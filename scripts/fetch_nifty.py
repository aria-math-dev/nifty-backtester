#!/usr/bin/env python3
"""Download daily prices from Yahoo Finance (pip install yfinance)."""
import argparse
import datetime
import pathlib
import sys
import zoneinfo

import yfinance as yf


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", type=datetime.date.fromisoformat,
                        help="last date to keep, YYYY-MM-DD")
    parser.add_argument("--completed-only", action="store_true",
                        help="drop today's bar before 16:00 IST")
    parser.add_argument("--start", type=datetime.date.fromisoformat,
                        help="first date to keep, YYYY-MM-DD")
    parser.add_argument("--symbol", default="^NSEI", help="Yahoo Finance symbol")
    parser.add_argument("--out", type=pathlib.Path,
                        default=pathlib.Path(__file__).resolve().parent.parent / "data" / "nifty50.csv")
    args = parser.parse_args()

    frame = yf.Ticker(args.symbol).history(period="max", interval="1d", auto_adjust=False)
    if frame.empty:
        sys.exit("Yahoo returned no data. Try again later.")
    frame = frame[["Open", "High", "Low", "Close"]].dropna()
    frame.index = frame.index.strftime("%Y-%m-%d")
    now = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Kolkata"))
    if args.completed_only and now.hour < 16:
        frame = frame[frame.index < now.date().isoformat()]
    if args.start:
        frame = frame[frame.index >= args.start.isoformat()]
    if args.end:
        frame = frame[frame.index <= args.end.isoformat()]
    frame.to_csv(args.out, index_label="Date")
    print(f"wrote {len(frame)} bars to {args.out}")


if __name__ == "__main__":
    main()
