#!/usr/bin/env python3
"""Join NSE price and total returns files into daily bars that include dividends.

Download both by hand from niftyindices.com (several date ranges are fine), then:
python3 scripts/merge_tri.py data/nse/price*.csv data/nse/total*.csv --out data/nse_merged.csv
"""
import argparse
import csv
import datetime
import pathlib
import sys

DATE_FORMATS = ("%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%Y-%m-%d", "%d-%m-%Y")


def plain(name):
    return name.lower().replace(" ", "")


def parse_date(text):
    for pattern in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text.strip(), pattern).date()
        except ValueError:
            pass
    sys.exit(f"cannot read the date {text!r}")


def number(text):
    """A positive number, or None where the file has nothing."""
    text = (text or "").strip().replace(",", "")
    if text in ("", "-"):
        return None
    value = float(text)
    if value <= 0:
        return None
    return value


def add(table, date, value, path):
    if date in table and table[date] != value:
        sys.exit(f"{path}: two different values for {date}")
    table[date] = value


def read(paths):
    prices, totals = {}, {}
    for path in paths:
        with open(path, newline="", encoding="utf-8-sig") as file:
            rows = csv.DictReader(file)
            columns = {plain(name): name for name in rows.fieldnames or []}
            is_total = "totalreturnsindex" in columns
            is_price = all(name in columns for name in ("open", "high", "low", "close"))
            if "date" not in columns or not (is_total or is_price):
                sys.exit(f"{path}: unexpected columns {rows.fieldnames}")
            for row in rows:
                if "indexname" in columns and plain(row[columns["indexname"]].strip()) != "nifty50":
                    sys.exit(f"{path}: this is {row[columns['indexname']]}, not NIFTY 50")
                date = parse_date(row[columns["date"]])
                if is_total:
                    add(totals, date, number(row[columns["totalreturnsindex"]]), path)
                else:
                    bar = tuple(number(row[columns[n]]) for n in ("open", "high", "low", "close"))
                    add(prices, date, bar, path)
    return prices, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=pathlib.Path)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    args = parser.parse_args()

    prices, totals = read(args.files)
    if not prices or not totals:
        sys.exit("need at least one price file and one total returns file")

    bars, no_open = [], 0
    for date in sorted(prices):
        opening, high, low, close = prices[date]
        total = totals.get(date)
        if close is None or total is None:
            continue
        if opening is None:
            # filling at that day's close is late, never early
            opening = close
            no_open += 1
        if high is None:
            high = max(opening, close)
        if low is None:
            low = min(opening, close)
        scale = total / close
        bars.append([date.isoformat()] + [f"{v * scale:.4f}" for v in (opening, high, low, close)])
    if not bars:
        sys.exit("the two kinds of file share no dates")

    with open(args.out, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["Date", "Open", "High", "Low", "Close"])
        writer.writerows(bars)

    unmatched = len(set(prices) | set(totals)) - len(bars)
    print(f"wrote {len(bars)} days, {bars[0][0]} to {bars[-1][0]}, to {args.out}")
    print(f"left out {unmatched} days that were not in both, {no_open} days had no open price")


if __name__ == "__main__":
    main()
