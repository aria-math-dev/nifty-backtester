"""The research page, built from the committed reports and drawn in a real browser."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHROME = shutil.which("google-chrome") or shutil.which("chromium")


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        out = Path(cls.folder.name, "research.html")
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_research.py"), "--out", str(out),
                        "--paper", str(ROOT / "research" / "paper")], check=True,
                       capture_output=True)
        cls.html = out.read_text()
        cls.out = out

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def data(self):
        return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', self.html, re.S)[1])

    def test_holds_both_periods_and_the_forward_record(self):
        data = self.data()
        self.assertEqual(sorted(data["periods"]), ["design", "holdout"])
        self.assertEqual(data["paper"]["record"]["signals"], len(
            (ROOT / "research" / "paper" / "log.jsonl").read_text().splitlines()))
        for period in data["periods"].values():
            self.assertNotIn("nifty50_tri", period["series"]["equity"])
            self.assertFalse([name for name in period["series"]["equity"] if name.startswith("index_tr_")])
        self.assertNotIn("NaN", self.html.split('id="data">')[1].split("</script>")[0])

    @unittest.skipUnless(CHROME, "needs Chrome or Chromium")
    def test_draws_every_section_and_states_the_reported_figures(self):
        shown = subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-background-networking", "--dump-dom",
                                "--virtual-time-budget=5000", self.out.as_uri()], check=True, capture_output=True,
                               text=True, timeout=60).stdout
        self.assertIn('data-ready="yes"', shown)
        text = unescape(re.sub(r"<(script|style)\b.*?</\1>", "", shown, flags=re.S))
        text = unescape(re.sub(r"<[^>]+>", " ", text))
        holdout = json.loads((ROOT / "research" / "reports" / "holdout.json").read_text())
        for name in (holdout["selected"], "nifty50_tri"):
            self.assertIn(f"{holdout['strategies'][name]['total_return']:.1%}", text)
        self.assertIn("Paper account", text)
        self.assertIn("Awaiting open", text)
        self.assertIn("of " + str(len(self.data()["paper"]["stocks"])) + " shares", text)
        self.assertIn("did not beat", text)
        self.assertNotRegex(text, r"\b(NaN|undefined|Infinity)\b")


if __name__ == "__main__":
    unittest.main()
