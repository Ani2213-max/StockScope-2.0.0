"""Resilience primitives: token bucket, TTL cache (with stale reads +
optional disk persistence for restart survival), circuit breaker,
exponential backoff with jitter, in-flight dedupe, provider health."""
from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

from .core import ProviderError

T = TypeVar("T")


class TokenBucket:
    """Per-provider rate limit. `acquire` never blocks longer than max_wait;
    returns False so callers fail over instead of queueing unboundedly."""

    def __init__(self, rate_per_s: float, burst: int | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.rate, self.capacity = rate_per_s, float(burst or max(1, int(rate_per_s)))
        self.tokens, self.clock, self._last = self.capacity, clock, clock()
        self._lock = threading.Lock()
        self.rejected = 0

    def _refill(self) -> None:
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.rate)
        self._last = now

    def try_acquire(self, n: float = 1.0) -> bool:
        with self._lock:
            self._refill()
            if self.tokens >= n:
                self.tokens -= n
                return True
            self.rejected += 1
            return False

    def wait_time_s(self, n: float = 1.0) -> float:
        with self._lock:
            self._refill()
            return 0.0 if self.tokens >= n else (n - self.tokens) / self.rate


class TTLCache:
    """Thread-safe TTL cache. Expired entries remain readable via
    `get_stale` (explicitly labelled by callers) until evicted.
    Optional JSON disk backing survives process restart."""

    def __init__(self, max_entries: int = 2000, clock: Callable[[], float] = time.time,
                 disk_path: str | Path | None = None):
        self.max_entries, self.clock = max_entries, clock
        self.disk_path = Path(disk_path) if disk_path else None
        self._store: dict[str, tuple[float, float, Any]] = {}  # key -> (stored, ttl, value)
        self._lock = threading.Lock()
        self.hits = self.misses = self.stale_hits = 0
        if self.disk_path:
            self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.disk_path.read_text())
            for k, (stored, ttl, value) in raw.items():
                self._store[k] = (float(stored), float(ttl), value)
        except Exception:
            self._store = {}  # corrupt/absent cache is a cold start, not a crash

    def _persist(self) -> None:
        if not self.disk_path:
            return
        try:
            self.disk_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.disk_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({k: [s, t, v] for k, (s, t, v) in self._store.items()}))
            tmp.replace(self.disk_path)
        except Exception:
            pass  # cache persistence is best-effort; never fail a request for it

    def set(self, key: str, value: Any, ttl_s: float) -> None:
        with self._lock:
            if len(self._store) >= self.max_entries and key not in self._store:
                oldest = min(self._store, key=lambda k: self._store[k][0])
                del self._store[oldest]
            self._store[key] = (self.clock(), ttl_s, value)
            self._persist()

    def get(self, key: str) -> Any | None:
        with self._lock:
            row = self._store.get(key)
            if row and self.clock() - row[0] <= row[1]:
                self.hits += 1
                return row[2]
            self.misses += 1
            return None

    def get_stale(self, key: str) -> tuple[Any, float] | None:
        """(value, age_s) even if expired; caller MUST label it stale."""
        with self._lock:
            row = self._store.get(key)
            if not row:
                return None
            self.stale_hits += 1
            return row[2], self.clock() - row[0]

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._persist()


class CircuitBreaker:
    """Opens after `fail_threshold` consecutive failures; half-open probe
    after cooldown. 429s open it immediately for retry_after/cooldown."""

    def __init__(self, fail_threshold: int = 3, cooldown_s: float = 120.0,
                 clock: Callable[[], float] = time.monotonic):
        self.fail_threshold, self.cooldown_s, self.clock = fail_threshold, cooldown_s, clock
        self.failures = 0
        self.open_until = 0.0
        self.state = "closed"
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            if self.state == "open":
                if self.clock() >= self.open_until:
                    self.state = "half_open"
                    return True
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            self.failures, self.state, self.open_until = 0, "closed", 0.0

    def record_failure(self, retry_after_s: float | None = None, immediate: bool = False) -> None:
        with self._lock:
            self.failures += 1
            if immediate or self.failures >= self.fail_threshold or self.state == "half_open":
                self.state = "open"
                self.open_until = self.clock() + max(self.cooldown_s, retry_after_s or 0)


@dataclass
class ProviderHealth:
    name: str
    successes: int = 0
    failures: int = 0
    last_success_at: float | None = None
    last_failure_at: float | None = None
    last_error: dict[str, Any] | None = None
    latency_ema_s: float | None = None
    breaker_state: str = "closed"

    def to_dict(self) -> dict[str, Any]:
        total = self.successes + self.failures
        return {"provider": self.name, "successes": self.successes, "failures": self.failures,
                "success_rate": round(self.successes / total, 4) if total else None,
                "last_success_at": self.last_success_at, "last_failure_at": self.last_failure_at,
                "last_error": self.last_error, "latency_ema_s": self.latency_ema_s,
                "circuit": self.breaker_state,
                "state": "ok" if total and self.failures == 0 else
                         ("degraded" if self.successes else ("unavailable" if total else "unknown"))}


class HealthRegistry:
    def __init__(self):
        self._h: dict[str, ProviderHealth] = {}
        self._lock = threading.Lock()

    def _get(self, name: str) -> ProviderHealth:
        return self._h.setdefault(name, ProviderHealth(name))

    def success(self, name: str, latency_s: float, breaker_state: str = "closed") -> None:
        with self._lock:
            h = self._get(name)
            h.successes += 1
            h.last_success_at = time.time()
            h.breaker_state = breaker_state
            h.latency_ema_s = latency_s if h.latency_ema_s is None else 0.7 * h.latency_ema_s + 0.3 * latency_s

    def failure(self, name: str, error: ProviderError, breaker_state: str = "closed") -> None:
        with self._lock:
            h = self._get(name)
            h.failures += 1
            h.last_failure_at = time.time()
            h.last_error = error.to_dict()
            h.breaker_state = breaker_state

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {k: v.to_dict() for k, v in sorted(self._h.items())}


def backoff_delays(attempts: int, base_s: float = 0.5, cap_s: float = 30.0,
                   rng: random.Random | None = None) -> list[float]:
    """Exponential backoff with full jitter: delay_i in [0, min(cap, base*2^i)]."""
    rng = rng or random.Random()
    return [rng.uniform(0, min(cap_s, base_s * (2 ** i))) for i in range(max(0, attempts - 1))]


class InFlightDedupe:
    """Concurrent identical requests share one execution (leader runs,
    followers wait for the same result/exception)."""

    def __init__(self):
        self._inflight: dict[str, threading.Event] = {}
        self._results: dict[str, tuple[Any, BaseException | None]] = {}
        self._lock = threading.Lock()
        self.deduped = 0

    def run(self, key: str, fn: Callable[[], T]) -> T:
        with self._lock:
            event = self._inflight.get(key)
            if event is None:
                event = threading.Event()
                self._inflight[key] = event
                leader = True
            else:
                leader = False
                self.deduped += 1
        if not leader:
            event.wait(timeout=120)
            value, exc = self._results.get(key, (None, RuntimeError("dedupe leader vanished")))
            if exc:
                raise exc
            return value
        try:
            value = fn()
            self._results[key] = (value, None)
            return value
        except BaseException as exc:  # noqa: BLE001 - re-raised to all waiters
            self._results[key] = (None, exc)
            raise
        finally:
            with self._lock:
                self._inflight.pop(key, None)
            event.set()
            # keep result briefly for late followers, then it is overwritten next run


@dataclass
class ResilientCaller:
    """Wraps one provider call with bucket + breaker + retry/backoff + health."""
    provider: str
    bucket: TokenBucket
    breaker: CircuitBreaker
    health: HealthRegistry
    attempts: int = 3
    base_backoff_s: float = 0.5
    sleep: Callable[[float], None] = time.sleep
    rng: random.Random = field(default_factory=random.Random)

    def call(self, fn: Callable[[], T]) -> T:
        if not self.breaker.allow():
            err = ProviderError(self.provider, "circuit_open",
                                "circuit breaker open after recent failures", retryable=True)
            self.health.failure(self.provider, err, self.breaker.state)
            raise err
        if not self.bucket.try_acquire():
            err = ProviderError(self.provider, "rate_limited_local",
                                "local token bucket empty; failing over",
                                retryable=True, retry_after_s=self.bucket.wait_time_s())
            self.health.failure(self.provider, err, self.breaker.state)
            raise err
        delays = backoff_delays(self.attempts, self.base_backoff_s, rng=self.rng)
        last: ProviderError | None = None
        for i in range(self.attempts):
            started = time.monotonic()
            try:
                result = fn()
                self.breaker.record_success()
                self.health.success(self.provider, time.monotonic() - started, self.breaker.state)
                return result
            except ProviderError as exc:
                last = exc
                if not exc.retryable or i == self.attempts - 1:
                    break
                wait = exc.retry_after_s if exc.retry_after_s is not None else delays[i]
                self.sleep(min(wait, 30.0))
        assert last is not None
        immediate = last.kind in {"http_429", "http_403"}
        self.breaker.record_failure(last.retry_after_s, immediate=immediate)
        self.health.failure(self.provider, last, self.breaker.state)
        raise last
