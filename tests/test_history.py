#!/usr/bin/env python3
"""Check that scripts/check_history.py lets new days through and notices a changed past."""
import json
import pathlib
import subprocess
import sys
import tempfile

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
from check_history import rewritten


def page(dates, values):
    data = {"dates": dates, "presets": [{"id": "none", "series": {"buy_and_hold": values}}]}
    return f"<script>\nconst DATA = {json.dumps(data)};\n</script>\n"


DAYS = [f"2026-12-{n:02d}" for n in range(1, 11)]
HELD = [1 + n / 100 for n in range(10)]
OLD = page(DAYS, HELD)

assert rewritten(OLD, OLD) is None
assert rewritten(OLD, page(DAYS + ["2026-12-11"], HELD + [1.2])) is None
assert rewritten(OLD, page(DAYS, HELD[:-1] + [2.0])) is None, "a newest close may still be corrected"
assert rewritten(OLD, page(DAYS, [1, 1.0105] + HELD[2:])) is None, "0.05% is rounding by the source"
assert "2026-12-02" in rewritten(OLD, page(DAYS, [1, 1.02] + HELD[2:])), "1% is not"
assert "2026-12-05" in rewritten(OLD, page(DAYS[:4] + DAYS[5:], HELD[:4] + HELD[5:])), "a day gone"
assert rewritten(OLD, page(["2026-11-30"] + DAYS, [1] + HELD)), "a day added to the past"

# run as the daily job runs it
with tempfile.TemporaryDirectory() as temp:
    old, new = pathlib.Path(temp) / "old.html", pathlib.Path(temp) / "new.html"
    old.write_text(OLD)
    new.write_text(page(DAYS, [1, 1.02] + HELD[2:]))
    run = subprocess.run([sys.executable, str(SCRIPTS / "check_history.py"), str(old), str(new)],
                         capture_output=True, text=True)
    assert run.returncode != 0 and "2026-12-02" in run.stderr, run
    run = subprocess.run([sys.executable, str(SCRIPTS / "check_history.py"), str(old), str(old)],
                         capture_output=True, text=True)
    assert run.returncode == 0, run
print("a changed past is noticed, new days are let through")
