#!/usr/bin/env python3
"""Run the same rules on several markets. Prices only, no dividends."""
import argparse
import csv
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
# name, Yahoo symbol, assumed interest on cash
MARKETS = [
    ("NIFTY 50", "^NSEI", 0.065),
    ("SENSEX", "^BSESN", 0.065),
    ("Bank NIFTY", "^NSEBANK", 0.065),
    ("Nifty BeES ETF", "NIFTYBEES.NS", 0.065),
    ("S&P 500", "^GSPC", 0.02),
    ("FTSE 100", "^FTSE", 0.02),
    ("Nikkei 225", "^N225", 0.001),
]


def sharpes(symbol, rf, args, folder):
    """Download one market and return {(name, kind): Sharpe}."""
    data = folder / (symbol.strip("^").replace(".", "_") + ".csv")
    summary = data.with_suffix(".summary.csv")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_nifty.py"), "--symbol", symbol,
                    "--out", str(data), "--start", args.start, "--end", args.end],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([args.binary, str(data), "--rf", str(rf), "--summary", str(summary)],
                   check=True, stdout=subprocess.DEVNULL)
    with open(summary, newline="") as file:
        return {(row["name"], row["kind"]): float(row["sharpe"])
                for row in csv.DictReader(file) if row["kind"] != "yardstick"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2007-09-17")
    parser.add_argument("--end", required=True)
    parser.add_argument("--binary", default=str(ROOT / "build" / "backtester"))
    args = parser.parse_args()
    folder = ROOT / "data" / "markets"
    folder.mkdir(parents=True, exist_ok=True)

    print("Sharpe ratio by market (price only)")
    wins, done = {}, 0
    for name, symbol, rf in MARKETS:
        try:
            result = sharpes(symbol, rf, args, folder)
        except subprocess.CalledProcessError:
            print(f"{name:<16}  failed, see the error above")
            continue
        if done == 0:
            print(f"{'market':<16}" + "".join(f"{rule:>18}" for rule, kind in result))
        done += 1
        print(f"{name:<16}" + "".join(f"{value:>18.2f}" for value in result.values()))
        held = next(value for (rule, kind), value in result.items() if kind == "benchmark")
        for (rule, kind), value in result.items():
            if kind == "rule":
                wins[rule] = wins.get(rule, 0) + (value > held)
    if done == 0:
        sys.exit("no market could be run")
    for rule, count in wins.items():
        print(f"{rule} beat buy-and-hold in {count} of {done} markets")


if __name__ == "__main__":
    main()
