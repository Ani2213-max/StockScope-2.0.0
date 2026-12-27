"""FastAPI router for OMEGA endpoints. Auth: bearer token from
OMEGA_API_TOKEN (required in production, fail-closed); per-IP rate limit;
strict input validation; structured errors. Health is unauthenticated
but reveals no secrets."""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .alerts import AlertEngine, AlertRule, ScheduleSpec, due_runs, next_run
from .core import session_state, validate_ticker
from .engine import OmegaEngine
from .profile import TAX_NOTES_CA, position_size, realism_report
from .providers import UNAVAILABLE_SOURCES, OmegaProviderHub
from .scanner import scan
from .security import RateLimiter, check_bearer_token, health_payload, structured_log
from .validation import CostModel, calibration, run_backtest, validation_verdict, walk_forward

router = APIRouter(prefix="/api/omega", tags=["omega"])
_engine = OmegaEngine()
_limiter = RateLimiter(per_minute=int(os.getenv("OMEGA_RATE_LIMIT_PER_MIN", "120")))
_alerts = AlertEngine(state_path=os.getenv("OMEGA_ALERTS_PATH") or None)


def _auth(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    limit = _limiter.allow(client)
    if not limit["allowed"]:
        raise HTTPException(429, {"error": "rate limited", **limit})
    result = check_bearer_token(request.headers.get("authorization"),
                                os.getenv("OMEGA_API_TOKEN") or None,
                                os.getenv("OMEGA_ENV", "development"))
    if not result["ok"]:
        raise HTTPException(result["status"], {"error": result["error"]})


def _ticker_or_422(raw: str) -> str:
    try:
        return validate_ticker(raw)
    except ValueError as e:
        raise HTTPException(422, {"error": str(e)}) from e


@router.get("/health")
def omega_health() -> dict[str, Any]:
    return health_payload(_engine.hub.health_snapshot())


@router.get("/session")
def omega_session(market: str = Query("US")) -> dict[str, Any]:
    if market.upper() not in ("US", "CA"):
        raise HTTPException(422, {"error": "market must be US or CA"})
    return {"US": session_state("US"), "CA": session_state("CA")}


@router.get("/report/{ticker}", dependencies=[Depends(_auth)])
def omega_report(ticker: str) -> dict[str, Any]:
    t = _ticker_or_422(ticker)
    structured_log("omega_report", ticker=t)
    return _engine.report(t)


@router.get("/quote/{ticker}", dependencies=[Depends(_auth)])
def omega_quote(ticker: str) -> dict[str, Any]:
    return _engine.hub.get_quote(_ticker_or_422(ticker)).to_dict()


@router.get("/scanner", dependencies=[Depends(_auth)])
def omega_scanner(market: str = Query("US"), limit: int = Query(20, ge=1, le=50)) -> dict[str, Any]:
    if market.upper() not in ("US", "CA"):
        raise HTTPException(422, {"error": "market must be US or CA"})
    def fetch(t: str):
        env = _engine.hub.get_bars(t, "1y")
        return env.data
    return scan(market, fetch, limit=limit)


class ProfileInput(BaseModel):
    monthly_cad: float = Field(ge=0, le=100_000)
    years: float = Field(gt=0, le=60)
    target_cad: float | None = Field(default=None, gt=0)
    starting_cad: float = Field(default=0, ge=0)


@router.post("/profile/realism", dependencies=[Depends(_auth)])
def omega_profile(body: ProfileInput) -> dict[str, Any]:
    out = realism_report(body.monthly_cad, body.years, body.target_cad, body.starting_cad)
    out["tax_notes_ca"] = TAX_NOTES_CA
    return out


class SizeInput(BaseModel):
    account_cad: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    invalidation_price: float = Field(gt=0)
    currency: str = "CAD"
    fx_usdcad: float | None = None
    risk_pct: float = Field(default=1.0, ge=0.05, le=5.0)


@router.post("/profile/position-size", dependencies=[Depends(_auth)])
def omega_size(body: SizeInput) -> dict[str, Any]:
    try:
        return position_size(body.account_cad, body.entry_price, body.invalidation_price,
                             body.currency.upper(), body.fx_usdcad, body.risk_pct)
    except ValueError as e:
        raise HTTPException(422, {"error": str(e)}) from e


class PortfolioInput(BaseModel):
    positions: list[dict[str, Any]] = Field(max_length=100)


@router.post("/portfolio/review", dependencies=[Depends(_auth)])
def omega_portfolio(body: PortfolioInput) -> dict[str, Any]:
    try:
        return _engine.portfolio_review(body.positions)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, {"error": str(e)}) from e


class AlertRuleInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    ticker: str
    kind: str
    threshold: float
    cooldown_minutes: int = 240


@router.post("/alerts/rules", dependencies=[Depends(_auth)])
def omega_alert_add(body: AlertRuleInput) -> dict[str, Any]:
    try:
        rule = _alerts.add_rule(AlertRule(**body.model_dump()))
    except ValueError as e:
        raise HTTPException(422, {"error": str(e)}) from e
    return {"rule": rule.__dict__, "hosted": False,
            "note": "Alerts evaluate when the engine runs; no host/push is provisioned."}


@router.get("/alerts/schedule", dependencies=[Depends(_auth)])
def omega_schedule() -> dict[str, Any]:
    from datetime import datetime, timezone
    spec = ScheduleSpec()
    now = datetime.now(timezone.utc)
    return {"hosted": False, "note": spec.note,
            "due_now": due_runs(spec, now), "next_morning_brief": next_run(spec, now).isoformat()}


@router.get("/validation/{ticker}", dependencies=[Depends(_auth)])
def omega_validation(ticker: str) -> dict[str, Any]:
    t = _ticker_or_422(ticker)
    env = _engine.hub.get_bars(t, "5y")
    bars = env.data or []
    if len(bars) < 200:
        return {"ticker": t, "state": "unavailable",
                "reason": f"only {len(bars)} bars; need >=200 for validation",
                "bars_state": env.state.value}
    bench = _engine._benchmark_bars("CA" if t.endswith(".TO") else "US")
    full = run_backtest(bars, costs=CostModel(), benchmark_bars=bench)
    full.pop("trades", None)
    wf = walk_forward(bars)
    calib = calibration(bars)
    return {"ticker": t, "bars": len(bars), "bars_state": env.state.value,
            "backtest": full, "walk_forward": wf, "calibration": calib,
            "verdict": validation_verdict(full, wf, calib)}


@router.get("/sources", dependencies=[Depends(_auth)])
def omega_sources() -> dict[str, Any]:
    return {"free_providers": ["yahoo", "stooq", "sec_edgar", "stocktwits",
                               "frankfurter_fx", "treasury_fiscaldata", "fred_keyless_csv"],
            "unavailable": UNAVAILABLE_SOURCES,
            "cors_proxies": "forbidden in backend (enforced)"}
