import numpy as np
import pandas as pd
import pytest

from ac_exec.calibrate import Calibration, corwin_schultz_spread
from ac_exec.model import (Params, expected_cost, frontier, half_life, immediate, kappa, optimal_holdings, simulate,
                           trades, twap, variance)
from ac_exec.study import lam_from_A, stats_bps

P = Params()   # the Almgren-Chriss (2000) example


def test_schedule_is_a_valid_liquidation():
    for lam in (0, 1e-7, 1e-6, 1e-5, 1e-3):
        x = optimal_holdings(P, lam)
        assert x[0] == pytest.approx(P.X) and x[-1] == pytest.approx(0, abs=1e-6)
        assert np.all(np.diff(x) <= 1e-9)               # only selling, never buying back
        assert trades(x).sum() == pytest.approx(P.X)


def test_zero_risk_aversion_is_twap_and_cheapest_in_expectation():
    np.testing.assert_allclose(optimal_holdings(P, 0.0), twap(P))
    np.testing.assert_allclose(optimal_holdings(P, 1e-14), twap(P), rtol=1e-6)
    E_twap = expected_cost(P, twap(P))
    rng = np.random.default_rng(0)
    for _ in range(50):                                 # any other monotone schedule costs more on average
        n = rng.dirichlet(np.ones(P.N)) * P.X
        x = P.X - np.concatenate([[0], np.cumsum(n)])
        assert expected_cost(P, x) >= E_twap - 1e-6


def test_optimal_schedule_minimises_mean_variance_objective():
    lam = 1e-6
    U = lambda x: expected_cost(P, x) + lam * variance(P, x)
    best = U(optimal_holdings(P, lam))
    rng = np.random.default_rng(1)
    for _ in range(200):                                # random perturbations never do better
        x = optimal_holdings(P, lam).copy()
        x[1:-1] *= np.exp(rng.normal(0, 0.05, P.N - 1))
        x[1:-1] = np.minimum.accumulate(x[1:-1])
        assert U(x) >= best - 1e-6


def test_kappa_equation_and_half_life():
    lam = 1e-6
    k = kappa(P, lam)
    assert 2 / P.tau ** 2 * (np.cosh(k * P.tau) - 1) == pytest.approx(lam * P.sigma ** 2 / P.eta_tilde)
    assert half_life(P, lam) == pytest.approx(1 / k)
    assert half_life(P, 1e-5) < half_life(P, 1e-6) < half_life(P, 1e-7)   # more risk-averse -> faster


def test_frontier_is_monotone_tradeoff():
    fr = frontier(P, np.logspace(-9, -4, 30))
    assert np.all(np.diff(fr["E"]) >= -1e-6)           # more risk aversion: higher expected cost ...
    assert np.all(np.diff(fr["V"]) <= 1e-6)            # ... and lower variance


def test_closed_form_matches_monte_carlo():
    for x in (twap(P), optimal_holdings(P, 1e-6)):
        s = simulate(P, x, 200_000, seed=3)
        se = s.std() / np.sqrt(len(s))
        assert abs(s.mean() - expected_cost(P, x)) < 4 * se
        assert s.std() == pytest.approx(np.sqrt(variance(P, x)), rel=0.01)
    assert simulate(P, immediate(P), 10, seed=0) == pytest.approx(expected_cost(P, immediate(P)))


def test_paper_example_numbers():
    # immediate sale: 1/2 gamma X^2 + eps X + eta~ X^2 / tau
    assert expected_cost(P, immediate(P)) == pytest.approx(0.5 * 2.5e-7 * 1e12 + 0.0625e6 + 2.375e-6 * 1e12)
    assert variance(P, immediate(P)) == 0


def test_sqrt_world_agrees_with_model_at_anchor_rate():
    cal = Calibration("T", "t", 100.0, 1e6, 0.02, 5e-4, 250)
    p1 = cal.params(0.25, T=1, N=13, method="sqrt")
    s_lin = simulate(p1, twap(p1), 1000, seed=0, impact="linear")
    s_sqrt = simulate(p1, twap(p1), 1000, seed=0, impact="sqrt", sqrt_coef=p1.eta * np.sqrt(p1.X))
    np.testing.assert_allclose(s_lin, s_sqrt)           # same rate -> same cost
    # and the 1-day TWAP's temporary cost equals the square-root law by construction
    temp = p1.eta * p1.X                                 # $/share at rate X per day
    assert temp / p1.S0 == pytest.approx(cal.sigma_ret * np.sqrt(0.25))


def test_risk_aversion_units():
    p = P
    lam = lam_from_A(p, 0.005)
    assert lam == pytest.approx(1e-6)                    # the paper's lambda on a $50M sale
    s = stats_bps(p, optimal_holdings(p, lam), 0.005)
    assert s["U"] == pytest.approx(1e4 * (expected_cost(p, optimal_holdings(p, lam)) + lam * variance(p, optimal_holdings(p, lam))) / p.notional)


def test_corwin_schultz_on_simulated_quotes():
    # Corwin-Schultz assumes ONE continuous price path: a day's high/low and the overnight link
    # between days come from the same random walk.  Simulate exactly that, minute by minute.
    rng = np.random.default_rng(4)
    days, steps, spread = 600, 390, 0.002               # true relative spread 20 bp
    logp = np.log(100) + np.cumsum(rng.normal(0, 0.01 / np.sqrt(steps), days * steps)).reshape(days, steps)
    mid = np.exp(logp)
    df = pd.DataFrame({"High": mid.max(1) * (1 + spread / 2),     # highs print at the ask ...
                       "Low": mid.min(1) * (1 - spread / 2),      # ... lows at the bid
                       "Close": mid[:, -1], "Open": mid[:, 0], "Volume": 1.0},
                      index=pd.bdate_range("2020-01-01", periods=days))
    assert corwin_schultz_spread(df) == pytest.approx(spread, rel=0.35)
