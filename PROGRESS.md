# Research platform: progress

The original research platform was merged into main. Follow-up work is tracked in the commit history.

## Reliability work

- The ensemble remains the live paper predictor. Single-model experiments use separate records.

- Python lint and combined line/branch coverage in CI. The required minimum is 90%.
- Late signals remain in the audit log but cannot trigger trades or enter forward skill metrics.
- Synthetic 50, 100 and 500 security benchmarks with repeated-output checks.
- A local, versioned SQLite index and read-only health and account endpoints.
- The published design and holdout reports remain historical results. No new trial was selected.
- See [operations](docs/DEPLOYMENT.md) for the local monitor and pending external inputs.

## Audit of the starting point (commit 762b254)

The seven problems in the brief, checked against the code:

| Problem | Confirmed | Where |
|---|---|---|
| No constituent training | yes | the engine runs one price series |
| Walk-forward Sharpe 0.88 fitted vs 0.09 unseen | yes (0.10 on data to 21 Dec), but not like for like: an average of fold Sharpes against one long series | `research/reports/baseline_reproduced.txt` |
| Rules trail buy and hold on CAGR | yes: 6.3 to 9.9% against 11.4% | same file |
| Few indicators | yes: moving average cross and momentum | `include/bt/strategy.hpp` |
| No machine learning | yes | |
| Constant dividend yield and risk-free rate | yes: 1.3% and 6.5% | `--div-yield`, `--rf` |
| 15 moving-average pairs | yes | `default_grid()` in `src/app.cpp` |

Baseline: 7 of 7 CTest tests pass; the published table reproduces to within rounding on three fewer days.

## Checklist

- [x] 0. Audit, reproduce baseline
- [x] 1. Data: constituents, point-in-time membership, corporate actions, TRI, repo rate, quality report
- [x] 2. Features, leakage tests
- [x] 3. Labels and models
- [x] 4. Purged nested walk-forward, experiment registry, overfitting statistics
- [x] 5. Regimes
- [x] 6. Portfolio construction
- [x] 7. C++ multi-share simulator with dated costs and taxes
- [x] 8. Fundamentals and sentiment: loader and tests only, awaiting data
- [x] 9. Analytics and benchmarks
- [x] 10. Dashboard (`scripts/build_research.py`)
- [x] 11. Paper trading (`.github/workflows/paper.yml`, weekdays after the exchange publishes; the record lives on the `paper` branch)
- [x] 12. Offline CI, coverage, documentation and regression checks. Forward evidence is still accumulating.

## Result on 2018 to 2024 (design years, after charges and capital gains tax)

Full table: `research/reports/design.json`. No strategy beat the NIFTY 50 total return index.

| | Return a year | Sharpe | Worst fall |
|---|---|---|---|
| NIFTY 50 total return (no costs or tax) | 13.8% | 0.53 | 38% |
| Equal weight of the members | 12.9% | 0.50 | 40% |
| Chosen: model ensemble, turnover capped | 11.8% | 0.42 | 38% |
| 12-1 momentum, no machine learning | 12.0% | 0.41 | 36% |
| Declared primary: model ensemble | 10.4% | 0.34 | 45% |

The models add nothing measurable over one momentum rule: the daily rank correlation on unseen years
is 0.027 against 0.028.

## Held-back years, 2025-01-01 to 2026-12-14 (run once, after `research/config/frozen.json` was committed)

| | Return in total | Sharpe (95% range) | Worst fall |
|---|---|---|---|
| NIFTY 50 total return | 11.7% | 0.09 (-1.40 to 1.59) | 15% |
| Equal weight of the members | 15.5% | 0.22 (-1.17 to 1.62) | 12% |
| Cash at the repo rate | 11.2% | 0.00 | 0% |
| Chosen: model ensemble, turnover capped | 9.8% | 0.02 (-1.38 to 1.41) | 15% |
| Declared primary: model ensemble | 6.7% | -0.05 (-1.40 to 1.15) | 14% |
| 12-1 momentum | -6.4% | -0.46 (-1.77 to 0.88) | 17% |

The selected ensemble trailed both the index and cash. Equal weight beat the index by 3.8 percentage points. Two years is too short to tell these apart: every range spans zero.

The full account, with every variant, is in `docs/RESEARCH.md`.

## Fixed after the held-back run

The per-share comparison model was not validated for 2018 and 2019 (no share had 60 rows in 2016, so the
score was not-a-number and the first setting won by default). Fixed with a test; only that variant
and the reality check against equal weight (0.94 to 0.93) moved. No held-back figure changed.

## Decisions

- Membership starts in 2015 (official press releases). Prices from 2013 are warm-up only.
- Outer test years 2018 to 2024. Final holdout 2025-01-01 to the data end, run once after everything is frozen.
  The holdout years have been looked at by people (they are history), so it is not untouched in the strict sense.
  A prospective paper record starts from the next trading day.
- Risk-free proxy: RBI repo rate in force that day. A T-bill series can replace it.
- Raw third-party data is fetched at pinned commits into `data/cache/` and never committed.
- Rejected sources: `fbil-sovereign-yield-curve` and `india-macro-regimes` (values do not match published RBI rates).

## External blockers

- 91-day T-bill history: not reachable from the build machine.
- Point-in-time fundamentals and news: no free source with publication timestamps.
- Sector classification: no machine-readable source found; a hand-made map is used and labelled as such.
