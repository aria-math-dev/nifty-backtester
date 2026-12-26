# nifty-backtester

A small event-driven backtester in C++17 for long-or-cash strategies on daily bars, built to test
NIFTY 50 ideas without fooling yourself.

The code and this README were written by Claude, an AI, at my direction.

## Results on NIFTY 50

Daily bars from Yahoo Finance (`^NSEI`), 12 Oct 2009 to 24 Dec 2026 (4224 bars, 17.2 years).
Risk-free 6.5%, costs 10 bps buy, 10 bps sell, 5 bps slippage, and a flat 1.3% dividend yield,
which is an assumption. The [backtest workflow](../../actions/workflows/backtest.yml) stops the data
at 24 Dec 2026 and publishes the chart and [full report](../../blob/results/results.txt), with a
fingerprint of the data file, to the `results` branch.

| Strategy | CAGR | Volatility | Sharpe | Max fall | Trades | Sharpe gap |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| Buy and hold | 11.4% | 16.3% | 0.36 | 38.3% | 1 | |
| SMA 50/200 | 6.9% | 12.3% | 0.09 | 38.5% | 25 | -0.57 to +0.03 |
| Momentum 126 | 6.2% | 11.4% | 0.03 | 36.0% | 159 | -0.71 to +0.02 |
| Walk-forward SMA | 6.9% | 10.9% | 0.09 | 17.0% | 85 | -0.65 to +0.14 |
| Fixed mix 64% | 9.9% | 10.5% | 0.35 | 26.1% | 8 | -0.02 to +0.01 |

![Value of 1 lakh and drawdown over time](https://raw.githubusercontent.com/aria-math-dev/nifty-backtester/results/performance.png)

- **No timing rule beat buy-and-hold** on return or Sharpe.
- **Walk-forward's timing added little.** The fixed mix is in the market just as much with no timing
  at all, and it had a higher CAGR and Sharpe with slightly less volatility. Walk-forward's one
  edge is a shallower worst fall (17.0% against 26.1%).
- **The gaps could still be luck.** "Sharpe gap" is the 95% interval for a strategy's Sharpe minus
  buy-and-hold's, and every one includes zero.
- **Fitting flatters.** The chosen SMA pairs averaged a Sharpe of 0.88 on the data they were fitted
  to and 0.09 on unseen data.

### With part of 2008

The data starts on 17 Sep 2007, so a 200-day rule can first be scored on 8 Jul 2008. That takes in
part of the 2008 crash, not its start. Walk-forward needs two years to fit and is left out.

| Strategy | CAGR | Sharpe | Max fall |
| --- | ---: | ---: | ---: |
| Buy and hold | 11.9% | 0.35 | 45.2% |
| SMA 50/200 | 7.6% | 0.14 | 38.5% |
| Momentum 126 | 8.0% | 0.17 | 36.0% |

Both rules fell less and still earned less, with a lower Sharpe.

## Live dashboard

[The dashboard](https://aria-math-dev.github.io/nifty-backtester/) rebuilds after each weekday
close. It shows what each rule does next session, charts you can zoom, and four cost settings.
Every signal is also added to [`forward.csv`](../../blob/results/forward.csv), which is only ever
appended to, so the rules can be judged on days nobody had seen when the record was written.

To watch during market hours on your own computer (Yahoo prices, possibly delayed, no orders):

```sh
python3 scripts/live.py            # needs yfinance and a built backtester
```

## Run it

```sh
cmake -S . -B build && cmake --build build
ctest --test-dir build --output-on-failure

./build/backtester data/sample.csv            # synthetic data, only to see it work

python3 -m venv .venv && . .venv/bin/activate
pip install yfinance matplotlib
python3 scripts/fetch_nifty.py --end 2026-12-24   # writes data/nifty50.csv
./build/backtester data/nifty50.csv --rf 0.065 --div-yield 0.013 --folds --csv equity.csv
./build/backtester data/nifty50.csv --rf 0.065 --div-yield 0.013 --from 200   # earlier start
python3 scripts/plot.py equity.csv chart.png
```

## How it avoids cheating

- **No lookahead by construction.** A strategy receives one closed bar at a time and returns a
  decision, which is filled at the *next* bar's open. A test removes future bars and checks that
  past results do not change.
- **Trading is not free.** Separate buy charges, sell charges and slippage. The defaults
  (10, 10 and 5 bps) are placeholder assumptions: replace them with your broker's charges.
- **Walk-forward.** The SMA pair is re-chosen every 126 bars using only the previous 504 bars,
  then traded on bars it has not seen.
- **Two benchmarks.** Buy-and-hold, and a fixed mix holding the same average share of the index as
  walk-forward. That share is only known after the run, so the mix is a yardstick, not a strategy.
- **Error bars.** A circular block bootstrap resamples each strategy and buy-and-hold on the same
  days, in 20-day blocks, to give an interval for the difference in Sharpe.
- **Calendar time.** CAGR and annualisation count years from the dates, and idle cash earns interest
  for every calendar day.

## Layout

| File | Contents |
| --- | --- |
| `include/bt/strategy.hpp` | strategy interface, buy-and-hold, SMA cross, momentum |
| `src/engine.cpp` | fills, costs, fixed mix, equity curve, metrics |
| `src/walk_forward.cpp` | rolling re-fit of the SMA parameters |
| `src/stats.cpp` | Sharpe ratio and block bootstrap |
| `src/csv.cpp` | CSV loading and validation |
| `scripts/plot.py` | value and drawdown chart |
| `scripts/build_site.py`, `site/template.html` | the dashboard |
| `scripts/live.py` | local view during market hours |
| `tests/tests.cpp` | hand-computed and lookahead tests |

## Limitations

- The 2008 crash is only partly covered.
- GitHub can run the daily update late or skip it, and switches schedules off after 60 days
  without repository activity. `forward.csv` shows when each signal was really written down.
- The NIFTY 50 index itself cannot be bought. Real trading would use an ETF or futures, with
  tracking error, rolls and margin that are not modelled.
- The index is a price index with no dividends. `--div-yield` adds a flat yield instead, which is
  an assumption and not real payouts. Idle cash earns the `--rf` rate. Both are 0 by default.
- Daily bars say nothing about latency or intraday execution. This is a research tool, not HFT.
- No shorting, fractional units, no taxes on gains.
- The intervals do not correct for having tried several rules. Trying many and keeping the best one
  is still overfitting, walk-forward or not.
