"""Descriptive checks on frozen daily wealth paths. No downloads, fitting or strategy selection."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

import numpy as np


def risk(paths):
    p = np.asarray(paths, dtype=float)
    if not np.isfinite(p).all() or (p <= 0).any():
        raise ValueError("Nonpositive or missing daily portfolio value")
    r = p[..., 1:] / p[..., :-1] - 1
    sd = r.std(axis=-1, ddof=1)
    if np.any(sd == 0):
        raise ValueError("Undefined Sharpe ratio")
    return (r.mean(axis=-1) * np.sqrt(252) / sd,
            (p / np.maximum.accumulate(p, axis=-1) - 1).min(axis=-1))


def generate(folder, code, market):
    raw = gzip.decompress((folder / (code + "-factor-rows.json.gz")).read_bytes())
    obj = json.loads(raw)
    dates, nav = obj["navDates"], obj["nav"]
    n = len(dates) - 1
    if (dates != sorted(set(dates)) or n % 5 or n < 60 or set(nav) != set(market["risks"])
            or market["firstEntry"] != dates[1] or market["end"] != dates[-1]):
        raise ValueError("Wrong vintage or incomplete path")
    # Circular 20-session blocks start at portfolio boundaries. Use the same draws
    # within a market. Rebuild full paths, including the peak at the initial unit.
    seed, reps, block = 20270101, 4000, 20
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n // 5, (reps, (n + block - 1) // block)) * 5
    indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(reps, -1)[:, :n]
    results = {}
    for name, values in nav.items():
        p = np.asarray(values, dtype=float)
        if len(p) != n + 1 or p[0] != 1:
            raise ValueError("Incomplete history")
        expected = market["risks"][name]
        s, d = risk(p)
        np.testing.assert_allclose([s, d, p[-1]-1],
                                   [expected["sharpe"], expected["maxDD"], expected["total"]],
                                   atol=1e-9, rtol=0)
        daily = p[1:] / p[:-1]
        trials = []
        for batch in np.array_split(indices, 20):
            paths = np.column_stack((np.ones(len(batch)), daily[batch].cumprod(axis=1)))
            trials.append(np.stack(risk(paths), axis=1))
        intervals = np.quantile(np.vstack(trials), [.025, .975], axis=0)
        entry = {"sharpe": intervals[:, 0].tolist(), "drawdown": intervals[:, 1].tolist()}
        if name not in ("SPY", "XIU.TO"):
            # At 30 bp the five-session multiplier is gross minus 0.003.
            gross = p[5::5] / p[:-5:5] + .003
            for bp in (10, 30, 50):
                np.testing.assert_allclose(np.prod(gross-bp/10000),
                                           expected["endingMultipliers"][str(bp)], rtol=1e-9)
            if min(gross) <= .006:
                raise ValueError("Nonpositive net value under doubled costs")
            entry["doubleCostTotal"] = float(np.prod(gross-.006)-1)
        results[name] = entry
    return dict(days=n, block=block, seed=seed, draws=reps, first=dates[1], last=dates[-1],
                inputSha256=hashlib.sha256(raw).hexdigest(), rows=results,
                studySha256=hashlib.sha256(json.dumps([market["risks"], market["chart"]],
                                                      sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    data = Path(sys.argv[1])
    study = json.loads((data / "study.json").read_text(), parse_int=float)
    output = {c: generate(data, c, study[c]) for c in ("US", "CA")}
    print(json.dumps(output, sort_keys=True, indent=2, allow_nan=False))
