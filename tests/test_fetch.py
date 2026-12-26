#!/usr/bin/env python3
"""Check that scripts/fetch_nifty.py turns down stale, short or broken downloads."""
import datetime
import pathlib
import sys
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from fetch_nifty import download, problem

TODAY = datetime.date(2026, 12, 24)
DATES = [(TODAY - datetime.timedelta(days=n)).isoformat() for n in range(4999, -1, -1)]
GOOD = [100.0] * len(DATES)

assert problem(DATES, GOOD, TODAY) is None
assert problem(DATES, GOOD, TODAY + datetime.timedelta(days=7)) is None
assert "newest price" in problem(DATES, GOOD, TODAY + datetime.timedelta(days=8))
assert "history" in problem(DATES[-100:], GOOD[-100:], TODAY)
assert "went from" in problem(DATES, GOOD[:-1] + [10.0], TODAY)
assert problem(DATES, GOOD[:-1] + [118.0], TODAY) is None

# a stand-in for yfinance that fails, returns nothing, then answers
answers = [OSError("reset"), types.SimpleNamespace(empty=True), types.SimpleNamespace(empty=False)]


def history(**_):
    answer = answers.pop(0)
    if isinstance(answer, Exception):
        raise answer
    return answer


sys.modules["yfinance"] = types.SimpleNamespace(Ticker=lambda symbol: types.SimpleNamespace(history=history))
assert not download("x", wait=0).empty and not answers
print("bad downloads are turned down, failed ones are asked again")
