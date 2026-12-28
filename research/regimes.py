"""Market regimes known at each close: simple rules, and a two-state hidden Markov model."""
import logging
import warnings

import numpy as np
import pandas as pd
from hmmlearn.hmm import GaussianHMM
from scipy.stats import norm

SEED, BAND = 42, 0.02
FIRST_FIT = 500  # days of history before the fitted model says anything
logging.getLogger("hmmlearn").setLevel(logging.ERROR)


def rules(close):
    """bull / bear / sideways from the 200-day average and six-month return; high or low volatility."""
    returns = close.pct_change()
    average = close.rolling(200).mean()
    half_year = close.pct_change(126)
    trend = pd.Series("sideways", index=close.index)
    trend[(close > average) & (half_year > BAND)] = "bull"
    trend[(close < average) & (half_year < -BAND)] = "bear"
    vol = returns.rolling(21).std()
    typical = vol.rolling(756, min_periods=252).median()
    level = pd.Series(np.where(vol > typical, "high", "low"), index=close.index)
    return pd.DataFrame({"trend": trend, "vol": level})


def _filtered(model, x):
    """P(state today | observations up to today). The library's own probabilities also look ahead."""
    spreads = np.sqrt(np.array([np.diag(c) for c in model.covars_]))
    likelihood = np.array([norm.pdf(x, m, s).prod(axis=1) for m, s in zip(model.means_, spreads)]).T
    out, belief = np.empty_like(likelihood), model.startprob_
    for i, row in enumerate(likelihood):
        belief = (belief @ model.transmat_ if i else belief) * row
        total = belief.sum()
        belief = belief / total if total > 0 else np.full(len(row), 1 / len(row))
        out[i] = belief
    return out


def turbulence(close):
    """Chance of being in the volatile state, refitted each year on the years before it."""
    returns = close.pct_change()
    x = pd.DataFrame({"r": returns, "v": np.log(returns.rolling(10).std())}).replace(-np.inf, np.nan).dropna()
    out = pd.Series(np.nan, index=close.index)
    for year in sorted(set(x.index.year)):
        train = x[x.index.year < year]
        if len(train) < FIRST_FIT:
            continue
        mean, spread = train.mean(), train.std()
        model = GaussianHMM(2, covariance_type="diag", n_iter=100, random_state=SEED)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", category=DeprecationWarning, module="hmmlearn")
            model.fit(((train - mean) / spread).to_numpy())
        wild = int(np.argmax([c[0, 0] if c.ndim == 2 else c[0] for c in model.covars_]))
        upto = x[x.index.year <= year]
        chance = _filtered(model, ((upto - mean) / spread).to_numpy())[:, wild]
        now = upto.index.year == year
        out.loc[upto.index[now]] = chance[now]
    return out


def exposure(close, method):
    """Share of the book to keep invested: half in a bear or turbulent market."""
    if method == "rules":
        return pd.Series(np.where(rules(close)["trend"] == "bear", 0.5, 1.0), index=close.index)
    return 1 - 0.5 * turbulence(close).fillna(0)
