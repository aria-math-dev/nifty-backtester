#!/usr/bin/env python3
"""Stop if a new page disagrees with the published one about the past.

Usage: python3 scripts/check_history.py published.html new.html
"""
import json
import pathlib
import re
import sys

PROVISIONAL = 3  # the newest published days, which the source may still correct
TOLERANCE = 0.001  # a judgement: small corrections pass, a different price does not


def held(page):
    """The days, and what one rupee held from the start was worth on each, with no costs."""
    data = json.loads(re.search(r"^const DATA = (.*);$", page, re.MULTILINE)[1])
    preset = next(p for p in data["presets"] if p["id"] == "none")
    return data["dates"], preset["series"]["buy_and_hold"]


def rewritten(published, new_page):
    """The first way the new page changes the published past, or None."""
    old_dates, old = held(published)
    new_dates, new = held(new_page)
    for i, date in enumerate(old_dates[:-PROVISIONAL]):
        found = new_dates[i] if i < len(new_dates) else "nothing"
        if found != date:
            return f"{date} was published, the new page has {found} in its place"
        if abs(new[i] / old[i] - 1) > TOLERANCE:
            return f"{date} was published as {old[i]}, the new page has {new[i]}"
    return None


def main() -> None:
    published, new_page = (pathlib.Path(name).read_text() for name in sys.argv[1:3])
    why = rewritten(published, new_page)
    if why:
        sys.exit(f"not publishing: {why}")
    print("the published history is unchanged")


if __name__ == "__main__":
    main()
