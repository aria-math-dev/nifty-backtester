# Research platform: progress

Branch `research-platform`. Nothing is pushed until the owner says so.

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
- [ ] 3. Labels and models
- [ ] 4. Purged nested walk-forward, experiment registry, overfitting statistics
- [ ] 5. Regimes
- [ ] 6. Portfolio construction
- [ ] 7. C++ multi-share simulator with dated costs and taxes
- [ ] 8. Fundamentals and sentiment interfaces (awaiting data)
- [ ] 9. Analytics and benchmarks
- [ ] 10. Dashboard
- [ ] 11. Paper trading
- [ ] 12. CI, coverage, docs, final verification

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
