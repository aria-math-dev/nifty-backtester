"""Daily prices, index membership and corporate actions: read, link, adjust, check.

Nothing is filled in. A day without a trade stays missing.
"""
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

SERIES = ("EQ", "BE", "BZ")  # normal, trade-to-trade and surveillance rows of the same shares
NUMERIC = ["open", "high", "low", "close", "prev_close", "volume"]
COLUMNS = ["date", "symbol", "series", *NUMERIC]


def read_bhavcopy(path):
    """One NSE daily file, in either of the two layouts the archive holds."""
    raw = pd.read_csv(path, skipinitialspace=True, dtype=str)
    raw.columns = [c.strip() for c in raw.columns]
    names = ({"DATE1": "date", "OPEN_PRICE": "open", "HIGH_PRICE": "high", "LOW_PRICE": "low",
              "CLOSE_PRICE": "close", "PREV_CLOSE": "prev_close", "TTL_TRD_QNTY": "volume"}
             if "DATE1" in raw.columns else
             {"TIMESTAMP": "date", "OPEN": "open", "HIGH": "high", "LOW": "low",
              "CLOSE": "close", "PREVCLOSE": "prev_close", "TOTTRDQTY": "volume"})
    out = raw.rename(columns={**names, "SYMBOL": "symbol", "SERIES": "series"})
    out = out[out["series"].isin(SERIES)][COLUMNS].copy()
    out["date"] = pd.to_datetime(out["date"].str.strip(), format="%d-%b-%Y")
    out[NUMERIC] = out[NUMERIC].apply(pd.to_numeric, errors="coerce")
    return out[(out["close"] > 0) & (out["open"] > 0)]


def bhavcopy_files(repo, since):
    """One file per trading date: the newer layout where both exist."""
    files = {}
    for path in Path(repo, "historic_data").glob("cm*bhav.csv"):
        files[pd.to_datetime(path.name[2:11], format="%d%b%Y")] = path
    for path in Path(repo, "data").glob("sec_bhavdata_full_*.csv"):
        files[pd.to_datetime(path.stem[-8:], format="%d%m%Y")] = path
    return [path for date, path in sorted(files.items()) if date >= pd.Timestamp(since)]


def load_prices(repo, cache, since="2013-01-01"):
    """All shares' daily rows. Only files not read before are parsed."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    store, seen_path = cache / "bhav.parquet", cache / "bhav_files.json"
    seen = json.loads(seen_path.read_text()) if store.exists() and seen_path.exists() else {}
    files = bhavcopy_files(repo, since)
    current = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    # Replacements and deletions may remove names. Appending would keep stale rows.
    if any(current.get(name) != checksum for name, checksum in seen.items()):
        seen = {}
    new = [p for p in files if p.name not in seen]
    frames = [pd.read_parquet(store)] if seen else []
    for path in new:
        try:
            frames.append(read_bhavcopy(path))
        except (KeyError, ValueError) as error:
            raise ValueError(f"cannot read {path.name}: {error}") from error
    if not frames:
        raise FileNotFoundError(f"no daily price files under {repo}")
    out = pd.concat(frames, ignore_index=True)
    # A later read of the same day wins; EQ wins over the other series.
    out["rank"] = out["series"].map({s: i for i, s in enumerate(SERIES)})
    out = (out.sort_values(["date", "symbol", "rank"], kind="stable")
              .drop_duplicates(["date", "symbol"]).drop(columns="rank").reset_index(drop=True))
    if new:
        out.to_parquet(store, index=False)
        seen_path.write_text(json.dumps(current))
    return out


def find_predecessors(prices, symbols, max_gap_days=10):
    """Old names of renamed shares: the old name stops and the new one opens on its last close."""
    span = prices.groupby("symbol")["date"].agg(["min", "max"])
    start = prices["date"].min()
    last = prices.loc[prices.groupby("symbol")["date"].idxmax()].set_index("symbol")
    found = {}
    todo = list(symbols)
    while todo:
        symbol = todo.pop()
        if symbol not in span.index or span.at[symbol, "min"] == start:
            continue
        first = span.at[symbol, "min"]
        opening = prices[(prices["symbol"] == symbol) & (prices["date"] == first)]["prev_close"].iloc[0]
        gone = last[(last["date"] < first) & (last["date"] >= first - pd.Timedelta(days=max_gap_days))]
        match = gone[np.isclose(gone["close"], opening, atol=0.001, rtol=0)]
        if len(match) == 1 and match.index[0] not in found:
            found[match.index[0]] = symbol
            todo.append(match.index[0])
    return found


def canonical(symbol, renames):
    seen = set()
    while symbol in renames and symbol not in seen:
        seen.add(symbol)
        symbol = renames[symbol]
    return symbol


def link(prices, renames):
    """Put every old name's rows under the current name."""
    out = prices.copy()
    out["old"] = out["symbol"].isin(renames)
    out["symbol"] = out["symbol"].map(lambda s: canonical(s, renames))
    out = out.sort_values(["symbol", "date", "old"], kind="stable").drop_duplicates(["symbol", "date"])
    return out.drop(columns="old").reset_index(drop=True)


def fill_gaps(prices, second, calendar, actions=None, tolerance=0.01):
    """Add days the first source lacks, taken from a second one and moved to the first's price level.

    A day is filled only between a share's own first and last trades, and only when both sources
    agree on the scale on the days either side, allowing for any split or bonus in between (the
    second source is split-adjusted, the first is not). Returns (prices with a `filled` flag, report).
    """
    calendar = pd.DatetimeIndex(calendar)
    out, report = [prices.assign(filled=False)], []
    extra = {symbol: group.set_index("date").sort_index() for symbol, group in second.groupby("symbol")}
    for symbol, group in prices.groupby("symbol"):
        if symbol not in extra:
            continue
        other = extra[symbol]
        own = group.set_index("date").sort_index()
        events = [] if actions is None else [
            (a.date, a.factor) for a in actions[actions["symbol"] == symbol].itertuples()
            if a.kind in ("bonus", "split") and pd.notna(a.factor)]
        inside = calendar[(calendar > own.index[0]) & (calendar < own.index[-1])]
        missing = inside.difference(own.index).intersection(other.index)
        for day in missing:
            before, after = own.index[own.index < day][-1], own.index[own.index > day][0]
            # Express both sides as the scale that applies on `before`.
            since = lambda end: np.prod([f for d, f in events if before < d <= end])
            scales = [own.at[d, "close"] / other.at[d, "close"] * since(d)
                      for d in (before, after) if d in other.index]
            if not scales or max(scales) / min(scales) - 1 > tolerance:
                report.append((symbol, day, "gap_sources_disagree", np.nan))
                continue
            row = other.loc[day]
            if not (row["open"] > 0 and row["close"] > 0):
                continue
            scale = scales[0] / since(day)
            values = {c: row[c] * scale for c in ("open", "high", "low", "close")}
            out.append(pd.DataFrame([{"date": day, "symbol": symbol, **values,
                                      "volume": row["volume"] / scale, "filled": True}]))
    joined = pd.concat(out, ignore_index=True).sort_values(["symbol", "date"]).reset_index(drop=True)
    return joined, pd.DataFrame(report, columns=["symbol", "date", "kind", "value"])


# ---------------------------------------------------------------- corporate actions

DIVIDEND = r"\bdiv(?!is)"  # "Sub-Division" is a split, not a dividend


def dividend_amount(text, face=None):
    """Rupees a share, adding every amount the announcement names. None if it names none."""
    total, found = 0.0, False
    for part in re.split(r"/(?!-)|\band\b", re.sub(r"\([^)]*\)", " ", str(text)), flags=re.I):
        if not re.search(DIVIDEND, part, re.I):
            continue
        amounts = re.findall(r"\bR[se]\b\.?\s*-?\s*(\d+(?:\.\d+)?)", part, re.I)
        if not amounts:  # written without a rupee sign: "- 14.50 Per Share", "12.50/-", "Dividend 3 Per Share"
            amounts = (re.findall(r"-\s*(\d+(?:\.\d+)?)\s*per\s*sh", part, re.I)
                       or re.findall(r"(\d+(?:\.\d+)?)\s*/-", part)
                       or re.findall(r"div\w*\s+(\d+(?:\.\d+)?)\s*per\s*sh", part, re.I))
        if not amounts and face:
            amounts = [float(p) * float(face) / 100 for p in re.findall(r"(\d+(?:\.\d+)?)\s*%", part)]
        total += sum(float(a) for a in amounts)
        found = found or bool(amounts)
    return round(total, 4) if found else None


def share_factor(kind, ratio, purpose):
    """Shares held after the event for each one held before. None if it cannot be told."""
    text = str(purpose)
    pair = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*", str(ratio))
    if kind == "BONUS":
        if re.search("debenture|preference", text, re.I):
            return None
        pair = pair or re.search(r"bonus\D*?(\d+)\s*:\s*(\d+)", text, re.I)
        return (float(pair[1]) + float(pair[2])) / float(pair[2]) if pair else None
    pair = pair or re.search(
        r"R[se]\.?\s*(\d+(?:\.\d+)?)\s*(?:/-)?\s*(?:per\s+share\s*)?to\s*R[se]\.?\s*(\d+(?:\.\d+)?)",
        text, re.I)
    return float(pair[1]) / float(pair[2]) if pair else None


def rights_terms(purpose, face):
    """(new shares, held shares, price of a new share), or None."""
    text = str(purpose)
    pair = re.search(r"rights\D*?(\d+)\s*:\s*(\d+)", text, re.I)
    premium = re.search(r"premium\D*?(\d+(?:\.\d+)?)", text, re.I)
    if not pair or not (premium or re.search(r"at par", text, re.I)):
        return None
    price = float(face or 0) + (float(premium[1]) if premium else 0.0)
    return float(pair[1]), float(pair[2]), price


ACTION_COLUMNS = ["date", "symbol", "kind", "factor", "cash", "new", "held", "price", "text"]
KINDS = {"dividend": DIVIDEND, "bonus": r"\bbonus", "split": r"spli?t|sub-?\s*division",
         "rights": r"\brights\b", "demerger": r"de-?merger|demerge"}


def parse_actions(raw, renames):
    """One row per share, ex-date and kind of event, read from the announcement text."""
    rows = []
    raw = raw[raw["Series"].isin(SERIES)]
    for r in raw.itertuples(index=False):
        text = str(r.Purpose)
        face = pd.to_numeric(r.Face_Value, errors="coerce")
        face = None if pd.isna(face) else float(face)
        for kind, pattern in KINDS.items():
            if not (re.search(pattern, text, re.I) or r.Action_Type == kind.upper()):
                continue
            row = dict.fromkeys(ACTION_COLUMNS)
            row.update(date=pd.Timestamp(r.Ex_Date), symbol=canonical(r.Symbol, renames), kind=kind, text=text)
            ratio = r.Ratio_or_Amount if r.Action_Type == kind.upper() else None
            if kind == "dividend":
                row["cash"] = dividend_amount(text, face)
            elif kind in ("bonus", "split"):
                row["factor"] = share_factor(kind.upper(), ratio, text)
            elif kind == "rights":
                terms = rights_terms(text, face)
                if terms:
                    row["new"], row["held"], row["price"] = terms
            rows.append(row)
    out = pd.DataFrame(rows, columns=ACTION_COLUMNS)
    return out.drop_duplicates(["date", "symbol", "kind"]).sort_values(["symbol", "date"]).reset_index(drop=True)


def adjust(prices, actions):
    """Add returns and adjusted prices for one share. Only past events affect any row."""
    p = prices.sort_values("date").reset_index(drop=True).copy()
    close, opening = p["close"].to_numpy(float), p["open"].to_numpy(float)
    factor, cash, bad = np.ones(len(p)), np.zeros(len(p)), np.zeros(len(p), bool)
    mine = actions[actions["symbol"] == p["symbol"].iloc[0]]
    days = p["date"].to_numpy()
    for a in mine.itertuples(index=False):
        i = int(np.searchsorted(days, np.datetime64(a.date)))
        if i <= 0 or i >= len(p):
            continue
        before = close[i - 1]
        if a.kind == "dividend" and pd.notna(a.cash):
            cash[i] += a.cash
        elif a.kind in ("bonus", "split") and pd.notna(a.factor):
            factor[i] *= a.factor
        elif a.kind == "rights" and pd.notna(a.price) and a.price < before:
            ex_price = (a.held * before + a.new * a.price) / (a.held + a.new)
            factor[i] *= before / ex_price
        elif a.kind == "demerger":
            # Normally the open already excludes the demerged business. If the price then moves more
            # than 25% that day, the open was still the old price: use the close and give up the day.
            bad[i] = abs(close[i] / opening[i] - 1) > 0.25
            ex_price = close[i] if bad[i] else opening[i]
            if ex_price < before:
                factor[i] *= before / ex_price
    p["bad_open"] = bad
    p.loc[bad, ["open", "high", "low"]] = p.loc[bad, ["close", "close", "close"]].to_numpy()
    previous = np.r_[np.nan, close[:-1]]
    p["factor"], p["dividend"] = factor, cash
    p["price_ret"] = factor * close / previous - 1
    p["ret"] = (factor * close + cash) / previous - 1
    scale = np.cumprod(1 + np.nan_to_num(p["ret"].to_numpy())) * close[0] / close
    for column in ("open", "high", "low", "close"):
        p["adj_" + column] = p[column] * scale
    p["adj_volume"] = p["volume"] / np.cumprod(factor)
    return p


def build_panel(prices, actions):
    return pd.concat([adjust(group, actions) for _, group in prices.groupby("symbol", sort=True)],
                     ignore_index=True)


# ---------------------------------------------------------------- membership and checks

def members(spells, date):
    date = pd.Timestamp(date)
    live = spells[(spells["start"] <= date) & (spells["end"].isna() | (spells["end"] > date))]
    return sorted(live["symbol"])


def member_mask(panel, spells):
    """True where the share was in the index on that row's date."""
    mask = np.zeros(len(panel), bool)
    for s in spells.itertuples(index=False):
        end = pd.Timestamp.max if pd.isna(s.end) else s.end
        mask |= ((panel["symbol"] == s.symbol) & (panel["date"] >= s.start) & (panel["date"] < end)).to_numpy()
    return mask


def check_prices(panel, calendar, actions, jump=0.25):
    """Report gaps and unexplained jumps. Reports only: nothing is repaired or filled."""
    issues = []
    known = {symbol: group["date"].to_numpy() for symbol, group in actions.groupby("symbol")}
    calendar = pd.DatetimeIndex(calendar)
    for symbol, group in panel.groupby("symbol"):
        group = group.sort_values("date")
        inside = calendar[(calendar >= group["date"].iloc[0]) & (calendar <= group["date"].iloc[-1])]
        for day in inside.difference(pd.DatetimeIndex(group["date"])):
            issues.append((symbol, day, "missing_day", np.nan))
        move = group["open"].to_numpy() / np.r_[np.nan, group["close"].to_numpy()[:-1]] - 1
        for i in np.flatnonzero(np.abs(np.nan_to_num(move)) > jump):
            day, before = group["date"].iloc[i], group["date"].iloc[i - 1]
            dates = known.get(symbol, np.array([], "datetime64[ns]"))
            if not ((dates > np.datetime64(before)) & (dates <= np.datetime64(day))).any():
                issues.append((symbol, day, "jump_without_action", move[i]))
    return pd.DataFrame(issues, columns=["symbol", "date", "kind", "value"])
