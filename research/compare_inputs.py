"""Compare two fixed XGBoost rankers on design years using publication-dated records."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research import fundamentals, models, splits, stats, train


def align(rows, records):
    """Attach values available at each close. Treat sentiment as a short-lived observation."""
    fields = sorted(records["field"].unique())
    if not fields or not np.isfinite(records["value"].to_numpy(float)).all():
        raise ValueError("expected finite numeric input records")
    if records.duplicated(["symbol", "field", "period_end", "published_at"]).any():
        raise ValueError("ambiguous duplicate publication")
    if "sentiment" in fields and (records.loc[records.field == "sentiment", "value"].abs() > 1).any():
        raise ValueError("sentiment must be in [-1, 1]")
    out = pd.DataFrame(np.nan, index=rows.index, columns=fields)
    for date, day in rows.groupby("date"):
        close = date.tz_localize("Asia/Kolkata") + pd.Timedelta(hours=15, minutes=30)
        available = records[(records.published_at <= close) &
                            ((records.field != "sentiment") | (records.published_at > close - pd.Timedelta(days=1)))]
        if not available.empty:
            values = fundamentals.as_of(available, close)
            out.loc[day.index] = values.reindex(index=day.symbol, columns=fields).to_numpy()
    return out


def compare(rows, records, years):
    if not years or min(years) < 2018 or max(years) >= train.HOLDOUT_START:
        raise ValueError("use design years 2018 to 2024 only")
    rows = rows[rows.date.dt.year <= max(years)].reset_index(drop=True)
    extra = align(rows, records)
    base = rows[models.FEATURES].to_numpy(float)
    enriched = np.column_stack([base, extra.to_numpy(float)])
    settings = dict(max_depth=3, min_child=100, learning_rate=0.05, reg_lambda=1., rounds=100)
    result = {}
    for fold in splits.walk_forward(rows, sorted(set(years)), 20):
        test = fold.test
        test = test[(rows.end_20.iloc[test] < pd.Timestamp(train.HOLDOUT_START, 1, 1)).to_numpy()]
        if not len(test) or any(extra.iloc[i].isna().all().any() for i in (fold.train, test)):
            raise ValueError(f"{fold.name}: missing feature history or outcomes")
        scores = {}
        for name, x in [("base", base), ("augmented", enriched)]:
            fit, _ = models._fit("xgboost", settings, x, rows.excess_20.to_numpy(float), fold.train)
            scores[name] = stats.daily_ic(rows.date.iloc[test], models._predict("xgboost", fit, x[test]),
                                          rows.fwd_20.iloc[test])
        common = pd.DataFrame(scores).dropna()
        if len(common) < 40:
            raise ValueError("insufficient matched sessions")
        delta = common.augmented - common.base
        result[fold.name] = {"sessions": len(common), "mean_rank_ic": common.mean().to_dict(),
                             "difference": float(delta.mean()),
                             "interval_95": stats.bootstrap_ci(delta.to_numpy(), np.mean, block=40),
                             "observed_fraction": extra.iloc[test].notna().mean().to_dict()}
    if len(result) != len(set(years)):
        raise ValueError("missing design year")
    return {"horizon": 20, "settings": settings, "years": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--years", type=int, nargs="+", required=True)
    args = parser.parse_args()
    rows, version = train.load_rows()
    report = compare(rows, fundamentals.load(args.csv), args.years)
    report.update(data_version=version, input_sha256=hashlib.sha256(args.csv.read_bytes()).hexdigest())
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
