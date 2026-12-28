"""Paper trading. Virtual money: there is no broker here and no order leaves this program.

    python -m research.get_data --latest   # after the market closes
    python -m research.paper              # continue the live ensemble record

The log is the record. Each line holds the scores and target weights made from data up to one day,
when it was written, and the hash of the line before, so a later edit shows. Each account is replayed
from the log through the backtest's simulator, which fills at the next day's open. A signal written
at or after that open stays in the log but cannot trade or contribute to ranking skill. Which day the market next opened is read
from the data once it arrives, so holidays need no calendar.
"""
import argparse
import datetime as dt
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from research import evaluate, features, models, portfolio, regimes, splits, stats, train

DEFAULT_MODEL = "ensemble"
BOOK = train.ROOT / "paper"
HORIZON = 20
CAPITAL = 1_000_000


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def carry_index(bench):
    """The benchmarks with the days the total return index has not published yet estimated from the price index.

    The source can lag the share prices by days, which would leave the models' index-based inputs blank. The
    estimate leaves out dividends, so only this record's model inputs see it: outcomes, account values and the
    research results keep the published index.
    """
    tri, price = bench["tri"], bench["index_close"]
    last = tri.last_valid_index()
    if last is None or not np.isfinite(tri[last]) or tri[last] <= 0:
        raise ValueError("no valid total-return index anchor")
    if not np.isfinite(price[last]) or price[last] <= 0:
        raise ValueError("no valid price index anchor at the last total-return observation")
    return bench.assign(tri=tri.where(bench.index <= last, tri[last] * price / price[last]))


def broken_at(lines):
    """The first log line whose number or link to the line before is wrong, or None."""
    for i, line in enumerate(lines):
        entry = json.loads(line)
        if entry["seq"] != i or entry["prev"] != (digest(lines[i - 1]) if i else ""):
            return i
    return None


def year_settings(data, folder, year, model="ensemble"):
    """Keep existing settings; a new search is confined to the design-period validation folds."""
    path = folder / "models.json"
    known = json.loads(path.read_text()) if path.exists() else {}
    if str(year) not in known:
        if model != "ensemble":
            if model not in models.RANKERS:
                raise ValueError(f"unknown ranking model {model}")
            fold = train.selection_fold(data.rows, year, HORIZON)
            fit = models.fit_fold(data.rows, fold, model, HORIZON, models.FAMILIES[model][3],
                                  folder / "experiments.jsonl", version=data.version)
            if fit is None:
                raise ValueError(f"{model} failed validation, no signal written")
            known[str(year)] = {"params": {model: fit["params"]}, "searched_on_data": data.version,
                                "selection_cutoff_year": min(year, train.HOLDOUT_START)}
            path.write_text(json.dumps(known, indent=1, allow_nan=False) + "\n")
            return known[str(year)]["params"]
        out = train.CACHE / "predictions"
        out.mkdir(parents=True, exist_ok=True)
        train.run_year(data.rows, year, HORIZON, data.version, out, folder / "experiments.jsonl")
        facts = json.loads((out / f"h{HORIZON}_{year}.json").read_text())["models"]
        ran = {m: facts[m] for m in models.RANKERS if not facts[m].get("failed")}
        if not ran:
            raise ValueError("all ranking models failed validation")
        useful = {m: f["params"] for m, f in ran.items() if np.mean(f["inner_ic"]) > 0}
        known[str(year)] = {"params": useful or {m: f["params"] for m, f in ran.items()},
                            "searched_on_data": data.version,
                            "selection_cutoff_year": min(year, train.HOLDOUT_START)}
        path.write_text(json.dumps(known, indent=1) + "\n")
    params = known[str(year)]["params"]
    if model != "ensemble" and set(params) != {model}:
        raise ValueError("annual model settings belong to another predictor")
    return params


def score(data, year, params, date):
    """The percentile score for each member on `date`, and a fingerprint of what it learned from."""
    rows = data.rows
    fold = splits.walk_forward(rows, years=[year], horizon=HORIZON)[0]
    x = rows[models.FEATURES].to_numpy(float)
    today = np.flatnonzero((rows["date"] == date).to_numpy())
    out, seen = {}, [x[fold.train]]
    for name, chosen in params.items():
        y = models.target_values(rows, name, HORIZON)
        fitted, _ = models._fit(name, chosen, x, y, fold.train)
        out[name] = models._predict(name, fitted, x[today])
        seen.append(y[fold.train])
    ranks = pd.DataFrame(out, index=rows["symbol"].to_numpy()[today]).rank(pct=True)
    return ranks.mean(axis=1), digest(b"".join(a.tobytes() for a in seen))


def new_entry(data, folder, frozen, entries, lines, now, model="ensemble"):
    """Scores and, on rebalance days, target weights from the latest day. None if already logged."""
    date = data.rows["date"].max()
    if entries and date <= pd.Timestamp(entries[-1]["signal_date"]):
        return None
    params = year_settings(data, folder, date.year, model)
    scores, trained_on = score(data, date.year, params, date)
    if scores.empty or not np.isfinite(scores).all() or not scores.index.is_unique:
        raise ValueError("expected one finite score per member")
    today = pd.DataFrame({"date": date, "symbol": scores.index, model: scores.to_numpy()})
    today = today.merge(data.momentum, on=["date", "symbol"], how="left")
    days = pd.DatetimeIndex(sorted(data.panel["date"].unique()))
    eligible = timely(entries, days)
    targets = {}
    for book in frozen["evaluate"]:
        config = frozen["configs"][book]
        last = next((e["signal_date"] for e in reversed(eligible) if e["targets"].get(book) is not None), None)
        if last is not None and ((days > last) & (days <= date)).sum() < config["horizon"]:
            targets[book] = None  # not a rebalance day
            continue
        exposure = regimes.exposure(data.index["index_close"], config["regime"]) if config["regime"] else None
        column = model if config["model"] == "ensemble" else config["model"]
        chosen = portfolio.targets(today, column, data.panel, data.sectors, {**config, "every": 1},
                                   exposure=exposure)
        targets[book] = {s: int(w * 1e6) / 1e6  # cut, not rounded: rounding can push the total past 100%
                         for s, w in zip(chosen["symbol"], chosen["weight"]) if s != "CASH"}
    # A slow annual refit can cross the next open. Timestamp the completed decision.
    now = now or dt.datetime.now(dt.timezone.utc)
    return {"seq": len(entries), "made_at": now.isoformat(timespec="seconds"), "signal_date": str(date.date()),
            "data_version": data.version, "trained_on": trained_on, "predictor": model,
            "total_return_to": str(data.tri.index[-1].date()),  # later days in the inputs were estimated
            "frozen_sha256": digest(train.FROZEN.read_bytes()),
            "scores": {s: round(float(v), 5) for s, v in scores.items()}, "targets": targets,
            "prev": digest(lines[-1]) if lines else ""}


def timing(entry, days):
    """Compare the recorded instant with the next observed session, including holidays."""
    date = pd.Timestamp(entry["signal_date"])
    pos = days.searchsorted(date)
    if pos == len(days) or days[pos] != date:
        raise ValueError(f"missing market session for recorded signal {date.date()}")
    made = pd.Timestamp(entry["made_at"])
    if made.tzinfo is None or pd.isna(made):
        raise ValueError("record time must include a timezone")
    closing = date.tz_localize("Asia/Kolkata") + pd.Timedelta(hours=15, minutes=30)
    if made < closing:
        raise ValueError("signal recorded before the market close")
    if pos + 1 == len(days):
        return "waiting"
    opening = days[pos + 1].tz_localize("Asia/Kolkata") + pd.Timedelta(hours=9, minutes=15)
    return "late" if made >= opening else "on_time"


def timely(entries, days):
    # Pending orders have no subsequent prices yet, so cannot fill in this replay.
    return [entry for entry in entries if timing(entry, days) != "late"]


def lateness(entries, days):
    states = [timing(entry, days) for entry in entries]
    return states.count("late"), states.count("waiting")


def replay(data, frozen, entries):
    """Each account from the first signal to the latest day, rebuilt from the log alone."""
    prices = data.prices_file()
    start, end = entries[0]["signal_date"], str(data.panel["date"].max().date())
    eligible = timely(entries, pd.DatetimeIndex(sorted(data.panel["date"].unique())))
    books = {}
    for book in frozen["evaluate"]:
        config, rows = frozen["configs"][book], []
        for entry in eligible:
            target = entry["targets"].get(book)
            if target is not None:
                rows += [(entry["signal_date"], s, w) for s, w in target.items()] or [(entry["signal_date"], "CASH", 0)]
        books[book] = evaluate.simulate(prices, pd.DataFrame(rows, columns=["date", "symbol", "weight"]), start, end,
                                        drawdown=config["drawdown_limit"], turnover=config["turnover_limit"],
                                        capital=CAPITAL)
    return books


def drift(data, entries):
    """Has the market left what the models learned from, and are the logged scores still ranking?"""
    rows = data.rows
    date = rows["date"].max()
    fold = splits.walk_forward(rows, years=[date.year], horizon=HORIZON)[0]
    learned = rows.iloc[fold.train]
    recent = rows[rows["date"] > sorted(rows["date"].unique())[-61]]
    outside = {}
    for column in features.MARKET:
        low, high = learned[column].quantile([0.01, 0.99])
        values = recent.drop_duplicates("date")[column].dropna()
        outside[column] = float(((values < low) | (values > high)).mean()) if len(values) else 0.0
    gaps = recent[features.SHARE].isna().mean() - learned[features.SHARE].isna().mean()
    later = rows.set_index(["date", "symbol"])[f"fwd_{HORIZON}"]
    ics = []
    days = pd.DatetimeIndex(sorted(data.panel["date"].unique()))
    for entry in entries:
        if timing(entry, days) != "on_time":
            continue
        said = pd.Series(entry["scores"])
        keys = pd.MultiIndex.from_product([[pd.Timestamp(entry["signal_date"])], said.index])
        happened = later.reindex(keys).to_numpy()
        if np.isfinite(happened).sum() >= 5:
            ic = stats.daily_ic(np.zeros(len(said)), said.to_numpy(), happened)
            if len(ic) and np.isfinite(ic.iloc[0]):
                ics.append(ic.iloc[0])
    return {"market_outside_training": outside, "most_new_gaps": float(gaps.max()), "gappiest": gaps.idxmax(),
            "scored_signals": len(ics), "live_ic": float(np.mean(ics)) if ics else None}


def remember(folder, books):
    """Append the days not yet in the history; return those whose value has since changed."""
    path = folder / "history.csv"
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["date", "book", "equity"])
    new = pd.concat([pd.DataFrame({"date": equity.index.strftime("%Y-%m-%d"), "book": book,
                                   "equity": equity["equity"].round(2).to_numpy()})
                     for book, (equity, _, _) in books.items()], ignore_index=True)
    both = new.merge(old, on=["date", "book"], how="left", suffixes=("", "_before"))
    fresh = both["equity_before"].isna()
    changed = both[~fresh & ((both["equity"] / both["equity_before"].astype(float) - 1).abs() > 0.005)]
    pd.concat([old, both.loc[fresh, ["date", "book", "equity"]]], ignore_index=True).to_csv(path, index=False)
    return changed


def number(value, digits):
    """Rounded for the status file, where a missing value is null."""
    return round(float(value), digits) if np.isfinite(value) else None


def stock_table(data, entry, targets):
    """What is known about each member on the signal date, and how the chosen account's holdings move together."""
    date = pd.Timestamp(entry["signal_date"])
    returns = data.panel[data.panel["date"] <= date].pivot(index="date", columns="symbol", values="ret")
    volatility = returns.tail(63).std() * np.sqrt(252)
    momentum = data.momentum[data.momentum["date"] == date].set_index("symbol")["momentum_12_1"]
    table = [{"symbol": symbol, "sector": data.sectors.get(symbol, "unknown"), "score": score,
              "momentum_12_1": number(momentum.get(symbol, np.nan), 4),
              "volatility_63": number(volatility.get(symbol, np.nan), 4), "target_weight": targets.get(symbol, 0)}
             for symbol, score in sorted(entry["scores"].items(), key=lambda kv: -kv[1])]
    names = sorted(targets)
    matrix = returns[names].tail(252).corr().to_numpy() if names else []
    return table, {"symbols": names, "matrix": [[number(v, 3) for v in row] for row in matrix]}


def status(data, frozen, entries, books, drifted, restated):
    """Everything the report and the page say."""
    start, end = entries[0]["signal_date"], str(data.panel["date"].max().date())
    index = data.index["index_close"]
    def matched_return(series):
        # Never compare accounts with a different start or a later benchmark close.
        if start == end or start not in series.index or end not in series.index:
            return None
        return float(series.loc[end] / series.loc[start] - 1)
    main = frozen["selected"] if frozen["selected"] in books else frozen["evaluate"][0]
    accounts = []
    for book, (equity, _, _) in books.items():
        value = equity["equity"]
        accounts.append({"book": book, "value": round(float(value.iloc[-1])),
                         "last_day": float(value.iloc[-1] / value.iloc[-2] - 1) if len(value) > 1 else 0.0,
                         "since_start": float(value.iloc[-1] / CAPITAL - 1),
                         "worst_fall": float((1 - value / value.cummax()).max()),
                         "turnover_limit": frozen["configs"][book]["turnover_limit"]})
    days = pd.DatetimeIndex(sorted(data.panel["date"].unique()))
    eligible = timely(entries, days)
    target = next((e["targets"][main] for e in reversed(eligible) if e["targets"].get(main) is not None), {})
    stocks, correlation = stock_table(data, entries[-1], target)
    orders = {b: t for b, t in entries[-1]["targets"].items() if t is not None and entries[-1]["signal_date"] == end}
    late, waiting = lateness(entries, days)
    return {
        "predictor": entries[-1].get("predictor", "ensemble"),
        "data_to": end, "started": start, "capital": CAPITAL, "selected": main,
        "index_since_start": matched_return(index), "tri_since_start": matched_return(data.tri),
        "freshness": {"share_prices_to": end, "price_index_to": str(index.index[-1].date()),
                      "total_return_to": str(data.tri.index[-1].date())},
        "accounts": accounts,
        "holdings": [{"symbol": r.symbol, "shares": float(r.shares), "value": round(float(r.value))}
                     for r in books[main][2]["holdings"].itertuples()],
        "excludes_late": True, "orders": orders, "drift": drifted, "restated": len(restated),
        "record": {"signals": len(entries), "late": int(late), "waiting": int(waiting),
                   "signal_date": entries[-1]["signal_date"], "made_at": entries[-1]["made_at"]},
        "stocks": stocks, "correlation": correlation,
    }


def report(now):
    """The status as a page of text."""
    since = ("has no matching start and end observations yet" if now["index_since_start"] is None
             else f"has moved {now['index_since_start']:+.2%} since")
    tri = now.get("tri_since_start")
    tri_text = "awaiting matching dates" if tri is None else f"{tri:+.2%}"
    fresh, record, drifted = now["freshness"], now["record"], now["drift"]
    lines = [f"# Paper trading, data to {now['data_to']}", "",
             f"Predictor: {now.get('predictor', 'ensemble')}. The momentum account is a separate baseline.", "",
             "Virtual money only. No broker is connected and no order is sent anywhere.", "",
             f"Each account started with Rs {now['capital']:,} on {now['started']}. "
             f"The NIFTY 50 price index (no dividends) {since}.", "",
             f"NIFTY 50 total return over the same period is {tri_text}.", "",
             f"Share prices to {fresh['share_prices_to']}. NIFTY 50 price index to {fresh['price_index_to']}. "
             f"Total-return index to {fresh['total_return_to']}.", "",
             "| Account | Value | Last day | Since start | Worst fall |", "|---|---|---|---|---|"]
    lines += [f"| {a['book']} | {a['value']:,} | {a['last_day']:+.2%} | {a['since_start']:+.2%} "
              f"| {a['worst_fall']:.1%} |" for a in now["accounts"]]
    lines += ["", f"## Held by {now['selected']}", ""]
    lines += [f"- {h['symbol']}: {h['shares']:g} shares, Rs {h['value']:,}" for h in now["holdings"]] or ["- nothing yet"]
    limits = {a["book"]: a["turnover_limit"] for a in now["accounts"]}
    for book, target in now["orders"].items():
        weights = ", ".join(f"{s} {w:.1%}" for s, w in sorted(target.items(), key=lambda kv: -kv[1]))
        lines += ["", f"## Orders for the next open: {book}", "", "Target weights: " + (weights or "all cash")]
        if limits[book] < 1:
            lines += ["", f"One rebalance trades at most {2 * limits[book]:.0%} of the account "
                          f"({limits[book]:.0%} one-way), so a larger gap closes over several."]
    live = "not yet known" if drifted["live_ic"] is None else f"{drifted['live_ic']:.3f}"
    far = [f"{c} ({share:.0%} of days)" for c, share in drifted["market_outside_training"].items() if share > 0.2]
    lines += ["", "## Is anything drifting?", "",
              f"- Market readings outside what the models learned from (last 60 days): {', '.join(far) or 'none'}",
              f"- Largest rise in missing inputs: {max(drifted['most_new_gaps'], 0):.1%} ({drifted['gappiest']})",
              f"- Rank correlation of logged scores with what followed: {live} "
              f"({drifted['scored_signals']} signals old enough)"]
    if now["restated"]:
        lines += ["", f"**{now['restated']} recorded values differ from today's replay by more than 0.5%:** "
                      "see revisions.csv for the original and replayed values."]
    lines += ["", "## The record", "",
              f"Signals logged: {record['signals']}. Written after the next open: {record['late']} "
              f"(excluded from fills and scoring, including signals exactly at the open). Waiting for the next trading day to check: {record['waiting']}."]
    return "\n".join(lines) + "\n"


def record_folder(model):
    return BOOK if model == "ensemble" else BOOK.with_name(f"paper-{model}")


def run(folder=None, now=None, *, model=DEFAULT_MODEL):
    """Stage a complete replay first. Failed fits, simulations or reports leave the record alone."""
    folder = Path(folder) if folder is not None else record_folder(model)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as workspace:
        stage = Path(workspace)
        for name in ("log.jsonl", "history.csv", "experiments.jsonl", "models.json"):
            if (folder / name).exists():
                shutil.copyfile(folder / name, stage / name)
        result = _run(stage, now, model)
        # The scheduled job has one writer. Publish status last as the completion marker.
        for item in sorted(stage.iterdir(), key=lambda p: p.name == "status.json"):
            item.replace(folder / item.name)
        return result


def _run(folder, now, model):
    """Log the latest day's signal if it is new, then replay the accounts. Returns the new entry."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frozen = json.loads(train.FROZEN.read_text())
    log_path = folder / "log.jsonl"
    lines = log_path.read_text().splitlines() if log_path.exists() else []
    bad = broken_at(lines)
    if bad is not None:
        raise SystemExit(f"{log_path}: line {bad + 1} does not follow from the one before; the record was edited")
    entries = [json.loads(line) for line in lines]
    if model != "ensemble" and model not in models.RANKERS:
        raise ValueError(f"unknown ranking model {model}")
    if any(e.get("predictor", "ensemble") != model for e in entries):
        raise SystemExit("predictor changed, choose a separate paper folder")
    frozen_hash = digest(train.FROZEN.read_bytes())
    dates = [e["signal_date"] for e in entries]
    if dates != sorted(set(dates)):
        raise SystemExit("paper signal dates must be unique and strictly increasing")
    if any(e["frozen_sha256"] != frozen_hash for e in entries):
        raise SystemExit("the frozen strategy changed since this record began; start a new record")
    data = evaluate.Data(evaluate.CACHE, inputs=carry_index)
    if data.rows.empty or data.rows["date"].max() != data.panel["date"].max():
        raise SystemExit("latest prices and model inputs differ; paper record unchanged")
    if entries and data.rows["date"].max() < pd.Timestamp(entries[-1]["signal_date"]):
        raise SystemExit("market data ends before the last signal; paper record unchanged")
    entry = new_entry(data, folder, frozen, entries, lines, now, model)
    if entry:
        with log_path.open("a") as out:
            out.write(json.dumps(entry, allow_nan=False) + "\n")
        entries.append(entry)
    books = replay(data, frozen, entries)
    for book, (_, trades, _) in books.items():
        trades.to_csv(folder / f"trades_{book}.csv", index=False, date_format="%Y-%m-%d")
    restated = remember(folder, books)
    restated.to_csv(folder / "revisions.csv", index=False)
    now_is = status(data, frozen, entries, books, drift(data, entries), restated)
    (folder / "status.json").write_text(json.dumps(now_is, indent=1, allow_nan=False) + "\n")
    (folder / "report.md").write_text(report(now_is))
    return entry


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--folder", type=Path, help="override the model-specific record directory")
    args.add_argument("--model", choices=["ensemble", *models.RANKERS], default=DEFAULT_MODEL)
    options = args.parse_args(argv)
    folder = options.folder or record_folder(options.model)
    entry = run(folder, model=options.model)
    print((folder / "report.md").read_text())
    print(f"new signal for {entry['signal_date']}" if entry else "no new day of data")


if __name__ == "__main__":
    main()
