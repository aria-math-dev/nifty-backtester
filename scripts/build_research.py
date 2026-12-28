#!/usr/bin/env python3
"""Build the research page from the committed reports and the paper record.

Usage: python3 scripts/build_research.py --out out/site/research.html [--paper research/paper]

Standard library only, so the daily job can run it without the research packages.
"""
import argparse
import csv
import json
import math
import pathlib
import statistics

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPORTS = ROOT / "research" / "reports"
RANKERS = ("ridge", "logistic", "forest", "xgboost", "lightgbm")


def read(path):
    return json.loads(path.read_text())


def clean(value):
    """Not-a-number is not JSON: a browser needs null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def period(name, series):
    report = read(REPORTS / f"{name}.json")
    fitting = {}
    for horizon, facts in report["fitting"].items():
        fitting[horizon] = {
            "validation_ic": {m: statistics.mean(v for v in years.values() if v is not None and math.isfinite(v))
                              for m, years in facts["validation_ic"].items() if m in RANKERS},
            "training_ic": facts.get("training_ic"),
            "importance": {m: sorted(columns.items(), key=lambda kv: -kv[1])[:12]
                           for m, columns in facts["importance"].items()},
        }
    keep = ("from", "to", "selected", "version", "strategies", "stress", "luck", "models")
    return {**{key: report[key] for key in keep}, "fitting": fitting, "series": series}


def rows(path):
    with open(path, newline="") as file:
        return list(csv.DictReader(file))


def paper(folder):
    """The forward record as it stands, or None before there is one."""
    if not (folder / "status.json").exists():
        return None
    now = read(folder / "status.json")
    now["history"] = [[r["date"], r["book"], float(r["equity"])] for r in rows(folder / "history.csv")]
    now["trades"] = {a["book"]: [[r["date"], r["symbol"], r["side"], float(r["value"]), float(r["charges"])]
                                 for r in rows(folder / f"trades_{a['book']}.csv")] for a in now["accounts"]}
    return now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    current = ROOT / "research" / "paper-xgboost"
    default = current if (current / "status.json").exists() else ROOT / "research" / "paper"
    parser.add_argument("--paper", type=pathlib.Path, default=default)
    args = parser.parse_args()
    series = read(REPORTS / "page.json")
    data = {"periods": {name: period(name, series[name]) for name in ("design", "holdout")},
            "paper": paper(args.paper)}
    payload = json.dumps(clean(data), separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    template = (ROOT / "site" / "research.html").read_text()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(template.replace("/*DATA*/", payload, 1))
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
