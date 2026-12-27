"""Data layer tests. Every price here is made up; nothing is market data."""
import unittest

import numpy as np
import pandas as pd

from research import build, data


def prices(symbol, closes, start="2020-01-01", opens=None, prev=None):
    dates = pd.bdate_range(start, periods=len(closes))
    closes = np.array(closes, float)
    prev_close = np.r_[closes[0], closes[:-1]] if prev is None else np.array(prev, float)
    return pd.DataFrame({
        "date": dates, "symbol": symbol, "open": closes if opens is None else opens,
        "high": closes, "low": closes, "close": closes, "prev_close": prev_close,
        "volume": 1000.0})


def action(symbol, date, purpose, kind, ratio=None, face=10):
    return {"Ex_Date": date, "Symbol": symbol, "Series": "EQ", "Action_Type": kind,
            "Ratio_or_Amount": ratio, "Purpose": purpose, "Face_Value": face}


class ActionParsing(unittest.TestCase):
    def test_every_dividend_amount_in_the_text_is_added(self):
        text = "Annual General Meeting/Special Dividend - Rs 8 Per Share /Dividend - Rs 20 Per Share"
        self.assertEqual(data.dividend_amount(text), 28.0)

    def test_dividend_written_with_dashes_and_re(self):
        self.assertEqual(data.dividend_amount("Dividend Rs - 9.40 Per Share"), 9.4)
        self.assertEqual(data.dividend_amount("Interim Dividend - Re 0.40 Per Sh"), 0.4)
        self.assertEqual(data.dividend_amount("Interim Dividend - 14.50 Per Share"), 14.5)
        self.assertIsNone(data.dividend_amount("Interim Dividend"))

    def test_bonus_and_split_factors(self):
        self.assertEqual(data.share_factor("BONUS", "1:1", "Bonus 1:1"), 2.0)
        self.assertEqual(data.share_factor("BONUS", "1:2", "Bonus 1:2"), 1.5)
        self.assertEqual(data.share_factor("SPLIT", "10:2", ""), 5.0)
        self.assertEqual(data.share_factor("SPLIT", None, "Face Value Split Rs.10/- To Re.1/- Per Share"), 10.0)

    def test_debenture_bonus_is_not_a_share_bonus(self):
        self.assertIsNone(data.share_factor(
            "BONUS", None, "Scheme Of Arangement- Bonus - 1 Debenture For 1 Equity Share Held"))

    def test_rights_price_adds_face_value_to_premium(self):
        self.assertEqual(data.rights_terms("Rights 1:15 @ Premium Rs 1247", 10), (1.0, 15.0, 1257.0))


class AnnouncementWording(unittest.TestCase):
    """Wordings taken from real announcements that an earlier version misread."""

    def kinds(self, text, action_type="OTHER"):
        rows = data.parse_actions(pd.DataFrame([action("A", "2020-01-02", text, action_type)]), {})
        return {r.kind: (r.factor, r.cash) for r in rows.itertuples()}

    def test_sub_division_is_a_split_and_never_a_dividend(self):
        for text in ["Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
                     "Sub-Division From Rs 10 To Rs 2"]:
            self.assertEqual(list(self.kinds(text, "SPLIT")), ["split"], text)

    def test_abbreviated_split(self):
        self.assertEqual(self.kinds("Fv Splt Frm Rs 10 To Re 1")["split"][0], 10.0)

    def test_dividend_without_a_rupee_sign(self):
        text = "Annual General Meeting/Dividend 12.50/-+Special Dividend 0.50/- Per Share"
        self.assertEqual(data.dividend_amount(text), 13.0)
        self.assertEqual(data.dividend_amount("Interim Dividend 3 Per Share"), 3.0)


class Adjustment(unittest.TestCase):
    def test_bonus_day_is_not_a_crash(self):
        p = prices("A", [100, 102, 51, 52])
        a = data.parse_actions(pd.DataFrame([action("A", "2020-01-03", "Bonus 1:1", "BONUS", "1:1")]), {})
        out = data.adjust(p, a)
        np.testing.assert_allclose(out["ret"].iloc[2], 0.0, atol=1e-12)
        self.assertEqual(out["factor"].tolist(), [1, 1, 2, 1])

    def test_dividend_counts_once_in_total_return_and_not_in_price_return(self):
        p = prices("A", [100, 95])
        a = data.parse_actions(pd.DataFrame([action(
            "A", "2020-01-02", "Dividend - Rs 5 Per Share", "DIVIDEND", "5")]), {})
        out = data.adjust(p, a)
        np.testing.assert_allclose(out["ret"].iloc[1], 0.0, atol=1e-12)
        np.testing.assert_allclose(out["price_ret"].iloc[1], -0.05, atol=1e-12)

    def test_demerger_drop_is_removed_but_the_day_still_moves(self):
        p = prices("A", [100, 82], opens=[100, 80])
        a = data.parse_actions(pd.DataFrame([action("A", "2020-01-02", "Demerger", "DEMERGER")]), {})
        out = data.adjust(p, a)
        np.testing.assert_allclose(out["ret"].iloc[1], 82 / 80 - 1, atol=1e-12)

    def test_demerger_that_opens_at_the_old_price_is_not_read_as_a_crash(self):
        p = prices("A", [637, 110], opens=[637, 573])
        a = data.parse_actions(pd.DataFrame([action("A", "2020-01-02", "Demerger", "DEMERGER")]), {})
        out = data.adjust(p, a)
        np.testing.assert_allclose(out["ret"].iloc[1], 0.0, atol=1e-12)
        # Nobody could have traded at 573: the open is replaced and flagged.
        self.assertEqual((out["open"].iloc[1], out["bad_open"].tolist()), (110, [False, True]))

    def test_rights_issue_adjusts_by_theoretical_ex_price(self):
        p = prices("A", [200, 190])
        a = data.parse_actions(pd.DataFrame([action(
            "A", "2020-01-02", "Rights 1:4 @ Premium Rs 90", "RIGHTS", "1:4")]), {})
        out = data.adjust(p, a)
        terp = (4 * 200 + 100) / 5
        np.testing.assert_allclose(out["ret"].iloc[1], 190 * (200 / terp) / 200 - 1, atol=1e-12)

    def test_later_actions_never_change_earlier_adjusted_values(self):
        p = prices("A", [100, 101, 102, 51, 52])
        a = data.parse_actions(pd.DataFrame([action("A", "2020-01-06", "Bonus 1:1", "BONUS", "1:1")]), {})
        full = data.adjust(p, a)
        cut = data.adjust(p.iloc[:3], a)
        pd.testing.assert_frame_equal(full.iloc[:3].reset_index(drop=True), cut.reset_index(drop=True))

    def test_action_on_a_day_without_trading_moves_to_the_next_one(self):
        p = prices("A", [100, 50], start="2020-01-03")  # Friday, Monday
        a = data.parse_actions(pd.DataFrame([action("A", "2020-01-04", "Bonus 1:1", "BONUS", "1:1")]), {})
        self.assertEqual(data.adjust(p, a)["factor"].tolist(), [1, 2])


class Identity(unittest.TestCase):
    def test_rename_is_followed_when_price_carries_over(self):
        old = prices("OLD", [10, 11, 12])
        new = prices("NEW", [13, 14], start="2020-01-06", prev=[12, 13])
        other = prices("ELSE", [50, 51, 52, 53, 54])
        found = data.find_predecessors(pd.concat([old, new, other]), ["NEW"])
        self.assertEqual(found, {"OLD": "NEW"})

    def test_new_listing_has_no_predecessor(self):
        new = prices("NEW", [500, 510], start="2020-01-06", prev=[500, 500])
        other = prices("ELSE", [50, 51, 52, 53, 54])
        self.assertEqual(data.find_predecessors(pd.concat([new, other]), ["NEW"]), {})


class Membership(unittest.TestCase):
    spells = pd.DataFrame({"symbol": ["A", "B"], "start": pd.to_datetime(["2020-01-01", "2020-03-02"]),
                           "end": pd.to_datetime(["2020-03-02", None])})

    def test_members_are_those_of_that_day(self):
        self.assertEqual(data.members(self.spells, "2020-03-01"), ["A"])
        self.assertEqual(data.members(self.spells, "2020-03-02"), ["B"])

    def test_no_members_are_invented_before_coverage(self):
        self.assertEqual(data.members(self.spells, "2019-12-31"), [])


class Validation(unittest.TestCase):
    def test_a_jump_explained_by_an_action_inside_a_hole_is_not_reported(self):
        p = prices("A", [100, 101, 101, 50, 51]).drop(index=2)
        calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=5))
        split = pd.DataFrame({"date": [pd.Timestamp("2020-01-03")], "symbol": ["A"]})
        issues = data.check_prices(p, calendar, split)
        self.assertEqual(issues["kind"].tolist(), ["missing_day"])

    def test_missing_day_and_unexplained_jump_are_reported_not_filled(self):
        p = prices("A", [100, 101, 101, 60, 61]).drop(index=2)
        calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=5))
        issues = data.check_prices(p, calendar, pd.DataFrame(columns=["date", "symbol"]))
        self.assertEqual(sorted(issues["kind"]), ["jump_without_action", "missing_day"])
        self.assertEqual(len(p), 4)


if __name__ == "__main__":
    unittest.main()


class Gaps(unittest.TestCase):
    """A second source fills days the first one is missing, on the first one's price scale."""
    calendar = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=5))

    def second(self, closes):
        return pd.DataFrame({"date": self.calendar, "symbol": "A", "open": closes, "high": closes,
                             "low": closes, "close": closes, "volume": 10.0})

    def test_missing_day_is_filled_on_the_raw_price_scale_and_marked(self):
        first = prices("A", [200, 202, 0, 206, 208]).drop(index=2)
        out, report = data.fill_gaps(first, self.second([100, 101, 102, 103, 104]), self.calendar)
        self.assertEqual(out["close"].tolist(), [200, 202, 204, 206, 208])
        self.assertEqual(out["filled"].tolist(), [False, False, True, False, False])
        self.assertEqual(len(report), 0)

    def test_nothing_is_filled_when_the_two_sources_disagree(self):
        first = prices("A", [200, 202, 0, 300, 303]).drop(index=2)
        out, report = data.fill_gaps(first, self.second([100, 101, 102, 103, 104]), self.calendar)
        self.assertEqual(len(out), 4)
        self.assertEqual(report["kind"].tolist(), ["gap_sources_disagree"])

    def test_a_split_inside_the_hole_switches_the_price_scale_on_its_date(self):
        # A 2-for-1 bonus takes effect on the fourth day; the third and fourth days are missing.
        first = prices("A", [200, 202, 0, 0, 104]).drop(index=[2, 3])
        bonus = data.parse_actions(pd.DataFrame([action("A", "2020-01-06", "Bonus 1:1", "BONUS", "1:1")]), {})
        out, report = data.fill_gaps(first, self.second([100, 101, 102, 103, 104]), self.calendar, bonus)
        self.assertEqual(out["close"].tolist(), [200, 202, 204, 103, 104])
        self.assertEqual(len(report), 0)

    def test_no_day_is_invented_before_listing_or_after_the_last_trade(self):
        first = prices("A", [202, 204], start="2020-01-02")
        out, _ = data.fill_gaps(first, self.second([100, 101, 102, 103, 104]), self.calendar)
        self.assertEqual(len(out), 2)


class CrossChecks(unittest.TestCase):
    def test_index_copies_are_compared_on_the_days_both_have(self):
        days = pd.bdate_range("2020-01-01", periods=4)
        a = pd.Series([100.0, 101, 102, 103], index=days)
        b = pd.Series([100.0, 101, 112.2], index=days[:3])
        out = build.compare_series(a, b)
        self.assertEqual(out["common_days"], 3)
        self.assertEqual(out["days_differing_over_0.5pct"], 1)

    def test_membership_disagreements_are_listed_by_month(self):
        ours = pd.DataFrame({"symbol": ["A", "B"], "start": pd.to_datetime(["2020-01-01", "2020-01-01"]),
                             "end": pd.to_datetime([None, None])})
        theirs = ours.assign(symbol=["A", "C"])
        out = build.compare_membership(ours, theirs, "2020-01-01", "2020-02-29")
        self.assertEqual(out["months_compared"], 2)
        self.assertEqual(out["only_ours"], {"B": 2})
        self.assertEqual(out["only_theirs"], {"C": 2})
