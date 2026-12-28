"""Scores the models, simulates every declared portfolio and the benchmarks, and writes the results.

    python -m research.evaluate                 # 2018-2024: every variant, then the choice
    python -m research.evaluate --holdout       # 2025 onwards: only what was frozen
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, f1_score, precision_score, recall_score, roc_auc_score

from research import features, labels, models, portfolio, regimes, splits, stats, train

ROOT = train.ROOT
REPO = ROOT.parent
CACHE = train.CACHE
SIM = CACHE / "sim"
REPORTS = train.REPORTS
BINARY = REPO / "build"
DESIGN = ROOT / "config" / "design.json"
COSTS = ROOT / "config" / "costs_india.csv"
PERIODS = {"design": (2018, 2024), "holdout": (2025, None)}
CAPITAL = 1_000_000
INDEX_LEVELS = {"nifty50_price", "nifty50_tri"}


class Data:
    """Everything read once."""

    def __init__(self, cache=CACHE, inputs=None):
        self.panel = pd.read_parquet(cache / "panel.parquet")
        bench = pd.read_parquet(cache / "benchmarks.parquet").set_index("date")
        self.tri = bench["tri"].dropna()
        self.index = bench[["index_open", "index_close"]].dropna()
        self.rate = bench["rate"].ffill()
        self.sectors = dict(pd.read_csv(ROOT / "config" / "sectors.csv").itertuples(index=False))
        rows, self.version = train.load_rows(cache, inputs)
        self.rows = rows
        raw = features.compute(self.panel, bench.reset_index())
        self.momentum = raw[["date", "symbol", "mom_12_1"]].rename(columns={"mom_12_1": "momentum_12_1"})

    def prices_file(self):
        SIM.mkdir(exist_ok=True)
        path = SIM / "prices.csv"
        columns = ["date", "symbol", "open", "high", "low", "close", "volume", "factor", "dividend"]
        self.panel[columns].to_csv(path, index=False, date_format="%Y-%m-%d")
        return path


def predictions(data, horizon, years):
    """Every model's score for each member and day, with the ensemble of the useful ones."""
    frames = []
    for year in years:
        frame = pd.read_parquet(CACHE / "predictions" / f"h{horizon}_{year}.parquet")
        facts = json.loads((CACHE / "predictions" / f"h{horizon}_{year}.json").read_text())
        if facts["version"] != data.version:
            raise SystemExit(f"predictions for {year} are stale: run python -m research.train")
        useful = [m for m in models.RANKERS
                  if not facts["models"][m].get("failed") and np.mean(facts["models"][m]["inner_ic"]) > 0]
        members = useful or [m for m in models.RANKERS if m in frame]
        frame["ensemble"] = frame.groupby("date")[members].rank(pct=True).mean(axis=1)
        frames.append(frame)
    out = pd.concat(frames, ignore_index=True)
    return out.merge(data.momentum, on=["date", "symbol"], how="left")


def simulate(prices, targets, start, end, *, drawdown=0.0, turnover=1.0, capital=CAPITAL, tax=True,
             cost_multiplier=1.0):
    """Runs the C++ simulator and returns the daily equity, the trades and the totals."""
    with tempfile.TemporaryDirectory() as folder:
        targets.to_csv(Path(folder, "targets.csv"), index=False, date_format="%Y-%m-%d")
        command = [str(BINARY / "portfolio"), "--prices", str(prices), "--targets", f"{folder}/targets.csv",
                   "--costs", str(COSTS), "--out", folder, "--capital", str(capital), "--from", start,
                   "--to", end, "--turnover", str(turnover), "--dd-limit", str(drawdown),
                   "--cost-mult", str(cost_multiplier)] + (["--tax"] if tax else [])
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=300)
        except subprocess.CalledProcessError as error:
            raise RuntimeError(f"portfolio simulator: {error.stderr.strip()}") from error
        equity = pd.read_csv(Path(folder, "equity.csv"), parse_dates=["date"]).set_index("date")
        trades = pd.read_csv(Path(folder, "trades.csv"), parse_dates=["date"])
        summary = dict(pd.read_csv(Path(folder, "summary.csv")).itertuples(index=False))
        summary["holdings"] = pd.read_csv(Path(folder, "holdings.csv"))
    return equity, trades, summary


def value_if_sold(equity, capital):
    """`capital` followed along `equity`, after selling at the end and paying long-term gains tax."""
    table = pd.read_csv(COSTS, parse_dates=["from"])
    rule = table[table["from"] <= equity.index[-1]].sort_values("from").groupby("name")["value"].last()
    final = capital * equity.iloc[-1] / equity.iloc[0]
    taxed = max(final - capital - rule["ltcg_exempt"], 0)
    return final - taxed * rule["ltcg_rate"] * (1 + rule["cess"])


def describe(data, equity, summary=None, capital=CAPITAL, cash=False):
    """One row of the comparison table."""
    out = stats.performance(equity, data.rate)
    out.update(stats.relative(equity, data.tri, data.rate))
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    excess = equity.pct_change().dropna() - data.rate.reindex(equity.index[1:]).fillna(0) / stats.YEAR
    out["sharpe_low"], out["sharpe_high"] = stats.bootstrap_ci(excess, stats.sharpe)
    if cash:  # the yardstick itself; rate-cut days would otherwise print as skill
        out.update(sharpe=0.0, sharpe_low=0.0, sharpe_high=0.0, sortino=0.0)
    if summary is not None:
        costs = sum(v for k, v in summary.items() if k.startswith("cost_"))
        out.update(turnover=summary["traded"] / 2 / equity.mean() / years, costs=costs, tax=summary["tax_paid"],
                   trades=int(summary["fills"]), orders_cut=int(summary["orders_cut"]),
                   cagr_if_sold=(summary["value_if_sold"] / capital) ** (1 / years) - 1)
    return out


def config_targets(data, config, years, cache):
    horizon = config["horizon"]
    if horizon not in cache:
        cache[horizon] = predictions(data, horizon, years)
    preds = cache[horizon]
    exposure = None
    if config["regime"]:
        exposure = regimes.exposure(data.index["index_close"], config["regime"])
    return portfolio.targets(preds, config["model"], data.panel, data.sectors, {**config, "every": horizon},
                             exposure=exposure,
                             downside="downside_probability" if config["downside_filter"] else None)


def configs(design):
    yield "primary", design["primary"]
    for name, changes in design["variants"].items():
        yield name, {**design["primary"], **changes}


def period_configs(period, design):
    """The held-back evaluation must use the saved configurations, not a mutable design file."""
    if period == "holdout":
        frozen = json.loads(train.FROZEN.read_text())
        return {name: frozen["configs"][name] for name in frozen["evaluate"]}
    return dict(configs(design))


# ------------------------------------------------------------------ benchmarks

def index_rules(data, start, end, total_return=False, sold=False):
    """The repository's original rules on the index itself, through the original engine.

    Returns money per rupee started with. With `total_return` they run on the total-return level, so
    money in the market collects the dividends, as the share portfolios do. The engine sells
    everything, and pays the tax, on the last bar it is given: with `sold` that is `end`, and without
    it that sale is pushed past the window, so the values compare with a portfolio still held.
    """
    bars = data.index.rename(columns={"index_open": "Open", "index_close": "Close"}).copy()
    if total_return:
        level = data.tri.reindex(bars.index).ffill()
        # the price index's overnight gap, applied to the total-return level
        bars["Open"] = level.shift(1) * bars["Open"] / bars["Close"].shift(1)
        bars["Close"] = level
        bars = bars.dropna()
    upto = int(bars.index.searchsorted(pd.Timestamp(end), side="right"))
    if not sold and upto == len(bars):  # no later day exists: repeat the last one to take the sale
        bars = pd.concat([bars, bars.iloc[[-1]].set_axis(bars.index[-1:] + pd.offsets.BDay())])
    bars = bars.iloc[: upto if sold else upto + 1]
    # the loader wants a high and a low; no rule reads them
    bars["High"], bars["Low"] = bars.max(axis=1), bars.min(axis=1)
    first = int((bars.index < start).sum())
    with tempfile.TemporaryDirectory() as folder:
        bars.rename_axis("Date")[["Open", "High", "Low", "Close"]].to_csv(Path(folder, "index.csv"),
                                                                         date_format="%Y-%m-%d")
        subprocess.run([str(BINARY / "backtester"), f"{folder}/index.csv", "--from", str(first), "--tax",
                        "--capital", str(CAPITAL), "--csv", f"{folder}/values.csv"],
                       check=True, capture_output=True, text=True)
        return pd.read_csv(Path(folder, "values.csv"), parse_dates=[0], index_col=0)[:end]


def on_days(series, days):
    """The last known value on each day: a source that skips a day has not moved."""
    return series.reindex(series.index.union(days)).ffill().reindex(days)


def benchmarks(data, prices, dates, risk_like=None):
    start, end = dates[0], dates[-1]
    out, sold = {}, {}
    out["nifty50_price"] = on_days(data.index["index_close"], dates)
    out["nifty50_tri"] = on_days(data.tri, dates)
    rate = on_days(data.rate, dates)
    out["cash_repo"] = (1 + rate.shift(1).fillna(0) / stats.YEAR).cumprod()

    members = data.panel[data.panel["member"] & data.panel["date"].between(start, end)]
    monthly = sorted(members["date"].unique())[::21]
    equal = members[members["date"].isin(monthly)][["date", "symbol"]].copy()
    equal["weight"] = 1 / equal.groupby("date")["symbol"].transform("size")
    equity, _, summary = simulate(prices, equal, str(start.date()), str(end.date()))
    out["equal_weight_members"] = equity["equity"].reindex(dates).ffill()

    for prefix, total_return in (("index", False), ("index_tr", True)):
        rules = index_rules(data, start, end, total_return)
        closed = index_rules(data, start, end, total_return, sold=True)
        for rule in rules:
            out[f"{prefix}_{rule}"] = on_days(rules[rule], dates).fillna(1.0)  # not yet invested
            sold[f"{prefix}_{rule}"] = float(closed[rule].iloc[-1])

    if risk_like is not None:  # the index and cash, mixed to move as much as the chosen strategy
        tri = out["nifty50_tri"].pct_change().fillna(0)
        share = min(risk_like.pct_change().std() / tri.std(), 1.0)
        mixed = share * tri + (1 - share) * rate.shift(1).fillna(0) / stats.YEAR
        out["risk_matched_passive"] = (1 + mixed).cumprod()
    return out, summary, sold


# ------------------------------------------------------------------ model skill

def classification(truth, predicted, score):
    keep = np.isfinite(truth) & np.isfinite(score)
    truth, predicted, score = truth[keep].astype(int), predicted[keep].astype(int), score[keep]
    if not len(truth):
        return dict.fromkeys(("accuracy", "precision", "recall", "f1", "roc_auc", "base_rate"), np.nan)
    return {"accuracy": accuracy_score(truth, predicted), "precision": precision_score(truth, predicted, zero_division=0),
            "recall": recall_score(truth, predicted, zero_division=0), "f1": f1_score(truth, predicted, zero_division=0),
            "roc_auc": roc_auc_score(truth, score) if len(np.unique(truth)) == 2 else np.nan,
            "base_rate": truth.mean()}


def daily_auc(dates, truth, score):
    """ROC area among one day's shares, for each day: level changes between yearly models drop out."""
    table = pd.DataFrame({"date": np.asarray(dates), "truth": truth, "score": score})
    table = table[np.isfinite(table["truth"]) & np.isfinite(table["score"])].dropna()
    both = table.groupby("date")["truth"].transform("nunique") == 2
    if not both.any():
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    return table[both].groupby("date")[["truth", "score"]].apply(lambda d: roc_auc_score(d["truth"], d["score"]))


def auc_summary(dates, truth, score):
    auc = daily_auc(dates, truth, score)
    return {"roc_auc_within_day": float(auc.mean()),
            "within_day_by_year": {int(k): float(v) for k, v in auc.groupby(auc.index.year).mean().items()}}


def model_skill(data, preds, horizon, before=None):
    """Out-of-sample ranking and classification skill. Outcomes realised on or after `before` are left out."""
    table = data.rows.copy()
    if before is not None:
        table = table[table[f"end_{horizon}"] < pd.Timestamp(before)]
    merged = preds.merge(table, on=["date", "symbol"], suffixes=("", "_row"))
    out = {}
    for name in models.RANKERS + ["per_stock", "ensemble", "momentum_12_1"]:
        if name not in merged:
            continue
        scores = merged[name].where(np.isfinite(merged[name]))
        ic = stats.daily_ic(merged["date"], scores, merged[f"fwd_{horizon}"])
        entry = stats.ic_summary(ic, horizon)
        entry["ci_low"], entry["ci_high"] = stats.bootstrap_ci(ic.to_numpy(), np.mean, block=max(20, horizon * 2))
        entry["by_year"] = {int(k): float(v) for k, v in ic.groupby(pd.DatetimeIndex(ic.index).year).mean().items()}
        day_median = scores.groupby(merged["date"]).transform("median")
        excess = merged[f"excess_{horizon}"].to_numpy(float)
        truth = np.where(np.isfinite(excess), (excess > 0).astype(float), np.nan)
        place = scores.groupby(merged["date"]).rank(pct=True).to_numpy()
        entry.update(classification(truth, (scores > day_median).to_numpy(), place))
        out[name] = entry
    beat = merged[f"beat_{horizon}"].to_numpy(float)
    chance = merged["logistic_probability"].to_numpy(float)
    keep = np.isfinite(beat) & np.isfinite(chance)
    bins = np.clip((chance[keep] * 10).astype(int), 0, 9)
    out["beats_index_probability"] = {
        **classification(beat, chance > 0.5, chance), **auc_summary(merged["date"], beat, chance),
        "brier": brier_score_loss(beat[keep], chance[keep]) if keep.any() else np.nan,
        "brier_of_base_rate": float(beat[keep].var()) if keep.any() else np.nan,
        "calibration": [{"predicted": float(chance[keep][bins == b].mean()),
                         "happened": float(beat[keep][bins == b].mean()), "count": int((bins == b).sum())}
                        for b in np.unique(bins)]}
    down = merged["down"].to_numpy(float)
    risk = merged["downside_probability"].to_numpy(float)
    keep = np.isfinite(down) & np.isfinite(risk)
    top = risk[keep] >= np.quantile(risk[keep], 0.9) if keep.any() else np.array([], dtype=bool)
    out["falls_7pct_in_20_days"] = {"roc_auc": classification(down, risk > 0.5, risk)["roc_auc"],
                                   **auc_summary(merged["date"], down, risk),
                                   "base_rate": float(down[keep].mean()) if keep.any() else np.nan,
                                   "rate_in_riskiest_tenth": float(down[keep][top].mean()) if top.any() else np.nan,
                                   "brier": float(brier_score_loss(down[keep], risk[keep])) if keep.any() else np.nan}
    return out


def training_skill(data, years, horizon):
    """In-sample IC of the final models, to set beside validation and out-of-sample."""
    target = CACHE / "predictions" / f"train_ic_h{horizon}.json"
    done = json.loads(target.read_text()) if target.exists() else {}
    for year in years:
        key = f"{year}-{data.version}"
        if key in done:
            continue
        facts = json.loads((CACHE / "predictions" / f"h{horizon}_{year}.json").read_text())
        fold = splits.walk_forward(data.rows, years=[year], horizon=horizon)[0]
        x = data.rows[models.FEATURES].to_numpy(float)
        done[key] = {}
        for name in models.RANKERS:
            params = facts["models"][name]["params"]
            fitted, _ = models._fit(name, params, x, models.target_values(data.rows, name, horizon), fold.train)
            done[key][name] = models.mean_ic(data.rows, fold.train, models._predict(name, fitted, x[fold.train]),
                                             horizon)
    target.write_text(json.dumps(done))
    return {name: float(np.mean([done[f"{y}-{data.version}"][name] for y in years])) for name in models.RANKERS}


def facts_summary(data, years, horizon):
    """Validation IC, chosen settings and feature importance, fold by fold."""
    validation, params, importance = {}, {}, {}
    for year in years:
        facts = json.loads((CACHE / "predictions" / f"h{horizon}_{year}.json").read_text())
        for name, fit in facts["models"].items():
            if fit.get("failed") or not fit["inner_ic"]:
                continue
            validation.setdefault(name, {})[year] = float(np.mean(fit["inner_ic"]))
            params.setdefault(name, {})[year] = fit.get("params")
            for column, drop in (fit.get("importance") or {}).items():
                importance.setdefault(name, {}).setdefault(column, []).append(drop)
    return {"validation_ic": validation, "params": params,
            "importance": {m: {c: float(np.mean(v)) for c, v in cols.items()} for m, cols in importance.items()}}


# ------------------------------------------------------------------ the two runs

def to_json(report):
    """JSON any program can read: a figure that does not exist is null, never NaN or Infinity."""
    def finite(value):
        if isinstance(value, dict):
            return {key: finite(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [finite(item) for item in value]
        if isinstance(value, (float, np.floating)) and not np.isfinite(value):
            return None
        return value
    return json.dumps(finite(report), indent=1, default=float, allow_nan=False) + "\n"

def run(period, data=None):
    data = data or Data()
    design = json.loads(DESIGN.read_text())
    first, last = PERIODS[period]
    last = last or int(data.panel["date"].max().year)
    years = list(range(first, last + 1))
    holdout = period == "holdout"
    wanted = period_configs(period, design)

    prices = data.prices_file()
    cache, results, curves = {}, {}, {}
    start = f"{first}-01-01"
    end = str(min(pd.Timestamp(f"{last}-12-31"), data.tri.index.max()).date())  # compare over the same days
    for name, config in wanted.items():
        targets = config_targets(data, config, years, cache)
        targets = targets[targets["date"] <= pd.Timestamp(end)]
        equity, trades, summary = simulate(prices, targets, start, end, drawdown=config["drawdown_limit"],
                                           turnover=config["turnover_limit"], capital=design["capital"])
        results[name] = describe(data, equity["equity"], summary, design["capital"])
        curves[name] = equity["equity"]
        if name in ("primary",) or holdout:
            targets.to_csv(SIM / f"{period}_{name}_targets.csv", index=False, date_format="%Y-%m-%d")
        trades.to_csv(SIM / f"{period}_{name}_trades.csv", index=False, date_format="%Y-%m-%d")
        equity.to_csv(SIM / f"{period}_{name}_equity.csv", date_format="%Y-%m-%d")
        print(f"{name:20s} CAGR {results[name]['cagr']:7.2%}  Sharpe {results[name]['sharpe']:5.2f}  "
              f"max fall {results[name]['max_drawdown']:6.1%}")

    selected = (json.loads(train.FROZEN.read_text())["selected"] if holdout
                else max(results, key=lambda n: results[n]["sharpe"]))
    dates = curves[selected].index
    reference, equal_summary, sold = benchmarks(data, prices, dates, risk_like=curves[selected])
    years_held = (dates[-1] - dates[0]).days / 365.25
    for name, equity in reference.items():
        results[name] = describe(data, equity, equal_summary if name == "equal_weight_members" else None,
                                 design["capital"], cash=name == "cash_repo")
        if name in sold:  # the original engine's own closing sale, at its own tax rates
            results[name]["cagr_if_sold"] = sold[name] ** (1 / years_held) - 1
        elif name in INDEX_LEVELS:
            results[name]["cagr_if_sold"] = (value_if_sold(equity, design["capital"])
                                             / design["capital"]) ** (1 / years_held) - 1
        curves[name] = equity * (design["capital"] / equity.iloc[0])

    # stress: the chosen portfolio with doubled and tripled costs, and before tax
    config = wanted[selected]
    targets = config_targets(data, config, years, cache)
    targets = targets[targets["date"] <= pd.Timestamp(end)]
    stress = {}
    for label, extra in (("costs_x2", {"cost_multiplier": 2}), ("costs_x3", {"cost_multiplier": 3}),
                         ("before_tax", {"tax": False}), ("capital_10_crore", {"capital": 100_000_000})):
        equity, _, summary = simulate(prices, targets, start, end, drawdown=config["drawdown_limit"],
                                      turnover=config["turnover_limit"],
                                      **{"capital": design["capital"], **extra})
        stress[label] = describe(data, equity["equity"], summary, extra.get("capital", design["capital"]))

    # is any of it more than luck?
    returns = pd.DataFrame({n: curves[n].pct_change() for n in wanted}).dropna()
    daily_rate = data.rate.reindex(returns.index).fillna(0) / stats.YEAR
    luck = {"selected": selected, "configurations_tried": len(wanted)}
    if not holdout:  # the later years choose nothing, so there is nothing to deflate
        own = curves[selected].pct_change().dropna()
        excess = own - data.rate.reindex(own.index).fillna(0) / stats.YEAR
        trials = [r.mean() / r.std() for _, r in returns.sub(daily_rate, axis=0).items()]
        luck["deflated_sharpe"] = stats.deflated_sharpe(excess, trials)

    def gap(first, second):
        pair = pd.concat([curves[first].pct_change(), curves[second].pct_change()], axis=1).reindex(returns.index)
        pair = pair.fillna(0).sub(daily_rate, axis=0).to_numpy()
        difference = lambda p: stats.sharpe(p[:, 0]) - stats.sharpe(p[:, 1])
        return {"estimate": difference(pair), "interval": stats.bootstrap_ci(pair, difference)}

    for rival in ("equal_weight_members", "nifty50_tri"):
        other = curves[rival].pct_change().reindex(returns.index).fillna(0)
        luck[f"reality_check_vs_{rival}"] = stats.reality_check(returns.sub(other, axis=0).to_numpy())
        luck[f"sharpe_gap_vs_{rival}"] = gap(selected, rival)
    if "rule_momentum" in curves:  # does the machine learning add anything to one simple rule?
        luck["sharpe_gap_primary_vs_rule_momentum"] = gap("primary", "rule_momentum")
        luck["sharpe_gap_selected_vs_rule_momentum"] = gap(selected, "rule_momentum")

    skill, fitting = {}, {}
    before = f"{PERIODS['holdout'][0]}-01-01" if not holdout else None
    for horizon in labels.HORIZONS:
        preds = cache.get(horizon)
        if preds is None:
            preds = cache[horizon] = predictions(data, horizon, years)
        skill[horizon] = model_skill(data, preds, horizon, before)
        fitting[horizon] = facts_summary(data, years, horizon)
        if not holdout:
            fitting[horizon]["training_ic"] = training_skill(data, years, horizon)

    REPORTS.mkdir(exist_ok=True)
    out = {"period": period, "from": start, "to": str(dates[-1].date()), "version": data.version,
           "selected": selected, "strategies": results, "stress": stress, "luck": luck,
           "models": skill, "fitting": fitting}
    (REPORTS / f"{period}.json").write_text(to_json(out))
    pd.DataFrame(curves).to_csv(SIM / f"{period}_curves.csv", date_format="%Y-%m-%d")
    return out


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--holdout", action="store_true")
    options = args.parse_args(argv)
    if options.holdout and not train.FROZEN.exists():
        raise SystemExit("freeze the design first")
    out = run("holdout" if options.holdout else "design")
    print("chosen:", out["selected"])
    print(json.dumps(out["luck"], indent=1))


if __name__ == "__main__":
    main()
