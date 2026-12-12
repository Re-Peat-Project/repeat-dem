"""Why does the ICESat-2 ground height rise beyond 1 km from canals at Pulau Padang? Refits of the trend on subsets, one pair per
candidate cause, with intervals over overpass days. Config and reading rules: benchmark/icesat2_forest_rise.yaml (written
before any result).

    python script/icesat2_forest_rise.py benchmark/icesat2_forest_rise.yaml

Points and fit as benchmark/dated_lidar.yaml (load_site, fit_group); track, night and burn class added as in
icesat2_trend_bias.py (annotate); intervals from resampling acquisition days (fit, paired_contrast).
Output: runs/checks/<report>.csv, <report>_years.csv, <report>.md.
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
from icesat2_subsidence_trend import WS, fit_group, load_site  # noqa: E402
from icesat2_trend_bias import annotate, day_interval, fit, paired_contrast, subset  # noqa: E402


def pick(d, spec):
    if "canopy" in spec:
        lo, hi = spec["canopy"]
        d = d[(d.canopy >= lo) & (d.canopy < float(hi))]
    if "licence" in spec:
        d = d[d.licence == spec["licence"]]
    return subset(d, {k: v for k, v in spec.items() if k not in ("canopy", "licence")})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    data = Path(os.environ.get("REPEAT_DATA") or WS / "_data")
    site, _, q = load_site(cfg["site"], cfg, data)
    q = annotate(q, {"khg": cfg["khg"], "atl08": cfg["atl08"]}, cfg, data)
    lo, hi = cfg["readout"]["distance_to_canal_m"]
    d0 = q[(q.d_canal >= lo) & (q.d_canal < float(hi))].copy()
    d0["canopy_return"] = (d0.r - cfg["ground_offset_m"]) > cfg["canopy_return_m"]
    base = fit(d0, cfg, with_insar=False)
    rows = [{"cause": "baseline", "subset": "readout", **base}]
    half = 0.5 * abs(base["icesat2"])
    verdicts = {}
    for cause, spec in cfg["causes"].items():
        dc, da = pick(d0, spec["clean"]), pick(d0, spec.get("affected", {})) if "affected" in spec else None
        rc = fit(dc, cfg, with_insar=False)
        rows.append({"cause": cause, "subset": "clean", **rc})
        ra, pc = None, None
        if da is not None:
            ra = fit(da, cfg, with_insar=False)
            rows.append({"cause": cause, "subset": "affected", **ra})
            if ra["testable"] and rc["testable"]:
                pc = paired_contrast(da, dc, cfg, np.random.default_rng(cfg["bootstrap"]["seed"]))
                rows.append({"cause": cause, "subset": "affected minus clean (paired days)", "days": pc["days"],
                             "icesat2": pc["trend_diff"], "day_lo": pc["day_lo"], "day_hi": pc["day_hi"], "testable": True})
        if not rc["testable"] or (ra is not None and not ra["testable"]) or np.isnan(rc.get("day_lo", np.nan)):
            v = "not testable"
        else:
            ok = rc["day_lo"] <= 0 <= rc["day_hi"] and abs(rc["icesat2"]) <= half
            if ra is not None:
                ok = ok and (ra["icesat2"] - rc["icesat2"]) >= half and pc is not None and pc["day_lo"] > 0
            v = "accounts" if ok else "does not account"
        verdicts[cause] = v
        print(cause, rc, ra, pc, v, flush=True)
    # reported: burned 2020-2024; ground-like points (truncated); canopy-return share trend (least squares, no Huber)
    rows.append({"cause": "burned_2020_2024", "subset": "reported", **fit(pick(d0, {"burn": "2020_2024"}), cfg, with_insar=False)})
    g = d0[(d0.r - cfg["ground_offset_m"]).abs() <= 1.0]
    rows.append({"cause": "ground_like_within_1m", "subset": "reported (truncated)", **fit(g, cfg, with_insar=False)})
    ols = {**cfg, "huber_m": 1e9}
    s = d0.assign(r=d0.canopy_return.astype(float))
    s = s[s.cell.map(s.cell.value_counts()) >= 2]
    slope, clo, chi, _ = fit_group(s, ols, np.random.default_rng(cfg["bootstrap"]["seed"]))
    dlo, dhi = day_interval(s, ols, np.random.default_rng(cfg["bootstrap"]["seed"]))
    share = {"slope": round(100 * slope, 2), "ci_lo": round(100 * clo, 2), "ci_hi": round(100 * chi, 2),
             "day_lo": round(100 * dlo, 2), "day_hi": round(100 * dhi, 2), "mean": round(100 * float(s.r.mean()), 1)}
    print("canopy-return share", share, flush=True)
    years = []
    for y, gy in d0.groupby("year"):
        years.append({"year": int(y), "points": len(gy), "cells": gy.cell.nunique(), "days": gy.day.nunique(),
                      "tracks": gy.rgt.nunique(), "night_share": round(float(gy.night.mean()), 2),
                      "inside_licence_share": round(float((gy.licence == "inside").mean()), 2),
                      "canopy_return_share": round(float(gy.canopy_return.mean()), 2),
                      "median_meta_canopy_m": round(float(gy.canopy.median()), 1),
                      "median_r_minus_offset_m": round(float((gy.r - cfg["ground_offset_m"]).median()), 2)})

    R, Y = pd.DataFrame(rows), pd.DataFrame(years)
    dest = REPO / "runs" / "checks" / f"{cfg['report']}.csv"
    R.to_csv(dest, index=False)
    Y.to_csv(dest.with_name(f"{cfg['report']}_years.csv"), index=False)
    f = lambda x: "" if pd.isna(x) else f"{x:+.2f}"
    iv = lambda r, a_, b_: "" if pd.isna(r.get(a_)) else f"{r[a_]:+.2f} to {r[b_]:+.2f}"
    L = ["# ICESat-2 rise beyond 1 km from canals at Pulau Padang: tests of causes", "",
         f"Generated by `script/icesat2_forest_rise.py`; do not edit. Config and reading rules: `{a.config}`. Points 1 km and "
         "more from canals, all canopy heights, 2019-2025; trend of ICESat-2 minus the 2016 LiDAR within 500 m cells, robust fit "
         "with annual terms; intervals from resampling cells and from resampling overpass days. Target: 0 cm/yr.", "",
         "| cause | verdict |", "|---|---|"]
    L += [f"| {c} | **{v}** |" for c, v in verdicts.items()]
    L += ["", f"Canopy-return share (ICESat-2 minus LiDAR more than {cfg['canopy_return_m']:.0f} m above the ground offset of "
          f"{cfg['ground_offset_m']:+.3f} m): mean {share['mean']}% of points; within-cell trend {share['slope']:+.2f} "
          f"percentage points/yr, cell interval {share['ci_lo']:+.2f} to {share['ci_hi']:+.2f}, day interval "
          f"{share['day_lo']:+.2f} to {share['day_hi']:+.2f}.", "",
          "| cause | subset | points | cells | days | trend (cm/yr) | cell interval | day interval |", "|---|---|---|---|---|---|---|---|"]
    for _, r in R.iterrows():
        pts = "" if pd.isna(r.get("points")) else int(r.points)
        cel = "" if pd.isna(r.get("cells")) else int(r.cells)
        L.append(f"| {r.cause} | {r.subset} | {pts} | {cel} | {'' if pd.isna(r.get('days')) else int(r.days)} | "
                 f"{f(r.get('icesat2'))} | {iv(r, 'ci_lo', 'ci_hi')} | {iv(r, 'day_lo', 'day_hi')} |")
    L += ["", "| year | points | cells | days | tracks | night share | inside licence | canopy returns | median Meta canopy (m) | "
          "median ICESat-2 minus LiDAR minus offset (m) |", "|---|---|---|---|---|---|---|---|---|---|"]
    L += [f"| {r.year:.0f} | {r.points:.0f} | {r.cells:.0f} | {r.days:.0f} | {r.tracks:.0f} | {r.night_share:.2f} | {r.inside_licence_share:.2f} | "
          f"{r.canopy_return_share:.2f} | {r.median_meta_canopy_m:.1f} | {r.median_r_minus_offset_m:+.2f} |" for _, r in Y.iterrows()]
    dest.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", dest.with_suffix(".md"))


if __name__ == "__main__":
    main()
