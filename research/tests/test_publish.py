"""The series the dashboard draws, on small made-up inputs."""
import unittest

import numpy as np
import pandas as pd

from research import publish

DAYS = pd.bdate_range("2020-01-01", periods=400)


class Series(unittest.TestCase):
    def test_a_year_of_steady_growth_is_measured_over_252_days(self):
        equity = pd.Series(100 * 1.001 ** np.arange(400), index=DAYS)
        cash = pd.Series(0.0, index=DAYS)
        rolled = publish.rolling_year(equity, cash)
        self.assertEqual(rolled.index[0], DAYS[252])
        self.assertAlmostEqual(rolled["return"].iloc[0], 1.001 ** 252 - 1)
        self.assertEqual(len(rolled), 400 - 252)

    def test_rolling_sharpe_is_measured_over_cash(self):
        step = np.where(np.arange(400) % 2 == 0, 0.011, -0.009)
        equity = pd.Series(np.cumprod(1 + step), index=DAYS)
        rate = pd.Series(0.252, index=DAYS)  # a repo rate of 25.2% a year is 0.1% a day
        sharpe = publish.rolling_year(equity, rate)["sharpe"].iloc[-1]
        self.assertAlmostEqual(sharpe, 0.0, places=1)  # earns 0.1% a day on average, as cash does

    def test_months_compound_to_the_year(self):
        equity = pd.Series(100 * 1.001 ** np.arange(400), index=DAYS)
        table = publish.monthly(equity)
        january = DAYS[DAYS.month.isin([1]) & (DAYS.year == 2020)]
        self.assertAlmostEqual(table[2020][0], 1.001 ** (len(january) - 1) - 1)
        year = np.prod([1 + m for m in table[2020] if m is not None])
        self.assertAlmostEqual(year, 1.001 ** (len(DAYS[DAYS.year == 2020]) - 1))
        self.assertIsNone(table[2021][11])  # no data for December 2021

    def test_regimes_are_given_as_unbroken_spans(self):
        close = pd.Series(np.r_[np.linspace(100, 200, 300), np.linspace(200, 100, 200)],
                          index=pd.bdate_range("2019-01-01", periods=500))
        spans = publish.regime_spans(close, close.index[250], close.index[-1])
        self.assertEqual(spans[0][:1] + spans[0][2:], [str(close.index[250].date()), "bull"])
        self.assertEqual(spans[-1][1:], [str(close.index[-1].date()), "bear"])
        for before, after in zip(spans, spans[1:]):
            self.assertLess(before[1], after[0])
            self.assertNotEqual(before[2], after[2])

    def test_allocation_adds_to_one_with_cash_as_the_rest(self):
        targets = pd.DataFrame({"date": ["2020-01-01"] * 2 + ["2020-02-01"], "symbol": ["A", "B", "CASH"],
                                "weight": [0.3, 0.2, 0.0]})
        out = publish.sector_weights(targets, {"A": "Banks", "B": "Banks"})
        self.assertEqual(out["sectors"], ["Banks", "Cash"])
        self.assertEqual(out["rows"], [["2020-01-01", 0.5, 0.5], ["2020-02-01", 0.0, 1.0]])

    def test_licensed_index_series_are_never_exported(self):
        curves = pd.DataFrame({name: 1.0 for name in
                               ("primary", "rule_momentum", "equal_weight_members", "nifty50_price", "cash_repo",
                                "nifty50_tri", "index_tr_walk_forward", "risk_matched_passive")}, index=DAYS[:3])
        self.assertEqual(publish.drawn(curves, "primary"),
                         ["primary", "rule_momentum", "equal_weight_members", "nifty50_price", "cash_repo"])


if __name__ == "__main__":
    unittest.main()
