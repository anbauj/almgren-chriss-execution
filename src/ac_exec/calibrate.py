"""Calibrate Almgren-Chriss parameters for real stocks from daily OHLCV data.

Spread.  Not in daily data, so it is ESTIMATED with the Corwin & Schultz (2012) high-low
estimator, averaged by month with negative months set to zero, floored at 1 bp.  (The
Abdi-Ranaldo (2017) estimator was tried first: on these liquid stocks it returned zero in
33-67% of months and an implausible 34 bps for Coca-Cola, so it was dropped.)

Two ways to set the impact parameters, compared throughout the study:

1. "paper"  - the Almgren-Chriss (2000) rules of thumb:
       eps = spread/2,  eta = spread / (1% of ADV),  gamma = spread / (10% of ADV)
   They reproduce the paper's example exactly, but tie ALL impact to the spread: the cost
   in bps then depends only on the spread and the trade's size relative to ADV - not on
   the stock's volatility.

2. "sqrt"   - anchored to the empirical square-root law of market impact, which says the
   average cost of a metaorder of Q shares is about  Y * sigma_daily * sqrt(Q / ADV)  (Y ~ 1).
   eta is chosen so that a one-day TWAP of the trade costs exactly that, gamma = eta/10 day
   (the paper's permanent/temporary ratio), eps = spread/2.  The linear model is then a
   local approximation of the concave law around the trade's natural one-day rate.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .model import Params

STOCKS = {"AAPL": "Apple — mega-cap", "KO": "Coca-Cola — large-cap",
          "CAKE": "Cheesecake Factory — mid-cap", "SAM": "Boston Beer — small, thinly traded"}


def load_ohlcv(tickers, start="2025-12-01", end="2026-12-01", cache_dir="data") -> dict[str, pd.DataFrame]:
    cache = Path(cache_dir) / f"ohlcv_{'_'.join(tickers)}_{start}_{end}.csv.gz"
    if cache.exists():
        raw = pd.read_csv(cache, header=[0, 1], index_col=0, parse_dates=True)
    else:
        import yfinance as yf  # lazy: tests run offline
        raw = yf.download(list(tickers), start=start, end=end, auto_adjust=False, progress=False)
        cache.parent.mkdir(parents=True, exist_ok=True)
        raw.to_csv(cache, compression="gzip")
    return {t: pd.DataFrame({f: raw[f][t] for f in ("Open", "High", "Low", "Close", "Volume")}).dropna() for t in tickers}


def corwin_schultz_spread(df: pd.DataFrame) -> float:
    """Relative spread (fraction of price): two-day high-low estimator, monthly means, negatives -> 0."""
    H, L = df["High"].to_numpy(), df["Low"].to_numpy()
    beta = np.log(H[:-1] / L[:-1]) ** 2 + np.log(H[1:] / L[1:]) ** 2
    gam = np.log(np.maximum(H[:-1], H[1:]) / np.minimum(L[:-1], L[1:])) ** 2
    k = 3 - 2 * np.sqrt(2)
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gam / k)
    s = pd.Series(2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha)), index=df.index[1:])
    return float(s.groupby(s.index.to_period("M")).mean().clip(lower=0).mean())


@dataclass
class Calibration:
    ticker: str
    name: str
    price: float
    adv: float              # shares / day
    sigma_ret: float        # daily return volatility
    spread_rel: float       # relative spread (fraction)
    days: int

    @property
    def adv_dollar(self) -> float:
        return self.adv * self.price

    @property
    def sigma_dollar(self) -> float:
        return self.price * self.sigma_ret

    @property
    def spread(self) -> float:
        return self.spread_rel * self.price

    def params(self, frac_adv: float, T: float = 1.0, N: int = 13, method: str = "sqrt", Y: float = 1.0) -> Params:
        X = frac_adv * self.adv
        if method == "paper":
            eta, gamma = self.spread / (0.01 * self.adv), self.spread / (0.10 * self.adv)
        elif method == "sqrt":
            # temporary cost per share of a 1-day TWAP = eta * (X / 1 day) = Y * sigma$ * sqrt(X/ADV)
            eta = Y * self.sigma_dollar * np.sqrt(frac_adv) / X
            gamma = eta / 10.0
        else:
            raise ValueError(method)
        return Params(X=X, T=T, N=N, S0=self.price, sigma=self.sigma_dollar, eps=self.spread / 2, eta=eta, gamma=gamma)

    def sqrt_law_bps(self, frac_adv: float, Y: float = 1.0) -> float:
        return 1e4 * Y * self.sigma_ret * np.sqrt(frac_adv)


def calibrate(ticker: str, df: pd.DataFrame, min_spread_bps: float = 1.0) -> Calibration:
    r = np.log(df["Close"]).diff().dropna()
    return Calibration(ticker=ticker, name=STOCKS.get(ticker, ticker), price=float(df["Close"].iloc[-1]),
                       adv=float(df["Volume"].mean()), sigma_ret=float(r.std()),
                       spread_rel=max(corwin_schultz_spread(df), min_spread_bps / 1e4), days=len(df))
