"""A figure counts from the moment it was published, not from the period it describes."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from research import fundamentals

HEADER = "symbol,period_end,published_at,field,value\n"


def records(*lines):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "facts.csv")
        path.write_text(HEADER + "".join(line + "\n" for line in lines))
        return fundamentals.load(path)


def at(text):
    return pd.Timestamp(text, tz="Asia/Kolkata")


class PointInTime(unittest.TestCase):
    def setUp(self):
        self.facts = records(
            "AAA,2024-03-31,2024-05-05T18:00:00+05:30,eps,10",
            "AAA,2024-06-30,2024-08-05T18:00:00+05:30,eps,12",
            "AAA,2024-03-31,2024-09-01T09:00:00+05:30,eps,9",  # the March quarter, restated later
            "BBB,2024-06-30,2024-08-20T10:00:00+05:30,eps,3")

    def seen(self, when):
        return fundamentals.as_of(self.facts, at(when))

    def test_nothing_before_publication(self):
        self.assertTrue(self.seen("2024-05-05 15:30").empty)  # out that evening, unknown at the close

    def test_published_figures_appear(self):
        self.assertEqual(self.seen("2024-05-06 15:30").loc["AAA", "eps"], 10)

    def test_the_newest_period_wins_over_a_late_restatement_of_an_old_one(self):
        table = self.seen("2024-09-02 15:30")
        self.assertEqual(table.loc["AAA", "eps"], 12)
        self.assertEqual(table.loc["BBB", "eps"], 3)

    def test_a_restatement_applies_only_once_published(self):
        facts = records("AAA,2024-03-31,2024-05-05T18:00:00+05:30,eps,10",
                        "AAA,2024-03-31,2024-07-01T09:00:00+05:30,eps,9")
        self.assertEqual(fundamentals.as_of(facts, at("2024-06-30 15:30")).loc["AAA", "eps"], 10)
        self.assertEqual(fundamentals.as_of(facts, at("2024-07-01 15:30")).loc["AAA", "eps"], 9)

    def test_times_without_a_zone_or_before_the_period_ends_are_refused(self):
        with self.assertRaises(ValueError):
            records("AAA,2024-03-31,2024-05-05 18:00,eps,10")
        with self.assertRaises(ValueError):
            records("AAA,2024-03-31,2024-03-01T18:00:00+05:30,eps,10")
        with self.assertRaises(ValueError):
            records("AAA,2024-03-31,,eps,10")

    def test_invalid_input_fields_are_refused(self):
        for line, reason in [
            (",2024-03-31,2024-05-05T18:00:00+05:30,eps,10", "missing symbol"),
            ("AAA,2024-03-31,2024-05-05T18:00:00+05:30,,10", "missing field"),
            ("AAA,,2024-05-05T18:00:00+05:30,eps,10", "calendar date"),
            ("AAA,2024-03-31,2024-05-05T18:00:00+05:30,eps,inf", "finite"),
            ("AAA,2024-03-31,2024-05-05T18:00:00+05:30,eps,unknown", "finite"),
        ]:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, reason):
                records(line)

    def test_duplicate_instants_are_refused_even_with_different_offsets(self):
        with self.assertRaisesRegex(ValueError, "duplicate publication"):
            records("AAA,2024-03-31,2024-05-05T18:00:00+05:30,eps,10",
                    "AAA,2024-03-31,2024-05-05T12:30:00Z,eps,12")

    def test_period_end_uses_indian_calendar_date(self):
        facts = records("AAA,2024-03-31,2024-03-31T01:00:00+05:30,eps,10")
        self.assertEqual(fundamentals.as_of(facts, at("2024-03-31 01:00")).loc["AAA", "eps"], 10)
        with self.assertRaisesRegex(ValueError, "published before"):
            records("AAA,2024-03-31,2024-03-30T18:29:00Z,eps,10")

    def test_no_data_gives_an_empty_table(self):
        self.assertTrue(fundamentals.as_of(records(), at("2024-09-02 15:30")).empty)


if __name__ == "__main__":
    unittest.main()
