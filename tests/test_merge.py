#!/usr/bin/env python3
"""Check scripts/merge_tri.py on a few made-up rows."""
import pathlib
import subprocess
import sys
import tempfile

PRICE = """Index Name,Date,Open,High,Low,Close
Nifty 50,02 Jan 2020,110,120,100,110
Nifty 50,01 Jan 2020,-,-,-,100
Nifty 50,03 Jan 2020,1,1,1,1
"""
TOTAL = """Index Name,Date,Total Returns Index
NIFTY 50,01 Jan 2020,150
NIFTY 50,02 Jan 2020,176
"""
WANTED = """Date,Open,High,Low,Close
2020-01-01,150.0000,150.0000,150.0000,150.0000
2020-01-02,176.0000,192.0000,160.0000,176.0000
"""
SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "merge_tri.py"


def merge(folder, price, total):
    (folder / "price.csv").write_text(price)
    (folder / "total.csv").write_text(total)
    command = [sys.executable, str(SCRIPT), str(folder / "price.csv"), str(folder / "total.csv"),
               "--out", str(folder / "out.csv")]
    return subprocess.run(command, capture_output=True, text=True)


with tempfile.TemporaryDirectory() as temp:
    folder = pathlib.Path(temp)
    result = merge(folder, PRICE, TOTAL)
    assert result.returncode == 0, result.stderr
    assert (folder / "out.csv").read_text() == WANTED, (folder / "out.csv").read_text()
    wrong = merge(folder, PRICE, TOTAL.replace("NIFTY 50", "NIFTY NEXT 50"))
    assert wrong.returncode != 0, "another index was accepted"
print("merge test passed")
