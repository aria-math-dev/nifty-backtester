"""Performance, ranking skill, and the checks that ask whether a result is luck."""
import numpy as np
import pandas as pd
from scipy.stats import kurtosis, norm, skew

YEAR = 252


def daily_ic(day, scores, outcomes):
    """Rank correlation between score and outcome, one number per day."""
    frame = pd.DataFrame({"day": np.asarray(day), "s": np.asarray(scores), "o": np.asarray(outcomes)})
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
    ranks = frame.groupby("day")[["s", "o"]].rank()
    ranks["day"] = frame["day"]
    ranks[["s", "o"]] -= ranks.groupby("day")[["s", "o"]].transform("mean")
    sums = pd.DataFrame({"so": ranks.s * ranks.o, "ss": ranks.s ** 2, "oo": ranks.o ** 2,
                         "day": ranks.day}).groupby("day").sum()
    ic = sums.so / np.sqrt(sums.ss * sums.oo)
    ic[(sums.ss == 0) & (sums.oo > 0)] = 0.0  # the same score for everyone ranks nothing
    return ic.replace([np.inf, -np.inf], np.nan).dropna()


def ic_summary(ic, horizon):
    """Mean daily IC. The t statistic counts one independent observation per `horizon` days."""
    ic = pd.Series(ic).dropna()
    periods = len(ic) // horizon
    spread = ic.std()
    t = ic.mean() / spread * np.sqrt(periods) if periods > 1 and spread > 0 else np.nan
    return {"mean_ic": float(ic.mean()), "ic_std": float(spread), "t": float(t),
            "independent_periods": int(periods), "share_positive": float((ic > 0).mean())}


def block_indices(length, block, draws, seed):
    """Circular block bootstrap: rows of positions, each row one resampled history."""
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, length, (draws, -(-length // block)))
    return ((starts[:, :, None] + np.arange(block)) % length).reshape(draws, -1)[:, :length]


def bootstrap_ci(values, statistic, block=20, draws=2000, seed=1, level=0.95):
    """Interval for `statistic` of one series, or of the rows of a two-column array taken together."""
    values = np.asarray(values, float)
    if not len(values) or not np.isfinite(values).all():
        return float("nan"), float("nan")
    results = [statistic(values[i]) for i in block_indices(len(values), block, draws, seed)]
    tail = (1 - level) / 2
    return float(np.quantile(results, tail)), float(np.quantile(results, 1 - tail))


def sharpe(excess):
    excess = np.asarray(excess, float)
    spread = excess.std(ddof=1)
    return float(excess.mean() / spread * np.sqrt(YEAR)) if spread > 0 else 0.0


def deflated_sharpe(excess, trial_sharpes):
    """Probability that the true Sharpe beats the best one expected from luck alone.

    Bailey and Lopez de Prado (2014). `trial_sharpes` are the daily (not annualised) Sharpe
    ratios of everything that was tried.
    """
    r = np.asarray(excess, float)
    ratio = r.mean() / r.std(ddof=1)
    trials = np.asarray(trial_sharpes, float)
    bar, n = 0.0, len(trials)
    if n > 1:
        euler = 0.5772156649
        bar = trials.std(ddof=1) * ((1 - euler) * norm.ppf(1 - 1 / n) + euler * norm.ppf(1 - 1 / (n * np.e)))
    spread = 1 - skew(r) * ratio + (kurtosis(r, fisher=False) - 1) / 4 * ratio ** 2
    return float(norm.cdf((ratio - bar) * np.sqrt(len(r) - 1) / np.sqrt(spread)))


def reality_check(excess, block=20, draws=2000, seed=1):
    """White's reality check: chance that the best of many strategies did this well by luck.

    `excess` has one column per strategy: daily return minus the benchmark's.
    """
    x = np.asarray(excess, float)
    means = x.mean(axis=0)
    best = means.max()
    luck = np.array([(x[i].mean(axis=0) - means).max() for i in block_indices(len(x), block, draws, seed)])
    return float((np.sum(luck >= best) + 1) / (draws + 1))


def performance(equity, rate):
    """Figures for one daily equity series. `rate` is the annual risk-free rate on each date."""
    equity = pd.Series(equity).astype(float)
    returns = equity.pct_change().dropna()
    excess = returns - rate.reindex(returns.index).fillna(0) / YEAR
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    total = equity.iloc[-1] / equity.iloc[0] - 1
    drawdown = 1 - equity / equity.cummax()
    peaks = equity.index[drawdown <= 1e-12]
    gaps = [(b - a).days for a, b in zip(peaks[:-1], peaks[1:]) if len(equity[a:b]) > 2]
    if drawdown.iloc[-1] > 1e-12:
        gaps.append((equity.index[-1] - peaks[-1]).days)
    cagr = (1 + total) ** (1 / years) - 1 if years > 0 and total > -1 else np.nan
    downside = np.sqrt(np.mean(np.minimum(excess, 0) ** 2))
    worst = np.sort(returns.to_numpy())[: max(1, int(len(returns) * 0.05))]
    gains, losses = returns[returns > 0].sum(), -returns[returns < 0].sum()
    moved = returns[returns != 0]
    return {
        "total_return": float(total), "cagr": float(cagr),
        "volatility": float(returns.std() * np.sqrt(YEAR)), "sharpe": sharpe(excess),
        "sortino": float(excess.mean() / downside * np.sqrt(YEAR)) if downside > 0 else 0.0,
        "max_drawdown": float(drawdown.max()), "recovery_days": int(max(gaps, default=0)),
        "calmar": float(cagr / drawdown.max()) if drawdown.max() > 0 else 0.0,
        "var95": float(-np.quantile(returns, 0.05)), "cvar95": float(-worst.mean()),
        "worst_day": float(-returns.min()), "win_rate": float((moved > 0).mean()) if len(moved) else 0.0,
        "profit_factor": float(gains / losses) if losses > 0 else np.inf,
    }


def relative(equity, benchmark, rate):
    """Beta, alpha and tracking figures against a benchmark over the same days."""
    both = pd.concat([equity, benchmark], axis=1, keys=["s", "b"], sort=True).dropna().pct_change().dropna()
    daily = rate.reindex(both.index).fillna(0) / YEAR
    own, market = both["s"] - daily, both["b"] - daily
    variance = market.var()
    beta = own.cov(market) / variance if variance > 0 else 0.0
    active = both["s"] - both["b"]
    tracking = active.std() * np.sqrt(YEAR)
    return {"beta": float(beta), "alpha": float((own.mean() - beta * market.mean()) * YEAR),
            "tracking_error": float(tracking),
            "information_ratio": float(active.mean() * YEAR / tracking) if tracking > 1e-12 else 0.0}
