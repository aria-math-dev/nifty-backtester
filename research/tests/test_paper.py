"""The forward record, on a made-up market that gains a few days between runs."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd

from research import evaluate, models, paper, train
from research.tests.synthetic import market

SYMBOLS = tuple(f"S{i}" for i in range(8))


class CarriedIndex(unittest.TestCase):
    def test_only_days_after_the_last_published_value_are_estimated(self):
        bench = pd.DataFrame({"date": pd.bdate_range("2026-12-10", periods=5),
                              "tri": [200.0, 220.0, np.nan, np.nan, np.nan],
                              "index_close": [100.0, 100.0, 105.0, np.nan, 90.0]})
        out = paper.carry_index(bench)
        np.testing.assert_allclose(out["tri"], [200.0, 220.0, 231.0, np.nan, 198.0])
        self.assertEqual(int(bench["tri"].isna().sum()), 3)  # the caller's table is left as published


    def test_estimation_requires_a_valid_anchor(self):
        bench = pd.DataFrame({"tri": [np.nan, np.nan], "index_close": [100., 101.]})
        with self.assertRaisesRegex(ValueError, "total-return index anchor"):
            paper.carry_index(bench)
        for invalid in (0., np.nan, np.inf):
            bench = pd.DataFrame({"tri": [200., np.nan], "index_close": [invalid, 101.]})
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "price index anchor"):
                paper.carry_index(bench)


class AnnualSettings(unittest.TestCase):
    def test_existing_year_settings_are_not_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "models.json"
            known = {"2026": {"params": {"ridge": {"alpha": 1}}, "searched_on_data": "legacy"}}
            path.write_text(json.dumps(known))
            before = path.read_bytes()
            with mock.patch.object(train, "run_year", side_effect=AssertionError("existing settings retuned")):
                self.assertEqual(paper.year_settings(None, folder, 2026), known["2026"]["params"])
            self.assertEqual(path.read_bytes(), before)

    def test_new_single_model_settings_use_only_design_validation(self):
        days = pd.bdate_range("2018-01-01", "2027-01-15")
        data = SimpleNamespace(rows=pd.DataFrame({"date": days, "end_20": days + pd.offsets.BDay(20)}),
                               version="synthetic")

        def fit(rows, fold, *args, **kwargs):
            self.assertTrue(fold.inner)
            for _, valid in fold.inner:
                self.assertTrue((rows.iloc[valid].end_20 < pd.Timestamp("2025-01-01")).all())
            return {"params": {"max_depth": 3}}

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with mock.patch.object(models, "fit_fold", side_effect=fit):
                params = paper.year_settings(data, folder, 2027, model="xgboost")
            self.assertEqual(params, {"xgboost": {"max_depth": 3}})
            facts = json.loads((folder / "models.json").read_text())
            self.assertEqual(facts["2027"]["selection_cutoff_year"], 2025)


@unittest.skipUnless((evaluate.BINARY / "portfolio").exists(), "build the C++ programs first")
class Paper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cache, self.book = root / "cache", root / "paper"
        (root / "config").mkdir()
        self.cache.mkdir()
        pd.DataFrame({"symbol": SYMBOLS, "sector": "x"}).to_csv(root / "config" / "sectors.csv", index=False)
        config = {**json.loads(evaluate.DESIGN.read_text())["primary"], "top": 3, "max_weight": 0.5,
                  "max_sector": 1.0, "max_corr": 1.01, "horizon": 20}
        frozen = root / "frozen.json"
        frozen.write_text(json.dumps({"selected": "models", "evaluate": ["models", "momentum"], "configs": {
            "models": config, "momentum": {**config, "model": "momentum_12_1"}}}))
        quick = {name: (*family[:3], 1) for name, family in models.FAMILIES.items()}
        self.patches = [mock.patch.object(module, name, value) for module, name, value in (
            (train, "CACHE", self.cache), (train, "FROZEN", frozen), (train, "REPORTS", root / "reports"),
            (evaluate, "CACHE", self.cache), (evaluate, "SIM", self.cache / "sim"), (evaluate, "ROOT", root),
            (models, "FAMILIES", quick), (models, "ROUNDS", 40))]
        for patch in self.patches:
            patch.start()
        self.panel, self.bench = market(days=1100, symbols=SYMBOLS)
        self.days = sorted(self.panel["date"].unique())
        self.have(1000)

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def have(self, count):
        """The data as it stands after `count` trading days."""
        end = self.days[count - 1]
        self.panel[self.panel["date"] <= end].to_parquet(self.cache / "panel.parquet")
        self.bench[self.bench["date"] <= end].to_parquet(self.cache / "benchmarks.parquet")
        (self.cache / "dataset.json").write_text(json.dumps({"version": "synthetic"}))

    def run_after_close(self, count, hours=10):
        self.have(count)
        day = pd.Timestamp(self.days[count - 1])
        return paper.run(self.book, model="ensemble", now=day.tz_localize("Asia/Kolkata") + pd.Timedelta(hours=16 + hours - 10))

    def entries(self):
        return [json.loads(line) for line in (self.book / "log.jsonl").read_text().splitlines()]

    def test_first_run_logs_orders_and_trades_nothing_yet(self):
        entry = self.run_after_close(1000)
        self.assertEqual(entry["signal_date"], str(pd.Timestamp(self.days[999]).date()))
        self.assertTrue(entry["targets"]["models"])
        report = (self.book / "report.md").read_text()
        self.assertIn("Orders for the next open", report)
        self.assertIn("No broker", report)
        self.assertIn("after the next open: 0", report)
        self.assertIn("Total-return index to", report)
        history = pd.read_csv(self.book / "history.csv")
        self.assertEqual(sorted(history["equity"]), [1_000_000, 1_000_000])

    def test_the_same_figures_are_written_for_the_page(self):
        entry = self.run_after_close(1000)
        status = json.loads((self.book / "status.json").read_text())
        day = str(pd.Timestamp(self.days[999]).date())
        self.assertEqual(status["freshness"], {"share_prices_to": day, "price_index_to": day, "total_return_to": day})
        self.assertEqual(status["record"], {"signals": 1, "late": 0, "waiting": 1, "signal_date": day,
                                            "made_at": entry["made_at"]})
        self.assertEqual([a["value"] for a in status["accounts"]], [1_000_000, 1_000_000])
        self.assertEqual(sorted(s["symbol"] for s in status["stocks"]), sorted(SYMBOLS))
        targets = entry["targets"]["models"]
        for stock in status["stocks"]:
            self.assertEqual(stock["target_weight"], targets.get(stock["symbol"], 0))
            self.assertGreater(stock["volatility_63"], 0)
        self.assertEqual(status["correlation"]["symbols"], sorted(targets))
        for i, row in enumerate(status["correlation"]["matrix"]):
            self.assertAlmostEqual(row[i], 1.0)

    def test_the_years_model_search_is_logged_with_the_record(self):
        self.run_after_close(1000)
        logged = [json.loads(line) for line in (self.book / "experiments.jsonl").read_text().splitlines()]
        self.assertEqual({trial["fold"] for trial in logged}, {str(pd.Timestamp(self.days[999]).year)})

    def test_failed_simulation_does_not_advance_the_log(self):
        self.run_after_close(1000)
        before = {p.name: p.read_bytes() for p in self.book.iterdir()}
        with mock.patch.object(paper, "replay", side_effect=RuntimeError("simulation failed")):
            with self.assertRaisesRegex(RuntimeError, "simulation failed"):
                self.run_after_close(1001)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.book.iterdir()})
        self.run_after_close(1001)
        self.assertEqual(len(self.entries()), 2)
        status = json.loads((self.book / "status.json").read_text())
        self.assertAlmostEqual(status["tri_since_start"], self.bench.tri.iloc[1000] / self.bench.tri.iloc[999] - 1)

    def test_default_continues_the_ensemble_record(self):
        self.assertEqual(paper.DEFAULT_MODEL, "ensemble")
        self.assertEqual(paper.record_folder(paper.DEFAULT_MODEL), paper.BOOK)
        self.run_after_close(1000)
        self.have(1001)
        now = pd.Timestamp(self.days[1000]).tz_localize("Asia/Kolkata") + pd.Timedelta(hours=16)
        with mock.patch.object(paper, "BOOK", self.book):
            entry = paper.run(now=now)
        self.assertEqual(entry["predictor"], "ensemble")
        self.assertEqual(entry["seq"], 1)
        self.assertEqual(json.loads((self.book / "status.json").read_text())["predictor"], "ensemble")
        self.assertFalse(pd.read_csv(self.book / "trades_models.csv").empty)

    def test_explicit_xgboost_uses_only_xgboost_and_refuses_to_mix_histories(self):
        now = pd.Timestamp(self.days[999]).tz_localize("Asia/Kolkata") + pd.Timedelta(hours=16)
        self.assertEqual(paper.record_folder("xgboost").name, "paper-xgboost")
        with mock.patch.object(train, "run_year", side_effect=AssertionError("full ensemble training")):
            entry = paper.run(self.book, model="xgboost", now=now)
        self.assertEqual(entry["predictor"], "xgboost")
        self.assertEqual(json.loads((self.book / "status.json").read_text())["predictor"], "xgboost")
        params = json.loads((self.book / "models.json").read_text())[str(now.year)]["params"]
        self.assertEqual(list(params), ["xgboost"])
        self.assertTrue(entry["targets"]["models"])
        self.assertTrue(entry["targets"]["momentum"])
        self.assertEqual(set(entry["scores"]), set(SYMBOLS))
        # Check the actual test-year predictions, independently of the status label.
        data = evaluate.Data(self.cache, inputs=paper.carry_index)
        rows = data.rows
        fold = paper.splits.walk_forward(rows, years=[now.year], horizon=20)[0]
        x = rows[models.FEATURES].to_numpy(float)
        regressor, _ = models._fit("xgboost", params["xgboost"], x,
                                   rows["excess_20"].to_numpy(float), fold.train)
        latest = rows["date"] == rows["date"].max()
        raw = regressor.predict(x[latest.to_numpy()])
        ranks = pd.Series(raw, index=rows.loc[latest, "symbol"]).rank(pct=True)
        self.assertEqual(entry["scores"], {s: round(v, 5) for s, v in ranks.items()})
        before = (self.book / "log.jsonl").read_bytes()
        with self.assertRaisesRegex(SystemExit, "predictor changed"):
            paper.run(self.book, model="ensemble", now=now)
        self.assertEqual(before, (self.book / "log.jsonl").read_bytes())
        self.have(1001)
        with mock.patch.object(models, "fit_fold", side_effect=AssertionError("unexpected retuning")):
            next_close = pd.Timestamp(self.days[1000]).tz_localize("Asia/Kolkata") + pd.Timedelta(hours=16)
            paper.run(self.book, model="xgboost", now=next_close)
        self.assertFalse(pd.read_csv(self.book / "trades_models.csv").empty)

    def test_single_model_failure_does_not_fall_back_to_ensemble(self):
        with mock.patch.object(models, "fit_fold", return_value=None):
            with self.assertRaisesRegex(ValueError, "failed validation"):
                paper.run(self.book, model="xgboost")
        self.assertFalse((self.book / "log.jsonl").exists())

    def test_same_data_adds_nothing(self):
        self.run_after_close(1000)
        self.assertIsNone(self.run_after_close(1000))
        self.assertEqual(len(self.entries()), 1)

    def test_orders_fill_at_the_next_open_and_weights_wait_for_the_schedule(self):
        self.run_after_close(1000)
        second = self.run_after_close(1001)
        self.assertEqual(second["targets"], {"models": None, "momentum": None})  # not yet 20 days
        trades = pd.read_csv(self.book / "trades_models.csv")
        self.assertEqual(set(trades["date"]), {str(pd.Timestamp(self.days[1000]).date())})
        third = self.run_after_close(1020)
        self.assertTrue(third["targets"]["models"])
        self.assertIsNone(paper.broken_at((self.book / "log.jsonl").read_text().splitlines()))

    def test_a_turnover_limit_is_stated_and_is_what_the_fill_does(self):
        frozen = json.loads(train.FROZEN.read_text())
        frozen["configs"]["momentum"]["turnover_limit"] = 0.3
        train.FROZEN.write_text(json.dumps(frozen))
        self.run_after_close(1000)
        self.assertIn("trades at most 60% of the account", (self.book / "report.md").read_text())
        self.run_after_close(1001)
        trades = pd.read_csv(self.book / "trades_momentum.csv")
        bought = (trades["shares"] * trades["price"]).sum()
        self.assertTrue(500_000 < bought < 610_000, bought)

    def test_an_edited_past_entry_stops_the_record(self):
        self.run_after_close(1000)
        self.run_after_close(1001)
        path = self.book / "log.jsonl"
        path.write_text(path.read_text().replace("synthetic", "edited", 1))
        with self.assertRaises(SystemExit):
            self.run_after_close(1002)

    def test_a_changed_strategy_needs_a_new_record(self):
        self.run_after_close(1000)
        train.FROZEN.write_text(train.FROZEN.read_text().replace('"top": 3', '"top": 4'))
        with self.assertRaises(SystemExit):
            self.run_after_close(1001)

    def test_a_signal_written_after_the_next_open_is_counted_apart(self):
        self.run_after_close(1000, hours=10 + 96)  # written four days later
        self.run_after_close(1001)  # the data now shows when the market next opened
        self.assertIn("after the next open: 1", (self.book / "report.md").read_text())

        # Excluding a late first order must also leave the next rebalance eligible.
        for book in ("models", "momentum"):
            self.assertTrue(pd.read_csv(self.book / f"trades_{book}.csv").empty)
            self.assertTrue(self.entries()[-1]["targets"][book])
        self.run_after_close(1002)
        trades = pd.read_csv(self.book / "trades_models.csv")
        self.assertEqual(set(trades["date"]), {str(pd.Timestamp(self.days[1001]).date())})

    def test_older_data_cannot_roll_the_record_back(self):
        self.run_after_close(1001)
        before = (self.book / "status.json").read_bytes()
        with self.assertRaisesRegex(SystemExit, "before the last signal"):
            self.run_after_close(1000)
        self.assertEqual((self.book / "status.json").read_bytes(), before)

    def test_a_late_total_return_index_is_estimated_for_the_inputs_and_nothing_else(self):
        self.bench[["index_open", "index_close"]] /= 2  # the price index: another level, the same daily moves
        punctual = self.run_after_close(1000)
        self.bench.loc[self.bench["date"] > self.days[989], "tri"] = np.nan  # published ten days short
        self.book = self.book.with_name("late")
        late = self.run_after_close(1000)
        status = json.loads((self.book / "status.json").read_text())
        published = str(pd.Timestamp(self.days[989]).date())
        self.assertLessEqual(status["drift"]["most_new_gaps"], 0.0)  # no input went blank
        self.assertEqual((late["scores"], late["targets"]), (punctual["scores"], punctual["targets"]))
        self.assertEqual(late["total_return_to"], published)  # the record says where the estimate began
        self.assertEqual(status["freshness"]["total_return_to"], published)
        rows = evaluate.Data(self.cache, inputs=paper.carry_index).rows
        self.assertTrue(rows.loc[rows["end_20"] > published, "bench_20"].isna().all())  # outcomes wait for the index

    def test_refitting_gives_the_scores_the_search_produced(self):
        self.run_after_close(1000)
        data = evaluate.Data(self.cache)
        year = pd.Timestamp(self.days[999]).year
        stored = evaluate.predictions(data, 20, [year])
        date = stored["date"].max()
        params = json.loads((self.book / "models.json").read_text())[str(year)]["params"]
        scores, _ = paper.score(data, year, params, date)
        expected = stored[stored["date"] == date].set_index("symbol")["ensemble"]
        pd.testing.assert_series_equal(scores.sort_index(), expected.sort_index(), check_names=False)


class SignalTiming(unittest.TestCase):
    def test_signal_cannot_use_the_close_before_it_happens(self):
        days = pd.DatetimeIndex(["2024-01-03", "2024-01-04"])
        entry = {"signal_date": "2024-01-03", "made_at": "2024-01-03T09:59:59Z"}
        with self.assertRaisesRegex(ValueError, "before the market close"):
            paper.timing(entry, days)
        entry["made_at"] = "2024-01-03T10:00:00Z"
        self.assertEqual(paper.timing(entry, days), "on_time")

    def test_next_observed_open_in_utc(self):
        days = pd.DatetimeIndex(["2025-01-03", "2025-01-07"])
        entry = {"signal_date": "2025-01-03", "made_at": "2025-01-07T03:44:59Z"}
        self.assertEqual(paper.timing(entry, days[:1]), "waiting")
        self.assertEqual(paper.timing(entry, days), "on_time")
        entry["made_at"] = "2025-01-07T03:45:00Z"
        self.assertEqual(paper.timing(entry, days), "late")
        self.assertEqual(paper.timely([entry], days), [])
        with self.assertRaisesRegex(ValueError, "missing market"):
            paper.timing(entry, days[1:])
        with self.assertRaisesRegex(ValueError, "timezone"):
            paper.timing({**entry, "made_at": "2025-01-03T16:00"}, days)


if __name__ == "__main__":
    unittest.main()
