# Forward evidence release (NEXUS 6)

The previous directional models remain disabled for execution. This release adds measurable, timestamped paper observations in Research, Discover, and the NEXUS evidence ledger. It is not a validated profitable strategy.

## One frozen historical experiment

The protocol in FORECAST_PROTOCOL.md was fixed before this run; no parameter changes were made after evaluation. On the separate 2003–2007 convenience dataset (56 stocks, 79 distinct signal dates), 4,403 walk-forward observations produced 91 selections. 32 selections beat the benchmark after assumed costs (35.2%); 36 had positive net price returns (39.6%); mean excess -0.689%, mean net -0.550%, Brier skill -0.789%. Twenty-one large gaps required review. Raw-gap sensitivity also failed (89 selections, 32.6% hit rate, -0.740% mean excess). The rule is rejected, weight zero. Results are not independent across stocks and the historical universe and corporate-action adjustment provenance are incomplete.

To reproduce: obtain the input CSVs listed in DATA_SOURCES.json into research/sample-data (verify each with git hash-object), then run:
 
    node research/evaluate-v1.cjs research/sample-data > reproduced.json
    node --test tests/*.test.cjs

No market data is bundled. The JSON report is historical research, not a current forecast. The direct Form 4 cluster hypothesis is separate and has no validated performance yet.

The app records live-source observations locally when eligible Research/Discover runs are opened, includes abstentions and controls, freezes the definition before later prices are observed, and can settle them on subsequent visits. NEXUS > Measured, not guessed shows counts, same-benchmark excess and calibration, and can export the local ledger. Browser-only storage is not tamper-proof, not shared across devices, and not a closed-app monitoring service. The nine separate paper portfolios, main branch and real trading are untouched. Browser integration tested via VM with synthetic fixture; physical iPhone/live provider and deployment still require verification.
