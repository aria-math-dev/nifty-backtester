#!/usr/bin/env python3
"""Chart value and drawdown from backtester output (needs matplotlib).

Usage: python3 scripts/plot.py equity.csv summary.csv chart.png   (from --csv and --summary)
"""
import csv
import datetime
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLOURS = ["#257de0", "#f47230", "#00b894"]  # for the rules the program marks as shown
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def drawdown(values):
    peak, out = 1.0, []
    for value in values:
        peak = max(peak, value)
        out.append(100 * (value / peak - 1))
    return out


def main(source: str, summary: str, target: str) -> None:
    with open(source, newline="") as file:
        rows = list(csv.DictReader(file))
    with open(summary, newline="") as file:
        shown = [row for row in csv.DictReader(file) if row["shown"] == "1"]
    dates = [datetime.date.fromisoformat(row["date"]) for row in rows]

    figure, (top, bottom) = plt.subplots(
        2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    ends = []
    for rule, colour in zip(shown, COLOURS):
        column, label = rule["strategy"], rule["name"]
        values = [float(row[column]) for row in rows]
        top.plot(dates, values, color=colour, linewidth=1.5, label=label)
        bottom.plot(dates, drawdown(values), color=colour, linewidth=1.0)
        ends.append((values[-1], colour))

    # End labels, nudged apart so that close finishes do not overlap.
    low, high = top.get_ylim()
    gap, previous = (high - low) * 0.055, None
    for value, colour in sorted(ends):
        place = value if previous is None else max(value, previous + gap)
        previous = place
        top.annotate(f"\u20b9{value:.2f} lakh", (dates[-1], place), xytext=(8, 0),
                     textcoords="offset points", va="center", color=INK, fontsize=9)
        top.plot(dates[-1], value, "o", color=colour, markersize=5)

    top.set_title("What \u20b91 lakh became (\u20b9 lakh). Straight stretches are time in cash earning interest.", loc="left", color=INK, fontsize=11)
    bottom.set_title("Drawdown from the previous peak (%)", loc="left", color=INK, fontsize=11)
    top.legend(frameon=False, fontsize=9, labelcolor=MUTED, loc="upper left")
    for axes in (top, bottom):
        axes.grid(axis="y", color=GRID, linewidth=0.8)
        axes.set_axisbelow(True)
        axes.tick_params(colors=MUTED, labelsize=9, length=0)
        for side in ("top", "right", "left"):
            axes.spines[side].set_visible(False)
        axes.spines["bottom"].set_color(AXIS)
    figure.tight_layout()
    figure.savefig(target, dpi=150, facecolor="white")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3])
