# Forward record: pass or fail

Written on 2 January 2027. The record had already started: 6 signals were logged from 24 December 2026,
and early values had been seen (`turnover_limit_30` +0.01%, `primary` +0.07%, `rule_momentum` +0.71%).
So the first week was not covered by a rule written in advance.

## What is judged

The `turnover_limit_30` account, which `research/config/frozen.json` marks as selected. The other two
accounts are reported beside it and cannot replace it.

## Period

From 24 December 2026 to the close on 24 December 2027, or the last trading day before it.

## Benchmark

The NIFTY 50 total return index over the same dates. The price index is never used in its place. If the
total return data cannot be obtained, the result is "not decided".

## Pass

All three must hold. Otherwise the result is a fail.

1. **Return:** higher than the index.
2. **Sharpe ratio:** higher than the index, using `sharpe` in `research/stats.py` on daily returns above
   the RBI repo rate.
3. **Worst fall:** no larger than the index's.

The account is counted after the charges and capital gains tax that the simulator deducts. The index pays
neither.

## No changes during the period

- The settings in `frozen.json` and the way signals are made and scored stay as they are at commit
  `deeee97`. The yearly settings search already in the code is part of the strategy.
- Signals written after the next open stay excluded, as now.
- A bug fix is recorded here with its date, its reason and the figures before and after it.
- A change to the strategy itself counts as a fail. A new test can then start under a new rule.

## Publish

By 31 January 2028, pass or fail, run `python -m research.forward_rule` on freshly built data and add to
this page the return, Sharpe ratio and worst fall of each account
and of the index.

## What the result will not show

One year is short: the standard error of an annual Sharpe ratio measured over one year is about 1. A pass
does not show skill, and a fail does not show there is none.

## Changes since the rule was written

- 2 January 2027: the public copy of the total return index had stopped at 14 December 2026. The benchmark
  is unchanged. If the copy is still behind at the end, download the total return history from
  niftyindices.com and run `python -m research.forward_rule --tri FILE`. No figures had been judged yet.
