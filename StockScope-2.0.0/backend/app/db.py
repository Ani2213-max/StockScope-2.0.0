from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Iterator

from .config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Ordered, append-only migrations. Never edit a shipped migration; add a new one.
MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "base schema", """
        CREATE TABLE cache (
            cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL,
            created_at REAL NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE watchlist (
            device_id TEXT NOT NULL DEFAULT 'local', symbol TEXT NOT NULL,
            market TEXT NOT NULL DEFAULT 'US', added_at REAL NOT NULL,
            PRIMARY KEY(device_id, symbol, market));
        CREATE TABLE analysis_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, market TEXT NOT NULL,
            score REAL NOT NULL, verdict TEXT NOT NULL, confidence REAL NOT NULL,
            payload TEXT NOT NULL, created_at REAL NOT NULL);
        CREATE INDEX idx_snapshots_symbol_date ON analysis_snapshots(symbol, market, created_at DESC);
        CREATE TABLE portfolio_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL DEFAULT 'local',
            symbol TEXT NOT NULL, market TEXT NOT NULL DEFAULT 'US',
            quantity REAL NOT NULL CHECK(quantity > 0), avg_cost REAL NOT NULL CHECK(avg_cost >= 0),
            currency TEXT NOT NULL DEFAULT 'USD', created_at REAL NOT NULL);
        CREATE TABLE alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL DEFAULT 'local',
            symbol TEXT NOT NULL, market TEXT NOT NULL DEFAULT 'US',
            kind TEXT NOT NULL DEFAULT 'verdict', threshold REAL, verdict TEXT NOT NULL DEFAULT 'Buy',
            enabled INTEGER NOT NULL DEFAULT 1, last_triggered REAL, created_at REAL NOT NULL);
    """),
    (2, "scan runs, notifications, devices", """
        CREATE TABLE scan_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, universe TEXT NOT NULL, market TEXT NOT NULL,
            status TEXT NOT NULL, started_at REAL NOT NULL, finished_at REAL,
            requested INTEGER NOT NULL DEFAULT 0, succeeded INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0, complete INTEGER NOT NULL DEFAULT 0, note TEXT);
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, alert_id INTEGER,
            title TEXT NOT NULL, body TEXT NOT NULL, symbol TEXT, market TEXT,
            created_at REAL NOT NULL, read INTEGER NOT NULL DEFAULT 0);
        CREATE INDEX idx_notifications_device ON notifications(device_id, created_at DESC);
        CREATE TABLE devices (
            device_id TEXT PRIMARY KEY, fcm_token TEXT, created_at REAL NOT NULL, last_seen REAL NOT NULL);
    """),
    (3, "latest snapshot lookup index", """
        CREATE INDEX idx_snapshots_created ON analysis_snapshots(created_at DESC);
    """),
    (4, "purge unsupported market data", """
        DELETE FROM watchlist WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM portfolio_positions WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM alerts WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM notifications WHERE upper(COALESCE(market, '')) NOT IN ('US', 'CA')
            OR (upper(COALESCE(market, '')) = 'US' AND upper(COALESCE(symbol, '')) GLOB '*.[A-Z][A-Z]');
        DELETE FROM analysis_snapshots WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM scan_runs WHERE upper(market) NOT IN ('US', 'CA')
            OR universe NOT IN ('SP500', 'NASDAQ100', 'TSX50', 'WATCHLIST');
        DELETE FROM cache;
    """),
    (5, "revalidate supported market data", """
        DELETE FROM watchlist WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM portfolio_positions WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM alerts WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM notifications WHERE upper(COALESCE(market, '')) NOT IN ('US', 'CA')
            OR (upper(COALESCE(market, '')) = 'US' AND upper(COALESCE(symbol, '')) GLOB '*.[A-Z][A-Z]');
        DELETE FROM analysis_snapshots WHERE upper(market) NOT IN ('US', 'CA')
            OR (upper(market) = 'US' AND upper(symbol) GLOB '*.[A-Z][A-Z]');
        DELETE FROM scan_runs WHERE upper(market) NOT IN ('US', 'CA')
            OR universe NOT IN ('SP500', 'NASDAQ100', 'TSX50', 'WATCHLIST');
        DELETE FROM cache;
    """),,
]


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at REAL)")
    row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
    return int(row["v"] or 0)


def init_db() -> int:
    """Apply pending migrations transactionally; returns the schema version."""
    conn = connect()
    try:
        version = current_version(conn)
        for number, name, sql in MIGRATIONS:
            if number <= version:
                continue
            try:
                conn.executescript("BEGIN;" + sql + "COMMIT;")
            except Exception:
                conn.execute("ROLLBACK") if conn.in_transaction else None
                raise
            conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
                         (number, name, time.time()))
            conn.commit()
            version = number
        return version
    finally:
        conn.close()


def cache_get(key: str) -> Any | None:
    now = time.time()
    with db_session() as conn:
        row = conn.execute("SELECT payload, expires_at FROM cache WHERE cache_key = ?", (key,)).fetchone()
        if not row:
            return None
        if row["expires_at"] < now:
            conn.execute("DELETE FROM cache WHERE cache_key = ?", (key,))
            return None
        try:
            return json.loads(row["payload"])
        except json.JSONDecodeError:
            conn.execute("DELETE FROM cache WHERE cache_key = ?", (key,))
            return None


def cache_get_stale(key: str) -> Any | None:
    """Return expired cache payloads too (used only as a labelled last-resort fallback)."""
    with db_session() as conn:
        row = conn.execute("SELECT payload FROM cache WHERE cache_key = ?", (key,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["payload"])
    except json.JSONDecodeError:
        return None


def cache_set(key: str, payload: Any, ttl: int) -> None:
    now = time.time()
    serialized = json.dumps(payload, separators=(",", ":"), default=str)
    with db_session() as conn:
        conn.execute(
            "INSERT INTO cache(cache_key,payload,created_at,expires_at) VALUES(?,?,?,?) "
            "ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, "
            "created_at=excluded.created_at, expires_at=excluded.expires_at",
            (key, serialized, now, now + ttl),
        )


def purge_expired_cache() -> int:
    with db_session() as conn:
        return conn.execute("DELETE FROM cache WHERE expires_at < ?", (time.time(),)).rowcount


def save_snapshot(symbol: str, market: str, analysis: dict[str, Any]) -> None:
    with db_session() as conn:
        conn.execute(
            "INSERT INTO analysis_snapshots(symbol,market,score,verdict,confidence,payload,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (symbol, market, analysis["score"], analysis["verdict"],
             analysis["confidence"], json.dumps(analysis, default=str), time.time()),
        )
