# Interoperability with other software (`gnsskit.interop`)

Write static baselines (ECEF `dx, dy, dz` + 3x3 covariance) for MOVE3 and StarNet, write
adjusted coordinates as SINEX and GeoJSON, and read MOVE3 adjustment reports. No extra dependencies. Reference: MOVE3 `File_Specification_MOVE3.pdf`,
section 1.1 (both the native project and the StarNet import are confirmed to load in MOVE3).

| Function | CLI | Purpose |
|---|---|---|
| `write_move3` | `gnsskit-move3 native` | MOVE3 project: `.gco` + `.obs` + `.prj` |
| `write_starnet` | `gnsskit-starnet` | StarNet `.gps` vectors (also importable in MOVE3) |
| `write_sinex` | - | Adjusted coordinates + covariance (`adjust_network` result) as SINEX 2.02 |
| `write_geojson` | - | Adjusted points and baselines as GeoJSON (QGIS, web maps) |
| `write_metashape_reference` | - | Camera positions (e.g. interpolated at photo times) as a Metashape reference file |
| `read_move3_report`, `read_move3_folder` | `gnsskit-move3 report` | MOVE3 HTML report -> pandas tables |

## 1. Input baselines

Baselines from `process_baseline` / `read_baselines`, or the CSV written by `write_baselines`:
one baseline per row, `dx, dy, dz` [m] and covariance `cov_xx ... cov_zz` [m^2] of the vector
base -> rover (not the ENU table: same column names, ENU values). They are built from the
last epoch of the RTKLIB `.pos` file (`dx` = rover minus `ref pos`; `sdxy`, `sdyz`, `sdzx` are
signed square roots, `cov_xy = sdxy * abs(sdxy)`). The `.pos` has 4 decimals (0.1 mm), which
is the resolution of the covariances. Check `Q = 1` (fixed) in the last row.

Common options (`-h` lists them): `--rename mil=MIL3` (station names, max 16 characters, no
spaces), `--m0` (sd multiplication factor, default 10), `--outdir`.

RTKLIB fixed solutions are optimistic (about 1 mm; loop closures reach 2-3 cm), hence
`m0 = 10`. Tune it until the F-test of the free-network adjustment is accepted, then run the
constrained adjustment.

## 2. MOVE3 native project

```python
from gnsskit import write_move3
write_move3("baselines.csv", "move3/", "MY", origin=("MIL3", 4421979.9187, 718518.3650, 4524921.2364),
            rename={"mil": "MIL3"}, m0=10.0, fix_origin=True)
```

```
gnsskit-move3 native baselines.csv --project MY --origin MIL3 4421979.9187 718518.3650 4524921.2364 \
    --rename mil=MIL3 --outdir move3 [--fix_origin]
```

Open `MY.prj` in MOVE3 (Project > Open). Generate into a fresh folder, and close without saving
if the tables are empty: saving an empty project overwrites the files. Without `fix_origin`,
mark the fixed point in the Stations table.

- **`.gco`**: `COORDINATES XYZ`, then `NAME X Y Z`; `*` right after a value = known. MOVE3
  needs approximate coordinates for all stations: gnsskit takes the `origin` and propagates
  them along the baselines.
- **`.obs`**: one record per baseline (repeated baselines stay separate):
  `DX from to dX dY dZ sdX corrXY sdY corrXZ corrYZ sdZ M0 f`. The values are **standard
  deviations [m]** and correlations (spec 1.1.4), converted from the covariance C:
  `sdX = sqrt(C11)`, `corrXY = C12 / (sdX sdY)`, and so on. `M0 f` multiplies the sds (assumed:
  the spec does not say), so variances scale by `f^2`.
- **`.prj`**: from `PRJ_TEMPLATE` with `TerCoord NO`, `TerObserv NO`, `GPSCoord YES`,
  `GPSObserv YES`, `Projection NONE`, WGS84, `GPSCoordType XYZ`, `AngleUnit GON`.
  `TerCoord YES` without a `.tco` triggers "errors or warnings detected". Defaults for
  baselines without precision: `SigmaAbsDX` / `SigmaRelDX`.

File rules (spec 1.1): fields separated by **at least two spaces**, fixed field order, records
up to 255 characters, station names up to 16 characters, blocks separated by `$` and every file
ends with a `$` record, flags (`*` known, `#` deselected) right after the value, CRLF line
endings, project/file/header names equal (case-sensitive on shared drives). MOVE3 gives no
default standard deviations: 0.0 stays 0.0.

## 3. StarNet `.gps` file

```python
from gnsskit import write_starnet
write_starnet("baselines.csv", "move3/", "MY", rename={"mil": "MIL3"})
```

MicroSurvey StarNet "GPS Vector Data", one block per baseline:

```
.GPS WEIGHT COVARIANCE         <- once at the top
G0  'label
G1  MIL3-A1  dX  dY  dZ        <- from-to, ECEF [m]
G2  Cxx  Cyy  Czz              <- variances [m^2] (units assumed)
G3  Cxy  Cxz  Cyz              <- covariances [m^2]
```

There is no `M0` field, so the covariances are multiplied by `m0^2` (or use `--m0 1` and the
multiplication factor of the import dialog).

Import in MOVE3: Import/export > Import GNSS/GPS file, Manufacturer **Other**, type
**StarNet (*.gps)**. No coordinates are imported and MOVE3 invents placeholders (all stations
at one point, height 0): enter the XYZ of one station in the Stations table (fixed) and run
"compute approximate coordinates".

## 4. SINEX

`write_sinex` writes the result of `adjust_network` (needs the `network` extra to run it) as a
SINEX 2.02 file, the IERS/IGS format for station coordinates with full covariance, read by
Bernese, GAMIT and similar software.

```python
from gnsskit import write_sinex
write_sinex(adj, "network.snx", agency="POL", rename={"063604": "3604"})
```

- Parameters `STAX/STAY/STAZ` [m]: the adjusted points (constraint code 2) followed by the
  held points (code 0, sd 0, also in `SOLUTION/APRIORI`). Header constraint code 0.
- `SOLUTION/MATRIX_ESTIMATE L COVA`: the full covariance of the adjusted points [m^2]. It
  already contains the a-posteriori variance factor, so `VARIANCE FACTOR` is 1 and the factor
  is written in a comment line.
- Site codes have at most 4 characters (SINEX A4): use `rename` for longer names. DOMES is
  `---------` (not available), point code `A`, solution `1`, technique `P` (GNSS).
- Epochs are the baseline epochs converted from GPST to UTC. Format checked against the
  SINEX 2.02 specification and by reading the file back; not tried in other software.

## 5. GeoJSON

```python
from gnsskit import write_geojson
write_geojson(adj, "network.geojson")
```

One FeatureCollection (WGS84 lon, lat, ellipsoidal height): a Point per station (`name`, `fixed`,
ECEF `X Y Z`, `sd_E sd_N sd_U` [m]) and a LineString per baseline (`session`, `from`, `to`,
`length_m`). Opens directly in QGIS. Camera positions of a kinematic flight: Metashape below and [dji.md](dji.md).

## Metashape camera positions

`write_metashape_reference(labels, pos, path, min_acc=0.03)` writes one position per image
(`label,lon,lat,alt,acc_E,acc_N,acc_h,Q`) for Reference pane > Import Reference. `pos` is an llh table with
standard deviations, such as `interpolate` output; the accuracies are floored at `min_acc`.
The DJI workflow is in [dji.md](dji.md).

## 6. MOVE3 adjustment report

Parses `PROJECT.out1.html` (UTF-16) for GNSS-only, terrestrial or combined networks, free or
constrained.

```python
from gnsskit import read_move3_report, read_move3_folder

rep = read_move3_report("move3/MY.out1.html")
rep["summary"]    # dict: counts, dof, F-test / chi-square results, variance components, n_rejected
rep["points"]     # DataFrame: station, X, Y, Z (or X, Y, H), *_sd, *_corr, known, ellipses
rep["obs_tests"]  # DataFrame: one row per observation: MDB, red_pct, BNR, w_test, resid, ...
tables = read_move3_folder("move3/")   # every *.out*.html below, three concatenated tables
```

`gnsskit-move3 report move3/ -o results` writes `summary.csv`, `points.csv`, `obs_tests.csv`.
`obs_tests` joins TEST OF OBSERVATIONS with ADJUSTED OBSERVATIONS (residuals); deselected
observations are in neither. `n_rejected` counts |w| above the critical value of the report.
Only the GNSS-only layout has been tested.

## 7. Troubleshooting

| Symptom | Likely cause |
|---|---|
| "There are errors or warnings detected" | `TerCoord YES` without a `.tco`, missing closing `$`, fields separated by one space, malformed record |
| Tables empty after opening | `.gco` / `.obs` overwritten by an empty project; wrong file names |
| "Sharing violation" on the `.prj` | another MOVE3 instance holds the file |
| All stations at one point, height 0 | StarNet placeholders, see section 3 |
