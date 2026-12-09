from app import yahoo


def series(v, n=1):
    return [(f"2025-0{i+1}-01", v) for i in range(n)]


def test_derive_ratios_from_statements():
    ts = {
        "quarterlyOperatingRevenue": series(250, 4), "quarterlyNetIncomeCommonStockholders": series(50, 4),
        "quarterlyOperatingIncome": series(75, 4), "quarterlyGrossProfit": series(125, 4),
        "annualOperatingRevenue": [("2023-12-31", 800), ("2024-12-31", 1000)],
        "annualNetIncomeCommonStockholders": [("2023-12-31", 100), ("2024-12-31", 150)],
        "quarterlyStockholdersEquity": series(1000), "quarterlyTotalDebt": series(500),
        "quarterlyOrdinarySharesNumber": series(100), "trailingFreeCashFlow": series(120),
    }
    d = yahoo.derive_fundamentals(ts, 20.0)
    assert d["market_cap"] == 2000 and d["pe"] == 10.0 and d["eps"] == 2.0
    assert round(d["revenue_growth"], 3) == 0.25 and round(d["earnings_growth"], 3) == 0.5
    assert d["roe"] == 0.2 and d["debt_equity"] == 0.5 and d["pb"] == 2.0
    assert d["net_margin"] == 0.2 and d["operating_margin"] == 0.3


def test_missing_inputs_stay_unavailable():
    d = yahoo.derive_fundamentals({}, 10.0)
    assert d.get("pe") is None and d.get("roe") is None and d.get("market_cap") is None
    d = yahoo.derive_fundamentals({"quarterlyNetIncomeCommonStockholders": series(-5, 4), "quarterlyOrdinarySharesNumber": series(10)}, 10.0)
    assert d.get("pe") is None          # negative earnings: P/E not meaningful, not invented
