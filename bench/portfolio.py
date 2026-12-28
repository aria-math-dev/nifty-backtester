"""Measure the portfolio CLI including CSV parsing and writing, on Linux. No downloads."""
import argparse
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def inputs(root, count):
    # Deterministic, integer prices, modest gaps and periodic changes of holdings.
    days = [dt.date(2020, 1, 1) + dt.timedelta(days=n) for n in range(365)]
    days = [d for d in days if d.weekday() < 5][:252]
    with (root / "quotes").open("w", newline="") as q, (root / "orders").open("w", newline="") as t:
        prices, targets = csv.writer(q, lineterminator="\n"), csv.writer(t, lineterminator="\n")
        prices.writerow("date symbol open high low close volume factor dividend".split())
        targets.writerow(["date", "symbol", "weight"])
        for d, date in enumerate(days):
            for i in range(count):
                base = 100 + i + abs((d + i) % 20 - 10)
                prices.writerow((date, f"S{i}", base, base + 2, base - 1, base + 1, 100000, 1, 0))
                if d % 20 == 0 and (i + d // 20) % 2 == 0:
                    targets.writerow((date, f"S{i}", 1.9 / count))
    (root / "costs").write_text("from,name,value\n2010-01-01,stt_buy_bps,10\n")


def measure(root, count, exe, repeats):
    inputs(root, count)
    times, peaks, hashes = [], [], set()
    for _ in range(repeats):
        start = time.perf_counter()
        subprocess.run(["/usr/bin/time", "-f", "%M", "-o", "peak", exe, "--prices", "quotes",
                        "--targets", "orders", "--costs", "costs", "--out", "."], cwd=root, check=True)
        times.append(time.perf_counter() - start)
        peaks.append(int((root / "peak").read_text()))
        hashes.add(hashlib.sha256(b"".join((root / file).read_bytes() for file in
                   ("equity.csv", "trades.csv", "summary.csv", "holdings.csv"))).hexdigest())
    with (root / "equity.csv").open() as stream:
        equity = list(csv.DictReader(stream))
    if len(hashes) != 1 or len(equity) != 252 or min(float(r["cash"]) for r in equity) < -0.005:
        raise RuntimeError("Inconsistent output, missing days or overdraft")
    return {"assets": count, "sessions": 252, "runs": repeats, "median_seconds": round(statistics.median(times), 4),
            "max_rss_kib": max(peaks), "output_sha256": hashes.pop()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=Path("build/portfolio"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for size in (50, 100, 500):
            print(json.dumps(measure(Path(tmp), size, args.binary.resolve(), 3)), flush=True)
