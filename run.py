"""Run the Almgren-Chriss study and rebuild the website.

    python run.py                 # full study (downloads one year of daily prices on first run; ~2 s after)
    python run.py --site-only --repo-url https://github.com/<you>/almgren-chriss-execution
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # labels contain Greek letters

from ac_exec.report import write_site, write_tables  # noqa: E402
from ac_exec.study import run  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-url", default="")
    ap.add_argument("--site-only", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.time()
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    if a.site_only:
        payload = json.loads((out / "study.json").read_text(encoding="utf-8"))
        payload["repo_url"] = a.repo_url or payload.get("repo_url", "")
    else:
        payload = run(cache_dir=ROOT / "data")
        payload.update({"repo_url": a.repo_url, "generated": time.strftime("%Y-%m-%d")})
        write_tables(payload, out)
    (out / "study.json").write_text(json.dumps(payload), encoding="utf-8")
    site = write_site(payload, ROOT / "docs")
    for t, s in payload["stocks"].items():
        q = s["sizes"]["0.25"]["sqrt"]
        print(f"{t:5s} sell 25% of ADV: now {q['immediate']['E']:7.1f} bp | TWAP 1d {q['twap1']['E']:6.1f} bp | "
              f"AC {q['ac5']['E']:6.1f} ± {q['ac5']['sd']:5.1f} bp (half-life {q['half_life']:.2f} d)")
    print(f"Wrote {site} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
