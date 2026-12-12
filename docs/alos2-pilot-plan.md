# L-band subsidence pilot with ALOS-2 PALSAR-2 ScanSAR: plan (deferred)

Status 2026-11-04: deferred by the project owner, who wants L-band (not Sentinel-1 C-band) and will run the processing later. Updated 2026-12-10 with the site choice, cloud options and the NISAR record (below). This note holds what is needed to start. Background and sources: `docs/nisar-subsidence.md` (its update of 2026-12-10 covers Tay et al. 2025, NISAR and Sentinel-1); the ICESat-2 result it should test: `runs/checks/icesat2_subsidence_trend.md`.

## Why

ICESat-2 2019-2025 shows drained land sinking (-5.2 cm/yr inside licences at Sugihan-Lumpur, -3.7 cm/yr at Mendahara-Batanghari, about 0 outside) on sparse 100 m track segments; with intervals over overpass days only the Sugihan-Lumpur rate excludes 0. An L-band InSAR rate map would give the same quantity wall to wall, over 2014-2025, which covers the unknown LiDAR dates. Against the camera-validated InSAR map at Kahayan-Sebangau, the ICESat-2 trend failed (step 1 below), so these ICESat-2 rates are indicative only and the InSAR pilot is needed for the numbers themselves. Tay et al. 2025 matched peat cameras to 0.36 cm/yr with ALOS-2 ScanSAR (see the NISAR note).

## Sites

| KHG | Role | Why | ICESat-2 (runs/checks) |
|---|---|---|---|
| Kahayan-Sebangau | main | Tay et al. 2025 study area: their GNSS reference (CPKY) and the Kalampangan camera village lie inside the KHG. Their ALOS-2 rates (2018-10 to 2024-08, about 180 m) are published (DR-NTU, doi:10.21979/N9/JGQE4O). | `insar_tay2025_compare.md` (ICESat-2 trend against the InSAR map: not supported) |
| Sugihan-Lumpur | reserve | Clearest ICESat-2 contrast: inside licences -5.24 cm/yr (-6.14 to -4.25, 1,860 cells), outside +0.62; 0-250 m from canals -6.28, beyond 1 km +0.53. LiDAR undated. | `icesat2_subsidence_trend.md` |
| Saleh-Sugihan | main | Same ALOS-2 stack as Sugihan-Lumpur; dated LiDAR (2020); mineral uplands in the south. Only 11 ICESat-2 cells inside licences, so no contrast of its own. | `icesat2_subsidence_trend_dated_lidar.md` |
| Mendahara-Batanghari | main | Weaker contrast (203 cells inside licences; outside -0.87 cm/yr, with 43.7% unlicensed tree crops per ForTy); two paths. Second site, for the smallholder case. | `icesat2_subsidence_trend.md` |

Pulau Padang (dated 2016 LiDAR) is not a control site: ICESat-2 beyond 1 km from canals gives +14.5 cm/yr, which looks like ATL08 ground caught in dense forest.

## Scenes (ASF, open; metadata queried 2026-11-04 and 2026-12-10)

`script/alos2_scene_inventory.py --khg "<KHG>"` writes the scene lists `docs/alos2_scenes_<khg>.csv` (scenes covering at least 20% of the KHG).

- Sugihan-Lumpur: path 33, frame 3700, descending, ScanSAR WBD, HH+HV: 143 scenes, 2014-09-02 to 2025-03-18, covering 99% of the KHG; 8.69 TB in total, about 61 GB per scene. Per year: 3 (2014), 7, 9, 8, 18 (2018), 18, 16, 18, 16, 14, 12, 4 (2025).
- Saleh-Sugihan: the same path 33 frame 3700 stack covers 91% of the KHG (frame 3650: 141 scenes, 95%; path 34 frame 3650: 135 scenes, 100%). One stack serves both South Sumatra KHG.
- Kahayan-Sebangau: path 28 frame 3700, descending WBD: 129 scenes, 2014-11-28 to 2025-03-07, 91% of the KHG, 7.84 TB; path 29 frame 3700: 131 scenes, 72%. Tay et al. give their stack as path 28, frame 3650; the frame number differs from ASF's listing and is not resolved.
- Mendahara-Batanghari: path 34 frame 3650 (135 scenes) and path 35 frame 3650 (131 scenes), descending WBD, each covering 100% of the KHG, 2014-2025, about 8 TB per path.
- ASF holds ALOS-2 ScanSAR only up to March 2025; ASF stated in March 2026 that newer acquisitions stay unavailable while the satellite is active (Earthdata forum thread, read as a search snippet).
- AWS Registry of Open Data, `jaxa-alos-palsar2-scansar` (read 2026-12-10): the registered resource is PALSAR-2 ScanSAR CARD4L (L2.2, normalised backscatter, 25 m) at `s3://jaxaalos2/palsar2/L2.2/Africa/`, anonymous, not requester-pays. L1.1, which InSAR needs, is not listed there, and the prefix names Africa only. JAXA's own page mentioning L1.1 on AWS was down for maintenance. Do not plan on AWS for L1.1 until a listing confirms it; the ASF archive is the source.

## Cloud options (checked 2026-12-10)

No hosted service produces ALOS-2 ScanSAR time series:
- ASF HyP3 on-demand InSAR takes Sentinel-1 only; NISAR custom pairs are in development.
- ASF OpenSARLab (JupyterHub on AWS) has MintPy recipes for HyP3 Sentinel-1 stacks; ALOS-2 is not documented, and terabyte stacks are unlikely to fit its storage.
- ESA Geohazards Exploitation Platform: ALOS-2 only under special arrangements; its time-series services are Sentinel-1. ESA openEO ClouDInSAR: Sentinel-1 only.

The ASF ALOS-2 files are served from NASA Earthdata Cloud (`cumulus.asf.earthdatacloud.nasa.gov`), which runs on AWS. The practical cloud route is ISCE2 alosStack and MintPy in Docker on a VM in the same AWS region, reading from Earthdata Cloud. The region and in-region access terms are not yet checked.

## Order of work

1. No InSAR processing: compare the Tay et al. rate map with the ICESat-2 trend at Kahayan-Sebangau. **Done 2026-12-10: not supported** (`script/insar_icesat2_compare.py`, `benchmark/insar_tay2025_compare.yaml`, `runs/checks/insar_tay2025_compare.md`). On low-canopy land the InSAR group medians are -0.44 to +0.15 cm/yr, while ICESat-2 shows the land rising (+7.00 cm/yr overall, +10.76 beyond 1 km from canals); Kapuas-Barito shows the same beyond 1 km (+14.31 against +0.50). The ICESat-2 rates above (including the "about 0 outside licences" control) stay indicative, and rates need InSAR. Follow-up (`script/icesat2_trend_bias.py`, `runs/checks/icesat2_trend_bias.md`): none of five tested causes (2019 drought, daylight, track mix, fire regrowth, flooding) accounts for the difference. Errors are shared along an overpass, and with intervals that resample the 27-28 overpass days (-2.36 to +17.42 and -0.14 to +27.38 cm/yr) both contain the InSAR rate, as do canal contrasts fitted on the same overpasses. An upward bias on low-canopy land is therefore not established; ICESat-2 does not resolve rates of a few cm/yr there. With the same intervals, Sugihan-Lumpur still sinks inside licences (-7.28 to -2.62 cm/yr; inside minus outside -8.38 to -2.42), Mendahara does not exclude 0, and Pulau Padang beyond 1 km from canals still rises against its LiDAR (+0.77 to +32.12). That rise is inside the production-forest licences (+50.65 cm/yr against +3.21 outside; `script/icesat2_forest_rise.py`), consistent with ATL08 taking canopy returns as ground on growing stands (canopy height not measured), so ICESat-2 trends there are not peat-surface rates.
2. Sentinel-1 bias check (optional, fully cloud via HyP3): Sentinel-1 SBAS over Kahayan-Sebangau for October 2018 to August 2024, compared with the Tay et al. map by land class and distance to canal. It tells whether C-band can stand in on drained land elsewhere; published comparisons show it reading too little subsidence (NISAR note).
3. NISAR feasibility (small, cloud notebook): coherence by land class at 12-48 days and the 2026 dry-season surface drop on track 061 D (Kahayan-Sebangau) and 119 D (Sugihan-Lumpur and Saleh-Sugihan); lists in `docs/nisar_scenes_<khg>.csv` from `script/nisar_scene_inventory.py`. Rates from NISAR need about two dry-wet cycles (2028).
4. ALOS-2 own processing, when the 2014-2025 history is needed (LiDAR dates, pre-2018 rates): path 33 frame 3700 for Sugihan-Lumpur and Saleh-Sugihan.

Write the decision rules for each step into a config before its first result exists, as for the other checks.

## Blockers on this machine (checked 2026-11-04)

- Disk: C: has 17 GB free; a 30-scene pilot is about 1.8 TB of input before processing. A NISAR GSLC stack is about 290 GB per track (13-14 dates); the 12-day GUNW pairs are about 2 GB each.
- No NASA Earthdata login: no `~/.netrc`, and the browser vault holds no saved login. Downloads from ASF need one; the owner creates `.netrc` (credentials are never typed by the agent).
- No Linux InSAR stack installed: ISCE2 alosStack runs on Linux; Docker and WSL are present. 16 cores, 16 GB RAM: tight for full-aperture ScanSAR.

## Processing chain (from the NISAR note)

ALOS-2 L1.1 → ISCE2 alosStack with range split-spectrum ionosphere correction → MintPy SBAS with closure-phase (phase-bias) correction → vertical rate assuming no horizontal motion → mean rate by licence, distance to canal and ForTy class → compare with the ICESat-2 trends and the ICESat-2-minus-LiDAR offsets. Pilot: about 30 scenes from 2018-2024 on path 33 frame 3700 (Sugihan-Lumpur and Saleh-Sugihan), the years with 14-18 scenes a year. Tay et al. multilooked 17 × 56 to about 180 m pixels, coarse for the 0-250 m canal band; use fewer looks where coherence allows. Write the success criteria into a config before the first rate exists (agreement with the ICESat-2 inside/outside-licence contrast within its interval), as for the other checks.
