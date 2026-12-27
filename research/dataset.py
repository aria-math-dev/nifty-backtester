"""The table models learn from: one row per index member per day.

Share indicators become ranks among that day's members, which needs no fitting and uses nothing
from other days.
"""
import numpy as np

from research import features

CLIP = 0.3          # returns beyond this count as this much, so one collapse cannot steer a fit
DOWN_LIMIT = -0.07  # "fell hard": closed this far under the entry price within 20 days


def assemble(feature_table, label_table, first="2015-01-01"):
    rows = feature_table.merge(label_table, on=["date", "symbol", "member"])
    rows = rows[rows["member"] & (rows["date"] >= first)].drop(columns="member")
    rows = rows.sort_values(["date", "symbol"]).reset_index(drop=True)
    by_day = rows.groupby("date")
    ranks = (by_day[features.SHARE].rank() - 0.5) / by_day[features.SHARE].transform("count") - 0.5
    rows[features.SHARE] = ranks
    for column in [c for c in rows.columns if c.startswith("fwd_")]:
        h = column.split("_")[1]
        clipped = rows[column].clip(-CLIP, CLIP)
        rows[f"excess_{h}"] = clipped - clipped.groupby(rows["date"]).transform("median")
        known = rows[column].notna() & rows[f"bench_{h}"].notna()
        rows[f"beat_{h}"] = np.where(known, (rows[column] > rows[f"bench_{h}"]).astype(float), np.nan)
    rows["down"] = np.where(rows["low"].notna(), (rows["low"] < DOWN_LIMIT).astype(float), np.nan)
    return rows
