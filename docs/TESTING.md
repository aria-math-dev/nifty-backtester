# Verification guide

Use a clean Linux checkout with Python 3.13, CMake, a C++17 compiler and GNU time.
Run these commands from the repository root.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-research.txt
python -m pip install --no-deps --only-binary=:all: -r requirements-quality.txt
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
python scripts/check_research.py
python bench/portfolio.py
```

| Question | Evidence |
| --- | --- |
| Can a late signal buy at an earlier price? | `research/tests/test_paper.py` checks the exact cutoff in UTC, a holiday gap and a replay through the C++ executable. |
| What if a replay fails? | A forced exception leaves the old log and outputs unchanged. A retry adds one signal. |
| Do two stocks overspend one balance? | `tests/portfolio_tests.cpp` reconciles two purchases and sales to half a paisa tolerance. |
| Can the optimiser produce unusable weights? | `research/tests/test_portfolio.py` tests zero variance, negative initial contribution, caps and missing data. |
| Can a refresh rewrite history? | `research/tests/test_monitor.py` checks rollback, a changed last entry, a repeated import and a real HTTP request on loopback. |
| Does the dashboard render? | `research/tests/test_dashboard.py` loads the report in headless Chrome when installed. |

The compiler matrix uses GCC and Clang with and without memory checks. A separate job
runs clang-tidy, fuzzing and a 90% C++ line threshold across tests and a CLI report.
Python uses Ruff rules E9, F63, F7 and F82 and a 90% combined statement and branch
threshold for the research package excluding tests. These thresholds use different denominators.
The synthetic suite never needs a market download. The CLI benchmark reports timings rather than
failing on a noisy runner's speed. The C++ page test requires Node, Clang and wasm-ld.

Run `python -m unittest research.tests.test_paper` for a smaller integration check.
Build the simulator first or the simulator-backed cases will be skipped.
