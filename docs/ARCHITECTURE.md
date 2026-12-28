# From a closing price to a paper account

| Boundary | Code | Contract |
| --- | --- | --- |
| Market data | `research/get_data.py`, `build.py` | Pin sources for a study. Refresh separately for paper tracking. |
| Training set | `features.py`, `labels.py`, `dataset.py` in research | Join by session and symbol. Preserve membership and the date each label becomes known. |
| Validation | `research/splits.py`, `models.py`, `train.py` | Keep the outer test year separate. Tune on earlier years with purged labels and an embargo. |
| Decisions | `research/portfolio.py` | Convert scores into dated weights. Leave unallocated capital in cash. |
| Execution | `research/evaluate.py` → `src/portfolio.cpp` | The C++ CLI processes sales before buys at the next open. It returns trades, holdings, summary and daily equity. |
| Forward record | `research/paper.py` | Keep the signal log. Exclude decisions written too late. Rebuild each virtual account from eligible decisions. |
| Inspection | `research/monitor.py`, `scripts/build_research.py` | Read a completed snapshot. Serve local JSON or embed report data in a static page. |

The original single-index rules still use `src/engine.cpp`. The index page shares calculations
with the C++ code via WebAssembly. The cross-sectional research page reads precomputed reports.
A browser never needs to train a model.

## One order, checked by hand

In `two_assets_share_one_cash_balance` the account starts with 100,000. Two 40% target
weights buy 400 shares at 100 and 800 at 50 on the next open. A synthetic 0.1% charge
costs 80, leaving 19,920. The next prices are 110 and 50. Selling brings in 84,000 less
84. The final cash must equal 103,836. Quotes after the sale cannot change that cash.

## Evidence boundaries

Original evaluations, replayed simulation and decisions published before the next open are
distinct records. A recorded decision can be late. A price source can also revise old observations.
The forward log is retained even when a decision is ineligible. The history chart keeps the original
observations, while account totals come from replay. See [design decisions](DESIGN_DECISIONS.md).
