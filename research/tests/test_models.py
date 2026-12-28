import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from research import dataset, features, labels, models, splits, train
from research.tests.synthetic import market


def learnable(days=1100):
    """A made-up market where next month's return really does depend on one indicator."""
    panel, bench = market(days=days, symbols=tuple("ABCDEFGH"))
    rows = dataset.assemble(features.compute(panel, bench), labels.compute(panel, bench), first="2015-01-01")
    signal = np.random.default_rng(0).uniform(-0.5, 0.5, len(rows))
    rows["mom_5"] = signal
    rows["excess_20"] = 0.05 * signal + np.random.default_rng(1).normal(0, 0.005, len(rows))
    rows["fwd_20"] = np.where(rows["fwd_20"].notna(), rows["excess_20"], np.nan)
    rows["beat_20"] = np.where(rows["fwd_20"].notna(), (rows["excess_20"] > 0).astype(float), np.nan)
    return rows


class Training(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = learnable()
        cls.fold = splits.walk_forward(cls.rows, years=[2018], horizon=20)[0]

    def run_one(self, name, rows=None, trials=2):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "experiments.jsonl")
            result = models.fit_fold(self.rows if rows is None else rows, self.fold, name, 20, trials, log)
            records = [json.loads(line) for line in log.read_text().splitlines()]
        return result, records

    def test_every_family_finds_a_real_signal_out_of_sample(self):
        for name in models.RANKERS:
            result, records = self.run_one(name)
            scores = result["test_scores"]
            truth = self.rows.loc[self.fold.test, "mom_5"]
            self.assertGreater(np.corrcoef(scores, truth)[0, 1], 0.5, name)
            self.assertEqual(sum(r["status"] == "ok" for r in records), len(records), name)

    def test_the_model_never_sees_test_outcomes(self):
        changed = self.rows.copy()
        for column in ("excess_20", "fwd_20", "beat_20"):
            changed.loc[self.fold.test, column] = -changed.loc[self.fold.test, column]
        first, _ = self.run_one("lightgbm")
        second, _ = self.run_one("lightgbm", rows=changed)
        np.testing.assert_allclose(first["test_scores"], second["test_scores"])

    def test_downside_model_predicts_a_probability_of_falling_hard(self):
        rows = self.rows.copy()
        rows["down"] = np.where(rows["fwd_20"].notna(), (rows["mom_5"] < -0.2).astype(float), np.nan)
        result, records = self.run_one("downside", rows=rows)
        self.assertTrue(((result["probabilities"] >= 0) & (result["probabilities"] <= 1)).all())
        self.assertGreater(min(result["inner_ic"]), 0.9)  # ROC area of the chosen setting

    def test_a_failed_trial_is_recorded_not_hidden(self):
        broken = self.rows.copy()
        broken["excess_20"] = np.nan
        result, records = self.run_one("ridge", rows=broken, trials=1)
        self.assertIsNone(result)
        self.assertTrue(records and all(r["status"] == "failed" and r["error"] for r in records))


class PerShare(unittest.TestCase):
    def test_setting_is_chosen_on_the_years_that_have_enough_history(self):
        # For the 2018 fold, the 2016 check has only 2015 to learn from: under 60 rows a share.
        rows = learnable()
        fold = splits.walk_forward(rows, years=[2018], horizon=20)[0]

        def refuse(name):
            raise AssertionError(f"the log holds {name}, which is not valid JSON")

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp, "experiments.jsonl")
            scores, inner = train.per_stock(rows, fold, 20, log, "v")
            records = [json.loads(line, parse_constant=refuse) for line in log.read_text().splitlines()]
        self.assertTrue(np.isfinite(inner))
        self.assertTrue(np.isfinite(scores).all())
        self.assertEqual(max(r["mean_ic"] for r in records), round(inner, 5))
        self.assertIn(None, records[0]["inner_ic"])  # the year that could not be checked says so


if __name__ == "__main__":
    unittest.main()
