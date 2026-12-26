# nifty-backtester

A small event-driven backtester in C++17 for long-or-cash strategies on daily bars, built to test
NIFTY 50 ideas without fooling yourself.

## Run it

```sh
cmake -S . -B build && cmake --build build
ctest --test-dir build --output-on-failure

./build/backtester data/sample.csv            # synthetic data, only to see it work

pip install yfinance
python3 scripts/fetch_nifty.py                # writes data/nifty50.csv
./build/backtester data/nifty50.csv --rf 0.065 --folds
```

## How it avoids cheating

- **No lookahead by construction.** A strategy receives one closed bar at a time and returns a
  decision, which is filled at the *next* bar's open. A test removes future bars and checks that
  past results do not change.
- **Trading is not free.** Separate buy charges, sell charges and slippage. The defaults
  (10, 10 and 5 bps) are placeholder assumptions: replace them with your broker's charges.
- **Walk-forward.** The SMA pair is re-chosen every 126 bars using only the previous 504 bars,
  then traded on bars it has not seen.
- **A benchmark on every run.** All strategies are compared with buy-and-hold over the same period.

## Layout

| File | Contents |
| --- | --- |
| `include/bt/strategy.hpp` | strategy interface, buy-and-hold, SMA cross, momentum |
| `src/engine.cpp` | fills, costs, equity curve, Sharpe and drawdown |
| `src/walk_forward.cpp` | rolling re-fit of the SMA parameters |
| `src/csv.cpp` | CSV loading and validation |
| `tests/tests.cpp` | hand-computed and lookahead tests |

## Limitations

- The NIFTY 50 index itself cannot be bought. Real trading would use an ETF or futures, with
  tracking error, rolls and margin that are not modelled.
- The index is a price index, so dividends are left out. Idle cash earns the `--rf` rate (0 by default).
- Daily bars say nothing about latency or intraday execution. This is a research tool, not HFT.
- All-in or all-out positions, fractional units, no shorting, no taxes on gains.
- Trying many strategies and keeping the best one is still overfitting, walk-forward or not.
