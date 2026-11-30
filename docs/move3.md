# MOVE3 export (`gnsskit.export`)

Export static baselines (ECEF + 3x3 covariance) to MOVE3, with no extra dependencies.
Reference: `File_Specification_MOVE3.pdf`, section 1.1. Both the StarNet import and the
native project are confirmed to load in MOVE3.

## 1. Quick start

From Python, straight from the baselines of `process_baseline` / `read_baselines`, or from
the CSV written by `write_baselines`:

```python
from gnsskit import write_move3, write_starnet

# complete native project: MY.gco + MY.obs + MY.prj
write_move3("baselines.csv", "move3/", "MY", origin=("MIL3", 4421979.9187, 718518.3650, 4524921.2364),
            rename={"mil": "MIL3"}, m0=10.0)
# StarNet file MY.gps, imported into an open project
write_starnet(baselines, "move3/", "MY", rename={"mil": "MIL3"})
```

From the command line (`pip install gnsskit` provides `gnsskit-move3`):

```
gnsskit-move3 native baselines.csv --project MY --origin MIL3 4421979.9187 718518.3650 4524921.2364 \
    --rename mil=MIL3 --outdir move3
gnsskit-move3 starnet baselines.csv --rename mil=MIL3 --outdir move3
```

Add `fix_origin=True` / `--fix_origin` to write the origin as fixed (`*`) in the `.gco`;
otherwise mark the fixed point in the Stations table of MOVE3.

Then open `MY.prj` in MOVE3 (Project > Open). Close the project without saving if the
tables are empty: saving an empty or wrongly set-up project overwrites the generated
files. Generate into a fresh folder.

## Input CSV (when a file is given)

The CSV written by `write_baselines` (`baselines_to_df(...).to_csv`): one baseline per row,
ECEF `dx, dy, dz` [m] and the covariance upper triangle `cov_xx ... cov_zz` [m^2] of the
vector base -> rover, plus the other `BaselineResult` columns (`session`, `epoch`, `Q`,
`ns`, `ratio`; `session` is only written in the StarNet `G0` record). Do not use an ENU
table: it has the same column names but ENU values.

### Where the CSV comes from: RTKLIB `.pos` files

RTKLIB (`rnx2rtkp`) writes one `.pos` text file per baseline (rover vs base),
e.g. `output/g2_s1_mil-A1.pos`. With `out-solformat=xyz` it has a `%` header
(input files, observation start/end, base position `ref pos`) and one row per epoch:

| Column | Meaning |
|---|---|
| `GPST` | epoch (GPS time) |
| `x-ecef`, `y-ecef`, `z-ecef` [m] | **rover position** in ECEF (WGS84), not the baseline |
| `Q` | solution quality: 1 fixed, 2 float, 3 SBAS, 4 DGPS, 5 single, 6 PPP |
| `ns` | number of satellites |
| `sdx`, `sdy`, `sdz` [m] | standard deviations of x, y, z |
| `sdxy`, `sdyz`, `sdzx` [m] | covariance terms as signed square roots: `sign(cov) * sqrt(abs(cov))`, so `cov_xy = sdxy * abs(sdxy)` |
| `age` | age of differential [s] (0 for post-processing) |
| `ratio` | ambiguity-resolution ratio test (fix accepted above `arthres`, here 3.0) |

In the notebook the static solution is cumulative, so the **last epoch** is the
final one. The CSV row is built from it: `dx, dy, dz` = rover position minus base
position (`ref pos`), and `cov_xx = sdx^2`, `cov_xy = sdxy*abs(sdxy)`, `cov_xz =
sdzx*abs(sdzx)`, and so on. Values in the `.pos` have 4 decimals (0.1 mm), so the
covariances are quantized: this is the resolution of the standard deviations in the
`.obs`. Check `Q = 1` (fixed) in the last row: a float solution (`Q = 2`) is much
less precise.

Options (`-h` after the subcommand shows them with descriptions):

| Option (CLI) / argument | `native` | `starnet` | Meaning |
|---|---|---|---|
| `csv` | required | required | baselines CSV (see "Input CSV (when a file is given)") |
| `--project NAME` | required | optional (default `project`) | native: project name = `.prj` base name; starnet: name of `NAME.gps` |
| `--origin NAME X Y Z` | required | - | station with known ECEF coordinates [m] (RINEX `APPROX POSITION XYZ` of the base) |
| `--fix_origin` | optional | - | mark the origin as fixed (`*`) in the `.gco`; without it, fix it in the MOVE3 GUI |
| `--outdir` | optional | optional | output folder (default `.`) |
| `--m0` | optional | optional | sd multiplication factor, default 10 |
| `--rename mil=MIL3` | optional | optional | station names in MOVE3 (max 16 characters) |

## 2. Native project

All files start with a 4-record header (`MOVE3 V4.5.1 <TYPE> file`, `$`, project
name, `$`).

**`PROJECT.gco`**: station coordinates.

```
COORDINATES XYZ            <- must equal GPSCoordType in the .prj
$
MIL3  X*  Y*  Z*           <- '*' directly after a value = known (fixed)
A1    X   Y   Z            <- no '*' = approximate
$
```

MOVE3 needs approximate coordinates for every station, and the CSV has none.
gnsskit takes one station from `origin` and propagates the others along the
baselines (MOVE3's own "compute approximate coordinates" gives the same result).

**`PROJECT.obs`**: one `DX` record per baseline (one CSV row).

```
ANGLEUNIT GON              <- must equal AngleUnit in the .prj
$

DX  from  to  dX  dY  dZ  sdX  corrXY  sdY  corrXZ  corrYZ  sdZ  M0  f
$
```

- `dX dY dZ`: columns `dx, dy, dz` [m].
- **The values in the `DX` record are standard deviations [m], not variances**
  (spec 1.1.4: "standard deviation DX", "standard deviation DY", ...). The
  correlations are dimensionless coefficients between -1 and 1. The CSV, instead,
  holds a covariance matrix C [m^2], so gnsskit converts it:

  | `.obs` field | Value | Unit |
  |---|---|---|
  | `sdX`, `sdY`, `sdZ` | `sqrt(C11)`, `sqrt(C22)`, `sqrt(C33)` | m |
  | `corrXY` | `C12 / (sdX sdY)` | - |
  | `corrXZ` | `C13 / (sdX sdZ)` | - |
  | `corrYZ` | `C23 / (sdY sdZ)` | - |

  Field order in the record: sdX, corrXY, sdY, corrXZ, corrYZ, sdZ. Example: a
  covariance `cov_xx = 6.4e-7 m^2` becomes `sdX = 0.0008 m`. The sds are printed
  with 4 decimals (0.1 mm); the RTKLIB covariances in the CSV have the same resolution.
- `M0 f`: multiplication factor (any positive value). The spec does not say
  explicitly what it multiplies; it is assumed to scale the standard deviations
  (like the "Multiplication factor for Standard Deviations" of the import dialog),
  so variances scale by `f^2`. The StarNet file instead carries **variances and
  covariances** [m^2] (`G2`, `G3`), hence gnsskit multiplies them by `m0^2`.
- Repeated baselines (MIL3->A1 in s1 and s4) are kept as separate records.
- The header accepts only `ANGLEUNIT` and an optional `LINEARUNIT` (factor to metres).

**`PROJECT.prj`**: built from the template embedded in the module
(`PRJ_TEMPLATE`), with these keys set for a GPS-only XYZ project: `TerCoord NO`,
`TerObserv NO`, `GPSCoord YES`, `GPSObserv YES`, `Projection NONE`, WGS84
ellipsoid, `GPSCoordType XYZ`, `AngleUnit GON`. `TerCoord YES` without a `.tco`
makes MOVE3 report "errors or warnings detected".

The Projection field is greyed out once known coordinates are loaded. This is not
needed for an XYZ network; the stations table then shows XYZ.

## 3. StarNet `.gps` import

Import/export > Import GNSS/GPS file, Manufacturer **Other**, file type
**StarNet (*.gps)**. Layout (MicroSurvey StarNet help, "GPS Vector Data"), one
block per baseline:

```
.GPS WEIGHT COVARIANCE         <- once at the top
G0  'label                     <- free text
G1  MIL3-A1  dX  dY  dZ        <- from-to, ECEF [m]
G2  Cxx  Cyy  Czz              <- variances [m^2]
G3  Cxy  Cxz  Cyz              <- covariances [m^2]
```

- The format has no `M0` field: gnsskit multiplies the covariances by `m0^2`.
  Alternatively use `--m0 1` and set the "Multiplication factor for Standard
  Deviations" in the import dialog.
- Units of G2/G3 are not stated in the source; m^2 is assumed.
- No station coordinates are imported, and MOVE3 invents placeholders (identical
  for all stations, or an arbitrary start point). Afterwards, in the Stations
  table, enter the XYZ of one station (mark it fixed) and run "compute
  approximate coordinates".

## 4. A priori standard deviations

Not mandatory: the `.obs` and the StarNet file already carry the RTKLIB
covariance of each baseline, which MOVE3 uses. RTKLIB fixed solutions are
optimistic (about 1 mm; loop closures reach 2-3 cm), hence the factor 10. Where
to change it:

- `m0` / `--m0` (default 10).
- In the `.obs`: edit `M0 f` of a baseline, or use the simple form
  `absolute_sd  ppm` (e.g. `0.0100  1.0`) instead of the covariance.
- StarNet import dialog: default standard deviation and multiplication factor
  (untested).
- In the `.prj`: `SigmaAbsDX` / `SigmaRelDX` are used for baselines without a
  precision of their own.

Tune the factor until the F-test of the free-network adjustment (Compute >
MOVE3, Results) is accepted, then run the constrained adjustment.

## 5. File formatting rules (specification, section 1.1)

- Fields are free-position, but must be separated by **at least two spaces**.
  Single spaces do not separate fields (this was the bug in the first `DX`
  records). Tabs are not mentioned in the spec: use spaces.
- The order of fields in a record is fixed. Maximum record length: 255 characters.
- Station names: up to 16 characters, no two consecutive spaces.
- Blocks are separated by a record starting with `$` (a comment may follow).
  The header is 4 records (network name at most 30 characters) and **every file
  must end with a `$` record**.
- Flags (`*` known, `#` deselected) go directly after the value, with no space.
- MOVE3 does not supply default standard deviations: 0.0 stays 0.0.
- Use CRLF line endings.
- Project name, file names and header name must agree: on the shared drive the
  file names are case-sensitive (`test_reteA_gr2` is not `test_retea_gr2`).

## 6. Troubleshooting

| Symptom | Likely cause |
|---|---|
| "There are errors or warnings detected" | `TerCoord YES` without a `.tco`, a missing closing `$`, fields separated by one space, or a malformed record |
| Tables empty after opening | `.gco` / `.obs` overwritten by an empty project; wrong file names |
| "Sharing violation" on the `.prj` | another MOVE3 instance or program holds the file; close it |
| All stations at the same point, height 0 | StarNet placeholders; enter real coordinates (section 3) |
