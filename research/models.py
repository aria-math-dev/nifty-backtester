"""Model families, the search over their settings, and the experiment log.

Every choice is made on years inside the training window. The test year is predicted once.
"""
import json
import logging
import time
import warnings
from pathlib import Path

import lightgbm
import numpy as np
import optuna
import xgboost
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from research import features, stats

SEED = 42
ROUNDS, PATIENCE = 400, 30
FEATURES = features.ALL
log = logging.getLogger("research.models")
optuna.logging.set_verbosity(optuna.logging.WARNING)


def _linear(estimator):
    # The fill values and scales are learned from the training rows alone.
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(), estimator)


def _ridge(p):
    return _linear(Ridge(alpha=p["alpha"]))


def _logistic(p):
    return _linear(LogisticRegression(C=p["C"], max_iter=3000))


def _forest(p):
    return RandomForestRegressor(n_estimators=100, max_depth=p["max_depth"], min_samples_leaf=p["leaf"],
                                 max_features=0.3, n_jobs=2, random_state=SEED)


def _xgboost(p):
    return xgboost.XGBRegressor(
        n_estimators=p.get("rounds", ROUNDS), max_depth=p["max_depth"], learning_rate=p["learning_rate"],
        min_child_weight=p["min_child"], reg_lambda=p["reg_lambda"], subsample=0.8, colsample_bytree=0.6,
        early_stopping_rounds=None if "rounds" in p else PATIENCE, n_jobs=2, random_state=SEED)


def _lightgbm(p):
    return lightgbm.LGBMRegressor(
        n_estimators=p.get("rounds", ROUNDS), num_leaves=p["leaves"], learning_rate=p["learning_rate"],
        min_child_samples=p["min_child"], reg_lambda=p["reg_lambda"], subsample=0.8, subsample_freq=1,
        colsample_bytree=0.6, random_state=SEED, n_jobs=2, deterministic=True, force_col_wise=True, verbose=-1)


def _boost_space(t, **extra):
    return {"learning_rate": t.suggest_float("learning_rate", 0.01, 0.1, log=True),
            "reg_lambda": t.suggest_float("reg_lambda", 1.0, 100.0, log=True), **extra}


FAMILIES = {
    # name: (target, builder, search space, trials)
    "ridge": ("excess", _ridge, lambda t: {"alpha": t.suggest_float("alpha", 1.0, 3000.0, log=True)}, 6),
    "logistic": ("beat", _logistic, lambda t: {"C": t.suggest_float("C", 1e-4, 1.0, log=True)}, 5),
    "forest": ("excess", _forest, lambda t: {"max_depth": t.suggest_int("max_depth", 3, 8),
                                             "leaf": t.suggest_int("leaf", 50, 600, log=True)}, 4),
    "xgboost": ("excess", _xgboost, lambda t: _boost_space(
        t, max_depth=t.suggest_int("max_depth", 2, 4),
        min_child=t.suggest_int("min_child", 50, 500, log=True)), 8),
    "lightgbm": ("excess", _lightgbm, lambda t: _boost_space(
        t, leaves=t.suggest_int("leaves", 4, 31, log=True),
        min_child=t.suggest_int("min_child", 100, 1000, log=True)), 8),
    "downside": ("down", _logistic, lambda t: {"C": t.suggest_float("C", 1e-4, 1.0, log=True)}, 5),
}
BOOSTED = {"xgboost", "lightgbm"}
RANKERS = [name for name in FAMILIES if name != "downside"]  # these put shares in order


def _fit(name, params, x, y, train, valid=None):
    """Fit on the training rows that have a target; boosting may stop early on `valid`."""
    train = train[np.isfinite(y[train])]
    if len(train) < 100:
        raise ValueError(f"only {len(train)} training rows with a known outcome")
    model = FAMILIES[name][1](params)
    if name in BOOSTED and "rounds" not in params and valid is not None:
        valid = valid[np.isfinite(y[valid])]
        if name == "lightgbm":
            model.fit(x[train], y[train], eval_X=x[valid], eval_y=y[valid],
                      callbacks=[lightgbm.early_stopping(PATIENCE, verbose=False)])
            return model, int(model.best_iteration_ or ROUNDS)
        model.fit(x[train], y[train], eval_set=[(x[valid], y[valid])], verbose=False)
        return model, int(model.best_iteration) + 1
    model.fit(x[train], y[train])
    return model, None


def _predict(name, model, x):
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="X does not have valid feature names")
        return model.predict_proba(x)[:, 1] if FAMILIES[name][0] != "excess" else model.predict(x)


def mean_ic(rows, index, scores, horizon):
    ic = stats.daily_ic(rows["date"].to_numpy()[index], scores, rows[f"fwd_{horizon}"].to_numpy()[index])
    return float(ic.mean()) if len(ic) else np.nan


def target_values(rows, name, horizon):
    target = FAMILIES[name][0]
    return rows["down" if target == "down" else f"{target}_{horizon}"].to_numpy(float)


def skill(rows, name, index, scores, horizon):
    """What a setting is chosen on: ranking skill, or for the downside model, ROC area."""
    if FAMILIES[name][0] != "down":
        return mean_ic(rows, index, scores, horizon)
    truth = rows["down"].to_numpy(float)[index]
    keep = np.isfinite(truth)
    return float(roc_auc_score(truth[keep], scores[keep]))


def platt(scores, outcomes):
    """Probability calibration: a logistic curve from raw probability to how often it happened."""
    keep = np.isfinite(outcomes)
    logit = np.log(np.clip(scores, 1e-6, 1 - 1e-6) / (1 - np.clip(scores, 1e-6, 1 - 1e-6)))
    curve = LogisticRegression(C=1e6).fit(logit[keep, None], outcomes[keep])
    return lambda s: curve.predict_proba(
        np.log(np.clip(s, 1e-6, 1 - 1e-6) / (1 - np.clip(s, 1e-6, 1 - 1e-6)))[:, None])[:, 1]


def importance(rows, name, model, valid, horizon, seed=SEED):
    """Drop in validation IC when one indicator is shuffled."""
    x = rows[FEATURES].to_numpy(float)[valid]
    base = mean_ic(rows, valid, _predict(name, model, x), horizon)
    rng = np.random.default_rng(seed)
    drops = {}
    for j, column in enumerate(FEATURES):
        shuffled = x.copy()
        shuffled[:, j] = rng.permutation(shuffled[:, j])
        drops[column] = base - mean_ic(rows, valid, _predict(name, model, shuffled), horizon)
    return drops


def fit_fold(rows, fold, name, horizon, trials, log_path, version="", explain=False):
    """Search settings on the inner years, refit on the whole training window, predict the test year.

    Returns None if every trial failed. Each trial, failed or not, is appended to `log_path`.
    """
    x = rows[FEATURES].to_numpy(float)
    y = target_values(rows, name, horizon)
    _, _, space, _ = FAMILIES[name]
    log_path = Path(log_path)

    def record(**entry):
        with log_path.open("a") as out:
            out.write(json.dumps({"fold": fold.name, "horizon": horizon, "model": name,
                                  "version": version, "seed": SEED, **entry}) + "\n")

    def objective(trial):
        params, started = space(trial), time.monotonic()
        try:
            if not fold.inner:
                raise ValueError("no earlier year to validate on")
            ics, rounds = [], []
            for train, valid in fold.inner:
                model, stopped = _fit(name, params, x, y, train, valid)
                ics.append(skill(rows, name, valid, _predict(name, model, x[valid]), horizon))
                rounds.append(stopped)
            score = float(np.mean(ics))
            if not np.isfinite(score):
                raise ValueError("validation score is not a number")
        except Exception as error:
            record(params=params, status="failed", error=f"{type(error).__name__}: {error}")
            raise
        if name in BOOSTED:
            trial.set_user_attr("rounds", int(np.median(rounds)))
        trial.set_user_attr("inner_ic", ics)
        record(params=params, status="ok", inner_ic=[round(v, 5) for v in ics], mean_ic=round(score, 5),
               rounds=trial.user_attrs.get("rounds"), seconds=round(time.monotonic() - started, 2))
        return score

    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=SEED))
    study.optimize(objective, n_trials=trials, catch=(Exception,))
    done = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    if not done:
        log.warning("%s %s h=%d: every trial failed", fold.name, name, horizon)
        return None
    best = study.best_trial
    params = dict(best.params)
    if name in BOOSTED:
        params["rounds"] = max(best.user_attrs["rounds"], 1)
    model, _ = _fit(name, params, x, y, fold.train)
    result = {"params": params, "inner_ic": best.user_attrs["inner_ic"], "model": model,
              "test_scores": _predict(name, model, x[fold.test]),
              "trial_ics": [t.value for t in done]}

    # Predictions on the inner years with the chosen settings, for calibration and importance.
    last_train, last_valid = fold.inner[-1]
    if FAMILIES[name][0] != "excess":
        seen, truth = [], []
        for train, valid in fold.inner:
            inner_model, _ = _fit(name, params, x, y, train)
            seen.append(_predict(name, inner_model, x[valid]))
            truth.append(y[valid])
        calibrate = platt(np.concatenate(seen), np.concatenate(truth))
        result["probabilities"] = calibrate(result["test_scores"])
    if explain:
        inner_model, _ = _fit(name, params, x, y, last_train)
        result["importance"] = importance(rows, name, inner_model, last_valid, horizon)
    return result
