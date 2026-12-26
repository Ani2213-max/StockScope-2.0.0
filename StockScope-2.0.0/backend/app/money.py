"""Owner ledger. Amounts persist as decimal strings, API numbers are display values.

Only the execution ledger changes settled balances. Jobs and forecasts have no
side effects. A writer replays and validates the entire ledger under SQLite's
write lock before committing its append and the legacy portfolio projection.
"""
from __future__ import annotations

import calendar
import csv
import io
import json
import secrets
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal as D, ROUND_DOWN
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .db import db_session, init_db
from .service import display_symbol, listing_id, normalize_symbol

Amount = Annotated[D, Field(ge=0, lt=10**12, decimal_places=8)]
Percent = Annotated[D, Field(ge=0, le=100, decimal_places=4)]
Key = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ZERO = D(0)
CURRENCIES = ("CAD", "USD")


def today():
    return datetime.now(ZoneInfo("America/Toronto")).date()


def cents(n):
    return D(n).quantize(D(".01"), rounding=ROUND_DOWN)


def require(condition, message):
    if not condition:
        raise HTTPException(409, message)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Record):
    bank_cad: Amount = ZERO
    settled_cad: Amount = ZERO
    settled_usd: Amount = ZERO
    pending_cad: Amount = ZERO
    unsettled_cad: Amount = ZERO
    reserved_cad: Amount = ZERO
    committed_cad: Amount = ZERO
    committed_usd: Amount = ZERO
    emergency_cad: Amount = ZERO
    minimum_cad: Amount = ZERO
    pay_cap: Amount = ZERO
    surplus_pct: Percent = ZERO
    trade_budget_cad: Amount = ZERO
    long_budget_cad: Amount = ZERO
    dip_budget_cad: Amount = ZERO
    risk_cad: Amount = ZERO
    open_risk_limit_cad: Amount = ZERO
    open_risk_cad: Amount = ZERO
    monthly_limit_cad: Amount = ZERO
    monthly_losses_cad: Amount = ZERO
    drawdown_pct: Percent = ZERO
    pause_pct: Percent = ZERO
    exposure_limit_cad: Amount = ZERO
    position_limit_cad: Amount = ZERO
    sector_limit_cad: Amount = ZERO
    correlation_pct: Percent = D(80)
    fee_cad: Amount = ZERO
    fx_pct: Percent = ZERO
    spread_bps: Amount = ZERO
    slippage_bps: Amount = ZERO
    increment: Annotated[D, Field(gt=0, le=100, decimal_places=8)] = D(1)
    fx: Amount | None = None
    fx_date: date | None = None
    horizon: str = Field(default="", max_length=80)
    assets: Literal["stocks", "etfs", "both"] = "both"
    goals: list[Literal["contributions", "gains", "distributions", "withdrawals"]] = Field(default_factory=list, max_length=4)
    start_cad: Amount = ZERO
    start_trade_cad: Amount = ZERO
    start_month: str = ""


class Schedule(Record):
    id: Key
    name: str = Field(min_length=1, max_length=64)
    amount: Amount
    next: date
    frequency: Literal["weekly", "biweekly", "twice monthly", "monthly", "irregular"] = "irregular"
    gross: bool = False
    deduction_pct: Percent = D(25)
    category: Literal["bill", "debt", "tax", "essential", "saving", "withdrawal"] = "bill"
    second_day: int = Field(default=15, ge=1, le=31)
    archived: bool = False


class Event(Record):
    id: Key
    kind: Literal["pay", "transfer", "settle", "bill", "opening", "buy", "sell",
                  "split", "deposit", "withdrawal", "dividend", "fee", "fx", "correct"]
    ref: str = Field(default="", max_length=90)
    amount: Amount = ZERO
    tips: Amount = ZERO
    received: Amount = ZERO
    currency: Literal["CAD", "USD"] = "CAD"
    account: str = Field(default="Brokerage", min_length=1, max_length=60)
    symbol: str = Field(default="", max_length=20)
    market: Literal["US", "CA"] = "CA"
    quantity: Amount = ZERO
    price: Amount = ZERO
    fee: Amount = ZERO
    date_paid: date | None = None
    horizon: str = Field(default="", max_length=80)
    sector: str = Field(default="", max_length=60)
    intent: Literal["long", "trade"] = "long"
    risk: Amount = ZERO
    setup_id: int | None = Field(default=None, ge=1)


class Import(Record):
    text: str = Field(max_length=100000)
    commit: bool = False


def init_money():
    # Money tables are versioned migration 7 in app.db; snapshot-era
    # databases that created them unversioned are adopted in place there.
    init_db()


def schedules(db, owner, kind):
    return [Schedule.model_validate_json(r[0]) for r in db.execute(
        "SELECT payload FROM money_profile WHERE owner=? AND kind=? ORDER BY rowid", (owner, kind))]


def settings(db, owner):
    row = db.execute("SELECT payload FROM money_profile WHERE owner=? AND kind='profile'", (owner,)).fetchone()
    return Profile.model_validate_json(row[0]) if row else Profile(), bool(row)


def dates(item, end):
    current = item.next
    while current <= end:
        yield current
        if item.frequency == "irregular":
            break
        if item.frequency in ("weekly", "biweekly"):
            current += timedelta(days=7 if item.frequency == "weekly" else 14)
            continue
        days = {item.next.day}
        if item.frequency == "twice monthly":
            days.add(item.second_day)
        last = calendar.monthrange(current.year, current.month)[1]
        options = [min(day, last) for day in days if min(day, last) > current.day]
        if options:
            current = current.replace(day=min(options))
        else:
            month = current.replace(day=last) + timedelta(days=1)
            current = month.replace(day=min(min(days), calendar.monthrange(month.year, month.month)[1]))


def history(db, owner):
    return [(Event.model_validate_json(r[0]), r[1]) for r in db.execute(
        "SELECT payload,recorded FROM money_events WHERE owner=? ORDER BY rowid", (owner,))]


def listing(event):
    try:
        event.symbol = normalize_symbol(event.symbol, event.market)
    except ValueError:
        raise HTTPException(422, "Invalid ticker or exchange")
    if event.currency != ("CAD" if event.market == "CA" else "USD"):
        raise HTTPException(422, "Use CAD for Canadian and USD for US listings")
    if event.date_paid and event.date_paid > today():
        raise HTTPException(422, "Use the actual purchase date or leave blank")
    if event.kind in {"opening", "buy", "sell", "split"} and not event.quantity:
        raise HTTPException(422, "Quantity must be positive")
    if event.kind in {"buy", "sell"} and not event.price:
        raise HTTPException(422, "Price must be positive")
    return event


def legacy(db, owner):
    for row in db.execute("""SELECT p.* FROM portfolio_positions p LEFT JOIN money_lots l
        ON p.id=l.position_id AND p.device_id=l.owner WHERE p.device_id=? AND l.id IS NULL""", (owner,)):
        yield row["id"], Event(id=f"legacy_{row['id']}", kind="opening", account="Imported",
            symbol=normalize_symbol(row["symbol"], row["market"]), market=row["market"],
            quantity=D(str(row["quantity"])).quantize(D(".00000001")),
            price=D(str(row["avg_cost"])).quantize(D(".00000001")), currency=row["currency"])


def position(event):
    return dict(id=event.id, symbol=event.symbol, market=event.market, currency=event.currency,
                quantity=event.quantity, avg_cost=event.price+event.fee/event.quantity,
                account=event.account, intent=event.intent, sector=event.sector,
                date_paid=event.date_paid, horizon=event.horizon, risk=event.risk,
                opening=event.kind == "opening")


def project(db, owner, lots):
    existing = dict(db.execute("SELECT id,position_id FROM money_lots WHERE owner=?", (owner,)))
    for key, row_id in existing.items():
        if key not in lots:
            db.execute("DELETE FROM portfolio_positions WHERE id=? AND device_id=?", (row_id, owner))
            db.execute("DELETE FROM money_lots WHERE id=? AND owner=?", (key, owner))
    for key, lot in lots.items():
        values = (lot["symbol"], lot["market"], str(lot["quantity"]), str(lot["avg_cost"]), lot["currency"])
        if key in existing:
            db.execute("""UPDATE portfolio_positions SET symbol=?,market=?,quantity=?,avg_cost=?,currency=?
                WHERE id=? AND device_id=?""", (*values, existing[key], owner))
        else:
            cursor = db.execute("""INSERT INTO portfolio_positions(symbol,market,quantity,avg_cost,currency,device_id,created_at)
                VALUES(?,?,?,?,?,?,?)""", (*values, owner, time.time()))
            db.execute("INSERT INTO money_lots VALUES(?,?,?)", (owner, key, cursor.lastrowid))


def replay(profile, events, month):
    cash = {"CAD": profile.settled_cad, "USD": profile.settled_usd}
    bank = profile.bank_cad
    payments, bills, pending, lots, lot_origin = {}, {}, {}, {}, {}
    transfers = defaultdict(D)
    metrics = ("realized", "distributions", "fees", "flows", "gains", "withdrawals", "loss", "income", "contributions")
    performance = {cur: dict.fromkeys(metrics, ZERO) for cur in cash}
    if profile.pending_cad:
        pending["opening_deposit"] = (profile.pending_cad, "CAD", "deposit")
    if profile.unsettled_cad:
        pending["opening_sale"] = (profile.unsettled_cad, "CAD", "sell")
    for event, stamp in events:
        kind, amount, cur, fee = event.kind, event.amount, event.currency, event.fee
        reference = event.ref
        in_month = (event.date_paid or datetime.fromtimestamp(stamp, ZoneInfo("America/Toronto")).date()).isoformat()[:7] == month
        stats = performance[cur]
        stats["fees"] += fee
        if kind == "pay":
            actual = amount + event.tips
            bank += actual - payments.get(reference, ZERO)
            payments[reference] = actual
        elif kind == "bill":
            require(reference not in bills, "This bill was already paid")
            bank -= amount
            bills[reference] = amount
        elif kind == "transfer":
            bank -= amount
            transfers[reference] += amount
            pending[event.id] = (amount, "CAD", kind)
        elif kind == "settle":
            require(reference in pending, "Already settled or unknown transfer")
            value, currency, source = pending.pop(reference)
            cash[currency] += value
            if source in ("transfer", "deposit"):
                stats["flows"] += value
                if in_month:
                    stats["contributions"] += value
        elif kind in ("opening", "buy", "correct"):
            if kind == "correct":
                require(reference in lots and lots[reference]["opening"], "Only an imported opening can be corrected")
                # Once part of the lot has been sold or split, replacing it
                # would resurrect shares and double-count the exit.
                require(lots[reference]["quantity"] == lot_origin.get(reference),
                        "This opening was already partly sold or split; record an adjustment instead")
                del lots[reference]
            if kind == "buy":
                cash[cur] -= event.quantity * event.price + fee
            if event.quantity:
                lots[event.id] = position(event)
                lots[event.id]["opening"] = kind != "buy"
                lot_origin[event.id] = event.quantity
        elif kind in ("sell", "split"):
            matching = [lot for lot in lots.values() if lot["symbol"] == event.symbol and
                        lot["market"] == event.market and lot["account"] == event.account and lot["currency"] == cur]
            require(matching, "No matching lots in this account")
            if kind == "split":
                for lot in matching:
                    require(D("0.00000001") <= lot["quantity"] * event.quantity < 10**12, "Check the split ratio")
                    lot["quantity"] *= event.quantity
                    lot["avg_cost"] /= event.quantity
                continue
            proceeds = cents(event.quantity * event.price - fee)
            require(proceeds >= 0, "Fee exceeds proceeds")
            pending[event.id] = (proceeds, cur, kind)
            remaining, basis = event.quantity, ZERO
            for lot in sorted(matching, key=lambda x: x["date_paid"] or date.min):
                sold = min(lot["quantity"], remaining)
                basis += sold * lot["avg_cost"]
                lot["risk"] *= (lot["quantity"]-sold)/lot["quantity"]
                lot["quantity"] -= sold
                remaining -= sold
                if not lot["quantity"]:
                    del lots[lot["id"]]
            require(not remaining, "Cannot sell more units than held")
            net = proceeds - basis
            stats["realized"] += net
            if in_month:
                stats["gains"] += net
                stats["loss"] += max(ZERO, -net)
        elif kind == "fx":
            require(event.received > 0, "Enter the actual amount received")
            cash[cur] -= amount + fee
            cash["USD" if cur == "CAD" else "CAD"] += event.received
        elif kind == "dividend":
            require(fee <= amount, "Fee exceeds the dividend")
            stats["distributions"] += amount - fee
            if in_month:
                stats["income"] += amount - fee
            cash[cur] += amount - fee
        elif kind == "fee":
            cash[cur] -= amount
            stats["fees"] += amount
            stats["realized"] -= amount
            if in_month:
                stats["loss"] += amount
                stats["gains"] -= amount
        else:
            sign = 1 if kind == "deposit" else -1
            require(kind != "deposit" or fee <= amount, "Fee exceeds the deposit")
            cash[cur] += sign * amount - fee
            stats["flows"] += sign * amount
            stats["realized"] -= fee
            if in_month:
                stats["loss"] += fee
                stats["gains"] -= fee
                stats["withdrawals" if sign < 0 else "contributions"] += amount
        require(min(cash.values()) >= 0, "Insufficient settled cash in this currency")
    return cash, bank, payments, bills, transfers, pending, lots, performance


def forecast(profile, jobs, bills, payments, paid, transfers, bank, reserved, day):
    end = day + timedelta(days=89)
    calendar_rows = []
    for kind, records, actual in (("pay", jobs, payments), ("bill", bills, paid)):
        for item in records:
            if item.archived:
                continue
            for due in dates(item, end):
                key = f"{item.id}:{due}"
                expected = cents(item.amount * (1-item.deduction_pct/100)) if item.gross and kind == "pay" else item.amount
                if due < day and key in actual and (kind == "bill" or (day-due).days > 31):
                    continue
                calendar_rows.append(dict(type=kind, name=item.name, ref=key, date=due.isoformat(),
                    due=due <= day, expected=expected, actual=actual.get(key),
                    irregular=item.frequency == "irregular", provisional=item.gross,
                    category=item.category, deduction_pct=item.deduction_pct))
    calendar_rows.sort(key=lambda row: (row["date"], row["type"]))
    obligations = sum((r["expected"] for r in calendar_rows if r["type"] == "bill" and r["actual"] is None), ZERO)
    protected = profile.minimum_cad + profile.emergency_cad
    surplus = bank - protected - obligations
    # A fixed portion of the pre-transfer surplus is available over all
    # simultaneous jobs. A second click cannot compound the percentage.
    transfers_made = sum((transfers[r["ref"]] for r in calendar_rows if r["type"] == "pay"), ZERO)
    available = max(ZERO, surplus)
    if profile.surplus_pct:
        pct_cap = cents((available+transfers_made)*profile.surplus_pct/100) - transfers_made
        available = max(ZERO, min(pct_cap, available))
    elif not profile.pay_cap:
        available = ZERO
    projected = low = bank
    due_count, next_pay, proposed = 0, None, ZERO
    for row in calendar_rows:
        if row["type"] == "bill":
            if row["actual"] is None:
                projected -= row["expected"]
        else:
            if row["actual"] is None:
                if row["due"]:
                    due_count += 1
                else:
                    if not row["irregular"]:
                        projected += row["expected"]
                next_pay = next_pay or row["date"]
            limit = row["actual"] or ZERO
            if profile.pay_cap:
                limit = min(limit, profile.pay_cap)
            suggestion = cents(max(ZERO, min(available, limit-transfers[row["ref"]])))
            available -= suggestion
            proposed += suggestion
            row.update(obligations=obligations, protected=protected, reserved=reserved,
                       suggestion=suggestion, buffer=surplus-proposed)
        low = min(low, projected)
        row["projection"] = projected
    if surplus < 0:
        reason = "Upcoming bills or protected cash exceed confirmed bank cash."
    elif not (profile.pay_cap or profile.surplus_pct):
        reason = "Choose a contribution limit to get a suggestion."
    elif not proposed:
        reason = "No unallocated confirmed pay within your limits."
    else:
        reason = "Based on confirmed deposits after protecting all unpaid bills due within 90 days."
    return calendar_rows, dict(surplus_cad=surplus, suggestion_cad=proposed, obligations_cad=obligations,
        protected_cad=protected, low_cad=low, due_pay=due_count, next_pay=next_pay, reason=reason)


def goals(profile, stats, month, fx):
    rows = []
    for goal in dict.fromkeys(profile.goals):
        metric = "income" if goal == "distributions" else goal
        usd = stats["USD"][metric]
        actual = None if usd and fx is None else stats["CAD"][metric] + usd*(fx or ZERO)
        def required(start):
            if not start or profile.start_month != month or goal in ("contributions", "withdrawals"):
                return None
            return [round(target*100/start, 2) for target in (500, 1000)]

        rows.append(dict(goal=goal, actual=actual, portfolio_pct=required(profile.start_cad),
            trade_pct=required(profile.start_trade_cad),
            gap=None if actual is None else [max(ZERO, n-actual) for n in (500, 1000)]))
    return rows


def plan_reservations(owner, db):
    from .setups import auto_holds, reserved
    return D(str(reserved(owner, conn=db))), D(str(auto_holds(owner, db)))


def holding_mark(db, lot):
    """Use only a compatible fresh mark, or the last completed bar when closed."""
    from . import eligibility
    market = lot["market"]
    symbol = display_symbol(lot["symbol"], market)
    row = db.execute("""SELECT payload,created_at FROM analysis_snapshots
                        WHERE symbol=? AND market=? ORDER BY created_at DESC LIMIT 1""",
                     (symbol, market)).fetchone()
    if not row:
        return None, None
    try:
        snapshot = json.loads(row[0])
        if snapshot.get("listing_id") != lot["listing_id"] or snapshot.get("currency") != lot["currency"]:
            return None, None
        snapshot["snapshot_at"] = row[1]
        check = eligibility.assess(snapshot)
        if check["eligible"]:
            quote = snapshot["quote"]
            return D(str(quote["price"])), quote["as_of_utc"]
        bar = snapshot.get("completed_bar") or {}
        value = bar.get("close")
        if (check["session"] == "closed" and check["last_session"] == bar.get("date")
                and eligibility.finite(value) and value > 0 and not snapshot["sources"]["stale"]):
            return D(str(value)), bar["date"]+" close"
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        pass
    return None, None


def mark_positions(db, positions, performance):
    marks = {}
    for stats in performance.values():
        stats.update(priced=0, held=0, unrealized=ZERO)
    for lot in positions:
        key = lot["listing_id"] = listing_id(lot["symbol"], lot["market"])
        if key not in marks:
            marks[key] = holding_mark(db, lot)
        price, as_of = marks[key]
        lot.update(last_price=price, as_of=as_of)
        stats = performance[lot["currency"]]
        stats["held"] += 1
        if price and lot["avg_cost"]:
            stats["priced"] += 1
            stats["unrealized"] += (price-lot["avg_cost"])*lot["quantity"]
    for stats in performance.values():
        if stats["priced"] != stats["held"]:
            stats["unrealized"] = None


def state(db, owner, *, materialize=False):
    p, configured = settings(db, owner)
    day = today()
    month = day.isoformat()[:7]
    jobs = schedules(db, owner, "job")
    bills = schedules(db, owner, "bill")
    events = history(db, owner)
    events.extend((item, time.time()) for _, item in legacy(db, owner))
    cash, bank, payments, paid, transfers, pending, lots, performance = replay(p, events, month)
    if materialize:
        project(db, owner, lots)
    saved, automatic = plan_reservations(owner, db)
    # A named reservation uses the dip envelope first. Existing unrelated
    # reserves and open commitments remain unavailable.
    reserved = p.reserved_cad + automatic + max(p.dip_budget_cad, saved-automatic)
    calendar_rows, overview = forecast(p, jobs, bills, payments, paid, transfers, bank, reserved, day)
    fx = p.fx if p.fx_date == day and p.fx else None
    positions = list(lots.values())
    mark_positions(db, positions, performance)
    value = sum((lot["quantity"]*max(lot["avg_cost"], lot["last_price"] or ZERO)*(D(1) if lot["currency"] == "CAD" else fx or ZERO)
                 for lot in positions), ZERO)
    trading = sum((lot["quantity"]*max(lot["avg_cost"], lot["last_price"] or ZERO)*(D(1) if lot["currency"] == "CAD" else fx or ZERO)
                   for lot in positions if lot["intent"] == "trade"), ZERO)
    incomplete = any(lot["avg_cost"] <= 0 or (lot["currency"] == "USD" and not fx) for lot in positions)
    unpriced = any(lot["last_price"] is None for lot in positions)
    capital = None
    if not incomplete and not unpriced and not (cash["USD"] and not fx):
        holdings = sum(lot["quantity"]*lot["last_price"]*(D(1) if lot["currency"] == "CAD" else fx)
                       for lot in positions)
        capital = cash["CAD"] + cash["USD"]*(fx or ZERO) + holdings
    open_risk = p.open_risk_cad + sum((lot["risk"] for lot in positions), ZERO)
    monthly_losses = p.monthly_losses_cad + performance["CAD"]["loss"] + performance["USD"]["loss"]*(fx or ZERO)
    open_left = max(ZERO, p.open_risk_limit_cad-open_risk)
    month_left = max(ZERO, p.monthly_limit_cad-monthly_losses-open_risk)
    pause = (
        "Complete your cash and risk limits." if not configured or not p.risk_cad or not p.pause_pct else
        "Confirm the CAD exchange rate and all opening costs." if incomplete or (not fx and performance["USD"]["loss"]) else
        "Refresh prices for all holdings." if unpriced else
        "Review reserves and open orders." if cash["CAD"] < saved+p.reserved_cad+p.committed_cad else
        "Drawdown pause reached." if p.drawdown_pct >= p.pause_pct else
        "Open or monthly loss limit reached." if not min(month_left, open_left) else
        "Set position, sector and exposure limits." if not min(p.position_limit_cad, p.sector_limit_cad, p.exposure_limit_cad) else
        "Confirm open risk for each trade." if any(lot["intent"] == "trade" and not lot["risk"] for lot in positions) else
        "Review the bank shortfall first." if overview["surplus_cad"] < 0 else ""
    )
    usd_free = max(ZERO, cash["USD"]-p.committed_usd)
    free = cents(max(ZERO, cash["CAD"]-reserved-p.committed_cad))
    trade_budget = max(ZERO, p.trade_budget_cad-trading)
    overview.update(configured=configured, free_cad=free, settled_cad=cash["CAD"], settled_usd=cash["USD"],
        reservable_cad=max(ZERO,cash["CAD"]-saved-p.reserved_cad-p.committed_cad),
        free_usd=usd_free, reserved_cad=reserved, saved_cad=saved, bank_cad=bank, positions=positions,
        risk_cad=p.risk_cad, remaining_open_risk_cad=open_left, remaining_monthly_risk_cad=month_left,
        position_limit_cad=p.position_limit_cad, sector_limit_cad=p.sector_limit_cad,
        exposure_limit_cad=max(ZERO, p.exposure_limit_cad-value), trade_budget_cad=trade_budget,
        trade_cad=min(free, trade_budget), capital_cad=capital, fx=fx, fee_cad=p.fee_cad, fx_pct=p.fx_pct,
        spread_bps=p.spread_bps, slippage_bps=p.slippage_bps, increment=p.increment,
        correlation_pct=p.correlation_pct, paused=bool(pause), pause_reason=pause, assets=p.assets, losses_cad=monthly_losses,
        long_cad=max(ZERO, p.long_budget_cad-(value-trading)), monthly=month)
    active_plans = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='setups'").fetchone():
        active_plans = [dict(r) for r in db.execute("""SELECT id,listing_id FROM setups WHERE owner=?
                        AND active=1 AND expires_at>? ORDER BY id""", (owner,time.time()))]
    return dict(version=1, active_plans=active_plans, today=day.isoformat(), summary=overview, profile=p.model_dump(),
        jobs=[item.model_dump() for item in jobs], bills=[item.model_dump() for item in bills],
        positions=positions, calendar=calendar_rows, performance=performance,
        pending=[dict(id=key, amount=v[0], currency=v[1], kind=v[2]) for key, v in pending.items()],
        ledger=[dict(**event.model_dump(), recorded=stamp) for event, stamp in reversed(events)],
        goals=goals(p, performance, month, fx))


def wire(obj):
    def encode(value):
        if isinstance(value, D):
            return float(value)
        if isinstance(value, date):
            return value.isoformat()
        raise TypeError
    return json.loads(json.dumps(obj, default=encode, allow_nan=False))


def summary(owner, conn=None):
    if conn is not None:
        return wire(state(conn, owner)["summary"])
    with db_session() as db:
        db.execute("BEGIN")
        return wire(state(db, owner)["summary"])


def write(db, owner, item):
    db.execute("INSERT INTO money_events VALUES(?,?,?,?)", (owner, item.id, item.model_dump_json(), time.time()))


def lock(db, owner):
    db.execute("BEGIN IMMEDIATE")
    for row_id, item in list(legacy(db, owner)):
        write(db, owner, item)
        db.execute("INSERT INTO money_lots VALUES(?,?,?)", (owner, item.id, row_id))


def duplicate_key(item):
    return (item.symbol, item.market, item.currency, item.account, item.quantity, item.price, item.date_paid)


def csv_positions(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    needed = {"symbol", "market", "currency", "account", "quantity", "price"}
    supported = needed | {"date_paid", "fee", "sector", "intent", "horizon", "risk"}
    try:
        headers = set(reader.fieldnames or [])
        if not needed <= headers <= supported or len(headers) != len(reader.fieldnames):
            raise HTTPException(422, "Use symbol,market,currency,account,quantity,price plus optional date_paid,fee,sector,intent,horizon,risk")
        rows = []
        for index, row in enumerate(reader, 2):
            if index > 201 or None in row or not all(row[k] for k in needed):
                raise HTTPException(422, f"Missing field, extra column or more than 200 positions at line {index}")
            rows.append(listing(Event(id=secrets.token_hex(16), kind="opening", **{k:v for k,v in row.items() if v})))
        if not rows:
            raise HTTPException(422, "No positions in this file")
        return rows
    except (ValidationError, csv.Error):
        raise HTTPException(422, f"Check CSV values on line {reader.line_num}")


def router_for(auth):
    api = APIRouter(prefix="/money")

    @api.get("")
    def get(owner: str = Depends(auth)):
        with db_session() as db:
            db.execute("BEGIN")
            return wire(state(db, owner))

    @api.post("/profile")
    def update(changes: dict, owner: str = Depends(auth)):
        with db_session() as db:
            lock(db, owner)
            previous, _ = settings(db, owner)
            if {"fx_date", "start_month"} & changes.keys():
                raise HTTPException(422, "Source dates are recorded automatically")
            settled = {item.ref for item, _ in history(db, owner) if item.kind == "settle"}
            if "fx" in changes:
                changes["fx_date"] = today()
            if {"start_cad", "start_trade_cad"} & changes.keys():
                changes["start_month"] = today().isoformat()[:7]
            try:
                profile = Profile.model_validate(previous.model_dump() | changes)
            except ValidationError:
                raise HTTPException(422, "Check balances, percentages and contribution limits")
            if "opening_deposit" in settled:
                require(profile.pending_cad == previous.pending_cad, "This opening deposit has cleared")
            if "opening_sale" in settled:
                require(profile.unsettled_cad == previous.unsettled_cad, "This opening sale has cleared")
            require(profile.start_trade_cad <= profile.start_cad, "Trading capital exceeds total capital")
            db.execute("INSERT OR REPLACE INTO money_profile VALUES(?,'profile','default',?)",
                       (owner, profile.model_dump_json()))
            return wire(state(db, owner))


    def schedule(kind: str, entry: Schedule, owner: str = Depends(auth)):
        with db_session() as db:
            lock(db, owner)
            require(today()-timedelta(days=3660) <= entry.next <= today()+timedelta(days=3660),
                    "Choose a date within ten years")
            require(entry.frequency != "twice monthly" or entry.next.day != entry.second_day,
                    "Choose a different second payday")
            db.execute("INSERT OR REPLACE INTO money_profile VALUES(?,?,?,?)",
                       (owner, kind, entry.id, entry.model_dump_json()))
            return wire(state(db, owner))

    @api.post("/event")
    def record(item: Event, owner: str = Depends(auth)):
        if item.id in {"opening_deposit", "opening_sale"} or item.id.startswith("legacy_"):
            raise HTTPException(422, "Select a different transaction ID")
        if item.kind in ("opening", "buy", "sell", "correct", "split"):
            listing(item)
        with db_session() as db:
            lock(db, owner)
            data = state(db, owner)
            existing = db.execute("SELECT payload FROM money_events WHERE owner=? AND id=?", (owner, item.id)).fetchone()
            if existing:
                original = Event.model_validate_json(existing[0])
                if item.kind == "settle" and original.kind == "settle":
                    item.amount, item.currency = original.amount, original.currency
                require(original == item, "Transaction ID already used")
                return wire(data)
            # Reject fields replay would silently ignore (or double-count),
            # so the ledger never shows a fee/amount that did nothing.
            holding = item.kind in ("opening", "buy", "sell", "correct", "split")
            if ((holding and item.amount) or (not holding and (item.quantity or item.price))
                    or (item.tips and item.kind != "pay")
                    or (item.received and item.kind != "fx")
                    or (item.fee and item.kind in ("pay", "transfer", "bill", "settle", "split", "fee"))):
                raise HTTPException(422, "Remove amounts that do not apply to this transaction type")
            if item.kind == "opening":
                require(not any(duplicate_key(e) == duplicate_key(item) for e, _ in history(db, owner)
                                if e.kind in ("opening", "buy", "correct")), "Opening position already recorded")
            if item.amount != cents(item.amount) or item.tips != cents(item.tips):
                raise HTTPException(422, "Enter cash amounts in dollars and cents")
            if item.kind == "settle":
                transaction = next((pending for pending in data["pending"] if pending["id"] == item.ref), None)
                require(transaction, "Already settled or unknown transfer")
                item.amount = cents(transaction["amount"])
                item.currency = transaction["currency"]
            if item.kind in ("pay", "transfer", "bill"):
                row = next((r for r in data["calendar"] if r["ref"] == item.ref and
                            r["type"] == ("bill" if item.kind == "bill" else "pay")), None)
                require(row and (row["due"] or item.kind == "bill"), "Check the due date and payment reference")
                require(item.currency == "CAD", "Bank payments use CAD")
                if item.kind == "transfer":
                    require(0 < item.amount <= row["suggestion"], "Transfer exceeds safe confirmed pay")
            if item.kind in ("buy", "withdrawal", "fx"):
                amount = item.quantity*item.price if item.kind == "buy" else item.amount
                available = data["summary"]["free_"+item.currency.lower()]
                if item.kind == "buy" and item.setup_id is not None:
                    from .setups import finish_fill
                    held = D(str(finish_fill(db, owner, item.setup_id, listing_id(item.symbol, item.market))))
                    if item.currency=="CAD":
                        # Re-read under the same write lock. An edited profile can
                        # reduce settled cash below a previously valid hold.
                        after = state(db, owner)["summary"]
                        available = min(available+held, after["reservable_cad"])
                require(amount+item.fee <= available,
                        "Release reserved cash or reduce the amount")
            if item.kind in ("deposit", "withdrawal", "fee", "dividend", "fx"):
                require(item.amount > 0, "Enter an amount above zero")
            if item.date_paid:
                require(item.date_paid <= today(), "Use a completed transaction date")
            write(db, owner, item)
            return wire(state(db, owner, materialize=True))

    @api.post("/csv")
    def upload(batch: Import, owner: str = Depends(auth)):
        rows = csv_positions(batch.text)
        with db_session() as db:
            if batch.commit:
                lock(db, owner)
            seen = {duplicate_key(e) for e, _ in history(db, owner) if e.kind in ("opening", "buy", "correct")}
            seen.update(duplicate_key(e) for _, e in legacy(db, owner))
            duplicates = []
            for index, row in enumerate(rows, 2):
                key = duplicate_key(row)
                if key in seen:
                    duplicates.append(index)
                seen.add(key)
            if not batch.commit:
                return wire(dict(rows=[row.model_dump() for row in rows], duplicates=duplicates))
            require(not duplicates, "Remove duplicate rows before importing")
            for row in rows:
                write(db, owner, row)
            return wire(state(db, owner, materialize=True))

    @api.post("/job")
    def job(entry: Schedule, owner: str = Depends(auth)):
        return schedule("job", entry, owner)

    @api.post("/bill")
    def bill(entry: Schedule, owner: str = Depends(auth)):
        return schedule("bill", entry, owner)

    return api
