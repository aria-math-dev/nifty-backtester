"""Made-up markets for tests. Nothing here is real data."""
import numpy as np
import pandas as pd


def market(days=400, symbols=("AAA", "BBB", "CCC"), seed=7, start="2015-01-01"):
    """(panel, benchmarks) shaped like the built tables, from a seeded random walk."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=days)
    index_ret = rng.normal(0.0004, 0.01, days)
    frames = []
    for i, symbol in enumerate(symbols):
        ret = 0.8 * index_ret + rng.normal(0.0001 * i, 0.012, days)
        close = 100 * np.cumprod(1 + ret)
        opening = np.r_[100, close[:-1]] * (1 + rng.normal(0, 0.003, days))
        frames.append(pd.DataFrame({
            "date": dates, "symbol": symbol, "open": opening, "close": close,
            "high": np.maximum(opening, close) * 1.004, "low": np.minimum(opening, close) * 0.996,
            "volume": rng.integers(100_000, 1_000_000, days).astype(float), "ret": ret, "price_ret": ret,
            "factor": 1.0, "dividend": 0.0, "member": True, "filled": False, "bad_open": False}))
    panel = pd.concat(frames, ignore_index=True)
    for column in ("open", "high", "low", "close", "volume"):
        panel["adj_" + column] = panel[column]
    tri = 1000 * np.cumprod(1 + index_ret)
    bench = pd.DataFrame({"date": dates, "tri": tri, "index_open": np.r_[1000, tri[:-1]],
                          "index_close": tri, "rate": 0.065})
    return panel, bench
