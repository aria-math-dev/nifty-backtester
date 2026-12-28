"""Point-in-time fundamentals and news. Awaiting data: no source is connected, because none with
publication times may be used here. Nothing in the models or the reports reads this yet.

A record counts from the moment it was published, never from the period it describes: June quarter
results that came out on 5 August are unknown on 4 August. The input is a CSV with the columns
below, one figure per line, with `period_end` an Indian calendar date (YYYY-MM-DD)
and `published_at` carrying its time zone.
"""
import numpy as np
import pandas as pd

COLUMNS = ["symbol", "period_end", "published_at", "field", "value"]


def load(path):
    """Read records, refusing any that could not have been known when they claim."""
    table = pd.read_csv(path, dtype={"symbol": str, "period_end": str, "published_at": str, "field": str})
    if list(table.columns) != COLUMNS:
        raise ValueError(f"{path}: the columns must be {', '.join(COLUMNS)}")
    for column in ("symbol", "field"):
        if table[column].fillna("").str.strip().eq("").any():
            raise ValueError(f"{path}: missing {column}")
    if not table["period_end"].fillna("").str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        raise ValueError(f"{path}: period_end must be a calendar date")
    table["value"] = pd.to_numeric(table["value"], errors="coerce")
    if not np.isfinite(table["value"]).all():
        raise ValueError(f"{path}: expected finite numeric values")
    stamped = table["published_at"].fillna("").str.contains(r"(?:Z|[+-]\d\d:?\d\d)$")
    if not stamped.all():
        raise ValueError(f"{path}: publication time needs a time zone on line {int((~stamped).idxmax()) + 2}")
    table["published_at"] = pd.to_datetime(table["published_at"], format="ISO8601", utc=True)
    table["period_end"] = pd.to_datetime(table["period_end"], format="ISO8601")
    early = table["published_at"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None) < table["period_end"]
    if early.any():
        raise ValueError(f"{path}: published before the period ended on line {int(early.idxmax()) + 2}")
    if table.duplicated(["symbol", "field", "period_end", "published_at"]).any():
        raise ValueError(f"{path}: ambiguous duplicate publication")
    return table


def as_of(records, when):
    """Each share's latest figure per field, using only what was published by `when` (with a zone)."""
    known = records[records["published_at"] <= when]
    latest = known.sort_values(["period_end", "published_at"]).drop_duplicates(["symbol", "field"], keep="last")
    return latest.pivot(index="symbol", columns="field", values="value")
