"""The full study.

Risk aversion is expressed in basis-point units so it means the same thing for every stock:
    minimise  E[cost in bps] + A * (sd of cost in bps)^2
which is Almgren-Chriss mean-variance with lambda = A * 1e4 / notional.  The paper's own
example (lambda = 1e-6 on a $50M sale) is A = 0.005: a 100 bp standard deviation "costs" 50 bp.
"""
from __future__ import annotations

import numpy as np

from .calibrate import STOCKS, Calibration, calibrate, load_ohlcv
from .model import (Params, bps, expected_cost, frontier, half_life, immediate, kappa, optimal_holdings,
                    simulate, twap, variance)

A_MAIN = 0.005
SIZES = (0.05, 0.10, 0.25, 0.50, 1.00)
STEPS_PER_DAY = 13                      # 30-minute intervals in a 6.5-hour session


def lam_from_A(p: Params, A: float) -> float:
    return A * 1e4 / p.notional


def stats_bps(p: Params, x: np.ndarray, A: float = A_MAIN) -> dict:
    E, sd = bps(expected_cost(p, x), p), bps(np.sqrt(variance(p, x)), p)
    return {"E": E, "sd": sd, "U": E + A * sd ** 2}


# ---------------------------------------------------------------------------
def replication(n_paths=100_000, seed=1) -> dict:
    p = Params()
    lams = {"TWAP (λ = 0)": 0.0, "λ = 1e-7": 1e-7, "λ = 1e-6 (paper)": 1e-6, "λ = 1e-5": 1e-5}
    traj = {}
    for nm, lam in lams.items():
        x = optimal_holdings(p, lam)
        traj[nm] = {"x": x.tolist(), "E": expected_cost(p, x), "sd": float(np.sqrt(variance(p, x))),
                    "kappa": kappa(p, lam), "half_life": half_life(p, lam)}
    x = immediate(p)
    traj["Sell immediately"] = {"x": x.tolist(), "E": expected_cost(p, x), "sd": 0.0, "kappa": None, "half_life": 0.0}
    fr = frontier(p, np.logspace(-9, -4, 50))
    mc = {}
    for nm, x in (("TWAP", twap(p)), ("Optimal λ = 1e-6", optimal_holdings(p, 1e-6)), ("Sell immediately", immediate(p))):
        s = simulate(p, x, n_paths, seed)
        mc[nm] = {"formula_E": expected_cost(p, x), "formula_sd": float(np.sqrt(variance(p, x))),
                  "mc_E": float(s.mean()), "mc_sd": float(s.std()), "mc_se": float(s.std() / np.sqrt(n_paths)),
                  "hist": np.histogram(s / 1e6, bins=np.linspace(-3, 5, 81))[0].tolist()}
    return {"params": p.__dict__, "t": (np.arange(p.N + 1) * p.tau).tolist(), "trajectories": traj,
            "frontier": fr, "mc": mc, "mc_bins": np.linspace(-3, 5, 81).tolist(), "n_paths": n_paths}


# ---------------------------------------------------------------------------
def stock_block(cal: Calibration) -> dict:
    out = {"ticker": cal.ticker, "name": cal.name, "price": cal.price, "adv": cal.adv, "adv_dollar": cal.adv_dollar,
           "sigma_ret": cal.sigma_ret, "spread_bps": cal.spread_rel * 1e4, "days": cal.days, "sizes": {}}
    for q in SIZES:
        row = {"sqrt_law": cal.sqrt_law_bps(q)}
        for m in ("paper", "sqrt"):
            p1, p5 = cal.params(q, 1, STEPS_PER_DAY, m), cal.params(q, 5, 5 * STEPS_PER_DAY, m)
            lam = lam_from_A(p5, A_MAIN)
            row[m] = {"immediate": stats_bps(p1, immediate(p1)), "twap1": stats_bps(p1, twap(p1)),
                      "twap5": stats_bps(p5, twap(p5)), "ac5": stats_bps(p5, optimal_holdings(p5, lam)),
                      "half_life": half_life(p5, lam), "notional": p1.notional}
        out["sizes"][f"{q:g}"] = row      # "1" not "1.0": matches JavaScript String(1)
    # "over how many days should I TWAP?" and the AC alternative, for a 25%-of-ADV sale
    Ts = [0.25, 0.5, 1, 1.5, 2, 3, 4, 5, 7, 10]
    q = 0.25
    hz = {"T": Ts}
    for A in (0.001, A_MAIN, 0.02):
        U, E, sd, Uac = [], [], [], []
        for T in Ts:
            p = cal.params(q, T, max(1, int(round(T * STEPS_PER_DAY))), "sqrt")
            s = stats_bps(p, twap(p), A); U.append(s["U"]); E.append(s["E"]); sd.append(s["sd"])
            Uac.append(stats_bps(p, optimal_holdings(p, lam_from_A(p, A)), A)["U"])
        i = int(np.argmin(U))
        hz[str(A)] = {"twap_U": U, "twap_E": E, "twap_sd": sd, "ac_U": Uac, "best_T": Ts[i], "best_U": U[i]}
    out["horizon"] = hz
    # frontier (bps) for the 25%-of-ADV sale over a 5-day window
    p = cal.params(q, 5, 5 * STEPS_PER_DAY, "sqrt")
    As = np.logspace(-4.5, 0, 30)
    fr = [stats_bps(p, optimal_holdings(p, lam_from_A(p, A)), A) for A in As]
    out["frontier"] = {"A": As.tolist(), "E": [f["E"] for f in fr], "sd": [f["sd"] for f in fr],
                       "twap": stats_bps(p, twap(p)), "twap1": stats_bps(cal.params(q, 1, STEPS_PER_DAY, "sqrt"), twap(cal.params(q, 1, STEPS_PER_DAY, "sqrt")))}
    pA = optimal_holdings(p, lam_from_A(p, A_MAIN))
    out["schedule"] = {"t": (np.arange(p.N + 1) * p.tau).tolist(), "x": (pA / p.X).tolist(),
                       "half_life": half_life(p, lam_from_A(p, A_MAIN))}
    return out


# ---------------------------------------------------------------------------
def stress(cal: Calibration, q: float = 0.5, n_paths: int = 20000, seed: int = 5) -> dict:
    """Plans are computed with the (linear) model; outcomes are simulated in three worlds."""
    p = cal.params(q, 5, 5 * STEPS_PER_DAY, "sqrt")
    p1 = cal.params(q, 1, STEPS_PER_DAY, "sqrt")
    c_sqrt = p1.eta * np.sqrt(p.X)          # concave truth that agrees with the model at the 1-day TWAP rate
    plans = {"Sell in first 30 min": immediate(p), "TWAP, 1 day": np.concatenate([twap(p1), np.zeros(p.N - p1.N)]),
             "AC, A = 0.005": optimal_holdings(p, lam_from_A(p, A_MAIN)),
             "AC, A = 0.05": optimal_holdings(p, lam_from_A(p, 0.05)), "TWAP, 5 days": twap(p)}
    worlds = {"Model (linear impact)": dict(impact="linear"),
              "Square-root impact": dict(impact="sqrt", sqrt_coef=c_sqrt),
              "Adverse drift (−0.5σ/day)": dict(impact="linear", drift=-0.5 * p.sigma)}
    out = {"ticker": cal.ticker, "q": q, "plans": list(plans), "worlds": {}}
    for wn, kw in worlds.items():
        out["worlds"][wn] = {}
        for pn, x in plans.items():
            s = simulate(p, x, n_paths, seed, **kw) / p.notional * 1e4
            out["worlds"][wn][pn] = {"E": float(s.mean()), "sd": float(s.std()), "U": float(s.mean() + A_MAIN * s.var()),
                                     "model_E": bps(expected_cost(p, x), p)}
    return out


def run(cache_dir="data") -> dict:
    data = load_ohlcv(list(STOCKS), cache_dir=cache_dir)
    cals = {t: calibrate(t, df) for t, df in data.items()}
    return {"A_main": A_MAIN, "sizes": list(SIZES), "replication": replication(),
            "stocks": {t: stock_block(c) for t, c in cals.items()},
            "stress": stress(cals["CAKE"]),
            "window": {"start": str(next(iter(data.values())).index[0].date()), "end": str(next(iter(data.values())).index[-1].date())}}
