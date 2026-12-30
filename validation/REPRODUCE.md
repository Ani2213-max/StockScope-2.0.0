# NEXUS 6.1 validation bundle — exact frozen baseline
- Tested commit: 4b3abfd96a1043447c2b06ab9edf5ea4abe05752. research/forecast-v1.js unchanged, SHA-256 0f51128eb22c42e69a558ed7f57bd9cbf6a36ba1576bcc247cac55e4a1c7e99d.
- PROTOCOL.md was frozen before outcomes. universe.json lists all 76 requested non-ETF US Discover tickers. CALENDAR_AUDIT.md documents the pre-score calendar correction and count typo.
- sources.json pins normalized input SHA-256s and public source commits. No source market data is distributed. Recreate the inputs with Node 18+ and network access:
  ```sh
  cd validation
  node fetch-data.cjs
  node replay.cjs --daily-risk
  ```
- The replay verifies each input hash, invokes the exact frozen model, checks a sample against direct fwForecast calls, and writes results.json. The repeated run with --daily-risk reproduced results.json byte-for-byte. daily-risk-results.json adds the documented fixed-sizing diagnostics; no model selections changed.
- If source fetch or checksum fails, stop; do not substitute prices. software-tests.txt is the 61-test baseline output (software tests, not trades).
- For the separate uploaded Muse handover, run: `python3 audit-muse.py /path/to/STOCKSCOPE-MUSE-HANDOVER.zip`. This checks the 40 archive checksums, all 15 daily return/NAV series, and the selected-output arithmetic; it cannot establish underlying sources or strategy signals. muse-audit.json is the actual output.
- MUSE-INTEGRATION.md explains the claims, fixes, remaining limits, and release gate.
