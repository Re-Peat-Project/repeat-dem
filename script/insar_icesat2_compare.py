"""ICESat-2 height trend against an InSAR long-term rate map, per group, on the same points.
Config and decision rules: benchmark/insar_tay2025_compare.yaml (written before any result).

    python script/insar_icesat2_compare.py benchmark/insar_tay2025_compare.yaml

Per site the ICESat-2 points are loaded, filtered and grouped exactly as in icesat2_subsidence_trend.py (load_site,
selections, fit_group). The InSAR rate is sampled at the same points; its group value is the median over cells of the cell
median. Scored items are the groups within canopy 0-2 m and the canal-distance contrast; the others are reported only.
Output: runs/checks/<report>.csv, <report>_contrasts.csv and <report>.md.
"""
import argparse
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
from dem_benchmark import sample  # noqa: E402
from icesat2_subsidence_trend import WS, fit_group, load_site, selections  # noqa: E402

LOW = "canopy 0-2 m"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    data = Path(os.environ.get("REPEAT_DATA") or WS / "_data")
    ins = cfg["insar"]
    rows, cons = [], []
    for sc in cfg["sites"]:
        rng = np.random.default_rng(cfg["bootstrap"]["seed"])
        site, _, q = load_site(sc, cfg, data)
        v = sample(str(data / ins["path"]), q.x.to_numpy(), q.y.to_numpy(), q.crs)
        v[np.isin(v, ins.get("nodata", []))] = np.nan
        q["insar"] = v * ins["to_cm_per_yr"]
        q = q[np.isfinite(q.insar)].copy()
        sel = selections(q, cfg)
        low = sel["canopy_m"]["0-2"]
        items = [(LOW, "all", low, True)]
        items += [(LOW, f"distance_to_canal_m {k}", m & low, True) for k, m in sel["distance_to_canal_m"].items()]
        items += [("all points", "all", sel["all"]["all"], False)]
        items += [("all points", f"licence {k}", m, False) for k, m in sel["licence"].items()]
        items += [("all points", "canopy_m 2-inf", sel["canopy_m"]["2-inf"], False)]
        boots = {}
        for subset, group, m, scored in items:
            d = q[m]
            d = d[d.cell.map(d.cell.value_counts()) >= 2]
            row = {"site": site, "role": sc.get("role", ""), "subset": subset, "group": group, "scored": scored,
                   "points": len(d), "cells": d.cell.nunique()}
            if row["cells"] < 10:
                rows.append({**row, "verdict": "not testable"})
                continue
            slope, lo, hi, bt = fit_group(d, cfg, rng)
            boots[(subset, group)] = bt
            insar = float(d.groupby("cell").insar.median().median())
            row.update({"icesat2_cm_per_yr": round(100 * slope, 2), "ci_lo": round(100 * lo, 2), "ci_hi": round(100 * hi, 2),
                        "insar_cm_per_yr": round(insar, 2)})
            row["verdict"] = "agrees" if 100 * lo <= insar <= 100 * hi else "differs"
            rows.append(row)
            print(f"   {site} {subset} {group}: ICESat-2 {row['icesat2_cm_per_yr']} [{row['ci_lo']}, {row['ci_hi']}], "
                  f"InSAR {row['insar_cm_per_yr']}, {row['cells']} cells: {row['verdict']}", flush=True)
        for subset, ga, gb, scored in ((LOW, "distance_to_canal_m 0-250", "distance_to_canal_m 1000-inf", True),
                                       ("all points", "licence inside", "licence outside", False)):
            c = {"site": site, "role": sc.get("role", ""), "subset": subset, "contrast": f"{ga} minus {gb}", "scored": scored}
            if (subset, ga) not in boots or (subset, gb) not in boots:
                cons.append({**c, "verdict": "not testable"})
                continue
            ra, rb = (next(r for r in rows if r["site"] == site and r["subset"] == subset and r["group"] == g) for g in (ga, gb))
            dd = 100 * (boots[(subset, ga)] - boots[(subset, gb)])
            lo, hi = np.percentile(dd, [2.5, 97.5])
            di = ra["icesat2_cm_per_yr"] - rb["icesat2_cm_per_yr"]
            dn = round(ra["insar_cm_per_yr"] - rb["insar_cm_per_yr"], 2)
            ok = (np.sign(dn) == np.sign(di)) and lo <= dn <= hi
            cons.append({**c, "icesat2_cm_per_yr": round(di, 2), "ci_lo": round(lo, 2), "ci_hi": round(hi, 2),
                         "insar_cm_per_yr": dn, "verdict": "agrees" if ok else "differs"})
            print(f"   {site} contrast {c['contrast']}: {cons[-1]}", flush=True)

    R, C = pd.DataFrame(rows), pd.DataFrame(cons)
    dest = REPO / "runs" / "checks" / f"{cfg['report']}.csv"
    R.to_csv(dest, index=False)
    C.to_csv(dest.with_name(f"{cfg['report']}_contrasts.csv"), index=False)

    def decision(site):
        g = R[(R.site == site) & R.scored]
        c = C[(C.site == site) & C.scored].iloc[0]
        testable = g[g.verdict != "not testable"]
        if len(testable) < 3 or c.verdict == "not testable":
            return "not testable", len(testable), int((testable.verdict == "agrees").sum())
        n_ok = int((testable.verdict == "agrees").sum())
        return ("supported" if c.verdict == "agrees" and n_ok >= 3 else "not supported"), len(testable), n_ok

    f = lambda x, s="+.2f": "" if pd.isna(x) else format(x, s)
    L = [f"# ICESat-2 trend against InSAR rates ({cfg.get('period_label', '')})", "",
         "Generated by `script/insar_icesat2_compare.py`; do not edit. Config and decision rules: "
         f"`{a.config}`. ICESat-2: trend within 500 m cells relative to {cfg.get('reference_label', 'a fixed DEM')}, robust fit "
         "with annual terms, 95% interval from resampling cells. InSAR: median over cells of the cell median at the same points. "
         "cm/yr, negative = subsidence. Scored: canopy 0-2 m groups and the canal-distance contrast.", ""]
    for site in R.site.unique():
        dec, nt, nok = decision(site)
        role = R[R.site == site].role.iloc[0]
        L += [f"## {site} ({role})", "", f"Decision: **{dec}** ({nok} of {nt} testable scored groups agree; contrast: "
              f"{C[(C.site == site) & C.scored].verdict.iloc[0]}).", "",
              "| subset | group | scored | points | cells | ICESat-2 | 95% interval | InSAR | verdict |",
              "|---|---|---|---|---|---|---|---|---|"]
        L += [f"| {r.subset} | {r.group} | {'yes' if r.scored else 'no'} | {r.points} | {r.cells} | {f(r.get('icesat2_cm_per_yr'))} | "
              f"{'' if pd.isna(r.get('ci_lo')) else f'{r.ci_lo:+.2f} to {r.ci_hi:+.2f}'} | {f(r.get('insar_cm_per_yr'))} | {r.verdict} |"
              for _, r in R[R.site == site].iterrows()]
        L += ["", "| subset | contrast | scored | ICESat-2 | 95% interval | InSAR | verdict |", "|---|---|---|---|---|---|---|"]
        L += [f"| {r.subset} | {r.contrast} | {'yes' if r.scored else 'no'} | {f(r.get('icesat2_cm_per_yr'))} | "
              f"{'' if pd.isna(r.get('ci_lo')) else f'{r.ci_lo:+.2f} to {r.ci_hi:+.2f}'} | {f(r.get('insar_cm_per_yr'))} | {r.verdict} |"
              for _, r in C[C.site == site].iterrows()]
        L.append("")
    dest.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", dest.with_suffix(".md"))


if __name__ == "__main__":
    main()
