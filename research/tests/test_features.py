import unittest

import numpy as np
import pandas as pd

from research import features, labels
from research.tests.synthetic import market


class NoLookAhead(unittest.TestCase):
    def test_removing_the_future_changes_no_earlier_feature(self):
        panel, bench = market()
        cut = panel["date"].sort_values().unique()[300]
        full = features.compute(panel, bench)
        short = features.compute(panel[panel["date"] <= cut], bench[bench["date"] <= cut])
        pd.testing.assert_frame_equal(
            full[full["date"] <= cut].reset_index(drop=True), short.reset_index(drop=True))

    def test_labels_near_the_end_of_the_data_are_unknown_not_guessed(self):
        panel, bench = market(days=60)
        out = labels.compute(panel, bench, horizons=(5,))
        last = out[out["symbol"] == "AAA"].sort_values("date")
        self.assertTrue(last["fwd_5"].tail(5).isna().all())
        self.assertTrue(last["fwd_5"].iloc[:-5].notna().all())


class Values(unittest.TestCase):
    def test_indicators_on_a_series_that_only_rises(self):
        panel, bench = market(days=260, symbols=("AAA",))
        rising = np.linspace(100, 200, len(panel))
        for column in ("open", "high", "low", "close"):
            panel[column] = panel["adj_" + column] = rising
        panel["ret"] = pd.Series(rising).pct_change().to_numpy()
        row = features.compute(panel, bench).iloc[-1]
        self.assertAlmostEqual(row["rsi_14"], 100.0)
        self.assertAlmostEqual(row["stoch_k"], 100.0)
        self.assertAlmostEqual(row["dd_252"], 0.0)
        self.assertAlmostEqual(row["mom_5"], rising[-1] / rising[-6] - 1)
        self.assertAlmostEqual(row["mom_12_1"], rising[-22] / rising[-253] - 1)
        self.assertGreater(row["adx_14"], 90)

    def test_beta_of_twice_the_index_is_two(self):
        panel, bench = market(days=300, symbols=("AAA",))
        index_ret = bench["tri"].pct_change().fillna(0)
        panel["ret"] = 2 * index_ret.to_numpy()
        row = features.compute(panel, bench).iloc[-1]
        self.assertAlmostEqual(row["beta_60"], 2.0)
        self.assertAlmostEqual(row["corr_60"], 1.0)


class Labels(unittest.TestCase):
    def test_entry_is_the_next_open_and_exit_the_close_after_the_horizon(self):
        panel, bench = market(days=40, symbols=("AAA",))
        out = labels.compute(panel, bench, horizons=(5,))
        expected = panel["adj_close"].iloc[15] / panel["adj_open"].iloc[11] - 1
        self.assertAlmostEqual(out["fwd_5"].iloc[10], expected)
        self.assertEqual(out["end_5"].iloc[10], panel["date"].iloc[15])

    def test_a_share_that_stops_trading_is_sold_at_its_last_close_not_dropped(self):
        panel, bench = market(days=40, symbols=("AAA", "GONE"))
        keep = (panel["symbol"] != "GONE") | (panel["date"] <= bench["date"].iloc[20])
        panel = panel[keep]
        out = labels.compute(panel, bench, horizons=(5,))
        gone = out[out["symbol"] == "GONE"].reset_index(drop=True)
        prices = panel[panel["symbol"] == "GONE"].reset_index(drop=True)
        self.assertAlmostEqual(gone["fwd_5"].iloc[18],
                               prices["adj_close"].iloc[20] / prices["adj_open"].iloc[19] - 1)
        self.assertTrue(np.isnan(gone["fwd_5"].iloc[20]))  # no next open to buy at


if __name__ == "__main__":
    unittest.main()
