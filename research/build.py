"""Turn the fetched sources into the tables everything else reads.

    panel.parquet       one row per index share per day: raw and adjusted prices, returns, membership
    benchmarks.parquet  total return index, price index, repo rate, per trading day
    quality.csv         every gap, unexplained jump and odd corporate action found
    dataset.json        source commits, file hashes, row counts: the dataset's version
"""
import hashlib
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from research import data

log = logging.getLogger("research.build")
CONFIG = Path(__file__).with_name("config")
SINCE = "2013-01-01"


def load_spells(path):
    raw = pd.read_csv(path)
    return pd.DataFrame({"symbol": raw["current_symbol"], "start": pd.to_datetime(raw["start"]),
                         "end": pd.to_datetime(raw["end"]), "entry": raw["symbol_at_entry"]})


def load_tri(path):
    tri = pd.read_csv(path, parse_dates=["date"])
    return tri.drop_duplicates("date").set_index("date")["tri"].sort_index()


def load_index(path):
    px = pd.read_parquet(path)
    return px.loc[px["Close"] > 0, ["Open", "Close"]].rename(columns=str.lower).rename_axis("date")


def load_repo(path):
    r = pd.read_csv(path, parse_dates=["Date"]).drop_duplicates("Date", keep="last")
    return r.set_index("Date")["Repo"].sort_index() / 100


def benchmarks(days, tri, index, repo):
    """One row per trading day. The rate is the one in force that day, never a later one."""
    out = pd.DataFrame(index=days)
    out["tri"] = tri.reindex(days)
    out["index_open"] = index["open"].reindex(days)
    out["index_close"] = index["close"].reindex(days)
    out["rate"] = repo.reindex(repo.index.union(days)).ffill().reindex(days)
    return out.rename_axis("date").reset_index()


def second_source(folder, symbols):
    frames = []
    for symbol in symbols:
        path = Path(folder, "data", "NSE", f"{symbol}_NS.parquet")
        if not path.exists():
            continue
        x = pd.read_parquet(path)
        x = x.rename(columns=str.lower).rename_axis("date").reset_index()
        x["date"] = pd.to_datetime(x["date"]).dt.normalize()
        frames.append(x[["date", "open", "high", "low", "close", "volume"]].assign(symbol=symbol))
    return pd.concat(frames, ignore_index=True)


def check_factors(panel, tolerance=0.35):
    """Each split or bonus should explain that morning's price drop. Report the ones that do not."""
    bad = []
    for symbol, g in panel.groupby("symbol"):
        g = g.reset_index(drop=True)
        ratio = g["close"].shift() / g["open"]
        for i in np.flatnonzero(g["factor"].to_numpy() != 1):
            if abs(ratio.iloc[i] / g["factor"].iloc[i] - 1) > tolerance:
                bad.append((symbol, g["date"].iloc[i], "factor_does_not_match_price", float(g["factor"].iloc[i])))
    return pd.DataFrame(bad, columns=["symbol", "date", "kind", "value"])


def compare_series(a, b):
    both = pd.concat([a, b], axis=1, join="inner").dropna()
    gap = (both.iloc[:, 0] / both.iloc[:, 1] - 1).abs()
    return {"common_days": len(both), "days_differing_over_0.5pct": int((gap > 0.005).sum()),
            "largest_difference": round(float(gap.max()), 5)}


def compare_membership(ours, theirs, first, last):
    """Month-end member lists from two independently built histories."""
    only_ours, only_theirs = {}, {}
    months = pd.date_range(first, last, freq="ME")
    for day in months:
        a, b = set(data.members(ours, day)), set(data.members(theirs, day))
        for symbol in a - b:
            only_ours[symbol] = only_ours.get(symbol, 0) + 1
        for symbol in b - a:
            only_theirs[symbol] = only_theirs.get(symbol, 0) + 1
    return {"months_compared": len(months), "only_ours": only_ours, "only_theirs": only_theirs}


def second_membership(path, renames):
    x = pd.read_csv(path)
    x = x[x["index_id"] == 217]
    return pd.DataFrame({"symbol": [data.canonical(s, renames) for s in x["symbol"]],
                         "start": pd.to_datetime(x["valid_from"]), "end": pd.to_datetime(x["valid_to"])})


def build(cache):
    cache = Path(cache)
    raw = cache / "raw"
    manifest = json.loads((raw / "manifest.json").read_text())
    spells = load_spells(raw / "membership" / "broad" / "intervals" / "NIFTY50.csv")
    universe = sorted(set(spells["symbol"]))

    prices = data.load_prices(raw / "prices", cache, since=SINCE)
    overrides = json.loads((CONFIG / "overrides.json").read_text())
    renames = data.find_predecessors(prices, sorted(set(universe) - set(overrides["no_predecessor"])))
    renames.update(overrides["renames"])
    linked = data.link(prices, renames)
    linked = linked[linked["symbol"].isin(universe)].drop(columns="series")
    log.info("%d rows for %d shares, %d renames followed", len(linked), linked["symbol"].nunique(), len(renames))

    tri = load_tri(raw / "tri" / "data" / "nifty50_tri.csv")
    index = load_index(raw / "market" / "data" / "INDICES" / "NIFTY_50.parquet")
    calendar = tri.index.union(index.index)
    calendar = calendar[(calendar >= prices["date"].min()) & (calendar <= prices["date"].max())]

    raw_actions = pd.read_csv(raw / "market" / "data" / "CORPORATE_ACTIONS" / "corporate_actions.csv", dtype=str)
    raw_actions = raw_actions[raw_actions["Ex_Date"] >= SINCE]
    actions = data.parse_actions(raw_actions, renames)
    actions = actions[actions["symbol"].isin(universe)]
    extra = pd.DataFrame(overrides["actions"])
    if len(extra):
        extra["date"] = pd.to_datetime(extra["date"])
        key = ["date", "symbol", "kind"]
        actions = pd.concat([extra.reindex(columns=data.ACTION_COLUMNS),
                             actions]).drop_duplicates(key).sort_values(["symbol", "date"])

    linked, gap_report = data.fill_gaps(linked, second_source(raw / "second_prices", universe), calendar, actions)
    panel = data.build_panel(linked, actions)
    panel["member"] = data.member_mask(panel, spells)

    trading_days = pd.DatetimeIndex(sorted(panel["date"].unique()))
    issues = [data.check_prices(panel, calendar, actions, jump=0.25), gap_report, check_factors(panel)]
    stale = panel[panel["bad_open"]]
    issues.append(pd.DataFrame({"symbol": stale["symbol"], "date": stale["date"],
                                "kind": "open_replaced_by_close", "value": np.nan}))
    unread = actions[((actions["kind"].isin(["bonus", "split"])) & actions["factor"].isna())
                     | ((actions["kind"] == "dividend") & actions["cash"].isna())
                     | ((actions["kind"] == "rights") & actions["price"].isna())]
    issues.append(pd.DataFrame({"symbol": unread["symbol"], "date": unread["date"],
                                "kind": "action_without_terms_" + unread["kind"], "value": np.nan}))
    nonempty = [i for i in issues if len(i)]
    quality = (pd.concat(nonempty, ignore_index=True).sort_values(["kind", "symbol", "date"])
               if nonempty else pd.DataFrame(columns=["symbol", "date", "kind", "value"]))

    bench = benchmarks(trading_days, tri, index, load_repo(raw / "market" / "data" / "MACRO" / "rbi_policy_rates.csv"))
    panel.to_parquet(cache / "panel.parquet", index=False)
    bench.to_parquet(cache / "benchmarks.parquet", index=False)
    actions.to_parquet(cache / "actions.parquet", index=False)
    spells.to_parquet(cache / "membership.parquet", index=False)
    quality.to_csv(cache / "quality.csv", index=False)

    other_tri = pd.read_csv(raw / "tri_check" / "nifty_tri.csv", parse_dates=["date"]).set_index("date")["value"]
    other_members = second_membership(
        raw / "membership_check" / "index_history" / "data" / "index_membership_history.csv", renames)

    summary = {
        "crosschecks": {"total_return_index": compare_series(tri, other_tri),
                        "membership": compare_membership(spells, other_members, "2015-01-01", trading_days[-1])},
        "sources": {k: {"commit": v["commit"], "sha256": v["sha256"], "fetched_at": v["fetched_at"]}
                    for k, v in manifest.items()},
        "first_day": str(trading_days[0].date()), "last_day": str(trading_days[-1].date()),
        "trading_days": len(trading_days), "rows": len(panel), "shares": int(panel["symbol"].nunique()),
        "member_rows": int(panel["member"].sum()), "rows_from_second_source": int(panel["filled"].sum()),
        "renames": renames, "issues": quality["kind"].value_counts().to_dict(),
    }
    # The version changes when either the inputs or the code that shapes them changes.
    code = [Path(data.__file__), Path(__file__), CONFIG / "overrides.json"]
    summary["version"] = hashlib.sha256((json.dumps(
        {k: v["sha256"] for k, v in summary["sources"].items()}, sort_keys=True)
        + "".join(p.read_text() for p in code)).encode()).hexdigest()[:12]
    (cache / "dataset.json").write_text(json.dumps(summary, indent=1))
    return summary
