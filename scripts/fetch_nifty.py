#!/usr/bin/env python3
"""Download daily prices from Yahoo Finance (pip install yfinance)."""
import argparse
import datetime
import pathlib
import sys
import time
import zoneinfo


def problem(dates, closes, today):
    """Why this download should not replace the last good page, or None if it looks right."""
    if len(dates) < 4700:  # NIFTY history from 2007; it only ever grows
        return f"only {len(dates)} days of history"
    if (today - datetime.date.fromisoformat(dates[-1])).days > 7:  # longer than any market holiday
        return f"newest price is from {dates[-1]}"
    for day, before, after in zip(dates[1:], closes, closes[1:]):
        if not 0.75 < after / before < 1.25:  # trading halts at a 20% move
            return f"price went from {before:.2f} to {after:.2f} on {day}"
    return None


def download(symbol, tries=3, wait=30):
    """Yahoo fails now and then, often by returning nothing, so ask again before giving up."""
    import yfinance as yf  # imported here so the check above can be tested without it

    for attempt in range(1, tries + 1):
        try:
            frame = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=False)
            if not frame.empty:
                return frame
            print("Yahoo returned no data")
        except Exception as error:
            print(f"download failed: {error}")
        if attempt < tries:
            time.sleep(wait * attempt)
    sys.exit("Yahoo returned no data. Try again later.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", type=datetime.date.fromisoformat,
                        help="last date to keep, YYYY-MM-DD")
    parser.add_argument("--completed-only", action="store_true",
                        help="drop today's bar before 16:00 IST")
    parser.add_argument("--start", type=datetime.date.fromisoformat,
                        help="first date to keep, YYYY-MM-DD")
    parser.add_argument("--symbol", default="^NSEI", help="Yahoo Finance symbol")
    parser.add_argument("--check", action="store_true",
                        help="stop if NIFTY prices are stale, short or jump implausibly")
    parser.add_argument("--out", type=pathlib.Path,
                        default=pathlib.Path(__file__).resolve().parent.parent / "data" / "nifty50.csv")
    args = parser.parse_args()

    frame = download(args.symbol)[["Open", "High", "Low", "Close"]].dropna()
    frame.index = frame.index.strftime("%Y-%m-%d")
    now = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Kolkata"))
    if args.completed_only and now.hour < 16:
        frame = frame[frame.index < now.date().isoformat()]
    if args.start:
        frame = frame[frame.index >= args.start.isoformat()]
    if args.end:
        frame = frame[frame.index <= args.end.isoformat()]
    if args.check:
        why = problem(list(frame.index), list(frame["Close"]), now.date())
        if why:
            sys.exit(f"not using this download: {why}")
    frame.to_csv(args.out, index_label="Date")
    print(f"wrote {len(frame)} bars to {args.out}")


if __name__ == "__main__":
    main()
