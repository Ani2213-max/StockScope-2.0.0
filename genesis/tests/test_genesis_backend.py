import json, pathlib, sys, unittest
from datetime import datetime, timezone
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from genesis import engine, ledger, providers, auth, scheduler, paperlab, export, health
V = json.loads((ROOT / "spec/parity-vectors.json").read_text())

class Parity(unittest.TestCase):
    def test_decisions(self):
        for v in V["decision_vectors"]:
            d = engine.decide(v["input"])
            self.assertEqual(d["verdict"], v["expect"]["verdict"], v["name"])
            self.assertEqual(d["vetoed"], v["expect"]["vetoed"], v["name"])
            self.assertEqual(d["vetoCodes"], v["expect"]["veto_codes"], v["name"])
    def test_vault(self):
        for v in V["vault_vectors"]:
            i = v["input"]; r = engine.vault(i["cashCAD"], i["monthlyCAD"], i["months"])
            self.assertEqual(r["contributedCAD"], v["expect"]["contributedCAD"], v["name"])
            self.assertEqual(r["scenarios"][0]["valueCAD"], v["expect"]["cashScenarioCAD"], v["name"])
    def test_paper(self):
        for v in V["paper_vectors"]:
            i = dict(v["input"]); cash = i.pop("cashCAD")
            kw = {("fx_spread_pct" if k == "fxSpreadPct" else k): val for k, val in i.items()}
            r = engine.paper_trade(cash, **kw)
            self.assertEqual(r["ok"], v["expect"]["ok"], v["name"])
            if "totalCAD" in v["expect"]: self.assertEqual(r["totalCAD"], v["expect"]["totalCAD"], v["name"])
            if "cashAfterCAD" in v["expect"]: self.assertEqual(r["cashAfterCAD"], v["expect"]["cashAfterCAD"], v["name"])
            if "shares" in v["expect"]: self.assertEqual(r["shares"], v["expect"]["shares"], v["name"])
    def test_scanner(self):
        for v in V["scanner_vectors"]:
            r = engine.scan(v["input"])
            self.assertEqual(r["qualifying"], v["expect"]["qualifying"], v["name"])
            self.assertEqual([x["symbol"] for x in r["ranked"]], v["expect"]["ranked"], v["name"])
            self.assertEqual(len(r["alternatives"]), v["expect"]["alternatives_count"], v["name"])
    def test_nine_services(self):
        self.assertEqual(len(engine.SERVICES), 9); self.assertIn("SENTINEL", engine.SERVICES)

    def test_votes_measurable(self):
        for v in V["vote_vectors"]:
            votes=engine.votes(v["input"])
            self.assertEqual([x["stance"] for x in votes],v["expect"]["stances"],v["name"])
            for x,exp in zip(votes,v["expect"]["metrics"]):
                self.assertTrue(x["metricLabel"])
                if exp is not None: self.assertEqual(x["metricValue"],exp,x["name"])
    def test_vault_complete(self):
        for v in V["vault_complete_vectors"]:
            r=engine.vault_complete(v["input"])
            for k,exp in v["expect"].items(): self.assertEqual(r[k],exp,k)
    def test_coverage_display(self):
        for v in V["coverage_vectors"]:
            r=engine.coverage_display(v["input"],v["symbol"])
            self.assertEqual(r["coverage"],v["expect"]["coverage"])
            self.assertEqual(r["availableCount"],v["expect"]["availableCount"])
            self.assertEqual([x["state"] for x in r["rows"]],v["expect"]["states"])
            self.assertIn(v["expect"]["note_contains"],r["institutionalNote"])
    def test_candidate_from_live(self):
        for v in V["candidate_vectors"]:
            r=engine.candidate_from_live(v["result"],v["linked"],v["vault"])
            for k,exp in v["expect"].items(): self.assertEqual(r[k],exp,k)
    def test_relay_decision(self):
        for v in V["relay_vectors"]:
            r=engine.relay_decision(v["state"],v["now"])
            self.assertEqual(r["action"],v["expect"]["action"]); self.assertEqual(r["waitMs"],v["expect"]["waitMs"])
    def test_yahoo_parse(self):
        for v in V["yahoo_vectors"]:
            r=engine.parse_yahoo_chart(v["input"])
            if "error_contains" in v["expect"]: self.assertIn(v["expect"]["error_contains"],r["error"])
            else:
                for k,exp in v["expect"].items(): self.assertEqual(r[k],exp,k)

class Ledger(unittest.TestCase):
    def test_chain_and_tamper(self):
        l = ledger.append([], "2026-12-27T08:15:03Z")
        l = ledger.append(l, "2026-12-27T08:16:03Z", decision="NO_TRADE_CASH")
        self.assertTrue(ledger.verify(l)["ok"])
        bad = [dict(e) for e in l]; bad[0]["verdict"] = "PAPER CANDIDATE — UNTESTED"
        self.assertFalse(ledger.verify(bad)["ok"])

class Providers(unittest.TestCase):
    def test_fallback_cache_circuit(self):
        bad = providers.FakeProvider(failures=99, status=429)
        good = providers.FakeProvider({"AAA": {"score": 80}})
        pool = providers.ProviderPool([bad, good], clock=lambda: 1000.0)
        bad.name, good.name = "bad", "good"
        pool.breakers = {p.name: providers.CircuitBreaker() for p in (bad, good)}
        pool.stats = {p.name: {"ok": 0, "err": 0, "last_status": None} for p in (bad, good)}
        r = pool.fetch("AAA"); self.assertEqual(r["source"], "good")
        self.assertEqual(pool.fetch("AAA")["source"], "cache")
        for _ in range(3): pool.fetch("ZZZ", use_cache=False)
        self.assertEqual(pool.health()["bad"]["circuit"], "open")
    def test_fail_closed_no_data(self):
        pool = providers.ProviderPool([providers.FakeProvider(failures=9)], clock=lambda: 0.0)
        r = pool.fetch("AAA"); self.assertIsNone(r["data"]); self.assertTrue(r["stale"])
    def test_backoff_and_queue(self):
        self.assertEqual([providers.backoff_delay(i) for i in range(4)], [1, 2, 4, 8])
        q = providers.PriorityQueue(); q.push("scan", 1); q.push("user", 0)
        self.assertEqual(q.pop(), "user"); self.assertEqual(q.pop(), "scan")
    def test_http_offline_by_default(self):
        with self.assertRaises(providers.ProviderError):
            providers.HttpProvider("x", "https://example.invalid/{symbol}").fetch("AAA")

class AuthScheduler(unittest.TestCase):
    def test_auth_fail_closed(self):
        self.assertFalse(auth.authorize("anything", env={})["ok"])
        self.assertFalse(auth.authorize(None, env={"GENESIS_API_TOKEN": "s"})["ok"])
        self.assertFalse(auth.authorize("wrong", env={"GENESIS_API_TOKEN": "s"})["ok"])
        self.assertTrue(auth.authorize("s", env={"GENESIS_API_TOKEN": "s"})["ok"])
    def test_scheduler(self):
        mon8 = datetime(2026, 12, 28, 8, 2)  # Monday
        self.assertIn("morning_briefing_email", scheduler.due_jobs(mon8))
        sat = datetime(2026, 12, 26, 8, 2)
        self.assertEqual(scheduler.due_jobs(sat), [])

class PaperLab(unittest.TestCase):
    def test_cash_decisions_recorded_for_all(self):
        lab = paperlab.PaperLab()
        recs = lab.run([], "2026-12-27T08:15:03Z")
        self.assertEqual(len(recs), 5)
        self.assertTrue(all(r["decision"] == "NO_TRADE_CASH" for r in recs))
        self.assertTrue(ledger.verify(lab.ledger)["ok"])
    def test_separate_portfolios_and_frozen(self):
        lab = paperlab.PaperLab()
        row = {"symbol": "AAA", "score": 85, "coverage": 90, "bars": 250,
               "linkedScore": 80, "priceCAD": 50}
        recs = {r["portfolio"]: r for r in lab.run([row], "2026-12-28T21:05:00Z")}
        self.assertEqual(recs["genesis"]["decision"], "PAPER_BUY")
        self.assertEqual(recs["passive"]["decision"], "NO_TRADE_CASH")
        self.assertLess(lab.portfolios["genesis"]["cashCAD"], 1000)
        self.assertEqual(lab.portfolios["passive"]["cashCAD"], 1000)
        self.assertIn("FAILED VALIDATION", lab.portfolios["original"]["frozenVersion"])
    def test_prospective_elapsed_not_fabricated(self):
        lab = paperlab.PaperLab()
        start = datetime(2026, 12, 27, 8, 15, 3, tzinfo=timezone.utc)
        self.assertEqual(lab.elapsed_days(start), 0.0)

class ExportHealth(unittest.TestCase):
    def test_export_roundtrip_and_tamper(self):
        lab = paperlab.PaperLab(); lab.run([], "2026-12-27T08:15:03Z")
        blob = export.export_state({"ledger": lab.ledger, "portfolios": lab.portfolios})
        self.assertTrue(export.verify_export(blob)["ok"])
        blob["state"]["portfolios"] = {}
        self.assertFalse(export.verify_export(blob)["ok"])
    def test_health_honest_not_hosted(self):
        h = health.health(lab=paperlab.PaperLab())
        self.assertFalse(h["hosted"])

if __name__ == "__main__":
    unittest.main(verbosity=1)
