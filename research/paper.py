"""Paper trading. Virtual money: there is no broker here and no order leaves this program.

    python -m research.build --latest   # after the market closes
    python -m research.paper            # log today's signal, replay the accounts, write the report

The log is the record. Each line holds the scores and target weights made from data up to one day,
when it was written, and the hash of the line before, so a later edit shows. Each account is replayed
from the log through the backtest's simulator, which fills at the next day's open. A signal written
after that open was not a forecast and is counted apart. Which day the market next opened is read
from the data once it arrives, so holidays need no calendar.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research import evaluate, features, models, portfolio, regimes, splits, stats, train

BOOK = train.ROOT / "paper"
HORIZON = 20
CAPITAL = 1_000_000


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def broken_at(lines):
    """The first log line whose number or link to the line before is wrong, or None."""
    for i, line in enumerate(lines):
        entry = json.loads(line)
        if entry["seq"] != i or entry["prev"] != (digest(lines[i - 1]) if i else ""):
            return i
    return None


def year_settings(data, folder, year):
    """Each model's settings for one year: searched when the year begins, then kept."""
    path = folder / "models.json"
    known = json.loads(path.read_text()) if path.exists() else {}
    if str(year) not in known:
        out = train.CACHE / "predictions"
        out.mkdir(parents=True, exist_ok=True)
        train.REPORTS.mkdir(parents=True, exist_ok=True)
        train.run_year(data.rows, year, HORIZON, data.version, out, train.REPORTS / "experiments.jsonl")
        facts = json.loads((out / f"h{HORIZON}_{year}.json").read_text())["models"]
        ran = {m: facts[m] for m in models.RANKERS if not facts[m].get("failed")}
        useful = {m: f["params"] for m, f in ran.items() if np.mean(f["inner_ic"]) > 0}
        known[str(year)] = {"params": useful or {m: f["params"] for m, f in ran.items()},
                            "searched_on_data": data.version}
        path.write_text(json.dumps(known, indent=1) + "\n")
    return known[str(year)]["params"]


def score(data, year, params, date):
    """The ensemble's score for each member on `date`, and a fingerprint of what it learned from."""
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


def new_entry(data, folder, frozen, entries, lines, now):
    """Scores and, on rebalance days, target weights from the latest day. None if already logged."""
    date = data.rows["date"].max()
    if entries and date <= pd.Timestamp(entries[-1]["signal_date"]):
        return None
    scores, trained_on = score(data, date.year, year_settings(data, folder, date.year), date)
    today = pd.DataFrame({"date": date, "symbol": scores.index, "ensemble": scores.to_numpy()})
    today = today.merge(data.momentum, on=["date", "symbol"], how="left")
    days = pd.DatetimeIndex(sorted(data.panel["date"].unique()))
    targets = {}
    for book in frozen["evaluate"]:
        config = frozen["configs"][book]
        last = next((e["signal_date"] for e in reversed(entries) if e["targets"].get(book) is not None), None)
        if last is not None and ((days > last) & (days <= date)).sum() < config["horizon"]:
            targets[book] = None  # not a rebalance day
            continue
        exposure = regimes.exposure(data.index["index_close"], config["regime"]) if config["regime"] else None
        chosen = portfolio.targets(today, config["model"], data.panel, data.sectors, {**config, "every": 1},
                                   exposure=exposure)
        targets[book] = {s: int(w * 1e6) / 1e6  # cut, not rounded: rounding can push the total past 100%
                         for s, w in zip(chosen["symbol"], chosen["weight"]) if s != "CASH"}
    return {"seq": len(entries), "made_at": now.isoformat(timespec="seconds"), "signal_date": str(date.date()),
            "data_version": data.version, "trained_on": trained_on,
            "frozen_sha256": digest(train.FROZEN.read_bytes()),
            "scores": {s: round(float(v), 5) for s, v in scores.items()}, "targets": targets,
            "prev": digest(lines[-1]) if lines else ""}


def lateness(entries, days):
    """How many signals were written after the next open, and how many cannot be checked yet."""
    late = waiting = 0
    for entry in entries:
        after = days[days > entry["signal_date"]]
        if len(after) == 0:
            waiting += 1
        else:
            late += pd.Timestamp(entry["made_at"]) >= pd.Timestamp(f"{after[0].date()} 09:15+05:30")
    return late, waiting


def replay(data, frozen, entries):
    """Each account from the first signal to the latest day, rebuilt from the log alone."""
    prices = data.prices_file()
    start, end = entries[0]["signal_date"], str(data.panel["date"].max().date())
    books = {}
    for book in frozen["evaluate"]:
        config, rows = frozen["configs"][book], []
        for entry in entries:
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
    for entry in entries:
        said = pd.Series(entry["scores"])
        keys = pd.MultiIndex.from_product([[pd.Timestamp(entry["signal_date"])], said.index])
        happened = later.reindex(keys).to_numpy()
        if np.isfinite(happened).sum() >= 5:
            ics.append(stats.daily_ic(np.zeros(len(said)), said.to_numpy(), happened).iloc[0])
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


def report(data, frozen, entries, books, drifted, restated):
    start, end = entries[0]["signal_date"], str(data.panel["date"].max().date())
    index = data.index["index_close"]
    base = index[index.index <= start].iloc[-1]
    since = (f"has moved {index.iloc[-1] / base - 1:+.2%} since" if str(index.index[-1].date()) > start
             else "has no data after that day yet")
    main = frozen["selected"] if frozen["selected"] in books else frozen["evaluate"][0]
    lines = [f"# Paper trading, data to {end}", "",
             "Virtual money only. No broker is connected and no order is sent anywhere.", "",
             f"Each account started with Rs {CAPITAL:,} on {start}. "
             f"The NIFTY 50 price index (no dividends) {since}.", "",
             f"Share prices to {end}. NIFTY 50 price index to {index.index[-1].date()}. "
             f"Total-return index to {data.tri.index[-1].date()}.", "",
             "| Account | Value | Last day | Since start | Worst fall |", "|---|---|---|---|---|"]
    for book, (equity, _, _) in books.items():
        value = equity["equity"]
        day = value.iloc[-1] / value.iloc[-2] - 1 if len(value) > 1 else 0.0
        lines.append(f"| {book} | {value.iloc[-1]:,.0f} | {day:+.2%} | {value.iloc[-1] / CAPITAL - 1:+.2%} "
                     f"| {(1 - value / value.cummax()).max():.1%} |")
    held = books[main][2]["holdings"]
    lines += ["", f"## Held by {main}", ""]
    lines += [f"- {r.symbol}: {r.shares:g} shares, Rs {r.value:,.0f}" for r in held.itertuples()] or ["- nothing yet"]
    if entries[-1]["signal_date"] == end:
        for book, target in entries[-1]["targets"].items():
            if target is not None:
                weights = ", ".join(f"{s} {w:.1%}" for s, w in sorted(target.items(), key=lambda kv: -kv[1]))
                lines += ["", f"## Orders for the next open: {book}", "", "Target weights: " + (weights or "all cash")]
                limit = frozen["configs"][book]["turnover_limit"]
                if limit < 1:
                    lines += ["", f"One rebalance trades at most {2 * limit:.0%} of the account ({limit:.0%} one-way), "
                                  "so a larger gap closes over several."]
    live = "not yet known" if drifted["live_ic"] is None else f"{drifted['live_ic']:.3f}"
    far = [f"{c} ({share:.0%} of days)" for c, share in drifted["market_outside_training"].items() if share > 0.2]
    lines += ["", "## Is anything drifting?", "",
              f"- Market readings outside what the models learned from (last 60 days): {', '.join(far) or 'none'}",
              f"- Largest rise in missing inputs: {max(drifted['most_new_gaps'], 0):.1%} ({drifted['gappiest']})",
              f"- Rank correlation of logged scores with what followed: {live} "
              f"({drifted['scored_signals']} signals old enough)"]
    if len(restated):
        lines += ["", f"**{len(restated)} recorded values differ from today's replay by more than 0.5%:** "
                      "past prices were restated at the source."]
    late, waiting = lateness(entries, pd.DatetimeIndex(sorted(data.panel["date"].unique())))
    lines += ["", "## The record", "",
              f"Signals logged: {len(entries)}. Written after the next open: {late} (late, so not a forecast). "
              f"Waiting for the next trading day to check: {waiting}."]
    return "\n".join(lines) + "\n"


def run(folder=BOOK, now=None):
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
    if entries and entries[0]["frozen_sha256"] != digest(train.FROZEN.read_bytes()):
        raise SystemExit("the frozen strategy changed since this record began; start a new record")
    data = evaluate.Data(evaluate.CACHE)
    entry = new_entry(data, folder, frozen, entries, lines, now or dt.datetime.now(dt.timezone.utc))
    if entry:
        with log_path.open("a") as out:
            out.write(json.dumps(entry) + "\n")
        entries.append(entry)
    books = replay(data, frozen, entries)
    for book, (_, trades, _) in books.items():
        trades.to_csv(folder / f"trades_{book}.csv", index=False, date_format="%Y-%m-%d")
    restated = remember(folder, books)
    (folder / "report.md").write_text(report(data, frozen, entries, books, drift(data, entries), restated))
    return entry


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--folder", default=BOOK, help="where the record is kept")
    options = args.parse_args(argv)
    entry = run(options.folder)
    print((Path(options.folder) / "report.md").read_text())
    print(f"new signal for {entry['signal_date']}" if entry else "no new day of data")


if __name__ == "__main__":
    main()
