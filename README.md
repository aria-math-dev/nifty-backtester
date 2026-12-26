# nifty-backtester

A small event-driven backtester in C++17 for long-or-cash strategies on daily bars, built to test
NIFTY 50 ideas without fooling yourself.

The code and this README were written by Claude, an AI, at my direction.

## Results on NIFTY 50

Daily bars from Yahoo Finance (`^NSEI`), 12 Oct 2009 to 24 Dec 2026 (4224 bars, 17.2 years),
risk-free 6.5%, costs 10 bps buy, 10 bps sell, 5 bps slippage. Table as of 26 Dec 2026. The
[backtest workflow](../../actions/workflows/backtest.yml) re-runs on code changes and publishes the
chart and [full report](../../blob/results/results.txt) to the `results` branch.

| Strategy | CAGR | Volatility | Sharpe | Max fall | Trades | Sharpe gap |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| Buy and hold | 9.9% | 16.3% | 0.28 | 38.4% | 1 | |
| SMA 50/200 | 5.9% | 12.3% | 0.02 | 39.4% | 25 | -0.56 to +0.04 |
| Momentum 126 | 5.2% | 11.4% | -0.05 | 36.9% | 159 | -0.70 to +0.03 |
| Walk-forward SMA | 5.8% | 10.9% | -0.01 | 17.9% | 87 | -0.66 to +0.11 |
| Fixed mix 64% | 9.0% | 10.4% | 0.27 | 25.4% | 8 | -0.02 to +0.01 |

![Value of 1 lakh and drawdown over time](https://raw.githubusercontent.com/aria-math-dev/nifty-backtester/results/performance.png)

- **No timing rule beat buy-and-hold** on return or Sharpe.
- **Walk-forward's timing added little.** The fixed mix is in the market just as much with no timing
  at all, and it had a higher CAGR and Sharpe with slightly less volatility. Walk-forward's one
  edge is a shallower worst fall (17.9% against 25.4%).
- **The gaps could still be luck.** "Sharpe gap" is the 95% interval for a strategy's Sharpe minus
  buy-and-hold's, and every one includes zero.
- **Fitting flatters.** The chosen SMA pairs averaged a Sharpe of 0.81 on the data they were fitted
  to and -0.01 on unseen data.

## Run it

```sh
cmake -S . -B build && cmake --build build
ctest --test-dir build --output-on-failure

./build/backtester data/sample.csv            # synthetic data, only to see it work

python3 -m venv .venv && . .venv/bin/activate
pip install yfinance matplotlib
python3 scripts/fetch_nifty.py                # writes data/nifty50.csv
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
| `tests/tests.cpp` | hand-computed and lookahead tests |

## Limitations

- The NIFTY 50 index itself cannot be bought. Real trading would use an ETF or futures, with
  tracking error, rolls and margin that are not modelled.
- The index is a price index with no dividends. `--div-yield` adds a flat yield instead, which is
  an assumption and not real payouts. Idle cash earns the `--rf` rate. Both are 0 by default.
- Daily bars say nothing about latency or intraday execution. This is a research tool, not HFT.
- No shorting, fractional units, no taxes on gains.
- The intervals do not correct for having tried several rules. Trying many and keeping the best one
  is still overfitting, walk-forward or not.
