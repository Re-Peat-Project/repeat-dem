# demnas_dtm: DEMNAS to DTM correction, calibration and smoothing

Turns DEMNAS into a ground estimate, calibrates the correction against ICESat-2 (and optionally GEDI) ground heights, and smooths the result to a dome-scale surface for canal block siting. One command runs everything.

DEMNAS is a radar DSM (IFSAR, TerraSAR-X, ALOS PALSAR) blended toward stereo-plotted mass points, so how much canopy it still contains is unknown and varies by area. In our three test sites the fitted canopy factor was far below the 0.8 prior, and the offset to lidar ground differed by site. Published accuracy is RMSE 2.2 to 5.0 m at open-ground control points; our smoothed results are 1.2 to 2.8 m at lidar points in vegetation. See [`docs/demnas-literature.md`](docs/demnas-literature.md) and [`docs/test-run-sebangau.md`](docs/test-run-sebangau.md). Treat `dtm_smooth.tif` as good for dome shape and regional slope, not for decimetre heights.

The same method also corrects DeltaDTM. A benchmark against 25 m LiDAR at Mendahara-Batanghari and Sugihan-Lumpur (configs in [`benchmark/`](benchmark/), report `re-peat/reports/dem_benchmark/report.md`) found processed DeltaDTM closest to the LiDAR (height-difference error over 1 km 0.64 m and 0.47 m); processed GEDTM30 v1.1 came third (1.29 m and 1.11 m) and DEMNAS, GLO-30 and FABDEM stayed at 1.7 to 2.5 m after processing. On peat cells at all four LiDAR sites (`runs/checks/peat_zone_rescore.md`) processed GEDTM30 scores 0.79 to 2.07 m against 0.45 to 0.70 m for processed DeltaDTM, and its Sugihan-Lumpur delineation matched the LiDAR units worse than a flat surface (IoU 0.33 against 0.40). No source met the pre-registered criterion. Block-bootstrap intervals (2026-11-13) put processed DeltaDTM at 0.54 to 0.76 m (Mendahara) and 0.45 to 0.48 m (Sugihan-Lumpur) and show it tied with the KLHK modelled DTM. Under tree cover the processing removes only half to two-thirds of the canopy effect in the surface models (GLO-30, DEMNAS); DeltaDTM's error does not depend on canopy height. GEM-15 v1 (Google, 15 m), tried at Mendahara, came last (2.83 m after processing): do not use it on forested peat. ICESat-2 points fetched before 2026-11-16 lack the 10-ground-photon cut (a column-name bug) and sit +1 to +6.5 m high under tall forest at Mendahara; the cut removes that, but recalibrating on cut points did not change k or the scores, and GEDI is unusable here ([docs/icesat2-ground-points-canopy.md](docs/icesat2-ground-points-canopy.md)).

```
DEMNAS tiles ─► mosaic, clip to KHG, reproject to UTM
                     │
land cover + canopy height (cloud COGs by default, or local files)
                     │
ground points (ICESat-2 / GEDI via SlideRule, or local) ─► fit k and bias per class
                     │
DTM = DEM − k[land cover] × canopy height − bias[land cover]
                     │
mask water, built-up, optional vectors (canals, settlements) ─► remove spikes
                     │
smoothing steps (median, gaussian, polynomial trend) ─► fill gaps ─► GeoTIFFs + report
                     │
validation on held-out ground points ─► validation.csv
```

If no ground points are available (no network, no coverage), the run continues with the prior `k` values in the config and says so in the log and report.

## Install

```bash
pip install -r requirements.txt
```

`script/prepare_khg_dem.py` and `script/demnas_ground_filter.py` also need `repeat-common` (`pip install -e ../repeat-common`); `script/delineation_compare_map.py` needs matplotlib. The workspace chain runs this repo in `repeat-dem/.venv`.

## Run

```bash
# defaults: download corrections, median 300 m then gaussian 150 m
python demnas_dtm.py --dem "demnas/*.tif" --aoi khg_01.gpkg --out out_khg01

# full control through a config file (CLI flags override it)
python demnas_dtm.py --print-default-config > my_config.yaml
python demnas_dtm.py --config my_config.yaml

# offline, with your own correction rasters
python demnas_dtm.py --dem dem.tif --out out --no-download --landcover lc.tif --chm chm.tif

# add GEDI for denser ground points (noisy under peat forest: NMAD 4 to 5 m against LiDAR, see the workspace AGENTS.md)
python demnas_dtm.py --dem "demnas/*.tif" --aoi khg_01.gpkg --out out --datasets icesat2_atl08 gedi_l2a

# your own ground points (CSV with lon, lat, h)
python demnas_dtm.py --dem dem.tif --aoi khg.gpkg --out out --ground-points points.csv

# skip calibration
python demnas_dtm.py --dem dem.tif --out out --ground none

# same method in strips, for grids that do not fit in memory (same config)
python script/tiled_dtm.py --config my_config.yaml [--strip-rows 2000]
```

Other flags: `--res`, `--crs`, `--peat-depth`, `-v`. [`config.example.yaml`](config.example.yaml) is the default config (as `--print-default-config`, without `peat_depth`). `script/tiled_dtm.py` writes a subset of the outputs below: `dtm_smooth.tif`, `dtm_corrected.tif`, `dem_utm.tif`, `landcover.tif`, `ground_points.gpkg` (and the `ground_points_raw.gpkg` cache), `validation.csv`, `run_report.json` and `run.log`, plus `landcover_input.tif` / `canopy_height_input.tif` when corrections are downloaded.

## Per-KHG chain

`re-peat/tools/khg_pipeline.py` calls two scripts here, in `repeat-dem/.venv`:

| Step | Command | Writes to `_khg/<code>_<name>/` |
|---|---|---|
| `dem_inputs` | `python script/prepare_khg_dem.py --khg "<KHG name>" [--buffer-m 0]` | `01_dem/inputs/`: `lidar_<source>.tif`, `deltadtm.tif`, `demnas.tif` on their own grids, `manifest.csv`; summary in `re-peat/sites/khg_dem_inputs.csv` |
| `dem_correction` (deltadtm, demnas) | `python script/tiled_dtm.py --config <out>/config.yaml` | `01_dem/processed/<dem>/` |

The correction config is filled from `re-peat/tools/pipeline/templates/dem_correction_{deltadtm,demnas}.yaml` (the benchmark parameters: DeltaDTM 30 m without canopy factor, DEMNAS 8 m with canopy factors), with a tracked copy in `re-peat/sites/<code>_<name>/<dem>/dem_correction.yaml`. LiDAR is used as delivered.

## Scripts

| Script | Use |
|---|---|
| `dem_benchmark.py benchmark/<site>.yaml` | DEM benchmark steps 00-03 against LiDAR, into `_khg/<code>_<name>/01_dem/benchmark/` |
| `dem_benchmark_process.py benchmark/<site>.yaml [--only ...]` | Step 04: every candidate through `tiled_dtm.py` |
| `dem_benchmark_pipeline.py benchmark/<site>.yaml [--only ...] [--no-neraca]` | Step 05: delineation and neraca air with only the DTM changed |
| `dem_benchmark_ci.py benchmark/<site>.yaml` | 95% intervals of the height-difference scores by block bootstrap, and each candidate minus a reference candidate (rules in the config's `uncertainty`) |
| `dem_benchmark_canopy.py benchmark/<site>.yaml ...` | Error against canopy height under tree cover, as delivered and processed: does the processing remove the canopy (rule in the docstring) |
| `ground_points_canopy.py benchmark/<site>.yaml ...` | ICESat-2 and GEDI ground points against the LiDAR by canopy height, unfiltered and with literature filters; writes the filtered point sets |
| `dem_benchmark_profile.py benchmark/<site>.yaml` | Cross-section profiles of every candidate (and GEM-15 DSM and DTM) against the LiDAR along two fixed transects |
| `delineation_compare_map.py benchmark/<site>.yaml <variant> ...` | Map of the step 05 sub-KHG units side by side |
| `demnas_ground_filter.py benchmark/demnas_ground_filter.yaml` | One-shot test of a ground filter and ICESat-2/GEDI trend on DEMNAS (`runs/checks/demnas_ground_filter.md`) |
| `canal_mask_sweep.py benchmark/canal_mask_sweep.yaml` | DeltaDTM with canal/river masks before smoothing, at five smoothing scales, scored against the LiDAR; decisions pre-registered in the config (`runs/checks/canal_mask_sweep.md`) |
| `canal_distance_diagnostic.py benchmark/canal_mask_sweep.yaml` | ICESat-2, LiDAR and DeltaDTM differences by distance to canal, land cover, canopy height and licence (`runs/checks/canal_distance_diagnostic.md`) |
| `icesat2_subsidence_trend.py benchmark/icesat2_subsidence_trend.yaml` | ICESat-2 height trend 2019-2025 relative to the LiDAR, within 500 m cells, by licence, canal distance and canopy (`runs/checks/icesat2_subsidence_trend.md`) |
| `stable_land_rescore.py benchmark/stable_land_rescore.yaml` | Step 03 metrics re-scored by zone: all, stable (outside licences, >1 km from canals), drained (`runs/checks/stable_land_rescore.md`) |
| `forest_offset.py benchmark/forest_offset.yaml` | DeltaDTM offsets per ForTy forest type and TMF clearing since the DEM epoch, fitted on ICESat-2 or the other site's LiDAR (`runs/checks/forest_offset.md`) |
| `alos2_scene_inventory.py --khg "<KHG>"` | Open ALOS-2 ScanSAR scenes over a KHG at ASF, metadata only (`docs/alos2_scenes_<khg>.csv`); plan for the L-band subsidence pilot in `docs/alos2-pilot-plan.md` |
| `insar_icesat2_compare.py benchmark/insar_tay2025_compare.yaml` | ICESat-2 height trend against the Tay et al. 2025 ALOS-2 InSAR rate map, per canal-distance band and licence, on the same points (`runs/checks/insar_tay2025_compare.md`); decision rules in the config; post-hoc sampling and map-gradient checks: `insar_sampling_check.py` (same config) |
| `icesat2_trend_bias.py benchmark/icesat2_trend_bias.yaml` | Tests of causes for the ICESat-2/InSAR difference (2019 drought, daylight, track mix, fire regrowth, flooding) and trend intervals that resample overpass days, also for the earlier trend reports (`runs/checks/icesat2_trend_bias.md`) |
| `icesat2_forest_rise.py benchmark/icesat2_forest_rise.yaml` | Tests of causes for the ICESat-2 rise beyond 1 km from canals at Pulau Padang (canopy, licences, daylight, track mix, fire), overpass-day intervals (`runs/checks/icesat2_forest_rise.md`) |
| `nisar_scene_inventory.py --khg "<KHG>"` | NISAR GSLC and GUNW products over a KHG at ASF, metadata only (`docs/nisar_scenes_<khg>.csv`, with collection, bandwidth and size); background in `docs/nisar-subsidence.md` |
| `dem_benchmark.py benchmark/saleh_sugihan.yaml`, `benchmark/pulau_padang.yaml` | Benchmark sites 3 and 4, LiDAR dated 2020 and Nov 2016; processed DeltaDTM copied from the chain run; Pulau Padang scored against 24 m block means of the 2 m LiDAR (`reference_resolution_test.py --write`). Reading rules in `benchmark/dated_lidar.yaml` |
| `icesat2_subsidence_trend.py benchmark/dated_lidar.yaml` | The ICESat-2 trend and LiDAR-date check at the dated sites (`runs/checks/icesat2_subsidence_trend_dated_lidar.md`) |
| `peat_zone_rescore.py` | Post-hoc: 1 km error on peat cells only (thickness >= 50 cm) at the four LiDAR sites (`runs/checks/peat_zone_rescore.md`) |
| `canal_visibility.py benchmark/canal_visibility.yaml` | Do mapped canals show as troughs in raw DEMNAS? Transects per canal class at Pulau Padang against the 2 m LiDAR (`runs/checks/canal_visibility.md`) |
| `dome_fit.py benchmark/dome_fit.yaml` | Constant-curvature (quadratic) surface per sub-KHG unit on a 100 m grid: premise check on the LiDAR, dome fits to DeltaDTM, perfect-edge ceiling (`runs/checks/dome_fit.md`; run 1 with interior-only fits kept as `dome_fit_v1_interior_only.*`) |
| `check_tiling.py`, `check_load_alignment.py`, `reference_resolution_test.py` | Method checks, output in `runs/checks/` |
| `lidar_benchmark.py`, `lidar_compare.py`, `compare_base_dem.py`, `relative_error.py` | Earlier comparisons of runs with LiDAR, GLO-30/FABDEM and ICESat-2/GEDI (outputs in `runs/`) |
| `qgis_demnas_clip_download_helper.py` | QGIS Processing script: download and clip DEMNAS sheets from Ina-Geoportal |

[`qgis_plugin/`](qgis_plugin/README.md) is a QGIS Processing port of `demnas_dtm.py`.

## Correction sources (mode: `download`)

| Layer | Default source | Read as |
|---|---|---|
| Land cover | ESA WorldCover 10 m v200 (2021), public COGs on AWS | nearest neighbour onto the DEM grid |
| Canopy height | Meta/WRI global canopy height, public COGs on AWS | average onto the DEM grid, using a COG overview near the target resolution so only small reads are needed |

Only the windows covering the AOI are fetched. Both URL templates are config keys (`corrections.worldcover_url`, `corrections.chm_url`). If a provider moves its files, update the template rather than the code. Any tile that can't be read is logged and skipped:
- Where canopy height is missing, per-class fallback heights apply (`chm_fallback_m`).
- Where land cover is missing, `k_default` applies everywhere.

Land cover classes follow ESA WorldCover codes (10 tree cover, 20 shrubland, 80 water, 90 herbaceous wetland, 95 mangroves, …). A local land cover raster must use the same codes, or `k_by_class` must be rewritten for your classes.

## Ground truthing

1. **Points.** By default the tool asks SlideRule's public service for ICESat-2 ATL08 segments (PhoREAL processing, 100 m segments) inside the AOI. Add `gedi_l2a` for GEDI footprints. SlideRule accepts only logged-in users since its server v5.9 (2026): set `SLIDERULE_GITHUB_TOKEN` to a GitHub personal access token (classic; scopes `public_repo`, `read:org`, `read:public_key`, `read:user`, `read:enterprise`) as an environment variable, never in a config file. Results are cached in `ground_points_raw.gpkg`, so reruns don't fetch again. With `--ground-points` you supply your own CSV (`lon`, `lat`, `h`; optional `time`, `source`) or vector file instead, for example RTK survey points.
2. **Datum.** ICESat-2 and GEDI heights are ellipsoidal. `ground.datum.mode` converts them to the DEM's datum:
   - `pyproj` (default): converts to WGS84 + EGM2008 heights using PROJ, fetching the geoid grid from the PROJ CDN if needed.
   - `raster`: uses your own geoid undulation GeoTIFF, e.g. INAGeoid2020.
   - `constant`: subtracts one value. Only for quick tests.
   - `none`: for points already in the DEM datum.
3. **Epoch (optional).** Set `ground.epoch.dem_year` and subsidence rates per class to shift ground heights back to the DEM acquisition year. Peat that subsided since then was higher when DEMNAS was made.
4. **Filtering.** Points are dropped when they are:
   - in water or built-up land cover;
   - within 50 m of a land-cover change, where footprints mix surfaces;
   - inside the vector masks, such as canal buffers;
   - more than 30 m from the DEM.

   Each dropped point keeps its `exclude_reason`.
5. **Split.** Usable points go to calibration or validation by **2 km spatial blocks**, 30% validation. Neighbouring footprints along a track are correlated, so a random split would overstate accuracy.
6. **Fit.** Model: `DEM − ground = bias + k[class] × canopy height`.
   - **bias:** a robust (Huber) mean over points with canopy below 2 m.
   - **k:** a robust slope through the origin for each class with at least 30 vegetated points, clipped to 0–1. Classes with too few points keep their prior k.
7. **Validation.** Errors at validation points (bias, RMSE, MAE, NMAD), per class and overall, for four surfaces: raw DEM, prior-k DTM, calibrated DTM and smoothed DTM.

## Key parameters

| Key | Default | Meaning |
|---|---|---|
| `target_res_m` | 8 | Output resolution (DEMNAS native ≈ 8 m) |
| `target_crs` | auto-utm | UTM zone from the AOI centre (south or north) |
| `aoi_buffer_m` | 500 | Extra margin so smoothing behaves at the KHG edge |
| `k_by_class` | 0.8 forest/mangrove, 0.5 shrub, 0.4 wetland, 0.2 grass/crop | Share of canopy height present in the DEM (**placeholder, not supported by data**: fitted tree-cover k was 0.04 to 0.21 at all three test sites, and the prior made two of them worse than the raw DEM) |
| `bias_by_class` | none | Constant offset per class (m), for later calibration |
| `corrections.chm_min_m` / `chm_max_m` | 2 / 60 | Canopy below 2 m treated as 0; above 60 m clipped |
| `mask.landcover_classes` | [80, 50] | Water and built-up excluded from the smoothing input |
| `mask.vectors` | none | e.g. `[{path: canals.gpkg, buffer_m: 15}]` so canal cuts don't pull the surface down |
| `mask.despike_threshold_m` | 2.5 | Cells further than this from a 400 m local median are removed |
| `smoothing.steps` | median 300 m → gaussian 150 m | Applied in order (see below) |
| `ground.source` | sliderule | `sliderule`, `local` or `none` |
| `ground.datasets` | icesat2_atl08 | add `gedi_l2a` for more points |
| `ground.t0` / `t1` | 2019–2025 | time window for ICESat-2 / GEDI |
| `ground.datum.mode` | pyproj (EGM2008) | must match the DEM's vertical datum |
| `ground.split.block_size_m` | 2000 | spatial block size for the calibration/validation split |
| `ground.fit.min_points_per_class` | 30 | below this, the prior k is kept |
| `ground.fit.joint_intercept` | false | true = fit `DEM − ground = a + k × canopy` per class instead of one global bias. Use when `datum_diagnostics.json` shows offsets that differ by class |
| `ground.diagnostics.warn_median_m` | 1.0 | warn when the median DEM − ground exceeds this (datum or ground point problem) |
| `ground.fail_on_error` | false | true = stop if ground truthing fails |

Smoothing methods, combinable in any order:
- `median` (`window_m`): robust large-window median, fast on large grids.
- `gaussian` (`sigma_m`): ignores masked cells instead of averaging them in as zeros.
- `polynomial` (`degree`, `huber_m`, `sample`): robust trend surface for the overall dome shape. Use degree 3–4 for one dome; follow it with a gentle gaussian if you want some local form back.

## Outputs

| File | Content |
|---|---|
| `dtm_smooth.tif` | Final smoothed ground surface: input for contours, profiles and flow direction |
| `dtm_residual.tif` | Corrected DTM minus smoothed surface: local relief and remaining noise |
| `mineral_elevation.tif` | Only with `--peat-depth <raster in m>` (or `peat_depth:` in the config): smoothed surface minus peat thickness. The report then also has a `peat` block with peat volume and water volume at 0.7 and 0.8 |
| `dtm_corrected.tif` | Vegetation-corrected, unsmoothed DTM |
| `dem_utm.tif` | DEMNAS mosaic on the output grid |
| `correction_m.tif`, `k_factor.tif` | What was subtracted, and the factor used |
| `landcover.tif`, `canopy_height.tif` | Corrections resampled to the DEM grid |
| `excluded_mask.tif` | Cells kept out of smoothing (1 = excluded) |
| `ground_points_raw.gpkg` | Ground points as fetched (cache) |
| `ground_points.gpkg` | All points with datum-corrected height, samples, `exclude_reason`, `split` and errors for each surface |
| `calibration.json` | Fitted k (with standard error and point counts) and bias per class |
| `datum_diagnostics.json` | Median geoid undulation, median DEM − ground, and low-canopy offset per class |
| `validation.csv` | Error statistics on validation points per surface and class |
| `run_report.json` | Config snapshot, sources actually used, k values applied, calibration and validation summary, runtime |

## Things to keep in mind

- **Vertical datum.** Outputs stay in DEMNAS's datum. Ground points are converted to it, so `ground.datum.target` must match the DEMNAS metadata (commonly EGM2008). A median DEM-minus-ground difference above `ground.diagnostics.warn_median_m` (1 m) triggers a warning; a large one is almost always a datum mismatch.
- **SlideRule fields.** The ATL08 and GEDI column names (`h_te_median`, `elevation_lm`, `sensitivity`) follow the SlideRule client at the time of writing. If the service changes them, the run stops ground truthing with an error naming the columns it received. You can then export points yourself and use `--ground-points`.
- **Dates differ.** DEMNAS, WorldCover (2021) and the canopy height product come from different years. Clearing or regrowth since DEMNAS was acquired will be over- or under-corrected; the calibration step will absorb part of this.
- **Memory.** A 50 × 50 km KHG at 8 m is about 40 million cells; expect roughly 1–2 GB of RAM. For larger grids use `script/tiled_dtm.py`, which keeps the full resolution.
- **Synthetic test.** On a synthetic dome with 25 m forest canopy, the run started from deliberately wrong priors (k = 0.5 forest, 0.3 shrub). Calibration on simulated ICESat-2 tracks recovered k = 0.80 and 0.49, close to the true 0.8 and 0.5. On held-out points, RMSE went from 12.4 m (raw DEM) and 4.8 m (prior k) to 1.1 m (calibrated) and 0.4 m (smoothed). The SlideRule and PROJ downloads could not be tested from the build environment.
- **Parked: ML correction.** Papers on ML correction of open DEMs (FABDEM, FREEL, stacking ensembles against ICESat-2) and the avenues and cautions for trying it here: `docs/ml-dem-correction-literature.md` (recorded 2026-11-10, not tested).
