import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd

from research import forward_rule

DAYS = pd.bdate_range("2026-12-24", "2027-12-24")
RATE = pd.Series(0.055, index=DAYS)


def series(daily, days=DAYS):
    """A path that rises by `daily` on average, with the same wobble every time."""
    steps = daily + np.where(np.arange(len(days)) % 2, 0.01, -0.01)
    steps[0] = 0
    return pd.Series(1_000_000 * np.cumprod(1 + steps), index=days)


class Verdict(unittest.TestCase):
    def test_beating_the_index_on_all_three_passes_and_the_reverse_fails(self):
        self.assertEqual(forward_rule.judge(series(0.001), series(0.0002), RATE)[2], "pass")
        self.assertEqual(forward_rule.judge(series(0.0002), series(0.001), RATE)[2], "fail")

    def test_a_tie_is_a_fail(self):
        self.assertEqual(forward_rule.judge(series(0.001), series(0.001), RATE)[2], "fail")

    def test_higher_return_with_a_deeper_fall_fails(self):
        account = series(0.001)
        account.iloc[5] *= 0.7
        self.assertEqual(forward_rule.judge(account, series(0.0002), RATE)[2], "fail")

    def test_no_verdict_before_the_year_is_over_or_without_index_data(self):
        self.assertEqual(forward_rule.judge(series(0.001, DAYS[:40]), series(0.0002), RATE)[2], "running")
        self.assertTrue(forward_rule.judge(series(0.001), series(0.0002)[:-3], RATE)[2].startswith("not decided"))

    def test_the_command_prints_one_verdict_for_the_judged_account(self):
        books = {name: (pd.DataFrame({"equity": series(0.001)}), None, None)
                 for name in ("primary", forward_rule.JUDGED)}
        data = SimpleNamespace(tri=series(0.0002), rate=RATE)
        with mock.patch.object(forward_rule.evaluate, "Data", return_value=data), \
                mock.patch.object(forward_rule.paper, "replay", return_value=books), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            forward_rule.main([])
        self.assertIn(f"{forward_rule.JUDGED} (judged): pass", out.getvalue())
        self.assertEqual(out.getvalue().count("judged"), 1)


class TotalReturnFile(unittest.TestCase):
    def read(self, text):
        return forward_rule.read_tri(io.StringIO(text))

    def test_reads_the_publisher_layout_oldest_first(self):
        series = self.read('Index Name,Date,Total Returns Index\nNIFTY 50,28 Dec 2026,"36,100.5"\n'
                           "NIFTY 50,24 Dec 2026,36000\n")
        self.assertEqual(list(series), [36000, 36100.5])
        self.assertEqual(series.index[0], pd.Timestamp("2026-12-24"))

    def test_refuses_dates_that_could_mean_two_days(self):
        with self.assertRaises(ValueError):
            self.read("Date,Total Returns Index\n04/01/2027,36000\n")


if __name__ == "__main__":
    unittest.main()
