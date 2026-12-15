"""Almgren-Chriss (2000) optimal execution, discrete time, solved exactly.

Problem.  Sell X shares by time T, trading at N equally spaced times
(interval tau = T/N).  Holdings x_0 = X, ..., x_N = 0; n_k = x_{k-1} - x_k is
the amount sold in interval k at rate v_k = n_k / tau.

Price dynamics (arithmetic, per share):
    unaffected / "fair" price   S_k = S_{k-1} + sigma*sqrt(tau)*xi_k - tau*g(v_k)
    price actually received      S~_k = S_{k-1} - h(v_k)
    permanent impact g(v) = gamma * v          (moves the market for everyone, forever)
    temporary impact h(v) = eps*sign(v) + eta*v (paid only on your own trade: spread + liquidity)

Implementation shortfall IS = X*S_0 - sum_k n_k * S~_k  (what the sale costs versus the
price when the decision was made).  For a fixed schedule:

    E[IS]   = 1/2 gamma X^2 + eps * sum|n_k| + (eta~ / tau) * sum n_k^2,   eta~ = eta - gamma*tau/2
    Var[IS] = sigma^2 * tau * sum_{k=1..N} x_k^2

Minimising E + lambda*Var gives the closed form

    x_j = X * sinh(kappa (T - t_j)) / sinh(kappa T),   t_j = j*tau,
    (2 / tau^2) * (cosh(kappa tau) - 1) = lambda sigma^2 / eta~

lambda -> 0 gives a straight line (TWAP, the cheapest schedule on average); large lambda
gives front-loaded selling.  1/kappa is the trade's natural "half-life".
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np


@dataclass(frozen=True)
class Params:
    """Defaults are the worked example of Almgren & Chriss (2000)."""
    X: float = 1e6          # shares to sell
    T: float = 5.0          # horizon (days)
    N: int = 5              # trading intervals
    S0: float = 50.0        # initial price ($)
    sigma: float = 0.95     # price volatility ($ / share / sqrt(day))
    eps: float = 0.0625     # fixed cost per share: half the bid-ask spread ($)
    eta: float = 2.5e-6     # temporary impact ($/share per share/day)
    gamma: float = 2.5e-7   # permanent impact ($/share per share)

    @property
    def tau(self) -> float:
        return self.T / self.N

    @property
    def eta_tilde(self) -> float:
        return self.eta - 0.5 * self.gamma * self.tau

    @property
    def notional(self) -> float:
        return self.X * self.S0

    def with_(self, **kw) -> "Params":
        return replace(self, **kw)


def kappa(p: Params, lam: float) -> float:
    """Decay rate of the optimal trajectory for risk aversion lam (1/$)."""
    if p.eta_tilde <= 0:
        raise ValueError("eta - gamma*tau/2 must be positive (temporary impact must dominate)")
    if lam <= 0:
        return 0.0
    k2 = lam * p.sigma ** 2 / p.eta_tilde
    return float(np.arccosh(1.0 + 0.5 * k2 * p.tau ** 2) / p.tau)


def optimal_holdings(p: Params, lam: float) -> np.ndarray:
    """x_0..x_N of the mean-variance optimal schedule."""
    t = np.arange(p.N + 1) * p.tau
    k = kappa(p, lam)
    if k * p.T < 1e-8:
        return p.X * (1 - t / p.T)                       # lambda -> 0 limit: TWAP
    kt = k * p.T
    if kt > 700:                                         # avoid overflow: exp form
        return p.X * np.exp(-k * t) * (1 - np.exp(-2 * k * (p.T - t))) / (1 - np.exp(-2 * kt))
    return p.X * np.sinh(k * (p.T - t)) / np.sinh(kt)


def twap(p: Params) -> np.ndarray:
    return p.X * (1 - np.arange(p.N + 1) / p.N)


def immediate(p: Params) -> np.ndarray:
    x = np.zeros(p.N + 1); x[0] = p.X
    return x


def trades(x: np.ndarray) -> np.ndarray:
    return -np.diff(x)


def expected_cost(p: Params, x: np.ndarray) -> float:
    n = trades(x)
    return float(0.5 * p.gamma * p.X ** 2 + p.eps * np.abs(n).sum() + p.eta_tilde / p.tau * (n ** 2).sum())


def variance(p: Params, x: np.ndarray) -> float:
    return float(p.sigma ** 2 * p.tau * (x[1:] ** 2).sum())


def half_life(p: Params, lam: float) -> float:
    """1/kappa in days: the time scale on which the optimal schedule decays."""
    k = kappa(p, lam)
    return float("inf") if k == 0 else 1.0 / k


def frontier(p: Params, lams) -> dict:
    E, V = [], []
    for lam in lams:
        x = optimal_holdings(p, lam)
        E.append(expected_cost(p, x)); V.append(variance(p, x))
    return {"lam": list(map(float, lams)), "E": E, "V": V, "sd": list(np.sqrt(V))}


def bps(cost: float, p: Params) -> float:
    return 1e4 * cost / p.notional


# ---------------------------------------------------------------------------
# Monte Carlo: execute a schedule against simulated prices
# ---------------------------------------------------------------------------
def simulate(p: Params, x: np.ndarray, n_paths: int = 20000, seed: int = 0,
             impact: str = "linear", drift: float = 0.0, sqrt_coef: float | None = None) -> np.ndarray:
    """Implementation shortfall ($) of schedule x on simulated paths.

    impact = "linear": the Almgren-Chriss temporary impact eta*v (model-consistent).
             "sqrt"  : temporary impact c*sqrt(v) - concave, as the empirical square-root law
                       suggests.  c (sqrt_coef) defaults to matching eta*v at the TWAP rate X/T,
                       so both worlds agree for a 'normal' trade and differ for fast ones.
    drift: price drift in $/share/day (negative = price falling while you sell).
    """
    rng = np.random.default_rng(seed)
    n = trades(x)
    v = n / p.tau
    if impact == "sqrt" and sqrt_coef is None:
        rate = p.X / p.T
        sqrt_coef = p.eta * rate / np.sqrt(rate)
    S = np.full(n_paths, p.S0)
    cash = np.zeros(n_paths)
    for k in range(p.N):
        if impact == "linear":
            h = p.eta * v[k]
        elif impact == "sqrt":
            h = sqrt_coef * np.sqrt(abs(v[k]))
        else:
            raise ValueError(impact)
        received = S - p.eps * np.sign(n[k]) - h
        cash += n[k] * received
        S = S + p.sigma * np.sqrt(p.tau) * rng.standard_normal(n_paths) - p.tau * p.gamma * v[k] + drift * p.tau
    return p.X * p.S0 - cash
