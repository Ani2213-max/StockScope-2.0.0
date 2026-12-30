"""Audit supplied output CSVs, without running Muse code or requiring its private data.
Usage: python3 audit-muse.py path/to/STOCKSCOPE-MUSE-HANDOVER.zip
This verifies arithmetic, not input integrity, strategy construction or a future edge.
"""
import csv, hashlib, io, json, math, statistics, sys, zipfile
from collections import defaultdict
from pathlib import PurePosixPath

with zipfile.ZipFile(sys.argv[1]) as archive:
    root = "STOCKSCOPE-MUSE-HANDOVER/"
    def read(name):
        return archive.read(root+name)
    def rows(name):
        return list(csv.DictReader(io.StringIO(read(name).decode())))
    checksums=read("CHECKSUMS.sha256").decode().splitlines()
    for line in checksums:
        expected, filename=line.split(maxsplit=1)
        filename=filename.lstrip("*").removeprefix("./")
        assert not PurePosixPath(filename).is_absolute() and ".." not in PurePosixPath(filename).parts
        assert hashlib.sha256(read(filename)).hexdigest()==expected, filename
    selected=[r for r in rows("RESULTS/predictions_price.csv") if r["selected"]=="True" and r["settled"]=="True"]
    grouped=defaultdict(list)
    for r in selected:
        assert math.isclose(float(r["net"]),float(r["gross"])-.003,abs_tol=1e-10)
        assert math.isclose(float(r["excess"]),float(r["net"])-float(r["bench"]),abs_tol=1e-10)
        grouped[(r["entry"],r["exit"])].append(float(r["net"]))
    sorted_groups=sorted(grouped)
    assert all(a[1]<b[0] for a,b in zip(sorted_groups,sorted_groups[1:]))
    # Equal capital within a block, no double counting, no positions on dates not supplied.
    nav=peak=1.; dd=0.
    for date in sorted_groups:
        nav*=1+statistics.mean(grouped[date]);peak=max(peak,nav);dd=min(dd,nav/peak-1)
    result={"checksum_files":len(checksums),"unverified_inputs":"Original Yahoo/ledger files absent",
            "muse_price":{"selected":len(selected),"profitable":sum(float(r["net"])>0 for r in selected)/len(selected),
                          "beat_benchmark":sum(float(r["excess"])>0 for r in selected)/len(selected),
                          "mean_excess":statistics.mean(float(r["excess"]) for r in selected),
                          "sequential_return_not_portfolio":math.prod(1+float(r["net"]) for r in selected)-1,
                          "completed_selected_blocks":len(grouped),"equal_weight_block_return":nav-1,"endpoint_drawdown":dd,
                          "warning":"Known settled rows only; missing/reviewed selections cannot be reconstructed. Not a full independently reproduced portfolio."},
            "quant_daily_arithmetic":{}}
    metrics={r["strategy"]:r for r in rows("RESULTS/metrics.csv")}
    controls={r["strategy"]:r for r in rows("RESULTS/controls.csv")}
    for name in archive.namelist():
        if not name.startswith(root+"RESULTS/daily_") or not name.endswith(".csv"):continue
        strategy=name.split("daily_",1)[1][:-4]
        daily=rows(name[len(root):])
        rets=[float(r["ret"]) for r in daily]; nav=peak=1.;dd=0.
        assert all(math.isfinite(r) and r>=-1 for r in rets)
        for row,r in zip(daily,rets):
            nav*=1+r;peak=max(peak,nav);dd=min(dd,nav/peak-1)
            assert math.isclose(nav*100000,float(row["nav"]),rel_tol=1e-9)
        stat={"sessions":len(daily),"total":nav-1,"drawdown":dd,"sharpe":statistics.mean(rets)/statistics.stdev(rets)*math.sqrt(252) if statistics.stdev(rets)>0 else 0.}
        expected=metrics.get(strategy) or controls.get(strategy)
        if expected:
            stat["total_matches"]=math.isclose(stat["total"],float(expected["total"]),abs_tol=1e-9)
            stat["drawdown_matches"]=math.isclose(stat["drawdown"],float(expected["max_dd"]),abs_tol=1e-9)
        result["quant_daily_arithmetic"][strategy]=stat
    print(json.dumps(result,indent=2,allow_nan=False))
