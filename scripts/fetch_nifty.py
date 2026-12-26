#!/usr/bin/env python3
"""Download NIFTY 50 daily bars from Yahoo Finance into data/nifty50.csv.

Needs: pip install yfinance
Use --end YYYY-MM-DD to stop at a fixed date, so a later run covers the same days.
"""
import argparse
import datetime
import pathlib
import sys

import yfinance as yf


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", type=datetime.date.fromisoformat,
                        help="last date to keep, YYYY-MM-DD")
    args = parser.parse_args()

    out = pathlib.Path(__file__).resolve().parent.parent / "data" / "nifty50.csv"
    frame = yf.Ticker("^NSEI").history(period="max", interval="1d", auto_adjust=False)
    if frame.empty:
        sys.exit("Yahoo returned no data. Try again later.")
    frame = frame[["Open", "High", "Low", "Close"]].dropna()
    frame.index = frame.index.strftime("%Y-%m-%d")
    if args.end:
        frame = frame[frame.index <= args.end.isoformat()]
    frame.to_csv(out, index_label="Date")
    print(f"wrote {len(frame)} bars to {out}")


if __name__ == "__main__":
    main()
