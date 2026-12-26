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
RULES = ["buy_and_hold", "sma_50_200", "momentum_126", "walk_forward"]


def sharpes(symbol, rf, args, folder):
    """Download one market and return {rule: Sharpe}."""
    data = folder / (symbol.strip("^").replace(".", "_") + ".csv")
    summary = data.with_suffix(".summary.csv")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_nifty.py"), "--symbol", symbol,
                    "--out", str(data), "--start", args.start, "--end", args.end],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([args.binary, str(data), "--rf", str(rf), "--summary", str(summary)],
                   check=True, stdout=subprocess.DEVNULL)
    with open(summary, newline="") as file:
        return {row["strategy"]: float(row["sharpe"]) for row in csv.DictReader(file)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2007-09-17")
    parser.add_argument("--end", required=True)
    parser.add_argument("--binary", default=str(ROOT / "build" / "backtester"))
    args = parser.parse_args()
    folder = ROOT / "data" / "markets"
    folder.mkdir(parents=True, exist_ok=True)

    print("Sharpe ratio by market (price only)")
    print(f"{'market':<16}" + "".join(f"{rule:>14}" for rule in RULES))
    wins = {rule: 0 for rule in RULES[1:]}
    done = 0
    for name, symbol, rf in MARKETS:
        try:
            result = sharpes(symbol, rf, args, folder)
        except subprocess.CalledProcessError:
            print(f"{name:<16}  failed, see the error above")
            continue
        done += 1
        print(f"{name:<16}" + "".join(f"{result[rule]:>14.2f}" for rule in RULES))
        for rule in wins:
            if result[rule] > result["buy_and_hold"]:
                wins[rule] += 1
    if done == 0:
        sys.exit("no market could be run")
    for rule, count in wins.items():
        print(f"{rule} beat buy-and-hold in {count} of {done} markets")


if __name__ == "__main__":
    main()
