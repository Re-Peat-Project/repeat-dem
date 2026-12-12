"""Inventory of NISAR L-band products over a KHG at ASF (metadata only, no download, no login).

    python script/nisar_scene_inventory.py --khg "KHG Sungai Kahayan - Sungai Sebangau" [--levels GSLC GUNW] [--out docs/nisar_scenes_<slug>.csv]

Queries the ASF SearchAPI (dataset=NISAR) with the KHG bounding box for each product level, keeps products covering at least
20% of the KHG, and writes one row per product (level, track, frame, direction, date(s), collection, range bandwidth,
polarisations, size of the main HDF5 file, KHG cover, granule name, URL), sorted by level/track/frame/date. GUNW rows carry
the secondary date as end_date. The collection name tells provisional products (NISAR_*_PROVISIONAL_V1, before 2026-10-21)
from the later ones (NISAR_*_V1). A summary per level, track and collection is printed. Used for the L-band subsidence work
(docs/nisar-subsidence.md, docs/alos2-pilot-plan.md).
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import shape

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO.parent / "repeat-common" / "src"))
from repeat_common import khg  # noqa: E402

BOUNDARY = ("batas_khg_indonesia.gpkg", "nama__khg__indonesia__2017__rev_tipologi", "NAMA_KHG")
API = "https://api.daac.asf.alaska.edu/services/search/param"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--khg", required=True)
    ap.add_argument("--levels", nargs="+", default=["GSLC", "GUNW"])
    ap.add_argument("--out")
    a = ap.parse_args()
    data = Path(os.environ.get("REPEAT_DATA") or REPO.parent / "_data")
    b = gpd.read_file(data / BOUNDARY[0], layer=BOUNDARY[1])
    norm = lambda s: " ".join(str(s).split())
    g = b[b[BOUNDARY[2]].map(norm) == norm(a.khg)].to_crs(4326).union_all()
    if g.is_empty:
        sys.exit(f"KHG not found: {a.khg}")
    x0, y0, x1, y1 = g.bounds
    rows = []
    for level in a.levels:
        q = urllib.parse.urlencode({"dataset": "NISAR", "processingLevel": level, "bbox": f"{x0:.4f},{y0:.4f},{x1:.4f},{y1:.4f}",
                                    "output": "geojson", "maxResults": 5000})
        with urllib.request.urlopen(f"{API}?{q}", timeout=180) as r:
            fs = json.load(r)["features"]
        for f in fs:
            p = f["properties"]
            cover = shape(f["geometry"]).intersection(g).area / g.area if f.get("geometry") else 0.0
            h5 = [v["bytes"] for k, v in (p.get("bytes") or {}).items() if k.endswith(".h5") and "_QA_" not in k]
            rows.append({"level": level, "track": p.get("pathNumber"), "frame": p.get("frameNumber"),
                         "direction": p.get("flightDirection"), "date": (p.get("startTime") or "")[:10],
                         "end_date": (p.get("stopTime") or "")[:10], "collection": p.get("collectionName"),
                         "bandwidth_mhz": "+".join(p.get("rangeBandwidth") or []),
                         "polarization": "+".join(p.get("mainBandPolarization") or []),
                         "size_gb": round(sum(h5) / 1e9, 1), "khg_cover": round(cover, 3),
                         "granule": p.get("sceneName") or p.get("fileID"), "url": p.get("url")})
    d = pd.DataFrame(rows)
    if d.empty:
        sys.exit("no NISAR products over this KHG")
    d = d[d.khg_cover >= 0.2].sort_values(["level", "track", "frame", "date"])
    out = Path(a.out) if a.out else REPO / "docs" / f"nisar_scenes_{khg.slug(a.khg)}.csv"
    d.to_csv(out, index=False)
    s = d.groupby(["level", "track", "direction", "collection"]).agg(products=("date", "size"), dates=("date", "nunique"),
                                                                     first=("date", "min"), last=("date", "max"),
                                                                     total_gb=("size_gb", "sum"), khg_cover=("khg_cover", "max"))
    print(s.to_string())
    print("wrote", out)


if __name__ == "__main__":
    main()
