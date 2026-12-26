#!/usr/bin/env python3
"""Second version of three rules in Python, to check the C++ one.

Usage: python3 scripts/crosscheck.py data/sample.csv
"""
import csv
import datetime
import pathlib
import subprocess
import sys
import tempfile

BUY, SELL, SLIP, RF, DIV, START = 0.001, 0.001, 0.0005, 0.065, 0.013, 504


def average(values):
    return sum(values) / len(values)


def wants_in(rule, closes):
    if rule == "buy_and_hold":
        return True
    if rule == "sma_50_200":
        if len(closes) < 200:
            return False
        return average(closes[-50:]) > average(closes[-200:])
    if len(closes) <= 126:
        return False
    return closes[-1] > closes[-127]


def run(rule, bars):
    cash, units, want = 1.0, 0.0, False
    closes, values = [], []
    for i, (date, opening, close) in enumerate(bars):
        if i >= START:
            years = (date - bars[i - 1][0]).days / 365.25
            cash *= (1 + RF) ** years
            units *= (1 + DIV) ** years
            if want and units == 0:
                units = cash / (opening * (1 + SLIP) * (1 + BUY))
                cash = 0.0
            elif not want and units > 0:
                cash = units * opening * (1 - SLIP) * (1 - SELL)
                units = 0.0
            values.append(cash + units * close)
        closes.append(close)
        want = wants_in(rule, closes)
    return values


def main():
    data = pathlib.Path(sys.argv[1])
    root = pathlib.Path(__file__).resolve().parent.parent
    bars = []
    with open(data, newline="") as file:
        for row in csv.DictReader(file):
            if row["Close"] not in ("", "null"):
                date = datetime.date.fromisoformat(row["Date"][:10])
                bars.append((date, float(row["Open"]), float(row["Close"])))

    with tempfile.TemporaryDirectory() as temp:
        output = pathlib.Path(temp) / "equity.csv"
        subprocess.run([str(root / "build" / "backtester"), str(data), "--rf", str(RF),
                        "--div-yield", str(DIV), "--csv", str(output)],
                       check=True, stdout=subprocess.DEVNULL)
        with open(output, newline="") as file:
            theirs = list(csv.DictReader(file))

    failed = False
    for rule in ("buy_and_hold", "sma_50_200", "momentum_126"):
        ours = run(rule, bars)
        if len(ours) != len(theirs):
            sys.exit(f"{rule}: {len(ours)} days here, {len(theirs)} in the C++ output")
        # The C++ file keeps six significant figures.
        worst = max(abs(a / float(row[rule]) - 1) for a, row in zip(ours, theirs))
        print(f"{rule}: {len(ours)} days, largest difference {worst:.1e}")
        if worst > 1e-5:
            failed = True
    if failed:
        sys.exit("the two versions disagree")


if __name__ == "__main__":
    main()
