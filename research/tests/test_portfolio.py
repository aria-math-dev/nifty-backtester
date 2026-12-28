import unittest

import numpy as np
import pandas as pd

from research import portfolio

NAMES = [f"S{i}" for i in range(12)]


def history(seed=5, days=260, twin=False):
    rng = np.random.default_rng(seed)
    spread = np.linspace(0.008, 0.03, len(NAMES))  # S0 is calmest
    out = pd.DataFrame(rng.normal(0.0003, 1, (days, len(NAMES))) * spread, columns=NAMES)
    if twin:
        out["S1"] = out["S0"] + rng.normal(0, 0.0005, days)
    return out


def scores():
    return pd.Series(np.arange(len(NAMES), 0, -1.0), index=NAMES)  # S0 ranks first


SECTORS = {name: "bank" if i < 6 else f"other{i}" for i, name in enumerate(NAMES)}


class Construction(unittest.TestCase):
    def build(self, **changes):
        config = {"scheme": "equal", "top": 5, "max_weight": 0.3, "max_sector": 1.0, "max_corr": 1.01,
                  "vol_target": None, **changes}
        return portfolio.weights(scores(), history(), SECTORS, config)

    def test_equal_weight_holds_the_best_ranked(self):
        out = self.build()
        self.assertEqual(sorted(out.index), ["S0", "S1", "S2", "S3", "S4"])
        np.testing.assert_allclose(out, 0.2)

    def test_every_scheme_respects_the_caps_and_never_borrows(self):
        for scheme in portfolio.SCHEMES:
            out = self.build(scheme=scheme, max_weight=0.25, max_sector=0.4, top=8)
            self.assertLessEqual(out.sum(), 1 + 1e-6, scheme)
            self.assertGreaterEqual(out.min(), -1e-9, scheme)
            self.assertLessEqual(out.max(), 0.25 + 1e-6, scheme)
            self.assertLessEqual(out.groupby(SECTORS).sum().max(), 0.4 + 1e-6, scheme)

    def test_inverse_volatility_and_risk_parity_give_calm_shares_more(self):
        for scheme in ("inverse_vol", "risk_parity", "min_variance"):
            out = self.build(scheme=scheme, max_weight=1.0)
            self.assertGreater(out.get("S0", 0), out.get("S4", 0), scheme)

    def test_risk_parity_shares_risk_equally(self):
        past = history()
        out = self.build(scheme="risk_parity", max_weight=1.0)
        cov = portfolio.covariance(past[out.index])
        contribution = out.to_numpy() * (cov @ out.to_numpy())
        np.testing.assert_allclose(contribution / contribution.sum(), 0.2, atol=0.002)

    def test_nearly_identical_shares_are_not_both_bought(self):
        out = portfolio.weights(scores(), history(twin=True), SECTORS,
                                {"scheme": "equal", "top": 5, "max_weight": 0.3, "max_sector": 1.0,
                                 "max_corr": 0.9, "vol_target": None})
        self.assertIn("S0", out.index)
        self.assertNotIn("S1", out.index)
        self.assertEqual(len(out), 5)

    def test_volatility_target_leaves_cash(self):
        out = self.build(vol_target=0.05)
        cov = portfolio.covariance(history()[out.index])
        self.assertAlmostEqual(float(np.sqrt(out @ cov @ out * 252)), 0.05, places=6)
        self.assertLess(out.sum(), 1)


    def test_flat_or_unobserved_stocks_cannot_poison_the_whole_book(self):
        panel = history()
        panel["S0"], panel["S1"] = 0, np.nan
        config = {"scheme": "inverse_vol", "top": 3, "max_weight": 0.5, "max_sector": 1,
                  "max_corr": 1.01, "vol_target": None}
        out = portfolio.weights(scores(), panel, SECTORS, config)
        self.assertEqual(set(out.index), {"S2", "S3", "S4"})
        self.assertAlmostEqual(out.sum(), 1)
        self.assertTrue(portfolio.weights(scores(), panel * 0, SECTORS, config).empty)
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.build(scheme="typo")

    def test_negative_initial_risk_contribution(self):
        cov = np.array([[1., -0.6, -0.6], [-0.6, 1., 0.1], [-0.6, 0.1, 1.]])
        w = portfolio.risk_parity(cov)
        self.assertTrue((w > 0).all())
        self.assertAlmostEqual(w.sum(), 1)
        np.testing.assert_allclose(w * (cov @ w), w @ cov @ w / 3, rtol=1e-6)


class Schedule(unittest.TestCase):
    def test_targets_are_made_every_horizon_days_from_scores_known_that_day(self):
        dates = pd.bdate_range("2020-01-01", periods=300)
        rng = np.random.default_rng(1)
        panel = pd.DataFrame({"date": np.repeat(dates, len(NAMES)), "symbol": NAMES * len(dates)})
        panel["ret"] = rng.normal(0, 0.01, len(panel))
        preds = panel[panel["date"] >= dates[250]][["date", "symbol"]].copy()
        preds["score"] = rng.normal(size=len(preds))
        config = {"scheme": "inverse_vol", "top": 3, "max_weight": 0.5, "max_sector": 1.0, "max_corr": 1.01,
                  "vol_target": None, "every": 20}
        full = portfolio.targets(preds, "score", panel, SECTORS, config)
        self.assertEqual(sorted(full["date"].unique()), [dates[250], dates[270], dates[290]])
        cut = portfolio.targets(preds[preds["date"] <= dates[270]], "score",
                                panel[panel["date"] <= dates[270]], SECTORS, config)
        pd.testing.assert_frame_equal(full[full["date"] <= dates[270]].reset_index(drop=True), cut)

    def test_exposure_overlay_scales_the_whole_book(self):
        dates = pd.bdate_range("2020-01-01", periods=80)
        panel = pd.DataFrame({"date": np.repeat(dates, 2), "symbol": ["S0", "S1"] * 80, "ret": 0.001})
        preds = panel[panel["date"] >= dates[70]][["date", "symbol"]].assign(score=1.0)
        config = {"scheme": "equal", "top": 2, "max_weight": 1.0, "max_sector": 1.0, "max_corr": 1.01,
                  "vol_target": None, "every": 5}
        out = portfolio.targets(preds, "score", panel, SECTORS, config,
                                exposure=pd.Series(0.4, index=dates))
        self.assertAlmostEqual(out[out["date"] == dates[70]]["weight"].sum(), 0.4)


if __name__ == "__main__":
    unittest.main()
