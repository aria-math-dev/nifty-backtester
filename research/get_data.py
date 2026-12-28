"""Fetch the sources and build the tables. Kept apart from build.py, whose own text is part of the data version.

    python -m research.get_data            # the pinned sources: what the reports were made from
    python -m research.get_data --latest   # newest data, for the forward record

`--latest` overwrites the same tables; run without it again before re-evaluating.
"""
import argparse
import logging

from research import build, sources, train


def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--latest", action="store_true", help="take each source's newest commit, not the pinned one")
    options = args.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sources.fetch(train.CACHE / "raw", latest=options.latest)
    summary = build.build(train.CACHE)
    print(f"version {summary['version']}: {summary['shares']} shares, {summary['rows']:,} rows, "
          f"{summary['first_day']} to {summary['last_day']}")


if __name__ == "__main__":
    main()
