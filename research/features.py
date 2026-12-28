"""Indicators from adjusted prices. A row for day t uses only that day and earlier ones.

Every column is a ratio or a bounded number, so shares at different price levels can be compared.
"""
import numpy as np
import pandas as pd

SHARE = ["sma_20", "sma_50", "sma_200", "ema_20", "wma_20", "rsi_14", "macd", "macd_hist", "boll_b",
         "boll_width", "atr_14", "adx_14", "stoch_k", "stoch_d", "obv_20", "roc_10", "vol_20", "vol_60",
         "rel_21", "rel_63", "rel_126", "rel_252", "beta_60", "beta_252", "corr_60", "volume_mom",
         "dd_63", "dd_252", "mom_5", "mom_21", "mom_63", "mom_126", "mom_252", "mom_12_1",
         "gap", "overnight_20", "intraday_20", "adv_20"]
MARKET = ["mkt_ret_21", "mkt_ret_126", "mkt_vol_21", "mkt_sma_200", "rate"]
ALL = SHARE + MARKET


def wilder(x, n):
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close, n=14):
    change = close.diff()
    gain, loss = wilder(change.clip(lower=0), n), wilder(-change.clip(upper=0), n)
    return 100 * gain / (gain + loss)


def atr(high, low, close, n=14):
    previous = close.shift()
    true_range = pd.concat([high - low, (high - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
    return wilder(true_range, n)


def adx(high, low, close, n=14):
    up, down = high.diff(), -low.diff()
    plus = up.where((up > down) & (up > 0), 0.0)
    minus = down.where((down > up) & (down > 0), 0.0)
    scale = atr(high, low, close, n)
    di_plus, di_minus = 100 * wilder(plus, n) / scale, 100 * wilder(minus, n) / scale
    total = di_plus + di_minus
    return wilder((100 * (di_plus - di_minus).abs() / total.where(total > 0)).fillna(0), n)


def one_share(g, tri):
    """All share indicators for one share, rows in date order."""
    close, high, low = g["adj_close"], g["adj_high"], g["adj_low"]
    opening, volume, ret = g["adj_open"], g["adj_volume"], g["ret"]
    index = pd.Series(tri.reindex(g["date"]).to_numpy(), index=g.index)
    out = {}
    for n in (20, 50, 200):
        out[f"sma_{n}"] = close / close.rolling(n).mean() - 1
    out["ema_20"] = close / close.ewm(span=20, adjust=False, min_periods=20).mean() - 1
    weights = np.arange(1, 21) / 210
    out["wma_20"] = close / close.rolling(20).apply(lambda v: v @ weights, raw=True) - 1
    out["rsi_14"] = rsi(close)
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    line = fast - slow
    out["macd"] = line / close
    out["macd_hist"] = (line - line.ewm(span=9, adjust=False, min_periods=9).mean()) / close
    mean, sd = close.rolling(20).mean(), close.rolling(20).std()
    out["boll_b"] = (close - (mean - 2 * sd)) / (4 * sd.where(sd > 0))
    out["boll_width"] = 4 * sd / mean
    out["atr_14"] = atr(high, low, close) / close
    out["adx_14"] = adx(high, low, close)
    bottom, top = low.rolling(14).min(), high.rolling(14).max()
    out["stoch_k"] = 100 * (close - bottom) / (top - bottom).where(top > bottom)
    out["stoch_d"] = out["stoch_k"].rolling(3).mean()
    obv = (np.sign(close.diff()).fillna(0) * volume).cumsum()
    out["obv_20"] = obv.diff(20) / volume.rolling(20).sum()
    out["roc_10"] = close / close.shift(10) - 1
    for n in (20, 60):
        out[f"vol_{n}"] = ret.rolling(n).std() * np.sqrt(252)
    for n in (21, 63, 126, 252):
        out[f"rel_{n}"] = (close / close.shift(n) - 1) - (index / index.shift(n) - 1)
    market = index / index.shift() - 1
    own = ret.where(market.notna())
    market = market.where(own.notna())
    for n in (60, 252):
        out[f"beta_{n}"] = own.rolling(n, min_periods=n * 9 // 10).cov(market) / market.rolling(
            n, min_periods=n * 9 // 10).var()
    out["corr_60"] = own.rolling(60, min_periods=54).corr(market)
    out["volume_mom"] = volume.rolling(20).mean() / volume.rolling(120).mean() - 1
    for n in (63, 252):
        out[f"dd_{n}"] = close / close.rolling(n).max() - 1
    for n in (5, 21, 63, 126, 252):
        out[f"mom_{n}"] = close / close.shift(n) - 1
    out["mom_12_1"] = close.shift(21) / close.shift(252) - 1
    out["gap"] = opening / close.shift() - 1
    out["overnight_20"] = out["gap"].rolling(20).mean()
    out["intraday_20"] = (close / opening - 1).rolling(20).mean()
    out["adv_20"] = (g["close"] * g["volume"]).rolling(20).mean()  # rupees traded a day
    return pd.DataFrame(out, index=g.index)


def market_features(bench):
    b = bench.set_index("date")
    tri = b["tri"].dropna()
    out = pd.DataFrame(index=b.index)
    out["mkt_ret_21"] = tri / tri.shift(21) - 1
    out["mkt_ret_126"] = tri / tri.shift(126) - 1
    out["mkt_vol_21"] = (tri / tri.shift() - 1).rolling(21).std() * np.sqrt(252)
    out["mkt_sma_200"] = tri / tri.rolling(200).mean() - 1
    out["rate"] = b["rate"]
    return out.reset_index()


def compute(panel, bench):
    panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)
    tri = bench.set_index("date")["tri"]
    parts = [one_share(group, tri) for _, group in panel.groupby("symbol", sort=False)]
    out = pd.concat([panel[["date", "symbol", "member"]], pd.concat(parts)], axis=1)
    return out.merge(market_features(bench), on="date", how="left").replace([np.inf, -np.inf], np.nan)
