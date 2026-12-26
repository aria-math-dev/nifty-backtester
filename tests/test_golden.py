#!/usr/bin/env python3
"""Fails if the headline figures for the sample data change.
After a change you meant to make: test_golden.py <backtester> --update, then read the difference."""
import csv
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPECTED = ROOT / "tests" / "expected_summary.csv"


def rows(path):
    with open(path, newline="") as file:
        return list(csv.reader(file))


def same(a, b):
    try:
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)))
    except ValueError:  # names and headings
        return a == b


def main():
    with tempfile.TemporaryDirectory() as temp:
        out = pathlib.Path(temp) / "summary.csv"
        subprocess.run([sys.argv[1], str(ROOT / "data" / "sample.csv"), "--rf", "0.065",
                        "--div-yield", "0.013", "--tax", "--summary", str(out)],
                       check=True, stdout=subprocess.DEVNULL)
        if "--update" in sys.argv:
            EXPECTED.write_text(out.read_text(), newline="\n")
            return
        want, got = rows(EXPECTED), rows(out)
    wrong = [f"  expected {w}\n       got {g}" for w, g in zip(want, got)
             if len(w) != len(g) or not all(map(same, w, g))]
    if len(want) != len(got):
        wrong.append(f"  expected {len(want) - 1} rules, got {len(got) - 1}")
    if wrong:
        sys.exit("figures changed:\n" + "\n".join(wrong))
    print("figures match the expected ones")


if __name__ == "__main__":
    main()
