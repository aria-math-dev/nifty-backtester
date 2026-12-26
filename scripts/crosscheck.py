#!/usr/bin/env python3
"""Second version of all five rules in Python, to check the C++ one.

Usage: python3 scripts/crosscheck.py data/sample.csv [program]
"""
import csv
import datetime
import pathlib
import statistics
import subprocess
import sys
import tempfile

BUY, SELL, SLIP, RF, DIV = 0.001, 0.001, 0.0005, 0.065, 0.013
TRAIN, REFIT, BAND = 504, 126, 0.05
GRID = [(fast, slow) for fast in (5, 10, 20, 50) for slow in (50, 100, 150, 200) if fast < slow]
WARMUP = max(slow for _, slow in GRID)


# Each rule takes the closes so far and says what share of the money to hold.
def buy_and_hold(closes):
    return 1.0


def sma(fast, slow):
    def rule(closes):
        if len(closes) < slow:
            return 0.0
        return 1.0 if statistics.fmean(closes[-fast:]) > statistics.fmean(closes[-slow:]) else 0.0

    return rule


def momentum(closes):
    return 1.0 if len(closes) > 126 and closes[-1] > closes[-127] else 0.0


def walk_forward(bars):
    """Every REFIT days, take the pair with the best Sharpe ratio over the last TRAIN days."""
    pair = None

    def rule(closes):
        nonlocal pair
        seen = len(closes)
        if seen >= TRAIN and (seen - TRAIN) % REFIT == 0:
            window = bars[seen - TRAIN:seen]
            pair = max(GRID, key=lambda p: sharpe(run(sma(*p), window, WARMUP)[0], window, WARMUP))
        return sma(*pair)(closes) if pair else 0.0

    return rule


def run(rule, bars, start):
    """Value and share invested at each close from bar `start` on."""
    cash, units, want = 1.0, 0.0, 0.0
    closes, values, invested = [], [], []
    for i, (date, opening, close) in enumerate(bars):
        if i >= start:
            years = (date - bars[i - 1][0]).days / 365.25
            cash *= (1 + RF) ** years
            units *= (1 + DIV) ** years
            value = cash + units * opening
            entering = units == 0 and want > 0
            leaving = units > 0 and want == 0
            if entering or leaving or abs(units * opening / value - want) > BAND:
                change = -units if want == 0 else want * value / opening - units
                if change > 0:
                    price = opening * (1 + SLIP) * (1 + BUY)
                    bought = min(change, cash / price)
                    units += bought
                    cash -= bought * price
                else:
                    units += change
                    cash -= change * opening * (1 - SLIP) * (1 - SELL)
            values.append(cash + units * close)
            invested.append(units * close / values[-1])
        closes.append(close)
        want = rule(closes)
    return values, invested


def sharpe(values, bars, start):
    """Return above cash for each unit of risk, a year being as many bars as the data has."""
    dates = [date for date, _, _ in bars[start - 1:]]
    excess = [now / before - (1 + RF) ** ((day - last).days / 365.25)
              for before, now, last, day in zip([1.0] + values, values, dates, dates[1:])]
    spread = statistics.stdev(excess)
    if spread <= 1e-12:
        return 0.0
    per_year = len(excess) * 365.25 / (dates[-1] - dates[0]).days
    return statistics.fmean(excess) / spread * per_year ** 0.5


def main():
    data = pathlib.Path(sys.argv[1])
    root = pathlib.Path(__file__).resolve().parent.parent
    program = sys.argv[2] if len(sys.argv) > 2 else root / "build" / "backtester"
    bars = []
    with open(data, newline="") as file:
        for row in csv.DictReader(file):
            if row["Close"] not in ("", "null"):
                date = datetime.date.fromisoformat(row["Date"][:10])
                bars.append((date, float(row["Open"]), float(row["Close"])))

    with tempfile.TemporaryDirectory() as temp:
        output = pathlib.Path(temp) / "equity.csv"
        subprocess.run([str(program), str(data), "--rf", str(RF), "--div-yield", str(DIV),
                        "--csv", str(output)], check=True, stdout=subprocess.DEVNULL)
        with open(output, newline="") as file:
            theirs = list(csv.DictReader(file))

    ours = {"buy_and_hold": run(buy_and_hold, bars, TRAIN),
            "sma_50_200": run(sma(50, 200), bars, TRAIN),
            "momentum_126": run(momentum, bars, TRAIN),
            "walk_forward": run(walk_forward(bars), bars, TRAIN)}
    share = statistics.fmean(ours["walk_forward"][1])
    ours["fixed_mix"] = run(lambda closes: share, bars, TRAIN)

    failed = False
    for rule, (values, _) in ours.items():
        if len(values) != len(theirs):
            sys.exit(f"{rule}: {len(values)} days here, {len(theirs)} in the C++ output")
        # The C++ file keeps six significant figures.
        worst = max(abs(a / float(row[rule]) - 1) for a, row in zip(values, theirs))
        print(f"{rule}: {len(values)} days, largest difference {worst:.1e}")
        if worst > 1e-5:
            failed = True
    if failed:
        sys.exit("the two versions disagree")


if __name__ == "__main__":
    main()
