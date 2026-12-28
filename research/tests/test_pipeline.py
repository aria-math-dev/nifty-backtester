"""End to end on a made-up market: train one year, build the portfolio, simulate it, describe it."""
import json
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from research import compare_inputs, evaluate, models, train, publish
from research.tests.synthetic import market


class EvaluationBoundaries(unittest.TestCase):
    def test_frozen_configs_do_not_follow_changed_design(self):
        # No market data or results are read: exercise the configuration boundary only.
        design = {"primary": {"top": 99}, "variants": {"extra": {"top": 88}}}
        frozen = {"evaluate": ["primary"], "configs": {"primary": {"top": 10}}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "frozen.json")
            path.write_text(json.dumps(frozen))
            with mock.patch.object(train, "FROZEN", path):
                self.assertEqual(evaluate.period_configs("holdout", design), {"primary": {"top": 10}})
                self.assertEqual(evaluate.period_configs("design", design)["primary"]["top"], 99)

    def test_classification_without_two_classes_or_completed_outcomes(self):
        day = pd.Timestamp("2024-01-02")
        rows = pd.DataFrame({"date": [day] * 2, "symbol": ["A", "B"],
                             "end_20": [day + pd.Timedelta(days=20)] * 2,
                             "fwd_20": [0.01, 0.02], "excess_20": [0.01, 0.02],
                             "beat_20": [1., 1.], "down": [0., 0.]})
        preds = rows[["date", "symbol"]].assign(ridge=[0.1, 0.2], logistic_probability=[0.7, 0.8],
                                               downside_probability=[0.1, 0.2])
        skill = evaluate.model_skill(SimpleNamespace(rows=rows), preds, 20)
        self.assertTrue(np.isnan(skill["ridge"]["roc_auc"]))
        self.assertAlmostEqual(skill["ridge"]["mean_ic"], 1.)
        self.assertTrue(np.isnan(skill["falls_7pct_in_20_days"]["roc_auc"]))
        self.assertTrue(np.isnan(skill["beats_index_probability"]["roc_auc_within_day"]))
        self.assertEqual(skill["beats_index_probability"]["within_day_by_year"], {})
        empty = evaluate.model_skill(SimpleNamespace(rows=rows), preds, 20, before=day)
        exported = json.loads(evaluate.to_json(empty))
        self.assertIsNone(exported["ridge"]["ci_low"])
        self.assertIsNone(exported["ridge"]["accuracy"])
        self.assertIsNone(exported["falls_7pct_in_20_days"]["brier"])
        self.assertIsNone(exported["beats_index_probability"]["brier"])
        self.assertEqual(exported["beats_index_probability"]["calibration"], [])


@unittest.skipUnless((evaluate.BINARY / "portfolio").exists(), "build the C++ programs first")
class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cache = Path(cls.tmp.name)
        panel, bench = market(days=1100, symbols=tuple(f"S{i}" for i in range(8)))
        panel.to_parquet(cache / "panel.parquet")
        bench.to_parquet(cache / "benchmarks.parquet")
        (cache / "dataset.json").write_text(json.dumps({"version": "synthetic"}))
        sectors = dict.fromkeys(panel["symbol"].unique(), "x")
        quick = {name: (*family[:3], 1) for name, family in models.FAMILIES.items()}  # this checks the wiring
        cls.patches = [mock.patch.object(module, name, value) for module, name, value in (
            (train, "CACHE", cache), (evaluate, "CACHE", cache), (evaluate, "SIM", cache / "sim"),
            (models, "FAMILIES", quick), (models, "ROUNDS", 40))]
        for patch in cls.patches:
            patch.start()
        rows, version = train.load_rows(cache)
        (cache / "predictions").mkdir()
        train.run_year(rows, 2018, 20, version, cache / "predictions", cache / "experiments.jsonl")
        cls.data = evaluate.Data(cache)
        cls.data.sectors = sectors

    @classmethod
    def tearDownClass(cls):
        for patch in cls.patches:
            patch.stop()
        cls.tmp.cleanup()

    def test_from_predictions_to_a_scored_portfolio(self):
        design = json.loads(evaluate.DESIGN.read_text())
        config = {**design["primary"], "top": 3, "max_weight": 0.5, "max_sector": 1.0, "max_corr": 1.01}
        targets = evaluate.config_targets(self.data, config, [2018], {})
        self.assertTrue((targets.groupby("date")["weight"].sum() <= 1 + 1e-9).all())
        equity, trades, summary = evaluate.simulate(self.data.prices_file(), targets, "2018-01-01", "2018-12-31")
        first_order = trades["date"].min()
        self.assertGreater(first_order, targets["date"].min())  # never on the day the score was made
        row = evaluate.describe(self.data, equity["equity"], summary)
        self.assertGreater(row["costs"], 0)
        self.assertLessEqual(row["sharpe_low"], row["sharpe_high"])

    def test_benchmarks_cover_the_same_days(self):
        dates = self.data.index.index[self.data.index.index.year == 2018]
        strategy = self.data.tri.reindex(dates)
        with mock.patch.object(self.data, "index", self.data.index.drop(dates[0])):  # the source skips days
            curves, _, _ = evaluate.benchmarks(self.data, self.data.prices_file(), dates, risk_like=strategy)
        rules = ("buy_and_hold", "sma_50_200", "momentum_126", "walk_forward", "fixed_mix")
        expected = ["nifty50_price", "nifty50_tri", "cash_repo", "equal_weight_members", "risk_matched_passive",
                    *[f"index_{rule}" for rule in rules], *[f"index_tr_{rule}" for rule in rules]]
        self.assertEqual(sorted(curves), sorted(expected))
        for name in expected:
            self.assertEqual(curves[name].notna().sum(), len(dates), name)
        growth = {name: curves[name].iloc[-1] / curves[name].iloc[0] for name in expected}
        self.assertAlmostEqual(growth["index_buy_and_hold"], growth["nifty50_price"], delta=0.05)

    def test_old_rules_on_total_return_collect_the_dividends(self):
        dates = self.data.index.index[self.data.index.index.year == 2018]
        with_dividends = self.data.tri * 1.0001 ** np.arange(len(self.data.tri))  # a steady payout
        with mock.patch.object(self.data, "tri", with_dividends):
            curves, _, _ = evaluate.benchmarks(self.data, self.data.prices_file(), dates)
        growth = {name: curves[name].iloc[-1] / curves[name].iloc[0] for name in curves}
        self.assertGreater(growth["index_tr_buy_and_hold"], growth["index_buy_and_hold"] * 1.015)

    def test_old_rules_are_compared_before_their_closing_sale(self):
        dates = self.data.index.index[self.data.index.index.year == 2018]
        booming = self.data.tri * 1.001 ** np.arange(len(self.data.tri))  # enough gain to be taxed
        with mock.patch.object(self.data, "tri", booming):
            curves, _, sold = evaluate.benchmarks(self.data, self.data.prices_file(), dates)
        held = curves["index_tr_buy_and_hold"]
        last_move = booming.reindex(dates).pct_change().iloc[-1]
        self.assertAlmostEqual(held.pct_change().iloc[-1], last_move, delta=0.005)  # no tax taken on the day
        self.assertLess(sold["index_tr_buy_and_hold"], held.iloc[-1] - 0.01)  # and taken when sold

    def test_tax_if_sold_takes_only_the_gain_above_the_exemption(self):
        dates = pd.bdate_range("2024-08-01", periods=2)
        double = pd.Series([100.0, 200.0], index=dates)
        # a 10 lakh gain: 12.5% of the part above 1.25 lakh, plus 4% cess
        self.assertAlmostEqual(evaluate.value_if_sold(double, 1_000_000),
                               2_000_000 - (1_000_000 - 125_000) * 0.125 * 1.04)
        self.assertAlmostEqual(evaluate.value_if_sold(double.iloc[::-1].set_axis(dates), 1_000_000), 500_000)

    def test_fall_risk_is_scored_inside_each_day(self):
        dates = pd.to_datetime(["2020-01-01"] * 2 + ["2021-01-01"] * 2)
        truth = np.array([0.0, 1.0, 0.0, 1.0])
        chance = np.array([0.7, 0.9, 0.1, 0.3])  # ranks right both days, but the second model runs lower
        self.assertEqual(evaluate.daily_auc(dates, truth, chance).mean(), 1.0)

    def test_cash_is_the_yardstick_so_it_has_no_sharpe_of_its_own(self):
        dates = self.data.index.index[self.data.index.index.year == 2018]
        rate = pd.Series(np.where(dates < dates[120], 0.065, 0.055), index=dates)  # a rate cut
        with mock.patch.object(self.data, "rate", rate):
            row = evaluate.describe(self.data, (1 + rate.shift(1).fillna(0) / 252).cumprod(), cash=True)
        self.assertEqual((row["sharpe"], row["sharpe_low"], row["sharpe_high"]), (0.0, 0.0, 0.0))

    def test_reports_are_json_any_program_can_read(self):
        text = evaluate.to_json({"a": [np.inf, np.float32("nan"), np.float64(1.5), 2], "b": {2018: float("nan")}})

        def refuse(name):
            raise AssertionError(name)

        self.assertEqual(json.loads(text, parse_constant=refuse), {"a": [None, None, 1.5, 2], "b": {"2018": None}})

    def test_publication_cutoff_and_expiry(self):
        days = pd.DataFrame({"symbol": ["A"] * 3, "date": pd.date_range("2020-01-01", periods=3)})
        events = pd.DataFrame({"symbol": ["A", "A"], "period_end": pd.Timestamp("2019-12-31"),
                               "field": ["sales", "sentiment"], "value": [50., 0.2],
                               "published_at": pd.Timestamp("2020-01-01T10:01Z")})
        extra = compare_inputs.align(days, events)
        self.assertTrue(extra.iloc[0].isna().all())
        self.assertEqual(extra.sentiment.iloc[1], 0.2)
        self.assertTrue(pd.isna(extra.sentiment.iloc[2]))
        self.assertEqual(extra.sales.iloc[2], 50)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare_inputs.align(days, pd.concat([events, events]))
        with self.assertRaisesRegex(ValueError, "design years"):
            compare_inputs.compare(days, events, [2025])

    def test_compare_on_matched_design_year_sessions(self):
        rows = self.data.rows
        events = pd.DataFrame({"symbol": rows.symbol.unique(), "field": "sales", "value": 1.,
                               "period_end": pd.Timestamp("2014-12-31"),
                               "published_at": pd.Timestamp("2015-01-01T06:00Z")})
        report = compare_inputs.compare(rows, events, [2018])
        year = report["years"]["2018"]
        self.assertEqual(year["observed_fraction"]["sales"], 1)
        self.assertGreaterEqual(year["sessions"], 40)
        self.assertTrue(np.isfinite(year["difference"]))

    def test_design_to_dashboard_without_accessing_published_results(self):
        out = train.CACHE / "scratch"
        out.mkdir(exist_ok=True)
        design = json.loads(evaluate.DESIGN.read_text())
        design["primary"].update(top=3, max_weight=0.5, max_sector=1, max_corr=1.01)
        design["variants"] = {"rule_momentum": {"model": "momentum_12_1"}}
        config = out / "design_config.json"
        config.write_text(json.dumps(design))
        with (mock.patch.object(evaluate, "DESIGN", config),
              mock.patch.object(evaluate, "REPORTS", out), mock.patch.object(train, "REPORTS", out),
              mock.patch.object(evaluate.labels, "HORIZONS", (20,)),
              mock.patch.dict(evaluate.PERIODS, {"design": (2018, 2018)})):
            result = evaluate.run("design", self.data)
            self.assertIn("sharpe_gap_vs_equal_weight_members", result["luck"])
            self.assertIn("costs_x3", result["stress"])
            self.assertIn("xgboost", result["fitting"][20]["training_ic"])
            self.assertIn("ensemble", result["models"][20])
            page = publish.export("design", self.data)
            self.assertEqual(page["selected"], result["selected"])
            self.assertEqual(len(page["dates"]), len(page["equity"][page["selected"]]))
            self.assertTrue(page["trades"])

    def test_training_cli_resumes_and_protects_holdout(self):
        root = train.CACHE / "cli"
        root.mkdir(exist_ok=True)
        marker = root / "marker.json"
        frozen = root / "frozen.json"
        with (mock.patch.object(train, "MARKER", marker), mock.patch.object(train, "FROZEN", frozen),
              mock.patch.object(train, "REPORTS", root), mock.patch.object(train, "HOLDOUT_START", 2018),
              mock.patch.object(train, "load_rows", return_value=(self.data.rows[self.data.rows.date.dt.year <= 2018], self.data.version))):
            with self.assertRaisesRegex(SystemExit, "freeze"):
                train.main(["--holdout"])
            frozen.write_text("{}")
            with mock.patch.object(models, "fit_fold", side_effect=AssertionError("retrained cached year")):
                train.main(["--holdout", "--horizons", "20"])
                with self.assertRaisesRegex(SystemExit, "already run"):
                    train.main(["--holdout"])
            self.assertEqual(len(json.loads(marker.read_text())), 1)

    def test_stale_predictions_are_refused(self):
        with mock.patch.object(self.data, "version", "other"), self.assertRaises(SystemExit):
            evaluate.predictions(self.data, 20, [2018])


if __name__ == "__main__":
    unittest.main()
