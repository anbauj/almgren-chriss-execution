# The Cheapest Way to Sell a Large Position: Almgren–Chriss, Solved and Stress-Tested

> **Independent personal project.** Built on my own initiative as a student. It was not commissioned by, done for, affiliated with or endorsed by any company or organisation named here. Company data is from public sources or is synthetic.

![tests](https://github.com/anbauj/almgren-chriss-execution/actions/workflows/tests.yml/badge.svg)

**Live report:** https://anbauj.github.io/almgren-chriss-execution/ ·
**Full write-up (PDF):** [report/Almgren_Chriss_Report.pdf](report/Almgren_Chriss_Report.pdf)

<!-- hero -->
<img src="docs/hero.png" alt="Optimal selling schedules for different risk aversions (left) and the cost-risk frontier they trace (right)" width="760">

*Optimal selling schedules for different risk aversions (left) and the cost-risk frontier they trace (right).*

Selling a big block of stock is a race between two costs. Sell **fast** and your own orders push the price down
(market impact). Sell **slowly** and the price can drift away while you wait (timing risk). The **Almgren–Chriss
(2000)** model solves this trade-off exactly. This project solves it, verifies the solution by Monte Carlo,
calibrates it to four real stocks, finds the cheapest way to sell, and stress-tests the model against how market
impact behaves in reality.

## Results at a glance

**Paper example** (sell 1M shares of a $50 stock over 5 days):

| Schedule | Expected cost | Risk (sd) | Monte Carlo check |
|---|---:|---:|---|
| Sell everything at once | $2.56M | $0 | exact |
| Optimal, λ = 10⁻⁶ (paper) | **$0.91M** | $0.60M | $0.91M ± 0.002 |
| Even selling (TWAP) | $0.66M | $1.04M | $0.67M ± 0.003 |

**Real stocks.** Selling 25% of a day's volume, with one year of daily data and the square-root calibration (costs in bp of the sale):

| Stock | $ volume/day* | Sell in 30 min | TWAP 1 day | TWAP 5 days | **Almgren–Chriss** | Half-life |
|---|---:|---:|---:|---:|---:|---:|
| AAPL | $17.0B | 1,028 | 84 ± 86 | 21 ± 202 | **55 ± 95** | 0.79 d |
| KO | $1.6B | 784 | 65 ± 65 | 17 ± 154 | **38 ± 78** | 0.91 d |
| CAKE | $155M | 1,658 | 136 ± 138 | 35 ± 325 | **111 ± 134** | 0.63 d |
| SAM | $48M | 1,597 | 134 ± 133 | 37 ± 312 | **108 ± 130** | 0.64 d |

\* average daily volume × latest price.

### The answer: what *is* the cheapest way to sell?

1. **If you only care about the average cost:** sell evenly (TWAP) over the longest window you can accept: for AAPL the
   expected cost falls from 84 bp over one day to 21 bp over five.
2. **If you care about risk** (and every real trader does): the best even schedule for a 25%-of-volume sale takes **1–1.5 days**
   (moderate risk aversion, A = 0.005). Shorter pays too much impact; longer carries too much price risk.
3. **Better still is the Almgren–Chriss schedule:** sell faster at first, then taper, with a half-life of about 0.6–0.9 days.
   It is **13–14% cheaper on a risk-adjusted basis** than the best even schedule, for every stock.
4. **Never dump it all at once.** Under the model, selling within 30 minutes costs about **12×** more than spreading the sale over one day.

### What else I found

- **The model's cost numbers are fragile, but its advice is robust.** Market impact is concave in reality (the square-root law),
  not linear. In that world the linear model overstates the cost of selling quickly by **3.6×** and understates the cost of
  selling slowly by **about 2×**. Yet the Almgren–Chriss schedule was the best plan in all three stress worlds: linear impact,
  square-root impact, and a price drifting down while you sell.
- **How you calibrate impact matters as much as the model.** The paper ties impact to the bid–ask spread, so stocks with the same
  spread get identical costs whatever their volatility. A square-root-law calibration ties it to volatility instead. For selling a
  full day's volume, the two disagree by **2.1–4.8×**.
- **Spread estimators from daily data are weak for liquid stocks.** Abdi–Ranaldo failed outright; Corwin–Schultz works but
  overstates small spreads (5 bp true → 12.6 bp estimated on simulated data).

## How it works — plain English

You hold X shares and must sell them within T days, trading every 30 minutes.

- **Temporary impact** (η): selling faster pushes *your* fill price down. It's paid only on your own trade.
- **Permanent impact** (γ): your selling moves the market price for good.
- **Spread** (ε): half the bid–ask spread on every share.
- **Volatility** (σ): while you hold shares, the price moves randomly. That's the risk.

The expected cost and its variance can be written exactly for any schedule:

```
E[cost] = ½ γ X² + ε Σ|n_k| + (η̃ / τ) Σ n_k²        Var[cost] = σ² τ Σ x_k²        η̃ = η − ½ γ τ
```

Minimising E + λ·Var gives the closed-form optimal schedule

```
x_j = X · sinh(κ (T − t_j)) / sinh(κ T),      (2/τ²)(cosh(κτ) − 1) = λ σ² / η̃
```

λ = 0 gives a straight line (TWAP). Larger λ front-loads the selling, and 1/κ is the trade's **half-life**.
Risk aversion is reported in basis-point units (minimise E_bp + A·sd_bp²), so it means the same thing for every stock; the paper's
λ = 10⁻⁶ on a $50M sale is A = 0.005.

## Project layout

```
almgren-chriss-execution/
├── run.py                    # full study (~1 s after the first data download); --site-only rebuilds the website
├── src/ac_exec/
│   ├── model.py              # costs, closed-form optimal schedule, frontier, Monte Carlo   ← start here
│   ├── calibrate.py          # real-stock data, spread estimate, two impact calibrations
│   ├── study.py              # replication, real-stock costs, horizon choice, stress test
│   ├── report.py             # results tables and the website
│   └── site_template.html    # web page (Plotly, KaTeX, light/dark)
├── tests/                    # 10 tests
├── results/                  # study.json + CSV tables
├── docs/index.html           # the website (GitHub Pages)
├── report/                   # the PDF write-up
└── PUSH_TO_GITHUB.md         # step-by-step publishing guide (Antigravity)
```

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m pytest                  # 10 tests
python run.py                     # downloads one year of daily prices on first run
```

## Limitations

- Linear impact is the model's core assumption; the stress test measures the damage.
- Spreads are estimated from daily highs and lows, and the square-root coefficient is set to Y = 1. Real desks calibrate from their own fills.
- No intraday volume pattern (VWAP), no participation limits, no view on price direction.

## References

- R. Almgren & N. Chriss (2000). Optimal execution of portfolio transactions. *Journal of Risk* 3(2).
- R. Almgren, C. Thum, E. Hauptmann & H. Li (2005). Direct estimation of equity market impact. *Risk* 18(7).
- B. Tóth, Y. Lempérière, C. Deremble, J. de Lataillade, J. Kockelkoren & J.-P. Bouchaud (2011). Anomalous price impact and the critical nature of liquidity in financial markets. *Physical Review X* 1.
- S. A. Corwin & P. Schultz (2012). A simple way to estimate bid-ask spreads from daily high and low prices. *Journal of Finance* 67(2).
- F. Abdi & A. Ranaldo (2017). A simple estimation of bid-ask spreads from daily close, high, and low prices. *Review of Financial Studies* 30(12).
