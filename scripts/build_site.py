#!/usr/bin/env python3
"""Make the dashboard page from a price file.

Usage: python3 scripts/build_site.py data/nifty50.csv --out out/site
"""
import argparse
import csv
import datetime
import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RF, DIV = 0.065, 0.013
# id, label, buy bps, sell bps, slippage bps
PRESETS = [
    ("none", "None", 0, 0, 0),
    ("base", "Default: 10 bps buy, 10 sell, 5 slippage", 10, 10, 5),
    ("double", "Double the default", 20, 20, 10),
    ("heavy", "Four times the default", 40, 40, 20),
]
FIELDS = ["recorded_at", "as_of", "strategy", "signal"]


def read_rows(path):
    with open(path, newline="") as file:
        return list(csv.DictReader(file))


def record(path: pathlib.Path, signals, now: str):
    """Append today's signals. Rows already written are never changed."""
    rows = read_rows(path) if path.exists() else []
    latest = max((row["as_of"] for row in rows), default="")
    if signals[0]["as_of"] > latest:
        new = [{"recorded_at": now, **signal} for signal in signals]
        with open(path, "a", newline="") as file:
            writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
            if not rows:
                writer.writeheader()
            writer.writerows(new)
        rows += new
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=pathlib.Path)
    parser.add_argument("--binary", default=str(ROOT / "build" / "backtester"))
    parser.add_argument("--out", type=pathlib.Path, required=True)
    parser.add_argument("--record", type=pathlib.Path, help="forward record to append to")
    parser.add_argument("--note", default="", help="warning shown at the top of the page")
    args = parser.parse_args()

    # The loader skips rows with no prices, so do the same here.
    price_dates = [row["Date"][:10] for row in read_rows(args.data)
                   if row["Close"] not in ("", "null")]
    presets, signals, dates, rules = [], [], [], []
    with tempfile.TemporaryDirectory() as temp:
        for ident, label, buy, sell, slippage in PRESETS:
            equity_path = pathlib.Path(temp) / f"{ident}.csv"
            signal_path = pathlib.Path(temp) / f"{ident}-signals.csv"
            summary_path = pathlib.Path(temp) / f"{ident}-summary.csv"
            subprocess.run(
                [args.binary, str(args.data), "--rf", str(RF), "--div-yield", str(DIV),
                 "--buy-bps", str(buy), "--sell-bps", str(sell),
                 "--slippage-bps", str(slippage),
                 "--csv", str(equity_path), "--signals", str(signal_path),
                 "--summary", str(summary_path)],
                check=True, stdout=subprocess.DEVNULL)
            rows = read_rows(equity_path)
            # Every curve starts at 1 on the close before the first scored day.
            first = price_dates.index(rows[0]["date"])
            dates = [price_dates[first - 1]] + [row["date"] for row in rows]
            series = {key: [1] + [round(float(row[key]), 6) for row in rows]
                      for key in rows[0] if key != "date"}
            presets.append({"id": ident, "label": label, "series": series})
            if ident == "base":
                signals = read_rows(signal_path)
                rules = [{"key": row["strategy"], "name": row["name"], "kind": row["kind"],
                          "shown": row["shown"] == "1"} for row in read_rows(summary_path)]

    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    forward = record(args.record, signals, now) if args.record else []
    data = {
        "rf": RF,
        "div": DIV,
        "note": args.note,
        "dates": dates,
        "rules": rules,
        "presets": presets,
        "signals": {row["strategy"]: row["signal"] for row in signals},
        "forward": forward,
    }
    template = (ROOT / "site" / "template.html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    args.out.mkdir(parents=True, exist_ok=True)
    page = args.out / "index.html"
    page.write_text(template.replace("/*DATA*/null", payload, 1))
    print(f"wrote {page} ({page.stat().st_size // 1024} KB), data to {dates[-1]}")


if __name__ == "__main__":
    main()
