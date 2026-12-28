"""Chronological, purged and embargoed walk-forward folds.

A training row may be used only if its label had finished `embargo` trading days before the
first day being tested.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Fold:
    name: str
    train: np.ndarray                                   # row numbers
    test: np.ndarray
    inner: list = field(default_factory=list)           # [(train rows, validation rows)]


def walk_forward(rows, years, horizon, embargo=5, step=5, inner_years=3):
    """One fold per test year; inside each, up to `inner_years` earlier years to choose settings on."""
    days = pd.DatetimeIndex(sorted(rows["date"].unique()))
    dates = rows["date"]
    ends = rows[f"end_{horizon}"]
    sampled = dates.isin(days[::step]).to_numpy()

    def cutoff(start):
        return days[days < start][-embargo - 1]

    def before(start):
        return np.flatnonzero(sampled & (ends <= cutoff(start)).to_numpy())

    folds = []
    for year in years:
        test = np.flatnonzero((dates.dt.year == year).to_numpy())
        if not len(test):
            continue
        start = dates.iloc[test].min()
        train = before(start)
        seen = sorted(dates.iloc[train].dt.year.unique())
        inner = []
        for v in seen[1:][-inner_years:]:
            valid = np.flatnonzero(((dates.dt.year == v) & (ends <= cutoff(start))).to_numpy())
            inner.append((before(dates.iloc[valid].min()), valid))
        folds.append(Fold(str(year), train, test, inner))
    return folds
