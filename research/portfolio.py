"""Turns model scores into target weights. Only returns up to the signal date are used."""
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.covariance import ledoit_wolf

SCHEMES = ("equal", "inverse_vol", "risk_parity", "min_variance", "mean_variance")
LOOKBACK, MIN_HISTORY = 252, 60
ASSUMED_IC, RISK_AVERSION = 0.05, 5.0  # only for mean_variance; fixed in advance


def covariance(past):
    return ledoit_wolf(np.nan_to_num(past.to_numpy(float)))[0]


def pick(scores, past, sectors, config):
    """The best-ranked names, skipping near-copies and crowded sectors."""
    order = sorted(scores.dropna().index, key=lambda name: (-scores[name], name))
    corr = past.corr() if config["max_corr"] < 1 else None
    per_sector = max(1, int(config["max_sector"] * config["top"] + 1e-9))
    chosen, held = [], {}
    for name in order:
        sector = sectors.get(name, name)
        if held.get(sector, 0) >= per_sector:
            continue
        if corr is not None and any(corr.at[name, other] > config["max_corr"] for other in chosen):
            continue
        chosen.append(name)
        held[sector] = held.get(sector, 0) + 1
        if len(chosen) == config["top"]:
            break
    return chosen


def cap(weights, groups, max_weight, max_sector):
    """Pushes weights inside both limits, handing the excess to names with room. The rest is cash."""
    w = np.asarray(weights, float).copy()
    budget = min(w.sum(), 1.0)
    members = [np.flatnonzero(groups == g) for g in np.unique(groups)]

    def clip():
        np.minimum(w, max_weight, out=w)
        for m in members:
            if w[m].sum() > max_sector:
                w[m] *= max_sector / w[m].sum()

    for _ in range(100):
        clip()
        short = budget - w.sum()
        room = w < max_weight - 1e-12
        for m in members:
            if w[m].sum() >= max_sector - 1e-12:
                room[m] = False
        if short < 1e-10 or not room.any():
            break
        share = w[room] if w[room].sum() > 0 else np.ones(room.sum())
        w[room] += short * share / share.sum()
    clip()
    return w


def risk_parity(cov):
    """Keep the fast update for ordinary cases. A hedge can have negative marginal risk."""
    diagonal = np.diag(cov)
    if not np.isfinite(cov).all() or (diagonal < 0).any():
        raise ValueError("invalid covariance")
    if (diagonal == 0).any():
        raise ValueError("risk parity requires positive variances")
    w = 1 / np.sqrt(diagonal)
    w /= w.sum()
    for _ in range(2000):
        contribution = w * (cov @ w)
        if contribution.max() - contribution.min() < 1e-10 * contribution.mean():
            break
        if (contribution <= 0).any():
            return coordinate_parity(cov)
        w *= np.sqrt(contribution.mean() / contribution)
        w /= w.sum()
    return w


def coordinate_parity(cov):
    """Solve x_i (C x)_i = 1 by positive quadratic roots, then normalise."""
    matrix = cov + np.eye(len(cov)) * np.max(np.diag(cov)) * 1e-10
    x = 1 / np.sqrt(np.diag(matrix))
    for _ in range(2000):
        for i, a in enumerate(np.diag(matrix)):
            b = matrix[i] @ x - a * x[i]
            root = np.hypot(b, 2 * np.sqrt(a))
            x[i] = 2 / (b + root) if b >= 0 else (root - b) / (2 * a)
        if np.max(np.abs(x * (matrix @ x) - 1)) < 1e-8:
            return x / x.sum()
    raise ValueError("risk parity failed to converge")


def optimise(objective, gradient, groups, max_weight, max_sector):
    """Long-only, inside both limits, as close to fully invested as the limits allow."""
    n = len(groups)
    members = [np.flatnonzero(groups == g) for g in np.unique(groups)]
    budget = min(1.0, sum(min(max_sector, max_weight * len(m)) for m in members))
    limits = [{"type": "eq", "fun": lambda w: w.sum() - budget}]
    limits += [{"type": "ineq", "fun": lambda w, m=m: max_sector - w[m].sum()} for m in members]
    start = cap(np.full(n, budget / n), groups, max_weight, max_sector)
    result = minimize(objective, start, jac=gradient, method="SLSQP", bounds=[(0, max_weight)] * n,
                      constraints=limits, options={"maxiter": 300, "ftol": 1e-12})
    return np.clip(result.x, 0, None) if result.success else start


def weights(scores, past, sectors, config):
    """Target weight for each chosen share. `scores` and `past` cover the day's candidates."""
    if config["scheme"] not in SCHEMES:
        raise ValueError("unknown weighting scheme")
    scores = scores[np.isfinite(scores)]
    if config["scheme"] in ("inverse_vol", "risk_parity"):
        window = past.tail(63) if config["scheme"] == "inverse_vol" else past
        vol = window[scores.index].std()
        scores = scores[np.isfinite(vol) & (vol > 1e-12)]
    chosen = pick(scores, past, sectors, config)
    if not chosen:
        return pd.Series(dtype=float)
    scheme, max_weight, max_sector = config["scheme"], config["max_weight"], config["max_sector"]
    groups = np.array([sectors.get(name, name) for name in chosen])
    n = len(chosen)
    needs_cov = scheme in ("risk_parity", "min_variance", "mean_variance") or config["vol_target"]
    cov = covariance(past[chosen]) * 252 if needs_cov else None

    if scheme == "equal":
        w = cap(np.full(n, 1 / n), groups, max_weight, max_sector)
    elif scheme == "inverse_vol":
        inverse = 1 / past[chosen].tail(63).std().to_numpy()
        w = cap(inverse / inverse.sum(), groups, max_weight, max_sector)
    elif scheme == "risk_parity":
        w = cap(risk_parity(cov), groups, max_weight, max_sector)
    elif scheme == "min_variance":
        w = optimise(lambda w: w @ cov @ w, lambda w: 2 * cov @ w, groups, max_weight, max_sector)
    else:
        spread = scores.std()
        z = (scores - scores.mean()) / spread if spread > 0 else scores * 0
        expected = ASSUMED_IC * np.sqrt(np.diag(cov)) * z[chosen].to_numpy()
        w = optimise(lambda w: RISK_AVERSION / 2 * w @ cov @ w - expected @ w,
                     lambda w: RISK_AVERSION * cov @ w - expected, groups, max_weight, max_sector)
    if not np.isfinite(w).all():
        raise ValueError("non-finite portfolio weights")
    w = cap(w, groups, max_weight, max_sector)

    if config["vol_target"]:
        risk = float(np.sqrt(w @ cov @ w))
        if risk > config["vol_target"]:
            w = w * config["vol_target"] / risk
    out = pd.Series(w, index=chosen)
    return out[out > 1e-6]


def targets(predictions, column, panel, sectors, config, exposure=None, downside=None):
    """One set of weights every `config["every"]` trading days, as rows of date, symbol, weight.

    `exposure` scales the whole book by date. `downside` names a column of fall probabilities;
    the fifth of shares most likely to fall hard are left out.
    """
    returns = panel.pivot(index="date", columns="symbol", values="ret")
    # Only materialise groups for the dates we will actually trade.
    by_day = predictions.groupby("date", sort=True)
    rows = []
    for date in sorted(by_day.indices)[::config["every"]]:
        day = by_day.get_group(date).set_index("symbol")
        scores = day[column]
        if downside is not None:
            scores = scores[~(day[downside] > day[downside].quantile(0.8))]
        past = returns.loc[:date, scores.index].tail(LOOKBACK)
        enough = past.notna().sum() >= min(MIN_HISTORY, len(past))
        past, scores = past.loc[:, enough], scores[enough]
        w = weights(scores, past, sectors, config)
        if exposure is not None:
            known = exposure.loc[:date]
            w = w * (known.iloc[-1] if len(known) else 1.0)
        if w.empty or w.sum() <= 1e-9:
            rows.append((date, "CASH", 0.0))
        else:
            rows.extend((date, name, float(value)) for name, value in w.items())
    return pd.DataFrame(rows, columns=["date", "symbol", "weight"])
