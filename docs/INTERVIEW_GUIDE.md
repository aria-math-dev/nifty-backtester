# NIFTY backtester interview practice

Start with the question the project tested, give the negative result, then demonstrate one
test you can explain. Be precise about what you directed, what AI generated and what you
personally verified. Use the answers as checks after you try explaining the code yourself.

## System design

1. **What did the project test?** The original engine compared index timing with holding NIFTY 50. The second experiment ranked historical members and simulated a shared portfolio. Neither established a reliable advantage.
2. **Why two engines?** `src/engine.cpp` applies a target fraction to one asset. `src/portfolio.cpp` tracks separate lots, shared cash, corporate actions and liquidity across names.
3. **Why Python and C++?** Python supplies model libraries and tabular analysis. C++ runs the stateful order loop. A CLI boundary makes each executable independently testable at the cost of CSV overhead.
4. **What crosses that boundary?** `research/evaluate.py::simulate` passes prices, dated targets and charges. It reads equity, trades, holdings and summary tables from a temporary directory.
5. **How does the page stay consistent?** The single-asset page reuses C++ calculations through WebAssembly. The research page reads precomputed results through `scripts/build_research.py`.
6. **What happens when an input source lags?** The paper report shows separate dates. The new return comparison requires both endpoint closes, so a late benchmark stays unavailable.
7. **Why use SQLite here?** `research/monitor.py::refresh` indexes one forward record transactionally. The training panels remain in Parquet for column-based processing.
8. **How would you scale beyond a local machine?** First profile the actual workload. For separate parameter trials use isolated output paths, bounded workers and a deterministic aggregation order.

## C++ internals

9. **What is the scale of the price grid?** With S symbols and D dates, the dense grid costs O(S × D) storage even if some quotes are missing. See `bt::Market`.
10. **How did memory use fall?** `Market::load` now parses each input row to a typed quote and stores references to repeated keys. The original loader retained a matrix of strings.
11. **Why can the new loader hold iterators?** Insertions into std::map preserve existing iterators. The local maps live through construction of the final grid. No iterator escapes that function.
12. **What does ordering cost?** A row needs ordered-map lookups for the date and symbol, O(log D + log S). Assigning final sorted positions needs one pass over each map.
13. **Why reject duplicate targets?** Summing the allocation budget while overwriting the per-share goal can yield inconsistent trades. `load_targets` rejects a repeated date and symbol.
14. **Why a deque for tax lots?** `take_lots` consumes the oldest purchase first. Front removals and appending later purchases are inexpensive.
15. **Where does RAII appear?** File streams close and vectors release storage when scope ends, including exceptions raised during parsing.
16. **Why avoid parallelising fills?** Buys share available cash. Running them concurrently without deterministic allocation could change the outcome. Independent simulations are safer to parallelise.
17. **What can a sanitizer catch?** AddressSanitizer detects many invalid memory accesses. UndefinedBehaviourSanitizer catches selected invalid operations. Neither proves a trading rule correct.
18. **What did the benchmark actually time?** The entire portfolio executable including CSV I/O. `bench/portfolio.py` excludes fixture generation and ML training. See [measurements](BENCHMARKS.md).

## Accounting and market data

19. **How are look-ahead errors tested?** Alter future data and compare earlier outputs. Inspect `later_prices_never_change_earlier_days` and the single-index future independence tests.
20. **What determines order size?** Signal-close equity and the last known closing price produce a share goal. Cash and execution costs can reduce the actual purchase.
21. **Why process sales first?** Their proceeds free simulated cash for buys. The ordering is a modelling assumption a different settlement model could change.
22. **Show a two-stock ledger.** Start at 100,000, buy 80,000 plus 80 fees, then sell for 84,000 less 84. The final balance is 103,836. See `two_assets_share_one_cash_balance`.
23. **What happens after a split?** `corporate_actions` adjusts shares and lot costs in opposite directions and restates the prior price. A split alone should preserve wealth.
24. **What is slippage?** The execution price differs from the reference open. `execute` models spread and an impact term related to size, average volume and return variability.
25. **What is imperfect about daily bars?** The daily high and low help model locked prices but become fully known only after the session. Intraday quotes would support more credible fill modelling.
26. **How are missing quotes handled?** A missing quote prevents that fill. The stale-position rule eventually uses the last close, which can overstate recoverable proceeds.
27. **How do you avoid survivorship bias?** `research/dataset.py::assemble` filters by membership on each historical date. Accuracy depends on the underlying membership events.
28. **What is the difference between a price index and TRI?** A total return index accounts for reinvested distributions. Comparing it with a cost-bearing portfolio still needs an explanation of fees and tax.

## Models and validation

29. **What do the rankers predict?** The ensemble orders securities by relative model scores. A percentile rank of 0.9 does not imply a 90% probability of making money.
30. **Why keep a momentum baseline?** It tests whether extra model complexity adds useful ranking information beyond a simple rule.
31. **What is a purged fold?** `research/splits.py::walk_forward` excludes training labels whose outcome extends too close to the next evaluation period.
32. **Why have inner folds?** Choose hyperparameters on earlier validation years. Keep the outer year for evaluation of that choice.
33. **What does an embargo add?** A further gap separates the last training label from evaluation. It cannot remove all serial dependence.
34. **Which models are combined?** See `research/models.py` and `evaluate.predictions`. Ridge, logistic regression, forest and two boosted families can contribute percentile ranks.
35. **How is a failed fit treated?** Failed trials are logged. If no ranking family succeeds, the updated paper pipeline refuses to create a new annual setting.
36. **How is ranking skill measured?** `research/stats.py::daily_ic` correlates score ranks with outcome ranks within each session. Small average correlations can be noisy.
37. **Why can 0.88 and 0.09 mislead?** The first figure averages selected in-sample fold Sharpes. The second is calculated over a longer stitched return series. Selection and aggregation both matter.
38. **Can a holdout be reused?** Reruns are useful for reproduction. Picking a new strategy after seeing the results makes those years part of model development.
39. **What if all returns are flat?** The inverse-volatility rule excludes names with unmeasurable volatility. A portfolio with no eligible names remains in cash.
40. **Why can risk parity fail?** A hedge may have a negative marginal contribution. `coordinate_parity` solves positive quadratic roots instead of taking a square root of a negative ratio.

## Monitoring and verification

41. **What is a late signal?** `paper.timing` compares the recorded instant with 09:15 IST on the next observed session. Equality is already late.
42. **How is it treated?** It stays visible in the log but cannot cause a fill, delay the next rebalance or enter the skill calculation.
43. **What if there is no next session yet?** The order is pending. Its timeliness is classified when the next session arrives.
44. **What is a replay revision?** A recomputed value differs from the original record. Differences above 0.5% appear in revisions.csv. Check input and code changes before blaming a source.
45. **How do failures affect files?** The paper job stages the simulation and reports before publishing. The individual replacements are separate operations. SQLite imports use one transaction.
46. **How is stale data surfaced?** The dashboard warns on age. The local health endpoint returns HTTP 503 when prices are over seven calendar days old or dated in the future.
47. **What does CI cover?** Two compilers, memory checks, C++ static analysis, fuzzing, Python lint and coverage, integration tests and container runs. Inspect the actual workflow for skipped cases.
48. **Does coverage establish quality?** It shows how much code executions reach. A separate hand calculation is needed to catch a shared accounting mistake.
49. **What evidence would change the conclusion?** A predeclared rule with enough genuinely prospective observations, appropriate benchmark costs and uncertainty estimates. A short winning period is weak evidence.
50. **What did you personally build?** Answer from your own work. Distinguish direction, generated code, tests you ran and modifications you can reproduce. Be ready to demonstrate one change.

## Ten practical exercises

Run each against a throwaway fixture and explain your expected result before executing it.

1. Add a 09:14:59 versus 09:15:00 boundary case using an IST offset.
2. Change one purchase cost in the two-asset ledger and calculate the final balance by hand.
3. Add a target date missing from the market calendar and document the desired treatment.
4. Test a 3-for-2 split and verify share value conservation.
5. Insert a duplicate quote and explain the resulting error path.
6. Add a portfolio where one sector hits its cap before all cash is allocated.
7. Recompute a daily rank correlation for five shares on paper, including a tie.
8. Make a benchmark close unavailable on the final day and verify the comparison disappears.
9. Add an isolated SQLite test that imports a shortened record and checks rollback.
10. Double benchmark sessions, collect peak memory and explain whether it matches the grid complexity.
