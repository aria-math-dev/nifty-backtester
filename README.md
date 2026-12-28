# nifty-backtester

Two related experiments ask whether timing the NIFTY 50 or ranking its members beats holding the index.
Neither demonstrated a reliable advantage in the published tests.

**Maintainer** [@aria-math-dev](https://github.com/aria-math-dev)

AI tools generated the original code and README under the maintainer's direction and assisted
with subsequent development, testing and documentation.

[Research results](docs/RESEARCH.md) · [Architecture](docs/ARCHITECTURE.md) ·
[Benchmarks](docs/BENCHMARKS.md) · [Run locally](docs/DEPLOYMENT.md) · [Testing](docs/TESTING.md)

## Forward predictions

The default paper predictor is **XGBoost**. It ranks current members using a 20-session horizon.
The momentum comparison is unchanged. New decisions go to `research/paper-xgboost/`.
The historical ensemble study and earlier paper record keep their original labels.
See the [run instructions](docs/DEPLOYMENT.md#xgboost-paper-run).

## Index timing results

12 Oct 2009 to 24 Dec 2026, Yahoo daily data, costs 10 bps each way plus 5 bps
slippage, cash at 6.5%, dividends assumed at 1.3%.

| Strategy | CAGR | Volatility | Sharpe | Max fall | Trades | Sharpe gap |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| Buy and hold | 11.4% | 16.3% | 0.36 | 38.3% | 1 | |
| SMA 50/200 | 6.9% | 12.3% | 0.09 | 38.5% | 25 | -0.57 to +0.03 |
| Momentum 126 | 6.2% | 11.4% | 0.03 | 36.0% | 159 | -0.71 to +0.02 |
| Walk-forward SMA | 6.9% | 10.9% | 0.09 | 17.0% | 85 | -0.65 to +0.14 |
| Fixed mix 64% | 9.9% | 10.5% | 0.35 | 26.1% | 8 | -0.02 to +0.01 |

![Value of 1 lakh and drawdown over time](https://raw.githubusercontent.com/aria-math-dev/nifty-backtester/results/performance.png)

- Walk-forward fell less at its worst, but a fixed 64% in NIFTY did better with no timing at all.
- "Sharpe gap" is a 95% range against buy and hold. All include zero, so it could be luck.
- The SMA pairs picked had a Sharpe of 0.88 on the data used to pick them and 0.09 after it.
- 50/200 is a textbook pair, not a tuned one. With ETF charges and tax its Sharpe is 0.10; the best of 15
  pairs, picked with hindsight, is 10/150 at 0.25. Luck alone would give about 0.12, and the chance that
  10/150 really beats that is 70%, short of the usual 95%.
- From July 2008 (part of the crash): buy and hold 11.9%, SMA 50/200 7.6%, momentum 8.0%.

Full report: [results.txt](../../blob/results/results.txt). Live page: https://aria-math-dev.github.io/nifty-backtester/
Signals are logged every weekday in [forward.csv](../../blob/results/forward.csv).

## Research platform

A second part of the repository trains ranking models on the NIFTY 50 members, builds portfolios from
their scores and simulates them with Indian charges and tax. It did not beat the index either.
[docs/RESEARCH.md](docs/RESEARCH.md) has the results, how to run it and what it cannot claim.

## Run

```sh
cmake -S . -B build && cmake --build build
ctest --test-dir build                      # all the tests; the page test needs node, clang and lld
./build/backtester data/sample.csv          # made-up data, just to try it

python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 scripts/fetch_nifty.py --end 2026-12-24
./build/backtester data/nifty50.csv --rf 0.065 --div-yield 0.013 --folds --csv equity.csv --falls falls.csv --summary summary.csv
python3 scripts/plot.py equity.csv falls.csv summary.csv chart.png
```

Other options:

```sh
--from 200     # start scoring earlier (no walk-forward)
--grid         # every SMA pair, and whether the best one beats luck
--sizing       # hold less when the index is jumpy (10% volatility target)
--years        # return of each rule by calendar year
--tax          # Indian capital gains tax
python3 scripts/markets.py --end 2026-12-24   # same rules on other markets
python3 scripts/live.py                       # watch during market hours
```

With dividends included: download the NIFTY 50 price and total returns files by hand from
[niftyindices.com](https://niftyindices.com/reports/historical-data) into `data/nse/`. Do not commit them.

```sh
python3 scripts/merge_tri.py data/nse/*.csv --out data/nse_merged.csv
./build/backtester data/nse_merged.csv --rf 0.065 --folds --sizing --years
```

## How it works

- A rule sees one day's close and trades at the next day's open, so it cannot see the future.
- Walk-forward picks the SMA pair from the last 504 days, again every 126 days.
- One trading loop serves every rule: a rule only says what share of the money to hold.
- A tax bill is paid from cash, then by selling the oldest units.
- `scripts/crosscheck.py` redoes all five rules in Python and must match the C++ on every day.
- The figures are written once, in `include/bt/figures.hpp`. The dashboard runs that same file,
  compiled to WebAssembly, so building the page needs clang and wasm-ld (`apt install clang lld`).
- Every formula and assumption is in [docs/METHOD.md](docs/METHOD.md).
- The daily job stops on a stale, short or implausible download and opens an issue. It also stops if
  past prices differ from the live page's; if the new ones are right, run the workflow by hand with
  "accept new history" ticked. Jobs that install packages cannot write to the repository. Versions are locked in `requirements.txt`
  (rebuild it with `uv pip compile --universal --python-version 3.12 --generate-hashes`).
- CI builds with gcc and clang, with and without memory checks, runs clang-tidy, throws random files at
  the price reader, and fails if the tests and one full report run less than 90% of the lines.
- One test fails if any headline figure for the sample data changes, so none can change unnoticed.

## Changing it

The trading loop is `src/engine.cpp`, the rules `src/strategy.cpp` and `src/walk_forward.cpp`, the luck
tests `src/stats.cpp` (the bootstrap is in `include/bt/figures.hpp`), the report `src/report.cpp`, and the page `site/template.html`.

To add a rule:

1. Derive from `bt::Strategy`: `on_bar` sees one closed day and returns the share to hold, 0 to 1.
2. Add it to `run_rules` in `src/app.cpp` with a key and a name. The report and the page pick it up.
3. Add it to `every_rule_ignores_the_future` in `tests/tests.cpp`, so that looking ahead fails a test.
4. Give it a line colour, `--s5`, in `site/template.html`. Until then it draws in grey.
5. Run `python3 tests/test_golden.py ./build/backtester --update`. The difference in
   `tests/expected_summary.csv` should be your new rule and nothing else.

## Speed

`./build/bench data/sample.csv` on a 2.1 GHz Xeon (1,500 made-up bars, one thread):

| Work | First version | Now |
| --- | ---: | ---: |
| One rule, per bar | 386 ns | 10 ns |
| Every rule, walk-forward included | 28 ms | 3 ms |
| A full report, bootstrap included | 97 ms | 9 ms |

Date parsing dominated the trading loop, so each bar's date is now turned into a day number once. Then a
power call for one day's interest dominated it, so each gap length is now worked out once. The bootstrap
adds up whole blocks from running totals instead of going through every day again. Tests hold both
shortcuts to the long way round.

## What it does not do

- One asset at a time, daily bars. No shorting or borrowing.
- The index cannot be bought; a real fund has tracking error.
- Tax uses today's rates for every year and ignores the eight-year limit on losses. Flat fees
  such as depository charges are left out.
- Free data with no licence, and only part of 2008.
- GitHub may run the daily update late or skip it, and it turns the schedule off after 60 days with no
  activity in the repository. The page says so when its newest price is over a week old.
