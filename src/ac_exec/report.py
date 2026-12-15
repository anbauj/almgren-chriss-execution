"""Results tables and the static website (docs/index.html, served by GitHub Pages)."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

TEMPLATE = Path(__file__).with_name("site_template.html")


def _clean(v, sig=5):
    if isinstance(v, dict):
        return {str(k): _clean(x, sig) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x, sig) for x in v]
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float):
        return None if not math.isfinite(v) else float(f"{v:.{sig}g}")
    return v


def write_site(payload: dict, out_dir) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(_clean(payload), separators=(",", ":")).replace("</", "<\\/")
    (out / "index.html").write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", blob), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    return out / "index.html"


def write_tables(payload: dict, out_dir) -> None:
    out = Path(out_dir)
    rows = []
    for t, s in payload["stocks"].items():
        for q, r in s["sizes"].items():
            for m in ("paper", "sqrt"):
                rows.append({"ticker": t, "frac_adv": q, "calibration": m, "sqrt_law_bps": r["sqrt_law"],
                             **{f"{k}_{st}": r[m][k][st] for k in ("immediate", "twap1", "twap5", "ac5") for st in ("E", "sd")},
                             "half_life_days": r[m]["half_life"]})
    with open(out / "stock_costs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    cal = [{k: s[k] for k in ("ticker", "price", "adv", "adv_dollar", "sigma_ret", "spread_bps", "days")} for s in payload["stocks"].values()]
    with open(out / "calibration.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(cal[0])); w.writeheader(); w.writerows(cal)
