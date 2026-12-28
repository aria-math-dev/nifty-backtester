"""Leakage and survivorship tests on the training table and its splits."""
import unittest

import numpy as np
import pandas as pd

from research import dataset, features, labels, splits
from research.tests.synthetic import market


def table(days=1100, symbols=("A", "B", "C", "D", "E"), horizon=20):
    panel, bench = market(days=days, symbols=symbols)
    return dataset.assemble(features.compute(panel, bench), labels.compute(panel, bench), first="2015-01-01")


class Splits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = table()
        cls.days = pd.DatetimeIndex(sorted(cls.rows["date"].unique()))

    def check(self, train, test, horizon=20, embargo=5):
        first_test = self.rows.loc[test, "date"].min()
        allowed = self.days[self.days < first_test][-embargo - 1]
        # Nothing a training label saw can reach the test period, plus the embargo.
        self.assertLessEqual(self.rows.loc[train, f"end_{horizon}"].max(), allowed)
        self.assertEqual(len(np.intersect1d(train, test)), 0)

    def test_outer_and_inner_folds_are_purged_and_embargoed(self):
        folds = splits.walk_forward(self.rows, years=[2018], horizon=20)
        self.assertEqual(len(folds), 1)
        fold = folds[0]
        self.check(fold.train, fold.test)
        self.assertEqual(len(fold.inner), 2)
        for train, valid in fold.inner:
            self.check(train, valid)
            self.assertLess(self.rows.loc[valid, "date"].max(), self.rows.loc[fold.test, "date"].min())

    def test_training_uses_every_nth_day_but_testing_every_day(self):
        fold = splits.walk_forward(self.rows, years=[2018], horizon=20, step=5)[0]
        train_days = self.rows.loc[fold.train, "date"].unique()
        gaps = np.diff(np.sort(self.days.searchsorted(train_days)))
        self.assertTrue((gaps == 5).all())
        self.assertEqual(self.rows.loc[fold.test, "date"].nunique(), (self.days.year == 2018).sum())


class Dataset(unittest.TestCase):
    def test_ranks_use_only_that_days_members(self):
        panel, bench = market(days=300, symbols=("A", "B", "C"))
        panel.loc[panel["symbol"] == "C", "member"] = False
        rows = dataset.assemble(features.compute(panel, bench), labels.compute(panel, bench), first="2015-01-01")
        self.assertEqual(set(rows["symbol"]), {"A", "B"})
        day = rows[rows["date"] == rows["date"].max()]
        self.assertEqual(sorted(day["mom_5"]), [-0.25, 0.25])

    def test_a_delisted_member_stays_in_the_training_data(self):
        panel, bench = market(days=300, symbols=("A", "B", "GONE"))
        panel = panel[(panel["symbol"] != "GONE") | (panel["date"] <= bench["date"].iloc[250])]
        rows = dataset.assemble(features.compute(panel, bench), labels.compute(panel, bench), first="2015-01-01")
        gone = rows[(rows["symbol"] == "GONE") & (rows["date"] == bench["date"].iloc[240])]
        self.assertEqual(len(gone), 1)
        self.assertFalse(gone["fwd_20"].isna().any())

    def test_targets(self):
        rows = table(days=300)
        day = rows[rows["date"] == rows["date"].iloc[0]]
        self.assertAlmostEqual(float(day["excess_20"].median()), 0.0)
        np.testing.assert_array_equal(day["beat_20"], (day["fwd_20"] > day["bench_20"]).astype(float))


if __name__ == "__main__":
    unittest.main()
