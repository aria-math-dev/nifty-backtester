"""Offline fixtures for the boundary between source repositories and model data."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from research import build, get_data, sources, train


class Ingest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = self.root / "raw"

    def file(self, name, content=""):
        path = self.raw / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def test_source_selection_manifest_and_refresh(self):
        self.file("prices/daily/a", "one")
        self.file("prices/daily/b", "two")
        self.file("prices/index", "three")
        spec = dict(url="fixture", commit="abc", paths=["daily", "index"], what="synthetic", terms="test")
        config = self.file("sources.json", json.dumps({"prices": spec, "skip": spec}))

        def fake(folder, command, *args):
            if command == "init":
                (folder / ".git").mkdir()
            return "" if command == "status" else "abc"

        with patch.object(sources, "git", side_effect=fake) as git:
            first = sources.fetch(self.raw, sources=config, only=["prices"])
            self.assertEqual(list(first), ["prices"])
            self.assertEqual(first["prices"]["files"], 3)
            git.reset_mock()
            second = sources.fetch(self.raw, sources=config, only=["prices"])
            self.assertFalse(any(c.args[1] == "fetch" for c in git.call_args_list))
            self.assertEqual(first["prices"]["sha256"], second["prices"]["sha256"])
            self.file("prices/index", "changed")
            with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                sources.fetch(self.raw, sources=config, only=["prices"])
            self.assertEqual(json.loads((self.raw / "manifest.json").read_text()), second)
            latest = sources.fetch(self.raw, latest=True, sources=config, only=["prices"])
            self.assertNotEqual(first["prices"]["sha256"], latest["prices"]["sha256"])
            with self.assertRaisesRegex(RuntimeError, "none of"):
                sources.fetch(self.raw, sources=config, only=["skip"])

    def test_pinned_source_checks_checkout_and_worktree(self):
        self.file("prices/index", "fixture")
        spec = dict(url="fixture", commit="abc", paths=["index"], what="synthetic", terms="test")
        config = self.file("sources.json", json.dumps({"prices": spec}))
        head = "abc"
        status = ""
        checkout_works = True

        def fake(folder, command, *args):
            nonlocal head
            if command == "init":
                (folder / ".git").mkdir()
            elif command == "checkout" and checkout_works:
                head = "abc"
            elif command == "status":
                return status
            return head

        with patch.object(sources, "git", side_effect=fake) as git:
            first = sources.fetch(self.raw, sources=config)
            head = "wrong"
            git.reset_mock()
            second = sources.fetch(self.raw, sources=config)
            self.assertTrue(any(c.args[1] == "fetch" for c in git.call_args_list))
            self.assertEqual(first["prices"]["sha256"], second["prices"]["sha256"])
            head = "wrong"
            checkout_works = False
            with self.assertRaisesRegex(RuntimeError, "expected pinned commit"):
                sources.fetch(self.raw, sources=config)
            head = "abc"
            status = "?? index/extra"
            with self.assertRaisesRegex(RuntimeError, "modified or untracked"):
                sources.fetch(self.raw, sources=config)

    def test_git_reports_fetch_failures(self):
        with patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "abc\n", "")
            self.assertEqual(sources.git(self.raw, "rev-parse", "HEAD"), "abc")
            run.return_value = subprocess.CompletedProcess([], 1, "", "offline")
            with self.assertRaisesRegex(RuntimeError, "offline"):
                sources.git(self.raw, "fetch")

    def test_same_length_revision_and_removed_file(self):
        header = "SYMBOL,SERIES,TIMESTAMP,OPEN,HIGH,LOW,CLOSE,PREVCLOSE,TOTTRDQTY\n"
        first = self.file("historic_data/cm01JAN2015bhav.csv",
                          header + "AAA,EQ,01-Jan-2015,100,101,99,100,100,10000\n")
        self.file("historic_data/cm02JAN2015bhav.csv",
                  header + "AAA,EQ,02-Jan-2015,100,101,99,100,100,10000\n")
        self.assertEqual(len(build.data.load_prices(self.raw, self.root)), 2)
        first.write_text(first.read_text().replace("AAA", "BBB"))
        self.assertEqual(build.data.load_prices(self.raw, self.root).symbol.tolist(), ["BBB", "AAA"])
        first.unlink()
        self.assertEqual(build.data.load_prices(self.raw, self.root).symbol.tolist(), ["AAA"])

    def test_clean_sources_build_without_any_quality_warnings(self):
        self.file("manifest.json", json.dumps({"prices": dict(commit="abc", sha256="fixture", fetched_at="today")}))
        self.file("overrides.json", json.dumps(dict(no_predecessor=[], renames={}, actions=[])))
        self.file("membership/broad/intervals/NIFTY50.csv",
                  "current_symbol,start,end,symbol_at_entry\nAAA,2015-01-01,,AAA\n")
        self.file("membership_check/index_history/data/index_membership_history.csv",
                  "index_id,symbol,valid_from,valid_to\n217,AAA,2015-01-01,\n")
        self.file("market/data/CORPORATE_ACTIONS/corporate_actions.csv",
                  "Ex_Date,Series,Purpose,Face_Value,Symbol,Action_Type,Ratio_or_Amount\n"
                  "2015-02-02,EQ,Dividend,10,OTHER,DIVIDEND,1\n")
        self.file("market/data/MACRO/rbi_policy_rates.csv", "Date,Repo\n2015-01-30,6\n2015-02-03,5\n")
        days = pd.bdate_range("2015-01-30", periods=3)
        frame = pd.DataFrame(dict(Open=100., High=101., Low=99., Close=100., Volume=10000.), index=days)
        frame.to_parquet(self.file("market/data/INDICES/NIFTY_50.parquet"))
        frame.to_parquet(self.file("second_prices/data/NSE/AAA_NS.parquet"))
        for path, field in (("tri/data/nifty50_tri.csv", "tri"), ("tri_check/nifty_tri.csv", "value")):
            pd.DataFrame({"date": days, field: 100.}).to_csv(self.file(path), index=False)
        for day in days:
            self.file(f"prices/historic_data/cm{day:%d%b%Y}bhav.csv",
                      "SYMBOL,SERIES,TIMESTAMP,OPEN,HIGH,LOW,CLOSE,PREVCLOSE,TOTTRDQTY\n"
                      f"AAA,EQ,{day:%d-%b-%Y},100,101,99,100,100,10000\n")
        with (patch.object(train, "CACHE", self.root), patch.object(build, "CONFIG", self.raw),
              patch.object(sources, "fetch") as fetch):
            get_data.main(["--latest"])
            fetch.assert_called_once_with(self.raw, latest=True)
            report = json.loads((self.root / "dataset.json").read_text())
            self.assertEqual(report["member_rows"], 3)
            self.assertEqual(report["issues"], {})
            self.assertTrue(pd.read_csv(self.root / "quality.csv").empty)
            self.assertEqual(report["crosschecks"]["total_return_index"]["common_days"], 3)
            self.assertEqual(pd.read_parquet(self.root / "benchmarks.parquet").rate.tolist(), [0.06, 0.06, 0.05])
            self.assertEqual(build.build(self.root)["version"], report["version"])
