#!/usr/bin/env python3
"""Watch NIFTY during market hours, on your own computer.

Shows what each rule said at the last close, and what it would say if today closed at the
latest price. Prices come from Yahoo Finance and may be delayed. Nothing is traded.

Needs: pip install yfinance, and a built backtester.
Usage: python3 scripts/live.py [--every 60] [--once]
"""
import argparse
import csv
import datetime
import pathlib
import subprocess
import sys
import tempfile
import time
import zoneinfo

import yfinance as yf

ROOT = pathlib.Path(__file__).resolve().parent.parent
IST = zoneinfo.ZoneInfo("Asia/Kolkata")
PRICES = ["Open", "High", "Low", "Close"]


def signals(bars, binary):
    """bars: list of (date, open, high, low, close). Returns {strategy: signal}."""
    with tempfile.TemporaryDirectory() as temp:
        data = pathlib.Path(temp) / "bars.csv"
        out = pathlib.Path(temp) / "signals.csv"
        with open(data, "w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Date", *PRICES])
            writer.writerows(bars)
        subprocess.run([binary, str(data), "--rf", "0.065", "--div-yield", "0.013",
                        "--signals", str(out)], check=True, stdout=subprocess.DEVNULL)
        with open(out, newline="") as file:
            return {row["strategy"]: row["signal"] for row in csv.DictReader(file)}


def show(binary) -> None:
    ticker = yf.Ticker("^NSEI")
    today = datetime.datetime.now(IST).date().isoformat()
    daily = ticker.history(period="max", interval="1d", auto_adjust=False)[PRICES].dropna()
    closed = [(day.strftime("%Y-%m-%d"), *row) for day, row in
              zip(daily.index, daily.itertuples(index=False, name=None))
              if day.strftime("%Y-%m-%d") < today]
    minutes = ticker.history(period="1d", interval="1m", auto_adjust=False)[PRICES].dropna()
    if not minutes.empty:
        minutes = minutes[minutes.index.strftime("%Y-%m-%d") == today]

    before = signals(closed, binary)
    if minutes.empty:
        print(f"No prices for today yet. Last close {closed[-1][4]:,.2f} on {closed[-1][0]}.")
        for name, signal in before.items():
            print(f"  {name:<14}{signal}")
        return

    now_bar = (today, minutes["Open"].iloc[0], minutes["High"].max(), minutes["Low"].min(),
               minutes["Close"].iloc[-1])
    if_closed_now = signals(closed + [now_bar], binary)
    stamp = minutes.index[-1].strftime("%H:%M")
    print(f"NIFTY 50  {now_bar[4]:,.2f}  at {stamp} IST (may be delayed)")
    print(f"  {'rule':<14}{'last close':<12}if it closed here")
    for name, signal in before.items():
        flag = "   <- would change" if if_closed_now[name] != signal and name != "fixed_mix" else ""
        print(f"  {name:<14}{signal:<12}{if_closed_now[name]}{flag}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--every", type=int, default=60, help="seconds between updates")
    parser.add_argument("--once", action="store_true", help="print once and stop")
    parser.add_argument("--binary", default=str(ROOT / "build" / "backtester"))
    args = parser.parse_args()
    if args.every < 30:
        sys.exit("--every must be at least 30, to be polite to Yahoo")

    while True:
        try:
            show(args.binary)
        except Exception as error:  # a failed download should not end the watch
            if args.once:
                raise
            print(f"could not update: {error}")
        if args.once:
            return
        try:
            time.sleep(args.every)
        except KeyboardInterrupt:
            return
        print()


if __name__ == "__main__":
    main()
