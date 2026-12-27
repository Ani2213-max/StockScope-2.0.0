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
<header><h1>STOCKSCOPE · GENESIS</h1><p class="mut">genesis-rc1 · Galaxy navigation · research &amp; paper only</p></header>
<p class="banner">EXPERIMENTAL · PAPER ONLY · UNTESTED — original engine failed validation (-28% vs +128.7% benchmark). Not advice. No broker. Default answer: NO QUALIFYING OPPORTUNITY.</p>

<section id="tab-HOME"><div class="card"><h2>Today</h2><div id="verdict"></div>
<p class="mut">Enter a candidate under OPPORTUNITIES. Missing data is never neutral-filled; SENTINEL can veto anything.</p></div>
<div class="card"><h2>9 services</h2><p class="mut">GENESIS PRIME · QUANTUM · SENTINEL · NEXUS · PULSE · RADAR · VAULT · CHRONOS · ARGUS — deterministic, labelled UNTESTED. Detail under INTELLIGENCE.</p></div></section>

<section id="tab-OPPORTUNITIES"><div class="card"><h2>Candidate (manual / synthetic demo)</h2>
<label>Symbol</label><input id="c-sym" value="DEMO" autocomplete="off">
<label>Legacy score 0–100 (record only — IC~0, NOT a gate)</label><input id="c-score" type="number" inputmode="decimal" placeholder="optional, never gates">
<label>Coverage %</label><input id="c-cov" type="number" inputmode="decimal" placeholder="missing = veto">
<label>Bars of history</label><input id="c-bars" type="number" inputmode="numeric" placeholder="missing = veto">
<label>Linked evidence score</label><input id="c-linked" type="number" inputmode="decimal" placeholder="missing = abstain">
<label><input id="c-stale" type="checkbox" style="width:auto"> Data is stale / snapshot</label>
<div id="votes"></div></div>
<div class="card"><h2>RADAR scanner + alternatives</h2><div id="scan"></div></div></section>

<section id="tab-PORTFOLIO"><div class="card"><h2>VAULT profile — phone only</h2>
<p class="mut">Stored in this phone's localStorage only. Never uploaded by this RC. Export under CONTROL.</p>
<label>Cash CAD</label><input id="v-cash" type="number" inputmode="decimal">
<label>Monthly contribution CAD</label><input id="v-monthly" type="number" inputmode="decimal">
<label>Horizon months</label><input id="v-months" type="number" inputmode="numeric">
<button class="act" id="v-save">Save on this phone</button><div id="vault-out"></div></div></section>

<section id="tab-INTELLIGENCE"><div class="card"><h2>Intelligence services</h2><div id="services"></div>
<p class="mut">Simplified from 14 Phoenix agents to 9. Deterministic rules, no LLM, no live feed in this RC.</p></div></section>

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
<p class="mut">Gates: no spend/card, no broker, merge-to-main/hosting/deletions NOT approved. Live app untouched; this is an RC only. Backend code is local-only, not hosted.</p></div></section>

<nav id="nav" aria-label="Galaxy"></nav>
<script>{core}</script>
<script>{app}</script>
</body></html>
"""
(ROOT/"docs/index.html").write_text(html)
print("built docs/index.html", len(html), "bytes")
