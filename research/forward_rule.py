"""Applies docs/FORWARD_RULE.md to the forward record: python -m research.forward_rule"""

import json

import pandas as pd

from research import evaluate, paper, stats, train

START, END = pd.Timestamp("2026-12-24"), pd.Timestamp("2027-12-24")
JUDGED = "turnover_limit_30"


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


def main():
    frozen = json.loads(train.FROZEN.read_text())
    log = paper.record_folder("ensemble") / "log.jsonl"
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    data = evaluate.Data(evaluate.CACHE, inputs=paper.carry_index)
    books = paper.replay(data, frozen, entries)
    # Only the judged account gets a verdict; the other two are shown beside it.
    for name, (equity, _, _) in books.items():
        account, index, verdict = judge(equity["equity"], data.tri, data.rate)
        print(f"{name}{' (judged): ' + verdict if name == JUDGED else ''}")
        for label, row in (("account", account), ("index", index)):
            if row is not None:
                print(f"  {label:8} return {row['total_return']:+.2%}  Sharpe {row['sharpe']:.2f}  "
                      f"worst fall {row['max_drawdown']:.1%}")


if __name__ == "__main__":
    main()
