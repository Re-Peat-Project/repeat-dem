"""Why is the ICESat-2 ATL08 ground trend biased upward on low-canopy land? Refits of the trend against the InSAR rate, one per
candidate cause. Config and reading rules: benchmark/icesat2_trend_bias.yaml (written before any result).

    python script/icesat2_trend_bias.py benchmark/icesat2_trend_bias.yaml

Points, footprint, cells and fit are those of insar_icesat2_compare.py (load_site, fit_group). Added per point: the
reference ground track (rgt, joined from the KHG's ATL08 file on time, lon and lat), night (solar elevation < 0, NOAA
approximation), burn class (KLHK burned area 2015-2024) and wetland (WorldCover 90). Per readout and cause, the clean and
affected subsets are refitted and compared with the InSAR value of the same points.
Output: runs/checks/<report>.csv, <report>_years.csv, <report>_series.csv, <report>.md and <report>.png.
"""
import argparse
import os
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
from dem_benchmark import sample  # noqa: E402
from icesat2_subsidence_trend import WS, demean, fit_group, huber_fit, load_site, selections  # noqa: E402
from repeat_common import khg  # noqa: E402


def solar_elevation(t, lon, lat):
    """Solar elevation in degrees (NOAA general solar position approximation; about 0.5 degree accuracy)."""
    doy = t.dt.dayofyear.to_numpy()
    hr = (t.dt.hour + t.dt.minute / 60 + t.dt.second / 3600).to_numpy()
    g = 2 * np.pi / 365 * (doy - 1 + (hr - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g)
           - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    ha = np.radians((hr * 60 + eqt + 4 * lon) / 4 - 180)
    la = np.radians(lat)
    cz = np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha)
    return 90 - np.degrees(np.arccos(np.clip(cz, -1, 1)))


def annotate(q, sc, cfg, data):
    """Add rgt, night, burn class, wetland and InSAR rate to the points of one site."""
    kdir = khg.folder(sc["khg"])
    a = gpd.read_file(kdir / sc["atl08"], ignore_geometry=True)
    key = lambda d: d.time.astype(str) + "_" + d.lon.round(7).astype(str) + "_" + d.lat.round(7).astype(str)
    rgt = pd.Series(a.track.str.split("_").str[0].astype(int).to_numpy(), index=key(a))
    if rgt.index.duplicated().any():
        sys.exit("ATL08 join key is not unique")
    q["rgt"] = key(q).map(rgt).to_numpy()
    if q.rgt.isna().any():
        sys.exit(f"{q.rgt.isna().sum()} points without a track")
    tt = pd.to_datetime(q.time, utc=True)
    q["year"] = tt.dt.year.to_numpy()
    q["night"] = solar_elevation(tt, q.lon.to_numpy(), q.lat.to_numpy()) < 0
    b = cfg["burned"]
    bb = tuple(q.to_crs(4326).total_bounds)
    ba = gpd.read_file(data / b["path"], layer=b["layer"], bbox=bb).to_crs(q.crs)
    yrs = {y: ba[f"BA_{y}"].notna().to_numpy() for y in range(2015, 2025)}
    early = np.any([yrs[y] for y in range(2015, 2020)], axis=0)
    late = np.any([yrs[y] for y in range(2020, 2025)], axis=0)
    ba["cls"] = np.where(late, "2020_2024", np.where(early, "before_2020", "none"))
    j = gpd.sjoin(q[["geometry"]], ba[["geometry", "cls"]], predicate="within")
    rank = {"2020_2024": 2, "before_2020": 1, "none": 0}               # a point on two polygons takes the later burn
    j = j.assign(k=j.cls.map(rank)).sort_values("k").groupby(level=0).cls.last()
    q["burn"] = j.reindex(q.index).fillna("none").to_numpy()
    q["wetland"] = (q.lc == 90).to_numpy()
    ins = cfg.get("insar")
    if not ins:                                                  # no rate map (icesat2_forest_rise.py)
        return q
    v = sample(str(data / ins["path"]), q.x.to_numpy(), q.y.to_numpy(), q.crs)
    v[np.isin(v, ins.get("nodata", []))] = np.nan
    q["insar"] = v * ins["to_cm_per_yr"]
    return q


def readout(q, rd):
    lo, hi = rd["distance_to_canal_m"]
    return q[(q.canopy >= 0) & (q.canopy < 2) & (q.d_canal >= lo) & (q.d_canal < float(hi))].copy()


def subset(d, spec):
    if "start" in spec:
        d = d[pd.to_datetime(d.time, utc=True) >= pd.Timestamp(spec["start"], tz="UTC")]
    if "night" in spec:
        d = d[d.night == spec["night"]]
    if "burn" in spec:
        d = d[d.burn == spec["burn"]]
    if "wetland" in spec:
        d = d[d.wetland == spec["wetland"]]
    if spec.get("cell_by_track"):
        d = d.assign(cell=d.cell * 1000 + d.rgt.astype(np.int64))
    if "drop_year" in spec:
        d = d[d.year != spec["drop_year"]]
    return d


def day_interval(d, cfg, rng):
    """95% interval of the trend from resampling acquisition days (an overpass is one cluster), cells demeaned as in fit_group."""
    cols = ["t", "s", "c"] if cfg["seasonal"] else ["t"]
    days = d.day.unique()
    idx = {k: np.flatnonzero(d.day.to_numpy() == k) for k in days}
    boots, reps = [], cfg["bootstrap"]["reps"]
    for _ in range(reps):
        pick = rng.choice(days, len(days), replace=True)
        sub = d.iloc[np.concatenate([idx[k] for k in pick])]
        D = demean(sub, ["r"] + cols)
        X = D[cols].to_numpy()
        # with few distinct days in a cell, time and the annual terms are near collinear: such a draw has no defined trend
        if len(set(pick)) < 2 or np.linalg.cond(X) > 1e4:
            continue
        boots.append(huber_fit(X, D["r"].to_numpy(), cfg["huber_m"])[0])
    if len(boots) < 0.9 * reps:                                  # more than 10% of draws undefined: no interval
        return np.nan, np.nan
    return np.percentile(boots, [2.5, 97.5])


def paired_contrast(da, db, cfg, rng):
    """Trend of da minus trend of db, 95% interval from drawing acquisition days once per replicate for both groups."""
    cols = ["t", "s", "c"] if cfg["seasonal"] else ["t"]
    da, db = (d[d.cell.map(d.cell.value_counts()) >= 2] for d in (da, db))
    if da.cell.nunique() < 10 or db.cell.nunique() < 10:
        return None
    est = []
    for d in (da, db):
        D = demean(d, ["r"] + cols)
        est.append(huber_fit(D[cols].to_numpy(), D["r"].to_numpy(), cfg["huber_m"])[0])
    days = np.union1d(da.day.unique(), db.day.unique())
    ia = {k: np.flatnonzero(da.day.to_numpy() == k) for k in days}
    ib = {k: np.flatnonzero(db.day.to_numpy() == k) for k in days}
    boots, reps = [], cfg["bootstrap"]["reps"]
    for _ in range(reps):
        pick = rng.choice(days, len(days), replace=True)
        b = []
        for d, ix in ((da, ia), (db, ib)):
            rows = np.concatenate([ix[k] for k in pick])
            D = demean(d.iloc[rows], ["r"] + cols) if len(rows) else None
            X = None if D is None else D[cols].to_numpy()
            if X is None or len(X) < 3 or np.linalg.cond(X) > 1e4:
                break
            b.append(huber_fit(X, D["r"].to_numpy(), cfg["huber_m"])[0])
        if len(b) == 2:
            boots.append(b[0] - b[1])
    lo, hi = np.percentile(boots, [2.5, 97.5]) if len(boots) >= 0.9 * reps else (np.nan, np.nan)
    return {"points_a": len(da), "points_b": len(db), "days": len(days), "trend_diff": round(100 * (est[0] - est[1]), 2),
            "day_lo": round(100 * lo, 2), "day_hi": round(100 * hi, 2)}


def fit(d, cfg, with_insar=True):
    d = d[d.cell.map(d.cell.value_counts()) >= 2]
    row = {"points": len(d), "cells": d.cell.nunique(), "days": d.day.nunique()}
    if row["cells"] < 10 or row["days"] < cfg.get("min_days", 3):
        return {**row, "testable": False}
    slope, lo, hi, _ = fit_group(d, cfg, np.random.default_rng(cfg["bootstrap"]["seed"]))
    if hi - lo > 1.0:                                            # wider than 100 cm/yr: the fit is not defined
        return {**row, "testable": False}
    dlo, dhi = day_interval(d, cfg, np.random.default_rng(cfg["bootstrap"]["seed"]))
    row.update({"testable": True, "icesat2": round(100 * slope, 2), "ci_lo": round(100 * lo, 2), "ci_hi": round(100 * hi, 2),
                "day_lo": round(100 * dlo, 2), "day_hi": round(100 * dhi, 2),
                "resolved": row["days"] >= cfg.get("min_days_resolved", 8)})
    if with_insar:
        row["insar"] = round(float(d.groupby("cell").insar.median().median()), 2)
        row["day_contains_insar"] = bool(row["day_lo"] <= row["insar"] <= row["day_hi"]) if np.isfinite(dlo) else None
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    data = Path(os.environ.get("REPEAT_DATA") or WS / "_data")
    rows, years, series, verdicts, contrasts = [], [], [], [], []
    for sc in cfg["sites"]:
        site, _, q = load_site(sc, cfg, data)
        q = annotate(q, sc, cfg, data)
        q = q[np.isfinite(q.insar)].copy()
        d0 = readout(q, cfg["readouts"][site])
        base = fit(d0, cfg)
        gap = abs(base["icesat2"] - base["insar"])
        rows.append({"site": site, "cause": "baseline", "subset": "readout", **base})
        print(site, "baseline", base, flush=True)

        def accounts_clean(r):
            return r["testable"] and r["ci_lo"] <= r["insar"] <= r["ci_hi"] and abs(r["icesat2"] - r["insar"]) <= 0.5 * gap

        for cause, spec in cfg["causes"].items():
            rc = fit(subset(d0, spec["clean"]), cfg)
            rows.append({"site": site, "cause": cause, "subset": "clean", **rc})
            ra = None
            if "affected" in spec:
                ra = fit(subset(d0, spec["affected"]), cfg)
                rows.append({"site": site, "cause": cause, "subset": "affected", **ra})
            if not rc["testable"] or (ra is not None and not ra["testable"]):
                v = "not testable"
            else:
                ok = accounts_clean(rc) and (ra is None or ra["ci_lo"] > ra["insar"])
                v = "accounts" if ok else "does not account"
            verdicts.append({"site": site, "cause": cause, "verdict": v})
            print(site, cause, rc, ra, v, flush=True)
        r20 = fit(subset(d0, {"burn": "2020_2024"}), cfg)
        rows.append({"site": site, "cause": "burned_2020_2024", "subset": "reported", **r20})
        for y in sorted(d0.year.unique()):
            r = fit(subset(d0, {"drop_year": int(y)}), cfg)
            rows.append({"site": site, "cause": f"leave_out_{y}", "subset": "reported", **r,
                         "drives": bool(r["testable"] and accounts_clean(r))})
        cr = cfg["contrasts"]["readouts"]
        low = q[(q.canopy >= cr["canopy_m"][0]) & (q.canopy < cr["canopy_m"][1])]
        band = lambda lo_, hi_: low[(low.d_canal >= lo_) & (low.d_canal < float(hi_))]
        da, db = band(*cr["a"]), band(*cr["b"])
        pc = paired_contrast(da, db, cfg, np.random.default_rng(cfg["bootstrap"]["seed"]))
        if pc:
            im = lambda d: float(d[d.cell.map(d.cell.value_counts()) >= 2].groupby("cell").insar.median().median())
            pc["insar_diff"] = round(im(da) - im(db), 2)
            pc["contains_insar"] = bool(pc["day_lo"] <= pc["insar_diff"] <= pc["day_hi"]) if np.isfinite(pc["day_lo"]) else None
        contrasts.append({"source": "readout", "site": site, "contrast": f"canopy 0-2 m, {cr['a'][0]}-{cr['a'][1]} minus "
                          f"{cr['b'][0]}-{cr['b'][1]} m from canals", **(pc or {})})
        print(contrasts[-1], flush=True)
        for y, g in d0.groupby("year"):
            years.append({"site": site, "year": int(y), "points": len(g), "cells": g.cell.nunique(), "tracks": g.rgt.nunique(),
                          "night_share": round(float(g.night.mean()), 2),
                          "burned_before_2020_share": round(float((g.burn == "before_2020").mean()), 2),
                          "wetland_share": round(float(g.wetland.mean()), 2)})
        # quarterly series of cell-demeaned residuals, footprint and whole KHG (no footprint, no InSAR)
        whole = readout(load_site({k: v for k, v in sc.items() if k != "footprint"}, cfg, data)[2], cfg["readouts"][site])
        for scope, d in (("insar footprint", d0), ("whole KHG", whole)):
            d = d[d.cell.map(d.cell.value_counts()) >= 2].copy()
            d["res"] = demean(d, ["r"])["r"]
            d["quarter"] = pd.to_datetime(d.time, utc=True).dt.tz_localize(None).dt.to_period("Q")
            for qtr, g in d.groupby("quarter"):
                series.append({"site": site, "scope": scope, "quarter": str(qtr), "t": 2022 + float(g.t.median()),
                               "points": len(g), "cells": g.cell.nunique(), "residual_cm": round(100 * float(g.res.median()), 2)})

    earlier = []                       # post-hoc: day interval for the earlier trend reports (cell intervals recomputed)
    for path in cfg.get("day_cluster_check", []):
        ec = {**yaml.safe_load(open(REPO / path, encoding="utf-8")), "min_days": cfg.get("min_days", 3),
              "min_days_resolved": cfg.get("min_days_resolved", 8)}
        for sc in ec["sites"]:
            site, _, q = load_site(sc, ec, data)
            sel = selections(q, ec)
            for gname, a_, b_ in cfg["contrasts"]["earlier"]:
                pc = paired_contrast(q[sel[gname][a_]], q[sel[gname][b_]], ec, np.random.default_rng(ec["bootstrap"]["seed"]))
                contrasts.append({"source": path, "site": site, "contrast": f"{gname}: {a_} minus {b_}", **(pc or {})})
                print(contrasts[-1], flush=True)
            for gname, vals in sel.items():
                for v, m in vals.items():
                    earlier.append({"config": path, "site": site, "group": gname, "value": v, **fit(q[m], ec, with_insar=False)})
                    print(earlier[-1], flush=True)

    R, Y, S, V, E, C = (pd.DataFrame(x) for x in (rows, years, series, verdicts, earlier, contrasts))
    C.to_csv(REPO / "runs" / "checks" / f"{cfg['report']}_contrasts.csv", index=False)
    dest = REPO / "runs" / "checks" / f"{cfg['report']}.csv"
    R.to_csv(dest, index=False)
    Y.to_csv(dest.with_name(f"{cfg['report']}_years.csv"), index=False)
    S.to_csv(dest.with_name(f"{cfg['report']}_series.csv"), index=False)
    E.to_csv(dest.with_name(f"{cfg['report']}_earlier_day_intervals.csv"), index=False)

    def overall(cause):
        vs = V[V.cause == cause].verdict.tolist()
        if all(v == "not testable" for v in vs):
            return "not testable"
        if all(v == "accounts" for v in vs):
            return "supported"
        if "accounts" in vs and all(v in ("accounts", "not testable") for v in vs):
            return "consistent"
        return "not supported"

    plot(R, S, dest.with_suffix(".png"), cfg)
    f = lambda x: "" if pd.isna(x) else f"{x:+.2f}"
    ci = lambda r: "" if pd.isna(r.get("ci_lo")) else f"{r.ci_lo:+.2f} to {r.ci_hi:+.2f}"
    L = ["# Upward bias of the ICESat-2 trend: tests of causes", "",
         f"Generated by `script/icesat2_trend_bias.py`; do not edit. Config and reading rules: `{a.config}`. Readouts: canopy "
         "0-2 m points on valid InSAR pixels, 2018-10 to 2024-08 (Kahayan-Sebangau all distances, Kapuas-Barito 1 km and more "
         "from canals). ICESat-2: trend within 500 m cells relative to DeltaDTM, robust fit with annual terms, 95% interval from "
         "resampling cells. InSAR: Tay et al. 2025, median over cells at the same points. cm/yr.", "",
         "| cause | " + " | ".join(R.site.unique()) + " | overall |", "|---|" + "---|" * (R.site.nunique() + 1)]
    for cause in cfg["causes"]:
        L.append(f"| {cause} | " + " | ".join(V[(V.cause == cause) & (V.site == s)].verdict.iloc[0] for s in R.site.unique())
                 + f" | **{overall(cause)}** |")
    dci = lambda r: ("undefined" if r.get("testable") else "") if pd.isna(r.get("day_lo")) else (f"{r.day_lo:+.2f} to {r.day_hi:+.2f}" + ("" if r.resolved else " (unresolved)"))
    L += ["flooding: no readout point lies on WorldCover 90 (herbaceous wetland), so the test has no data.", "",
          "### Post-hoc: overpass clustering", "",
          "Same trends with the 95% interval from resampling acquisition days (one overpass is one cluster). Fewer than "
          f"{cfg.get('min_days_resolved', 8)} days: unresolved.", "",
          "| site | readout | days | ICESat-2 | cell interval | day interval | InSAR | InSAR inside day interval |", "|---|---|---|---|---|---|---|---|"]
    for _, r in R[R.cause == "baseline"].iterrows():
        L.append(f"| {r.site} | baseline | {r.days} | {f(r.icesat2)} | {ci(r)} | {dci(r)} | {f(r.insar)} | "
                 f"{ {True: 'yes', False: 'no'}.get(r.day_contains_insar, '') } |")
    L += ["", "Paired-day contrasts: both groups refitted on the same draw of acquisition days, so an error shared along an "
          "overpass cancels.", "", "| source | site | contrast | days | trend difference | paired day interval | InSAR difference |",
          "|---|---|---|---|---|---|---|"]
    L += [f"| {r.source} | {r.site} | {r.contrast} | {'' if pd.isna(r.get('days')) else int(r.days)} | {f(r.get('trend_diff'))} | "
          f"{'' if pd.isna(r.get('day_lo')) else f'{r.day_lo:+.2f} to {r.day_hi:+.2f}'} | {f(r.get('insar_diff'))} |" for _, r in C.iterrows()]
    L += ["", f"![quarterly residuals]({dest.with_suffix('.png').name})", ""]
    for site in R.site.unique():
        L += [f"## {site}", "", "| cause | subset | points | cells | days | ICESat-2 | cell interval | day interval | InSAR |",
              "|---|---|---|---|---|---|---|---|---|"]
        for _, r in R[R.site == site].iterrows():
            name = r.cause + (" (drives the trend)" if r.get("drives") is True else "")
            L.append(f"| {name} | {r.subset} | {r.points} | {r.cells} | {r.days} | {f(r.get('icesat2'))} | {ci(r)} | {dci(r)} | "
                     f"{f(r.get('insar'))} |")
        L += ["", "| year | points | cells | tracks | night share | burned before 2020 share | wetland share |", "|---|---|---|---|---|---|---|"]
        L += [f"| {r.year} | {r.points} | {r.cells} | {r.tracks} | {r.night_share:.2f} | {r.burned_before_2020_share:.2f} | "
              f"{r.wetland_share:.2f} |" for _, r in Y[Y.site == site].iterrows()]
        L.append("")
    if len(E):
        L += ["## Post-hoc: day intervals for the earlier trend reports", "",
              "Trends relative to the LiDAR, 2019-2025, as in the reports named; cell interval recomputed with a fresh seed per "
              "group, so it can differ in the second decimal from the report.", "",
              "| site | group | value | points | cells | days | trend | cell interval | day interval |", "|---|---|---|---|---|---|---|---|---|"]
        L += [f"| {r.site} | {r.group} | {r.value} | {r.points} | {r.cells} | {r.days} | {f(r.get('icesat2'))} | {ci(r)} | {dci(r)} |"
              for _, r in E.iterrows()]
        L.append("")
    dest.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", dest.with_suffix(".md"))


def plot(R, S, path, cfg):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, ink2, grid = "#191919", "#666666", "#e6e6e6"
    col = {"insar footprint": "#257de0", "whole KHG": "#f47230"}
    sites = list(S.site.unique())
    fig, axes = plt.subplots(1, len(sites), figsize=(6.2 * len(sites), 3.9), sharey=True)
    for ax, site in zip(np.atleast_1d(axes), sites):
        b = R[(R.site == site) & (R.cause == "baseline")].iloc[0]
        for scope, g in S[S.site == site].groupby("scope"):
            g = g[g.points >= 20]
            ax.plot(g.t, g.residual_cm, color=col[scope], lw=2, marker="o", ms=4)
            ax.annotate(scope, (g.t.iloc[-1], g.residual_cm.iloc[-1]), xytext=(6, 0), textcoords="offset points",
                        color=ink, fontsize=8, va="center")
        x = np.array([2019.0, 2024.6])
        ax.plot(x, b.icesat2 * (x - 2022), color=ink2, lw=1.2, ls="--")
        ax.plot(x, b.insar * (x - 2022), color=ink, lw=1.2, ls=":")
        ax.annotate(f"ICESat-2 fit {b.icesat2:+.1f} cm/yr", (x[1], b.icesat2 * (x[1] - 2022)), xytext=(-4, 6),
                    textcoords="offset points", ha="right", color=ink2, fontsize=8)
        ax.annotate(f"InSAR {b.insar:+.1f} cm/yr", (x[1], b.insar * (x[1] - 2022)), xytext=(-4, -12),
                    textcoords="offset points", ha="right", color=ink, fontsize=8)
        ax.axhline(0, color=grid, lw=1, zorder=0)
        ax.set_title(site.replace("_", "-").title(), color=ink, fontsize=10, loc="left")
        ax.tick_params(colors=ink2, labelsize=8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(grid)
        ax.set_xlim(2019, 2025.4)
    np.atleast_1d(axes)[0].set_ylabel("residual within cell, quarterly median (cm)", color=ink2, fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
