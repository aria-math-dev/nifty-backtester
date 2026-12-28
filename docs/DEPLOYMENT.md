# Run locally

These commands assume Linux. No API key, exchange account or live order connection is needed.

## Containers

```sh
docker build --target core -t nifty-core .
docker run --rm --network none nifty-core
docker build --target research -t nifty-research .
docker run --rm --network none nifty-research
```

The core build runs the two C++ test executables. Starting that image tests the offline
monitor. The research image adds the pinned analysis stack and runs the Python quality checks.
Both need network access during build. The base image and OS packages may change over time.
There is no browser in the images. Use the Linux CI research job for the headless page test.

## Ensemble paper run

The weekday job continues the ensemble record in `paper/` on the paper branch. It works
on a copy and checks the existing log prefix before appending. The dashboard and monitor
default to the ensemble. Single-model comparisons must use a separate record.

For a local rehearsal after [setup](TESTING.md), work on a copy in a new directory.

```sh
python -m research.get_data --latest
mkdir -p out
cp -r research/paper out/ensemble-copy
python -m research.paper --model ensemble --folder out/ensemble-copy
python scripts/build_research.py --paper out/ensemble-copy --out out/research.html
```

The same job also keeps an XGBoost record in `paper-xgboost/` on the paper branch. The ensemble
record is the official forward test and the XGBoost one is a comparison. That was declared on
28 December 2026, before either record had an outcome. A failed XGBoost run does not stop the
ensemble record.

## Local monitor

The monitor uses Python's standard library, SQLite and the system timezone database.
The copy in `research/paper` is a historical fixture. Use a separate checkout of the published
record to inspect later signals from the paper branch.

```sh
git worktree add --detach ../nifty-record origin/paper
python -m research.monitor --folder ../nifty-record/paper --serve
```

Open these local endpoints on the same machine.

| Method and route | Response |
| --- | --- |
| GET /health | Source dates, age in calendar days, signal count and issues. HTTP 503 for future dates or prices over seven days old. |
| GET /v1/status | Full paper account status, selected book, scores, simulated orders and drift. |
| GET /v1/history | Original daily equity observations ordered by date and account. |

The service listens on 127.0.0.1 port 8765 by default. Use `--port` to change the port.
It serves the snapshot indexed at startup. Stop it before refreshing the worktree.
Refresh the record from the original checkout with
`git -C ../nifty-record fetch origin paper && git -C ../nifty-record switch --detach FETCH_HEAD`.
Restart the monitor. Omit `--serve` for a single JSON health check with a nonzero exit on stale data.

## Failure recovery

1. Compare the latest log date with share prices, the price index and the total return index.
2. A mismatch in recorded rows stops import. Keep the old database and compare the source
   with the paper branch. For a genuinely separate study pass a new path with `--db`.
3. If a fit or simulation fails, correct the source problem and repeat the paper command
   with the same folder. Use one writer. Never backdate the decision.
4. Review `revisions.csv` for differences above 0.5% between original and replayed values.
   Files are staged before publication. Individual renames do not provide a global filesystem
   transaction during power loss. The SQLite import is transactional.

## Scope

No production deployment or broker account is required. Publication jobs remain separate.
The research pipeline still needs permissioned, publication-dated news and fundamentals,
an authoritative sector history and a historical Treasury bill feed. The local monitor
does not fetch prices or manufacture missing observations.
