# The research platform: what it does and what it found

Written by Claude, an AI, which also wrote the code. Every figure comes from the files in
`research/reports/`. Where this page and the code disagree, the code is right.

## Verdict

- The chosen ensemble trailed the NIFTY 50 total return index in both periods. In the held-back
  period the equal-weight benchmark returned 15.5% after costs and tax against 11.7% for the
  index, a 3.8 percentage point lead. This short period does not establish a persistent advantage.
- Over 20 days, the horizon the chosen portfolio trades on, five models and their ensemble ranked shares
  no better than one momentum rule on 2018 to 2024: a rank correlation of 0.027 against 0.028.
- On 2025 to 2026 the models ranked better than momentum, over only 23 non-overlapping periods, and the
  chosen portfolio still made less than cash (9.8% in total against 11.2%).
- This is not a reason to put money into anything.

## What counts as evidence

| Kind | Period | How much it can be trusted |
| --- | --- | --- |
| Design years | 2018 to 2024 | Each model setting uses earlier years only. The final portfolio was then picked as the best of 22 on these same years, so its figures are optimistic. |
| Held back | 1 Jan 2025 to 14 Dec 2026 | Run once, after `research/config/frozen.json` was committed. The years are history that people, including the author, have seen, so it is not an untouched test in the strict sense. |
| Forward record | from 28 Dec 2026 | The only kind nobody could have seen. One signal so far, so it says nothing yet. |

The list of portfolios to try (`research/config/design.json`) was written by the same author on the same
day as the runs. It was committed after the models for 2018 to 2022 had trained, when only their
validation scores from earlier years had been printed. No test-year score had been computed.

## Results

Rs 10 lakh, after charges and capital gains tax, except the two indices and cash. Sharpe is over the RBI repo
rate in force each day.

### Design years, 2018 to 2024

| | A year | A year if sold at the end | Sharpe (95% range) | Worst fall | Turnover a year |
| --- | ---: | ---: | ---: | ---: | ---: |
| NIFTY 50 total return (index, no charges) | 13.8% | 12.6% | 0.53 (-0.25 to 1.38) | 38% | - |
| NIFTY 50 price index | 12.3% | 11.2% | 0.45 (-0.32 to 1.30) | 38% | - |
| Equal weight of the members | 12.9% | 12.3% | 0.50 (-0.32 to 1.39) | 40% | 0.4x |
| **Chosen: ensemble, turnover capped** | 11.8% | 11.5% | 0.42 (-0.34 to 1.29) | 38% | 3.3x |
| 12-1 momentum, no machine learning | 12.0% | 11.5% | 0.41 (-0.28 to 1.19) | 36% | 3.3x |
| Declared primary: ensemble | 10.4% | 10.2% | 0.34 (-0.44 to 1.25) | 45% | 7.5x |
| Cash at the repo rate | 5.5% | - | - | 0% | - |

### Held back, 2025 to 2026

| | Total return | Sharpe (95% range) | Worst fall |
| --- | ---: | ---: | ---: |
| NIFTY 50 total return (index, no charges) | 11.7% | 0.09 (-1.40 to 1.59) | 15% |
| Equal weight of the members | 15.5% | 0.22 (-1.17 to 1.62) | 12% |
| **Chosen: ensemble, turnover capped** | 9.8% | 0.02 (-1.38 to 1.41) | 15% |
| 12-1 momentum, no machine learning | -6.4% | -0.46 (-1.77 to 0.88) | 17% |
| Declared primary: ensemble | 6.7% | -0.05 (-1.40 to 1.15) | 14% |
| Cash at the repo rate | 11.2% | - | 0% |

Every range spans zero and they overlap. Two years is too short to tell these apart.

## The old rules and the new portfolio on the same days

The old rules are the ones this project started with, run by the original engine with its flat 0.10%
charge and 0.05% slippage, plus capital gains tax. Cash earns nothing in them, as in the new simulator.
These figures differ from the table in the README, which covers 2009 to 2026 with cash at 6.5%, assumed
dividends and no tax.

| Rule | Price index: 2018-24 | With dividends: 2018-24 | With dividends: 2025-26 |
| --- | ---: | ---: | ---: |
| Buy and hold (old) | 12.3% a year, Sharpe 0.45, fall 38% | 13.7% a year, Sharpe 0.52, fall 38% | 5.8% a year, Sharpe 0.09, fall 15% |
| SMA 50/200 (old) | 3.5% a year, Sharpe -0.07, fall 43% | 4.6% a year, Sharpe 0.01, fall 42% | -3.6% a year, Sharpe -1.21, fall 12% |
| Momentum 126 (old) | 3.3% a year, Sharpe -0.11, fall 40% | 4.7% a year, Sharpe 0.00, fall 39% | -1.1% a year, Sharpe -0.79, fall 12% |
| Walk-forward SMA (old) | 8.3% a year, Sharpe 0.28, fall 21% | 10.9% a year, Sharpe 0.49, fall 16% | -2.6% a year, Sharpe -1.02, fall 13% |
| Fixed mix (old) | 9.1% a year, Sharpe 0.34, fall 29% | 9.9% a year, Sharpe 0.40, fall 29% | 3.0% a year, Sharpe -0.33, fall 8% |
| Chosen portfolio (new) | - | 11.8% a year, Sharpe 0.42, fall 38% | 4.9% a year, Sharpe 0.02, fall 15% |

On 2018 to 2024 the old walk-forward rule, given dividends, had a higher Sharpe than the new portfolio
and less than half its worst fall. It then lost money in 2025 to 2026.

## How much could be luck

The chosen portfolio is the best of 22 tries, so its own Sharpe overstates it.

| Test, 2018 to 2024 | Result | What would be convincing |
| --- | --- | --- |
| Deflated Sharpe ratio, 22 tries | 0.73 | 0.95 or more |
| Reality check against equal weight (p) | 0.93 | under 0.05 |
| Reality check against total return (p) | 0.99 | under 0.05 |
| Sharpe gap to total return (95% range) | -0.11 (-0.35 to 0.14) | entirely above zero |
| Sharpe gap to equal weight | -0.08 (-0.36 to 0.21) | entirely above zero |
| Sharpe gap to the momentum rule | 0.01 (-0.38 to 0.42) | entirely above zero |

On the held-back years the reality check gives 0.95 against equal weight and 0.79 against total return.
Ranges come from a circular block bootstrap with a fixed seed.

## Charges, tax and size

Chosen portfolio. On 2018 to 2024 it paid Rs 1.41 lakh in charges and Rs 1.99 lakh in tax.

| | 2018-24: a year | Sharpe | 2025-26: a year | Sharpe |
| --- | ---: | ---: | ---: | ---: |
| As tested | 11.8% | 0.42 | 4.9% | 0.02 |
| Charges doubled | 10.2% | 0.34 | 3.6% | -0.07 |
| Charges tripled | 8.7% | 0.26 | 2.0% | -0.18 |
| Before tax | 13.8% | 0.52 | 6.0% | 0.10 |
| Rs 10 crore instead of Rs 10 lakh | 11.7% | 0.41 | 4.9% | 0.02 |

## Every variant, including the ones that failed

2018 to 2024. The first is the choice.

| Variant | A year | Sharpe | Worst fall | Turnover a year |
| --- | ---: | ---: | ---: | ---: |
| Turnover capped at 30% a rebalance (chosen) | 11.8% | 0.42 | 38% | 3.3x |
| 12-1 momentum, no model | 12.0% | 0.41 | 36% | 3.3x |
| One ridge model per share | 11.0% | 0.36 | 41% | 4.4x |
| Risk parity | 10.7% | 0.35 | 45% | 7.6x |
| Top 15 | 10.3% | 0.34 | 41% | 6.6x |
| Mean-variance | 10.4% | 0.34 | 47% | 7.7x |
| Minimum variance | 10.3% | 0.34 | 47% | 7.7x |
| Ensemble, inverse volatility, top 10 (declared primary) | 10.4% | 0.34 | 45% | 7.5x |
| Top 20 | 10.1% | 0.33 | 40% | 5.6x |
| Equal weights | 10.0% | 0.31 | 46% | 7.4x |
| Regime, hidden Markov | 8.6% | 0.29 | 23% | 6.3x |
| Random forest alone | 9.3% | 0.28 | 44% | 7.8x |
| LightGBM alone | 9.3% | 0.28 | 45% | 7.7x |
| Drop the riskiest fifth | 8.1% | 0.23 | 45% | 7.4x |
| XGBoost alone | 7.8% | 0.21 | 44% | 7.9x |
| Ridge alone | 7.7% | 0.21 | 40% | 7.4x |
| Regime rules | 7.5% | 0.20 | 37% | 7.2x |
| Drawdown control | 7.4% | 0.20 | 37% | 7.0x |
| 15% volatility target | 7.3% | 0.19 | 38% | 6.5x |
| Logistic alone | 7.3% | 0.19 | 42% | 7.4x |
| 10-day target | 6.8% | 0.16 | 39% | 12.4x |
| 5-day target | 4.7% | 0.06 | 48% | 23.1x |

Variants that hold cash (volatility target, drawdown control, the two regime ones) are at a
disadvantage in this table: idle cash earns nothing in the simulator, while Sharpe is measured over the
repo rate.

## What the models can and cannot predict

Daily rank correlation between a model's score and the next 20 days' return. 0 is no skill.

| Model | Training | Validation | Unseen 2018-24 (95% range) | 2025-26 (95% range) |
| --- | ---: | ---: | ---: | ---: |
| Ridge | 0.097 | 0.032 | 0.014 (-0.021 to 0.049) | 0.081 (0.021 to 0.136) |
| Logistic | 0.092 | 0.036 | 0.025 (-0.013 to 0.061) | 0.049 (-0.009 to 0.107) |
| Random forest | 0.203 | 0.044 | 0.026 (-0.005 to 0.057) | 0.071 (0.010 to 0.129) |
| XGBoost | 0.206 | 0.057 | 0.031 (0.003 to 0.062) | 0.063 (0.014 to 0.111) |
| LightGBM | 0.199 | 0.050 | 0.018 (-0.014 to 0.048) | 0.064 (0.023 to 0.109) |
| One per share | - | 0.055 | 0.015 (-0.024 to 0.055) | 0.042 (-0.013 to 0.095) |
| Ensemble | - | - | 0.027 (-0.006 to 0.059) | 0.067 (0.015 to 0.119) |
| 12-1 momentum | - | - | 0.028 (-0.018 to 0.074) | -0.027 (-0.084 to 0.031) |

- The tree models score about 0.2 on the data they were fitted to and about 0.02 to 0.03 on unseen
  years. That gap is overfitting.
- The ranges are not corrected for how many models and horizons were looked at, so one or two that
  exclude zero are expected by chance.
- At 5 days the ensemble is above zero on 2018 to 2024 (0.025, range 0.006 to 0.041, against 0.012 for
  momentum). Trading that often cost so much that the Sharpe was 0.06.
- Picking the shares that will beat the index: no skill (area under the curve within a day 0.51 on
  2018 to 2024 and 0.48 on 2025 to 2026, where 0.5 is a coin).
- Picking the shares that will fall more than 7% within 20 days: some skill (0.64 and 0.64). Dropping
  the riskiest fifth still lowered the Sharpe.
- On 2018 to 2024 LightGBM leaned most on MACD, 12-1 momentum, the 50-day average, market volatility
  and the repo rate.

## How it works

```mermaid
flowchart TD
    S[Public repositories at pinned commits] --> D[data.py: prices, members, actions, quality report]
    D --> F[features.py and labels.py]
    F --> M[models.py: walk-forward training]
    M --> P[portfolio.py and regimes.py: target weights]
    P --> X[src/portfolio.cpp: fills, charges, tax]
    X --> E[evaluate.py: figures and luck tests]
    E --> W[publish.py and build_research.py: web page]
    M --> L[paper.py: forward record]
    L --> X
    L --> W
```

### Data

2013 to 24 December 2026: 3,454 trading days, 87 shares, 274,898 rows. Members of the NIFTY 50 are the
ones that were in it on each day, from 2015, so companies that later left or were delisted are included.
Prices before 2015 are only used to warm up the indicators. The 19 sectors were assigned by hand.

The quality report records what could not be fixed:

- 821 share-days with no price.
- 4 bonus issues of debentures or preference shares whose value is not credited (Britannia 2019 and
  2021, NTPC 2015, ZEEL 2014), so returns are understated on those days.
- One overnight gap on which the two price sources disagree (UPL, 18 November 2024), one jump with no
  recorded action (Tata Motors DVR, 14 October 2021) and one bad opening price replaced by the close
  (Adani Enterprises, 3 June 2015).
- 7,520 rows filled from a second source, only where both agree on the price scale within 1%.

The total return index matches a second copy on all 2,721 days compared (within 0.5%). Membership was
checked against an independent list on 143 month ends: every name on that list was on ours, and ours had
a few more at some month ends, mostly Tata Motors DVR.

### Inputs and targets

38 indicators per share, each turned into a rank among that day's members, and 5 readings of the market.
All use only data up to the day's close. The target starts at the next day's open and ends at the close
5, 10 or 20 trading days after the signal. A share that is delisted in between is sold at its last close.

### Training

One fold per test year. Training rows are every fifth day, and their targets must have ended at least
five trading days before the test year. Settings are chosen on up to three earlier years with Optuna
(seed 42). Filling of missing values and scaling are fitted on training rows only. 117 trials a test
year, 1,053 in all, each logged in `research/reports/experiments.jsonl`.

The ensemble is the average percentile rank of ridge, logistic, forest, XGBoost and LightGBM, counting
only those whose validation score was positive.

### Portfolios

Every 20 days: the 10 best-scored members, at most 15% in one share and 30% in one sector, skipping a
share that moves almost with one already held (correlation above 0.85), weighted by inverse volatility.
The variants change one thing each. The regime rules halve the money invested in a bear market (below the
200-day average and down more than 2% over six months). The hidden Markov version, refitted each year on
earlier years, cuts it by up to half as the chance of a turbulent market rises.

### Simulator and charges

Orders fill at the next day's open, in whole shares, sales first. They pay half a spread, a square-root
price impact, and at most 5% of the 20-day average volume can fill. A day with no range that had moved
4.5% or more against the order is treated as locked. A share with no price for 10 days is sold at its last
one. Splits, bonuses, rights issues and demergers change the share count (the last two approximately).
Tax uses first in, first out lots, the short and long term rates of the year, set-off of losses, and
dividend tax. Idle cash earns nothing.

Charges are in `research/config/costs_india.csv`, each with a date and a source. Several are assumptions,
not checked facts: no brokerage, a 5 basis point half spread, the size of the price impact, the
depository charge and a 31.2% dividend tax rate.

### Selection boundary for future runs

The saved reports are the output of the original chronological walk-forward protocol, which
allowed a later year's validation to use earlier years, including earlier held-back years.
They have not been regenerated and are not evidence of a strictly frozen parameter search.

For new training, the parameter search, early stopping, probability calibration and ensemble
membership selection use only the inner folds available before 2025. Later annual final
fits may still learn from outcomes known by the start of their own year; those outcomes
cannot choose the settings. A missing design reference stops the search. New prediction
metadata records the selection cutoff, and the training code is included in the version
fingerprint so the historical and revised protocols cannot share a cache silently.
The existing paper record and its already saved annual settings remain unchanged;
this rule applies to newly searched settings. Reproducing the archived reports requires
the original code version. No new held-back performance figures have been measured.

### Paper trading

The [live paper run](DEPLOYMENT.md#ensemble-paper-run) uses the ensemble. Single-model experiments use separate records.

`python -m research.paper` logs the day's scores and weights with a hash of the line before, then replays
virtual accounts of Rs 10 lakh from that log. Since the reliability update, a decision recorded at or after the next observed 09:15 IST open
is logged but excluded from replay, rebalance scheduling and forward scoring. It
refuses to go on if an old line or the frozen choice has changed, and it reports market readings
outside the training range and missing inputs. There is no broker connection and no order leaves the
program. `.github/workflows/paper.yml` runs it on weekdays and keeps the record on a `paper` branch.
GitHub only runs that schedule once the workflow is on `main`.

The total return index source can lag the share prices by days. For those days the paper job estimates the
index from price index moves, without dividends, for the models' inputs only; each log line records the
last published day. Carried 8 trading days, the estimate has been at most 0.33% away from the published
index since 2013 (median 0.02%). Outcomes, account values and the results above use the published index.

### Waiting for data

`research/fundamentals.py` loads company figures or news by the date they were published and rejects
rows that lack one. No free source with those dates was found, so no model uses it.

## Run it from a clean clone

Linux, Python 3.13, a C++17 compiler, CMake 3.16 or later, git and about 3 GB of disk.

```sh
git clone https://github.com/aria-math-dev/nifty-backtester && cd nifty-backtester
cmake -S . -B build && cmake --build build && ctest --test-dir build
python3.13 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-research.txt
python -m research.get_data                 # fetches the pinned sources into data/cache/
python -m unittest discover -s research/tests -t .
python -m research.train                    # 2018 to 2024
python -m research.evaluate
python -m research.train --holdout --rerun  # the rerun is added to holdout_run.json
python -m research.evaluate --holdout
python -m research.publish
python scripts/build_research.py --out research.html
```

One page test is skipped if Chrome is not installed.

## Reproducibility of the original study

The published reports predate the reliability updates. The newer implementation has not been
rerun on the held-back period. For the original snapshot, see [the merged study](https://github.com/aria-math-dev/nifty-backtester/tree/b9bbc3ae8ee87b63137c6d99beeb8a437bec8b2e).

On 27 December 2026 the whole pipeline was run again in a fresh clone, with a new virtual environment and
the pinned sources (data version `43b499f1396e`). `design.json`, `holdout.json` and `page.json` came out
identical, and all 1,053 logged trials had the same settings and scores; only the seconds each took
differed. It took about 35 minutes on two processor cores.

That run was made before the per-share fix below. After the fix only the per-share column was recomputed,
with the same function, and the same step reproduced an untouched year exactly. A from-scratch run of the
fixed code has not been done.

## Changes made after the held-back run

- The one-model-per-share comparison was not being checked on earlier years for 2018 and 2019: in 2016
  no share had enough history, the score came out as not-a-number, and the first setting was taken by
  default. It now skips a year it cannot check. On 2018 to 2024 that variant went from a Sharpe of 0.18
  to 0.36, the deflated Sharpe stayed at 0.73 and the reality check against equal weight went from 0.94
  to 0.93. The choice, the frozen settings and every held-back figure are unchanged.
- The report files held `NaN` and `Infinity`, which are not valid JSON. They are now `null`. In the
  experiment log, 18 old rows have `NaN` written as `null`, and 18 rerun rows with a note follow them.
- The simulator now also reports holdings, and two display fixes were made to the cash row. No scoring
  changed.
- From 28 December 2026 the paper job estimates late total return index days, as described under Paper
  trading. The first signal, for 24 December, was made with 10 of its 43 inputs blank and stays as made.
  On data fetched on 28 December, filling them would have changed 2 of its 10 top-ranked shares (rank
  correlation 0.85). The reports and their code version are unchanged.

## Limits

- Prices come from public copies on GitHub, not from exchange files. One has no licence and others are
  for non-commercial use. The NIFTY 50 total return index is fetched when needed and never committed.
- The risk-free rate is the RBI repo rate, because no Treasury bill history could be fetched.
- No surcharge, no relief for gains built up before February 2018, and losses are carried forward without
  the eight-year limit.
- 2025 to 2026 holds only 23 non-overlapping 20-day periods.
- One market, one universe of 50 large companies, no shorting and no borrowing.
- Python lint checks catch selected errors. There is no full static type check. See [testing](TESTING.md).
- CI has passed on GitHub, but the weekday paper job is new and its record is short.

## How mature is it

This is the author's own assessment. It is not independent, and an independent one needs a reviewer who
did not write the code.

| Area | State |
| --- | --- |
| Data | Good enough for research. Not exchange-grade. |
| Validation | Sound for model settings. The portfolio was chosen on the years it is reported on. |
| Models | Run as designed and show little skill. |
| Simulation | Detailed, with some charges assumed. |
| Statistics | Corrects for the 22 portfolios tried, not for every model and horizon score. |
| Engineering | C++ and Python tests run in CI with coverage thresholds. |
| Forward record | Started on 24 December 2026. Too short to judge. |

Overall: a research tool that reports a negative result honestly. It is not ready to manage money. To get
closer it needs exchange data, a Treasury bill series, company figures with publication dates, a forward
record of a year or more, and review by someone else.

## Optional input comparison

Run `python -m research.compare_inputs private.csv --years 2022 2023 2024` after building
the pinned data. Supply authorised numeric observations using the column order
`symbol,period_end,published_at,field,value`. Include a timezone in publication timestamps.
For news use the field `sentiment` with a score between −1 and 1. Only the latest observation
eligible at 15:30 IST is used. Sentiment expires after 24 hours.

The command compares two fixed XGBoost specifications on matched design sessions with and
without extra inputs. It reports observed fractions and a paired 40-session block bootstrap
interval for the difference in mean daily rank correlation. This is exploratory ranking
evidence. It does not change the frozen paper strategy or establish net profitability.
