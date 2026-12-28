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

## XGBoost paper run

After installing the [research stack](TESTING.md), use a separate working copy for current data.

```sh
python -m research.get_data --latest
python -m research.paper --model xgboost
python scripts/build_research.py --out out/research.html
python -m research.monitor --folder research/paper-xgboost --serve
```

The default is XGBoost. Only this model is tuned for the new paper account. Its annual parameters
are reused, while the trained estimator is reconstructed from the purged training fold. The 20-session
horizon, weighting rules, turnover limits and momentum comparison are unchanged. A failed fit
stops the run. The CLI also accepts `--model ensemble`, `ridge`, `logistic`, `forest` or `lightgbm`.
Use a separate directory for each record. The original ensemble log remains at `research/paper`.
An explicit `--folder` that contains a different predictor's log is rejected.

The weekday job on main stores the new series under `paper-xgboost/` on the paper branch.
Until the first XGBoost record is published, the dashboard can still show the earlier ensemble,
identified by the predictor label. Historical design and held-back reports never change model.
No result from the old account is evidence of future XGBoost performance.

## Local monitor

The monitor uses Python's standard library, SQLite and the system timezone database.
The copy in `research/paper` is a historical fixture. Use a separate checkout of the published
record to inspect later signals from the paper branch.

```sh
git worktree add --detach ../nifty-record origin/paper
python -m research.monitor --folder ../nifty-record/paper-xgboost --serve
```

Open these local endpoints on the same machine.

| Method and route | Response |
| --- | --- |
| GET /health | Source dates, age in calendar days, signal count and issues. HTTP 503 for future dates or prices over seven days old. |
| GET /v1/status | Full paper account status, selected book, scores, simulated orders and drift. |
| GET /v1/history | Original daily equity observations ordered by date and account. |

Before the first XGBoost record exists, use `../nifty-record/paper` for the earlier ensemble.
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
