"""CAD paper lab: contributions, costs, FX spread, frozen version."""
from . import VERSION

def paper_trade(cash_cad, price, shares, currency="CAD", fee_cad=0.0, fx=1.36,
                fx_spread_pct=1.5, side="BUY"):
    shares = int(shares)
    if price <= 0 or shares <= 0: return {"ok": False, "reason": "Valid price + whole shares required."}
    price_cad = price * fx * (1 + (fx_spread_pct if side == "BUY" else -fx_spread_pct) / 100) \
        if currency == "USD" else price
    gross = shares * price_cad
    total = gross + fee_cad if side == "BUY" else gross - fee_cad
    if side == "BUY" and total > cash_cad:
        return {"ok": False, "reason": f"Paper cost ${total:.2f} exceeds paper cash ${cash_cad:.2f}."}
    return {"ok": True, "side": side, "shares": shares, "price_cad": price_cad,
            "total_cad": total, "cash_after_cad": cash_cad - total if side == "BUY" else cash_cad + total,
            "version": VERSION, "note": "Paper only; fee + FX spread included."}

def vault_realism(cash_cad=750, monthly_cad=100, months=12):
    def fv(rate):
        m = (1 + rate) ** (1 / 12) - 1; v = cash_cad
        for _ in range(months): v = v * (1 + m) + monthly_cad
        return v
    return {"contributed_cad": cash_cad + monthly_cad * months,
            "scenarios": {"cash_0pct": fv(0), "illustrative_5pct": fv(0.05),
                          "illustrative_10pct": fv(0.10), "drawdown_-20pct": fv(-0.20)},
            "note": "Illustrative arithmetic, not a forecast."}
