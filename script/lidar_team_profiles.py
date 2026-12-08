"""Cross-section profiles of the team's 2 m LiDAR DTMs against the open DEMs, as delivered and after repeat-dem processing.

    python script/lidar_team_profiles.py benchmark/lidar_team_profiles.yaml

Transects (by rule, not picked by eye; as in dem_benchmark_profile.py): two straight lines through the centroid of the LiDAR
cells inside the KHG, west-east and south-north, each cut to the longest unbroken run of LiDAR cells inside the KHG. Points
every 10 m; every source is read at its nearest cell (the 2 m LiDAR therefore shows canals and ditches it crosses). Heights
as delivered (no datum conversion: the team LiDAR's vertical datum and flight date are not recorded).
Per source and transect: median of (source - LiDAR) and the spread of the difference after removing that median (RMS), on
points where both exist.

Writes <out>/<khg>_profile_<we|sn>.png, <out>/profiles.csv (every sampled value) and <out>/profile_stats.csv.
"""
import argparse
import os
from pathlib import Path

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd
import rasterio
import yaml
from rasterio.features import geometry_mask

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

STEP_M = 10.0
COL = {"lidar": "#111111", "raw": "#9e9e9e", "proc": "#d6604d", "ref": "#2166ac"}


def expand(p):
    return Path(os.path.expandvars(str(p)))


def sample(path, xs, ys, crs):
    """Nearest-cell values at points given in crs (NaN outside or at nodata)."""
    from pyproj import Transformer
    with rasterio.open(path) as r:
        if r.crs is None or r.crs.to_epsg() != crs.to_epsg():
            xx, yy = Transformer.from_crs(crs, r.crs or "EPSG:4326", always_xy=True).transform(xs, ys)
        else:
            xx, yy = xs, ys
        rows, cols = rasterio.transform.rowcol(r.transform, xx, yy)
        rows, cols = np.asarray(rows), np.asarray(cols)
        ok = (rows >= 0) & (rows < r.height) & (cols >= 0) & (cols < r.width)
        out = np.full(len(xs), np.nan)
        if ok.any():
            r0, r1, c0, c1 = rows[ok].min(), rows[ok].max() + 1, cols[ok].min(), cols[ok].max() + 1
            a = r.read(1, window=((r0, r1), (c0, c1)), masked=True).astype("float64").filled(np.nan)
            out[ok] = a[rows[ok] - r0, cols[ok] - c0]
        if r.nodata is not None and np.isfinite(r.nodata):
            out[out == r.nodata] = np.nan
        out[(out < -1000) | (out > 9000)] = np.nan
    return out


def longest_run(ok):
    best, start, cur = (0, 0), None, 0
    for i, v in enumerate(list(ok) + [False]):
        if v and start is None:
            start = i
        if not v and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


def transects(lidar, khg_path):
    """{'we': (xs, ys), 'sn': (xs, ys)} in the LiDAR CRS."""
    with rasterio.open(lidar) as r:
        f = max(1, int(max(r.width, r.height) / 3000))
        shape = (r.height // f, r.width // f)
        a = r.read(1, out_shape=shape, masked=True)
        tf = r.transform * r.transform.scale(r.width / shape[1], r.height / shape[0])
        crs = r.crs
    k = gpd.read_file(khg_path).to_crs(crs)
    inside = ~geometry_mask(list(k.geometry), out_shape=shape, transform=tf)
    valid = inside & ~np.ma.getmaskarray(a)
    rr, cc = np.nonzero(valid)
    cx, cy = rasterio.transform.xy(tf, int(np.median(rr)), int(np.median(cc)))
    xmin, ymax = tf.c, tf.f
    xmax, ymin = xmin + shape[1] * tf.a, ymax + shape[0] * tf.e
    lines = {}
    for name, (xs, ys) in {"we": (np.arange(xmin, xmax, STEP_M), None), "sn": (None, np.arange(ymin, ymax, STEP_M))}.items():
        if xs is None:
            xs = np.full(len(ys), cx)
        else:
            ys = np.full(len(xs), cy)
        rows, cols = rasterio.transform.rowcol(tf, xs, ys)
        rows, cols = np.clip(rows, 0, shape[0] - 1), np.clip(cols, 0, shape[1] - 1)
        i0, i1 = longest_run(valid[rows, cols])
        lines[name] = (xs[i0:i1], ys[i0:i1])
    return lines, crs, k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    out = expand(cfg["out"])
    out.mkdir(parents=True, exist_ok=True)
    rows, stats = [], []
    for site in cfg["sites"]:
        lidar = expand(site["lidar"])
        lines, crs, _ = transects(lidar, expand(site["khg"]))
        for tname, (xs, ys) in lines.items():
            d = np.hypot(xs - xs[0], ys - ys[0]) / 1000
            p = {"lidar": sample(lidar, xs, ys, crs)}
            panels = []
            for s in site["sources"]:
                for tag in ("raw", "proc"):
                    if s.get(tag) and expand(s[tag]).exists():
                        p[f"{s['name']}|{tag}"] = sample(expand(s[tag]), xs, ys, crs)
                panels.append(s)
            df = pd.DataFrame({"site": site["name"], "transect": tname, "x": xs, "y": ys, "d_km": d, **p})
            rows.append(df)
            for k, v in p.items():
                if k == "lidar":
                    continue
                ok = np.isfinite(v) & np.isfinite(p["lidar"])
                if ok.sum() < 50:
                    continue
                diff = v[ok] - p["lidar"][ok]
                stats.append({"site": site["name"], "transect": tname, "source": k.split("|")[0], "version": k.split("|")[1],
                              "points": int(ok.sum()), "median_diff_m": float(np.median(diff)),
                              "rms_after_median_m": float(np.sqrt(np.mean((diff - np.median(diff)) ** 2))),
                              "r": float(np.corrcoef(v[ok], p["lidar"][ok])[0, 1])})
            # figure: one panel per source, same height scale, LiDAR in every panel
            allv = np.concatenate([x for x in p.values()])
            lo, hi = np.nanpercentile(allv, 0.5) - 0.5, np.nanpercentile(allv, 99.5) + 0.5
            fig, axes = plt.subplots(len(panels), 1, figsize=(12, 2.0 * len(panels) + 1.0), sharex=True, squeeze=False)
            axes = axes[:, 0]
            for ax, s in zip(axes, panels):
                ax.plot(d, p["lidar"], color=COL["lidar"], lw=0.5, label=site.get("lidar_label", "LiDAR 2 m (team)"))
                st = []
                for tag, c, lab in (("raw", COL["raw"] if not s.get("reference") else COL["ref"], "as delivered"),
                                    ("proc", COL["proc"], "after repeat-dem processing")):
                    key = f"{s['name']}|{tag}"
                    if key in p:
                        ax.plot(d, p[key], color=c, lw=1.0, label=lab if not s.get("reference") else s["label"])
                        m = [x for x in stats if x["site"] == site["name"] and x["transect"] == tname and x["source"] == s["name"]
                             and x["version"] == tag]
                        if m:
                            st.append(f"{'raw' if tag == 'raw' else 'processed'}: offset {m[0]['median_diff_m']:+.2f} m, "
                                      f"spread {m[0]['rms_after_median_m']:.2f} m")
                ax.set_ylim(lo, hi)
                ax.grid(alpha=0.3)
                ax.set_ylabel("m", fontsize=8)
                ax.text(0.005, 0.95, s["label"], transform=ax.transAxes, va="top", fontsize=9, weight="bold")
                ax.text(0.995, 0.05, "   |   ".join(st), transform=ax.transAxes, ha="right", va="bottom", fontsize=7.5, alpha=0.85)
                ax.legend(loc="upper right", ncol=3, frameon=False, fontsize=7.5)
            lab = {"we": "west → east", "sn": "south → north"}[tname]
            axes[-1].set_xlabel(f"distance along the transect ({lab}), km", fontsize=9)
            fig.suptitle(f"{site['title']}: elevation sources against the 2 m LiDAR, transect {lab}", fontsize=11, x=0.01, ha="left")
            fig.text(0.01, 0.935 if len(panels) > 2 else 0.9,
                     "Nearest cell every 10 m; heights as delivered, no datum conversion (LiDAR datum not recorded). "
                     "Offset = median(source - LiDAR); spread = RMS of the difference after removing the offset.",
                     fontsize=8, alpha=0.8)
            fig.tight_layout(rect=(0, 0, 1, 0.93))
            fig.savefig(out / f"{site['name']}_profile_{tname}.png", dpi=150)
            plt.close(fig)
            print(f"{site['name']} {tname}: {d[-1]:.1f} km, {len(d)} points", flush=True)
    pd.concat(rows).round(3).to_csv(out / "profiles.csv", index=False)
    pd.DataFrame(stats).round(3).to_csv(out / "profile_stats.csv", index=False)


if __name__ == "__main__":
    main()
