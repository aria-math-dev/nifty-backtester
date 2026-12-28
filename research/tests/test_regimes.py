import unittest

import numpy as np
import pandas as pd

from research import regimes


def index(seed=3, days=900):
    """Calm rising years, then a turbulent fall."""
    rng = np.random.default_rng(seed)
    calm, rough = days - 250, 250
    step = np.r_[rng.normal(0.001, 0.006, calm), rng.normal(-0.002, 0.025, rough)]
    return pd.Series(100 * np.cumprod(1 + step), index=pd.bdate_range("2015-01-01", periods=days))


class Regimes(unittest.TestCase):
    def test_rules_see_the_fall(self):
        out = regimes.rules(index())
        self.assertEqual(out["trend"].iloc[600], "bull")
        self.assertEqual(out["trend"].iloc[-1], "bear")
        self.assertEqual(out["vol"].iloc[-1], "high")

    def test_the_fitted_model_sees_the_turbulence(self):
        # It can only learn what "turbulent" looks like from a history that has had it once.
        rng = np.random.default_rng(3)
        calm, rough = lambda n: rng.normal(0.001, 0.006, n), lambda n: rng.normal(-0.002, 0.025, n)
        close = pd.Series(100 * np.cumprod(1 + np.r_[calm(400), rough(200), calm(400), rough(200)]),
                          index=pd.bdate_range("2014-01-01", periods=1200))
        chance = regimes.turbulence(close)
        self.assertLess(chance.iloc[700:950].mean(), 0.2)
        self.assertGreater(chance.iloc[1050:].mean(), 0.8)

    def test_nothing_uses_later_prices(self):
        close = index()
        for cut in (500, 700):
            pd.testing.assert_frame_equal(regimes.rules(close.iloc[:cut]), regimes.rules(close).iloc[:cut])
            np.testing.assert_allclose(regimes.turbulence(close.iloc[:cut]),
                                       regimes.turbulence(close).iloc[:cut], atol=1e-10)


if __name__ == "__main__":
    unittest.main()
