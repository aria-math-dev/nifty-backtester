import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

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


class SelectionBoundary(unittest.TestCase):
    def setUp(self):
        # Dates and outcomes are synthetic; no saved results or market data are used.
        days = pd.bdate_range("2018-01-01", "2027-01-15")
        self.rows = pd.DataFrame({"date": days, "symbol": "A", "end_20": days + pd.offsets.BDay(20)})

    def test_held_back_years_share_only_design_validation_folds(self):
        boundary = pd.Timestamp(train.HOLDOUT_START, 1, 1)
        first = train.selection_fold(self.rows, 2025, 20)
        for year in (2026, 2027):
            later = train.selection_fold(self.rows, year, 20)
            self.assertGreater(len(later.train), len(first.train))
            self.assertTrue((self.rows.iloc[later.train].end_20.dt.year < year).all())
            self.assertEqual(len(later.inner), len(first.inner))
            self.assertTrue(later.inner)
            for (a, b), (c, d) in zip(first.inner, later.inner):
                np.testing.assert_array_equal(a, c)
                np.testing.assert_array_equal(b, d)
                self.assertTrue((self.rows.iloc[c].end_20 < boundary).all())
                self.assertTrue((self.rows.iloc[d].end_20 < boundary).all())

    def test_missing_design_reference_fails_closed(self):
        rows = self.rows[self.rows.date.dt.year != 2025].reset_index(drop=True)
        with self.assertRaisesRegex(ValueError, "no pre-holdout validation"):
            train.selection_fold(rows, 2026, 20)
        with self.assertRaisesRegex(ValueError, "no rows"):
            train.selection_fold(rows, 2030, 20)

    def test_old_held_back_cache_is_not_used_for_a_new_search(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            target, facts = out / "h20_2026.parquet", out / "h20_2026.json"
            self.rows.iloc[:1].to_parquet(target)
            facts.write_text(json.dumps({"version": "synthetic"}))

            def fit(rows, fold, name, horizon, trials, log_path, **kwargs):
                for _, valid in fold.inner:
                    self.assertTrue((rows.iloc[valid].end_20 < pd.Timestamp("2025-01-01")).all())
                return {"test_scores": np.zeros(len(fold.test)), "params": {}, "inner_ic": [0.1],
                        "trial_ics": [0.1]}

            with (patch.object(models, "fit_fold", side_effect=fit) as search,
                  patch.object(train, "per_stock", side_effect=lambda rows, fold, *args: (np.zeros(len(fold.test)), 0.1))):
                train.run_year(self.rows, 2026, 20, "synthetic", out, out / "log", families=["ridge"])
                search.assert_called_once()
            self.assertEqual(json.loads(facts.read_text())["selection_cutoff_year"], 2025)
            with patch.object(models, "fit_fold", side_effect=AssertionError("unexpected search")):
                train.run_year(self.rows, 2026, 20, "synthetic", out, out / "log", families=["ridge"])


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
