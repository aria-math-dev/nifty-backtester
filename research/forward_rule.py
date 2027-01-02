"""Applies docs/FORWARD_RULE.md to the forward record: python -m research.forward_rule [--tri FILE]"""

import argparse
import json

import pandas as pd

from research import evaluate, paper, stats, train

START, END = pd.Timestamp("2026-12-24"), pd.Timestamp("2027-12-24")
JUDGED = "turnover_limit_30"


def read_tri(path):
    """The total return history as downloaded from niftyindices.com: a date column and a total return column."""
    table = pd.read_csv(path, dtype=str)
    names = {name.strip().lower(): name for name in table.columns}
    date = next((names[n] for n in names if "date" in n), None)
    value = next((names[n] for n in names if "total" in n or n == "tri"), None)
    if date is None or value is None:
        raise ValueError(f"{path}: needs a date column and a total return column, found {list(table.columns)}")
    # Named months and ISO dates only: 04/01 could be read as January or April.
    days = pd.Series(pd.NaT, index=table.index)
    for layout in ("%d %b %Y", "%d-%b-%Y", "%Y-%m-%d"):
        days = days.fillna(pd.to_datetime(table[date].str.strip(), format=layout, errors="coerce"))
    if days.isna().any():
        raise ValueError(f"{path}: cannot read the date {table[date][days.isna()].iloc[0]!r}")
    values = pd.to_numeric(table[value].str.replace(",", ""), errors="raise")
    series = pd.Series(values.to_numpy(), index=pd.DatetimeIndex(days)).sort_index()
    return series[~series.index.duplicated()]


def judge(equity, tri, rate):
    """`equity` is an account's daily value. Returns its figures, the index's and the verdict."""
    window = equity[START:END]
    account = stats.performance(window, rate)
    if tri.reindex(window.index).isna().any():
        return account, None, "not decided: total return data is missing"
    index = stats.performance(tri.reindex(window.index), rate)
    if equity.index[-1] < END:
        return account, index, "running"
    passed = (account["total_return"] > index["total_return"] and account["sharpe"] > index["sharpe"]
              and account["max_drawdown"] <= index["max_drawdown"])
    return account, index, "pass" if passed else "fail"


def main(argv=None):
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--tri", help="total return file to use in place of the fetched copy")
    args = options.parse_args(argv)
    frozen = json.loads(train.FROZEN.read_text())
    log = paper.record_folder("ensemble") / "log.jsonl"
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    data = evaluate.Data(evaluate.CACHE, inputs=paper.carry_index)
    books = paper.replay(data, frozen, entries)
    tri = data.tri if args.tri is None else read_tri(args.tri)
    # Only the judged account gets a verdict; the other two are shown beside it.
    for name, (equity, _, _) in books.items():
        account, index, verdict = judge(equity["equity"], tri, data.rate)
        print(f"{name}{' (judged): ' + verdict if name == JUDGED else ''}")
        for label, row in (("account", account), ("index", index)):
            if row is not None:
                print(f"  {label:8} return {row['total_return']:+.2%}  Sharpe {row['sharpe']:.2f}  "
                      f"worst fall {row['max_drawdown']:.1%}")


if __name__ == "__main__":
    main()
