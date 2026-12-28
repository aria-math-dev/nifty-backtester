import unittest

import numpy as np
import pandas as pd

from research import stats


class Ranking(unittest.TestCase):
    def test_ic_is_one_for_a_perfect_ranking_and_minus_one_for_a_reversed_one(self):
        day = pd.Series(["a"] * 4 + ["b"] * 4)
        outcome = pd.Series([1.0, 2, 3, 4, 4, 3, 2, 1])
        np.testing.assert_allclose(stats.daily_ic(day, outcome, outcome), [1, 1])
        np.testing.assert_allclose(stats.daily_ic(day, -outcome, outcome), [-1, -1])

    def test_nonfinite_scores_do_not_count_as_rankings(self):
        ic = stats.daily_ic(["a"] * 3, [1., 2., np.inf], [1., 2., 0.])
        np.testing.assert_allclose(ic, [1.])

    def test_t_statistic_counts_only_periods_that_do_not_overlap(self):
        ic = pd.Series(np.tile([0.1, 0.3], 100))
        all_days, spaced = stats.ic_summary(ic, horizon=1), stats.ic_summary(ic, horizon=20)
        self.assertEqual(spaced["independent_periods"], 10)
        self.assertLess(abs(spaced["t"]), abs(all_days["t"]))


class Luck(unittest.TestCase):
    def setUp(self):
        self.noise = np.random.default_rng(1).normal(0, 0.01, (1000, 20))

    def test_bootstrap_interval_covers_the_mean_of_noise(self):
        low, high = stats.bootstrap_ci(self.noise[:, 0], np.mean)
        self.assertLess(low, 0)
        self.assertGreater(high, 0)

    def test_unavailable_bootstrap_has_no_interval(self):
        for values in ([], [0., np.nan], [[0., np.inf]]):
            with self.subTest(values=values):
                self.assertTrue(np.isnan(stats.bootstrap_ci(values, np.mean)).all())

    def test_deflated_sharpe_falls_as_more_things_are_tried(self):
        returns = self.noise[:, 0] + 0.001
        trials = np.random.default_rng(2).normal(0, 0.03, 100)
        few, many = stats.deflated_sharpe(returns, trials[:2]), stats.deflated_sharpe(returns, trials)
        self.assertGreater(few, many)
        self.assertTrue(0 <= many <= 1)

    def test_reality_check_keeps_noise_and_finds_a_real_edge(self):
        self.assertGreater(stats.reality_check(self.noise), 0.1)
        edge = self.noise.copy()
        edge[:, 3] += 0.002
        self.assertLess(stats.reality_check(edge), 0.05)


class Portfolio(unittest.TestCase):
    def test_summary_of_a_known_series(self):
        equity = pd.Series([100.0, 110, 99, 99, 120], index=pd.bdate_range("2020-01-01", periods=5))
        out = stats.performance(equity, rate=pd.Series(0.0, index=equity.index))
        self.assertAlmostEqual(out["total_return"], 0.2)
        self.assertAlmostEqual(out["max_drawdown"], 0.1)
        self.assertEqual(out["recovery_days"], 5)  # peak on 2 January, regained on 7 January
        self.assertAlmostEqual(out["win_rate"], 2 / 3)  # flat days are not counted
        self.assertAlmostEqual(out["profit_factor"], (0.1 + 21 / 99) / 0.1)

    def test_beta_and_tracking_against_itself(self):
        equity = pd.Series(100 * np.cumprod(1 + self.returns()), index=pd.bdate_range("2020-01-01", periods=300))
        out = stats.relative(equity, equity, rate=pd.Series(0.06, index=equity.index))
        self.assertAlmostEqual(out["beta"], 1.0)
        self.assertAlmostEqual(out["alpha"], 0.0)
        self.assertAlmostEqual(out["tracking_error"], 0.0)

    def returns(self):
        return np.random.default_rng(3).normal(0.0005, 0.01, 300)


if __name__ == "__main__":
    unittest.main()
