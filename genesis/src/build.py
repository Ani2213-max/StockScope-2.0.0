#!/usr/bin/env python3
"""Build docs/index.html (single-file PWA shell) from src/. Offline: manifest+sw+icon alongside."""
import pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
css = (ROOT/"src/genesis.css").read_text()
core = (ROOT/"src/genesis-core.js").read_text()
app = (ROOT/"src/genesis-app.js").read_text()
html = f"""<!DOCTYPE html>
<html lang="en" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<title>StockScope GENESIS (Experimental/Paper)</title>
<link rel="manifest" href="./manifest.webmanifest">
<link rel="apple-touch-icon" href="./icons/icon.svg">
<style>{css}</style></head><body>
<header><h1>STOCKSCOPE · GENESIS</h1><p class="mut">GENESIS live-1 (from genesis-rc1 b3235a8) · Galaxy navigation · research &amp; paper only</p></header>
<p class="banner">EXPERIMENTAL · PAPER ONLY · UNTESTED — original engine failed validation (-28% vs +128.7% benchmark). Not advice. No broker. Default answer: NO QUALIFYING OPPORTUNITY.</p>

<section id="tab-HOME"><div class="card"><h2>Today</h2><div id="verdict"></div>
<p class="mut">Enter a candidate under OPPORTUNITIES. Missing data is never neutral-filled; SENTINEL can veto anything.</p></div>
<div class="card"><h2>9 services</h2><p class="mut">GENESIS PRIME · QUANTUM · SENTINEL · NEXUS · PULSE · RADAR · VAULT · CHRONOS · ARGUS — deterministic, labelled UNTESTED. Detail under INTELLIGENCE.</p></div></section>

<section id="tab-OPPORTUNITIES"><div class="card"><h2>Candidate — live price + manual research inputs</h2>
<p class="mut">Fetch live fills bars from Yahoo daily history via free relays (rotation, 429 cooldown, 10-min cache). Failure = UNAVAILABLE + SENTINEL data-error veto. Coverage/linked come from integrated research in the main live app; missing is never neutral-filled.</p>
<button class="act" id="live-fetch">Fetch live price history (free relays)</button>
<label>Symbol</label><input id="c-sym" value="DEMO" autocomplete="off">
<label>Legacy score 0–100 (record only — IC~0, NOT a gate)</label><input id="c-score" type="number" inputmode="decimal" placeholder="optional, never gates">
<label>Coverage %</label><input id="c-cov" type="number" inputmode="decimal" placeholder="missing = veto">
<label>Bars of history</label><input id="c-bars" type="number" inputmode="numeric" placeholder="missing = veto">
<label>Linked evidence score</label><input id="c-linked" type="number" inputmode="decimal" placeholder="missing = abstain">
<label><input id="c-stale" type="checkbox" style="width:auto"> Data is stale / snapshot</label>
<div id="votes"></div></div>
<div class="card"><h2>RADAR scanner + alternatives</h2><div id="scan"></div></div>
<div class="card"><h2>Institutional / news coverage</h2><div id="coverage"></div></div></section>

<section id="tab-PORTFOLIO"><div class="card"><h2>VAULT profile — phone only</h2>
<p class="mut">Stored in this phone's localStorage only. Never uploaded by this RC. Export under CONTROL.</p>
<label>Cash CAD</label><input id="v-cash" type="number" inputmode="decimal">
<label>Monthly contribution CAD</label><input id="v-monthly" type="number" inputmode="decimal">
<label>Horizon months</label><input id="v-months" type="number" inputmode="numeric">
<label>Goal CAD</label><input id="v-goal" type="number" inputmode="decimal">
<label>Monthly income CAD</label><input id="v-income" type="number" inputmode="decimal">
<label>Monthly expenses CAD</label><input id="v-expenses" type="number" inputmode="decimal">
<label>Debt CAD</label><input id="v-debt" type="number" inputmode="decimal">
<label>Holdings value CAD</label><input id="v-holdings" type="number" inputmode="decimal">
<label>Max position % (SENTINEL cap)</label><input id="v-maxpos" type="number" inputmode="decimal">
<label>Max paper drawdown % (SENTINEL)</label><input id="v-maxdd" type="number" inputmode="decimal">
<button class="act" id="v-save">Save on this phone</button><div id="vault-out"></div></div></section>

<section id="tab-INTELLIGENCE"><div class="card"><h2>Intelligence services</h2><div id="services"></div>
<p class="mut">Simplified from 14 Phoenix agents to 9. Deterministic rules, no LLM. Each service shows a measurable metric under OPPORTUNITIES. Live price via free relays; linked coverage in integrated live app.</p></div></section>

<section id="tab-GENESIS CHAT"><div class="card"><h2>GENESIS CHAT</h2>
<p class="mut">Deterministic guidance from current state — not an LLM, no live data, cannot place trades.</p>
<label>Ask: why / cash / sentinel / proven</label><input id="chat-in" autocomplete="off">
<button class="act" id="chat-send">Ask GENESIS</button><p id="chat-out"></p></div></section>

<section id="tab-PAPER LAB"><div class="card"><h2>Paper lab — frozen, prospective</h2><div id="paper-out"></div>
<button class="act" id="paper-run">Record cash decision for all 5 portfolios</button>
<p class="mut">Original / Phoenix / Genesis / Passive / Risk-matched run separately in the backend lab. Cash decisions are recorded explicitly; silence is not a decision.</p></div></section>

<section id="tab-CONTROL"><div class="card"><h2>Control</h2>
<label><input id="kill" type="checkbox" style="width:auto"> SENTINEL kill switch (vetoes everything)</label>
<button class="ghost" id="theme">Toggle dark / light</button>
<button class="ghost" id="export">Export backup (vault + ledger JSON)</button>
<p class="mut">Gates: no spend/card, no broker, merge-to-main/hosting/deletions NOT approved. Ani authorized GENESIS experimental/paper on the live Pages branch 2026-12-27; rollback = prior live e9e496c (see genesis/GENESIS-LIVE.md). Backend code is local-only, not hosted.</p></div>
<div class="card"><h2>Notifications</h2><div id="notify-out"></div>
<label>Quiet from (Toronto)</label><input id="q-from" type="time">
<label>Quiet to (Toronto)</label><input id="q-to" type="time">
<button class="ghost" id="q-save">Save quiet hours on this phone</button></div></section>

<nav id="nav" aria-label="Galaxy"></nav>
<script>{core}</script>
<script>{app}</script>
</body></html>
"""
(ROOT/"docs/index.html").write_text(html)
print("built docs/index.html", len(html), "bytes")
