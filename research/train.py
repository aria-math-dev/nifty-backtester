"""Walk-forward training on the real data. Predictions are saved per test year, so a run can resume.

    python -m research.train                     # design years, 2018 to 2024
    python -m research.train --holdout           # 2025 onwards, once, after the design is frozen
"""
import argparse
import datetime as dt
import hashlib
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from research import dataset, features, labels, models, splits

ROOT = Path(__file__).resolve().parent
CACHE = ROOT.parent / "data" / "cache"
REPORTS = ROOT / "reports"
FROZEN = ROOT / "config" / "frozen.json"
MARKER = REPORTS / "holdout_run.json"
HOLDOUT_START = 2025
DESIGN_YEARS = list(range(2018, HOLDOUT_START))
log = logging.getLogger("research.train")


def code_version():
    digest = hashlib.sha256()
    for name in ("features.py", "labels.py", "dataset.py", "splits.py", "models.py", "train.py"):
        digest.update((ROOT / name).read_bytes())
    return digest.hexdigest()[:10]


def load_rows(cache=CACHE, inputs=None):
    """Features and outcomes by share and day. `inputs` may adjust the benchmarks the features read."""
    panel = pd.read_parquet(cache / "panel.parquet")
    bench = pd.read_parquet(cache / "benchmarks.parquet")
    seen = inputs(bench) if inputs else bench
    rows = dataset.assemble(features.compute(panel, seen), labels.compute(panel, bench))
    version = json.loads((cache / "dataset.json").read_text())["version"]
    return rows, f"{version}-{code_version()}"


def per_stock(rows, fold, horizon, log_path, version):
    """One ridge model per share, to compare against the pooled models."""
    x = np.nan_to_num(rows[features.ALL].to_numpy(float))
    y = rows[f"excess_{horizon}"].to_numpy(float)
    symbol = rows["symbol"].to_numpy()

    def predict(alpha, train, test):
        out = np.full(len(test), np.nan)
        train = train[np.isfinite(y[train])]
        for name in np.unique(symbol[test]):
            own, want = train[symbol[train] == name], symbol[test] == name
            if len(own) < 60:
                continue  # too little history for a model of its own
            mean, spread = x[own].mean(0), x[own].std(0)
            spread[spread == 0] = 1
            model = Ridge(alpha=alpha).fit((x[own] - mean) / spread, y[own])
            out[want] = model.predict((x[test[want]] - mean) / spread)
        return out

    scores = {}
    for alpha in (100.0, 1000.0, 10000.0):
        ics = []
        for train, valid in fold.inner:
            guess = predict(alpha, train, valid)
            seen = np.isfinite(guess)
            # an early year can leave every share too short of history to be checked
            ics.append(models.mean_ic(rows, valid[seen], guess[seen], horizon) if seen.any() else np.nan)
        checked = [v for v in ics if np.isfinite(v)]
        scores[alpha] = float(np.mean(checked)) if checked else np.nan
        with Path(log_path).open("a") as out:
            out.write(json.dumps({"fold": fold.name, "horizon": horizon, "model": "per_stock_ridge",
                                  "version": version, "params": {"alpha": alpha}, "status": "ok",
                                  "inner_ic": [round(v, 5) if np.isfinite(v) else None for v in ics],
                                  "mean_ic": round(scores[alpha], 5) if checked else None}) + "\n")
    best = max(scores, key=lambda a: scores[a] if np.isfinite(scores[a]) else -np.inf)
    return predict(best, fold.train, fold.test), scores[best]


def selection_fold(rows, year, horizon):
    """Keep all hyperparameter selection within the design period.

    A later year's final fit can learn from outcomes that were already known at its
    start, but its validation folds (including early stopping and calibration) are
    fixed to those available before the first held-back year.
    """
    folds = splits.walk_forward(rows, years=[year], horizon=horizon)
    if not folds:
        raise ValueError(f"no rows for test year {year}")
    fold = folds[0]
    if year > HOLDOUT_START:
        reference = splits.walk_forward(rows, years=[HOLDOUT_START], horizon=horizon)
        if not reference or not reference[0].inner:
            raise ValueError("no pre-holdout validation folds; refusing to search on held-back years")
        fold.inner = reference[0].inner
    return fold


def run_year(rows, year, horizon, version, out_dir, log_path, families=None):
    """Train every family for one test year and save its predictions and facts."""
    target = out_dir / f"h{horizon}_{year}.parquet"
    facts_file = target.with_suffix(".json")
    if target.is_file() and facts_file.is_file():
        try:
            facts = json.loads(facts_file.read_text())
            if (facts.get("version") == version and
                    (year <= HOLDOUT_START or facts.get("selection_cutoff_year") == HOLDOUT_START)):
                return
        except json.JSONDecodeError:
            log.warning("Rebuilding incomplete prediction metadata for %s", target.name)
    fold = selection_fold(rows, year, horizon)
    out = rows.iloc[fold.test][["date", "symbol"]].reset_index(drop=True)
    facts = {"version": version, "year": year, "horizon": horizon, "train_rows": len(fold.train),
             "test_rows": len(fold.test), "selection_cutoff_year": min(year, HOLDOUT_START), "models": {}}
    for name in families or models.FAMILIES:
        result = models.fit_fold(rows, fold, name, horizon, models.FAMILIES[name][3], log_path,
                                 version=version, explain=name in ("logistic", "lightgbm"))
        if result is None:
            facts["models"][name] = {"failed": True}
            continue
        out[name] = result["test_scores"]
        if "probabilities" in result:
            out[f"{name}_probability"] = result["probabilities"]
        facts["models"][name] = {"params": result["params"], "inner_ic": result["inner_ic"],
                                 "trial_ics": result["trial_ics"], "importance": result.get("importance")}
        log.info("%s h=%d %s inner %.4f", year, horizon, name, np.mean(result["inner_ic"]))
    guess, inner = per_stock(rows, fold, horizon, log_path, version)
    out["per_stock"] = guess
    facts["models"]["per_stock"] = {"inner_ic": [inner] if np.isfinite(inner) else []}
    pending = target.with_suffix(".parquet.tmp")
    metadata = facts_file.with_suffix(".json.tmp")
    out.to_parquet(pending, index=False)
    metadata.write_text(json.dumps(facts, indent=1, allow_nan=False))
    # Stale metadata must never validate new predictions after an interrupted replacement.
    facts_file.unlink(missing_ok=True)
    pending.replace(target)
    metadata.replace(facts_file)


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--holdout", action="store_true", help="predict the held-back years, once")
    args.add_argument("--rerun", action="store_true", help="run the holdout again; the rerun is recorded")
    args.add_argument("--horizons", type=int, nargs="+", default=list(labels.HORIZONS))
    options = args.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    rows, version = load_rows()
    years = DESIGN_YEARS
    if options.holdout:
        if not FROZEN.exists():
            raise SystemExit("freeze the design first: research/config/frozen.json is missing")
        runs = json.loads(MARKER.read_text()) if MARKER.exists() else []
        if runs and not options.rerun:
            raise SystemExit(f"the holdout was already run on {runs[0]['at']}; use --rerun to run it again")
        years = list(range(HOLDOUT_START, rows["date"].dt.year.max() + 1))
        REPORTS.mkdir(exist_ok=True)
        runs.append({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "version": version,
                     "frozen_sha256": hashlib.sha256(FROZEN.read_bytes()).hexdigest()})
        MARKER.write_text(json.dumps(runs, indent=1) + "\n")

    out_dir = CACHE / "predictions"
    out_dir.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    for year in years:
        for horizon in options.horizons:
            run_year(rows, year, horizon, version, out_dir, REPORTS / "experiments.jsonl")


if __name__ == "__main__":
    main()
