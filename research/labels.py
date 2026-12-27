"""What happened next: the targets a model is trained to predict.

A signal formed at the close of day t is filled at the next open, so returns are measured from
there to the close h trading days after t. `end_h` is the last day a label looks at; training
data is cut on it, not on t.
"""
import numpy as np
import pandas as pd

HORIZONS = (5, 10, 20)


def one_share(g, stopped, horizons):
    n = len(g)
    close, opening = g["adj_close"].to_numpy(), g["adj_open"].to_numpy()
    dates = g["date"].to_numpy()
    entry = np.r_[opening[1:], np.nan]
    out = {}
    for h in horizons:
        exit_at = np.arange(n) + h
        # A share that left the market is sold at its last close. Beyond the end of the data
        # nothing is known yet.
        known = (exit_at < n) | stopped
        exit_at = np.minimum(exit_at, n - 1)
        out[f"fwd_{h}"] = np.where(known, close[exit_at] / entry - 1, np.nan)
        out[f"end_{h}"] = np.where(known, dates[exit_at], np.datetime64("NaT", "ns"))
    h = max(horizons)
    # Lowest close over the holding period, against the entry price.
    ahead = pd.Series(close[::-1]).rolling(h, min_periods=1).min().to_numpy()[::-1]
    lowest = np.r_[ahead[1:], np.nan]
    out["low"] = np.where((np.arange(n) + h < n) | stopped, lowest / entry - 1, np.nan)
    return pd.DataFrame(out, index=g.index)


def compute(panel, bench, horizons=HORIZONS):
    panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)
    last_day = panel["date"].max()
    parts = []
    for _, g in panel.groupby("symbol", sort=False):
        stopped = g["date"].iloc[-1] < last_day - pd.Timedelta(days=10)
        parts.append(one_share(g, stopped, horizons))
    out = pd.concat([panel[["date", "symbol", "member"]], pd.concat(parts)], axis=1)

    # The index over the same span: from the next day's open to the close h days on.
    b = bench.set_index("date")
    overnight = b["index_open"].shift(-1) / b["index_close"]
    for h in horizons:
        start = out["date"]
        end = out[f"end_{h}"]
        ratio = b["tri"].reindex(end).to_numpy() / b["tri"].reindex(start).to_numpy()
        gap = overnight.reindex(start).to_numpy()
        out[f"bench_{h}"] = ratio / np.where(np.isfinite(gap), gap, 1.0) - 1
    return out
