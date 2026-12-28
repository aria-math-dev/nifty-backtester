# Portfolio CLI measurements

The main bottleneck addressed here was the peak memory of the price reader. The old reader
kept a table of strings for every field while allocating the final quote grid. The new reader
parses each number once and stores a compact quote plus stable references to dates and symbols.

| Securities | Before, peak KiB | After, peak KiB | Before, median ms | After, median ms |
| ---: | ---: | ---: | ---: | ---: |
| 50 | 11,340 | 5,716 | 23.1 | 20.4 |
| 100 | 18,884 | 7,512 | 43.2 | 38.3 |
| 500 | 79,544 | 22,104 | 204.6 | 182.6 |

At 500 securities the measured peak fell 72.2%. Output digests for equity, trades, summary and
holdings matched across the two builds at each size. Small timing differences are sensitive to
runner load. The two runs used separate GitHub-hosted Linux runners.

- [Before, c105a53](https://github.com/aria-math-dev/nifty-backtester/actions/runs/52237776135/job/161539992586)
- [After, 31671d3](https://github.com/aria-math-dev/nifty-backtester/actions/runs/52237924124/job/161540457749)

## Reproduce

Build the Release configuration on Linux with GNU time available at `/usr/bin/time`.
Run `python bench/portfolio.py`. Each JSON line reports three runs on the same 252 synthetic
sessions. The timer includes starting the process, parsing quotes, simulation and output files.
Input generation, Python, fetching market data and fitting models are outside the measurement.
The script checks the number of days, overdrafts and exact repeatability. It fails on any mismatch.

Use the same machine to compare local builds. Pass `--binary path/to/portfolio` for each.
The benchmark does not measure order latency or demonstrate exchange execution speed.
