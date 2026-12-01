# Stop-and-go surveys (`gnsskit.stopgo`)

Per-point coordinates from a stop-and-go GNSS survey (Stonex Cube-a or Emlid Flow projects), with the
command `stopgo` or the Python API below. RTKLIB options and tools are explained in
[rtklib-guide.md](rtklib-guide.md). No extra Python dependencies; `static` needs `rnx2rtkp`.
A worked example with data (Emlid and Stonex surveys) is [example/stopgo](../example/stopgo/README.md); the full sample datasets are in the archived [stopgo](https://github.com/franioli/stopgo) repository.

## Workflow

A survey controller gives you *when* each point was occupied; RTKLIB gives you *where* the rover was. `stopgo`
joins the two: it turns each occupation into a window in GPST, then gets one coordinate per point in one of two ways.

| Command | Input | Method | RTKLIB needed |
|---|---|---|---|
| `windows` | survey file | list the occupation windows (check times, antenna height) | no |
| `extract` | survey file + kinematic `.pos` | average the epochs of a trajectory that fall in each window | no |
| `static` | survey file + RINEX (rover, base, nav) | run `rnx2rtkp` in static mode once per window | yes |

Use `extract` when you already have a kinematic solution (e.g. from Emlid Studio, RTKLIB or the vendor software)
and `static` when you want a fresh solution with your own settings. Comparing the two is a good consistency check.

Inputs: the survey is a Stonex `.PD` or an Emlid Flow `.csv`; the trajectory is an RTKLIB-style llh `.pos`
(latitude/longitude in decimal degrees, GPST or UTC time; ECEF or dms files are rejected);
RINEX obs/nav are standard RINEX 3 files. 

## Options shared by all commands

| Option | Meaning |
|---|---|
| `survey` | positional: `.PD` or `.csv` |
| `-o, --out FILE` | also write the result as CSV |
| `--points A B ...` | process only these point names |
| `--trim S` | drop `S` seconds at both ends of every window (settling after arriving, leaving early) |
| `--ant-h M` | override the antenna height of all points [m]; use `0` if the `.pos` is already reduced to the ground |
| `--leap S` | GPST - UTC [s], default 18 (valid since 2017); the survey logs UTC, RTKLIB uses GPST |

## `stopgo windows`

```sh
stopgo windows survey.PD --trim 5
```

Prints `name, start, end, n_logged, ant_h` (start/end in GPST). Check here that the windows fall inside your
RINEX/`.pos` time span before processing.

## `stopgo extract`

```sh
stopgo extract survey.csv kinematic.pos [more.pos ...] [--all-q] [--ant-h 0] [-o points.csv]
```

Averages the trajectory epochs inside each window. By default only fixed epochs (Q = 1) are used; `--all-q` also
accepts float ones. Several `.pos` files (e.g. two sessions) are merged by time. A point with no usable epoch is
printed with empty coordinates: look at `fix_pct` and `n_epochs` to see whether the window had no data or no fix.

## `stopgo static`

```sh
stopgo static survey.PD --rover rover.obs [rover2.obs ...] --base base.obs \
    --nav base.nav rover.nav [--base-pos LAT LON H] [RTKLIB options] [-o points.csv]
```

Each window is solved with `rnx2rtkp -ts/-te` (times at 1 s resolution) on the first rover file that fully covers
it; the result is the last epoch of the forward filter. Windows not covered by any rover file are reported as
"no rover data".

- **Base position.** By default read from the base RINEX header (`APPROX POSITION XYZ` plus antenna delta H).
  Override with `--base-pos LAT LON H` (WGS84, ellipsoidal) or `ant2-pos1..3` in `--conf`. Use it when the header
  is only approximate. The base file does not need to cover more than the survey span, so trimmed files are fine.
- **Navigation.** Pass every nav file needed for the systems you use (base and rover nav can be mixed).

### Multiple input files

`--rover` and `--nav` accept any number of files; `--base` takes exactly one. `stopgo` does not expand wildcards
itself: let the shell do it (quote nothing, so the pattern is expanded), or list the files explicitly.

```sh
# several rover sessions + one nav file per constellation/receiver
stopgo static survey.PD --rover rover/*.23O --base base/base.23O --nav base/*.23[NPGLH] rover/*.nav

# brace expansion for a few named files
stopgo static survey.PD --rover rover/{am,pm}.obs --base base.obs --nav base.nav rover.nav
```

- **Rover files are alternatives, not a concatenation.** Each window is solved on the first file (in the order
  given) whose time span fully covers it, so a window straddling two files gets "no rover data". Merge such files
  first (e.g. with `gfzrnx` or RTKLIB `convbin`).
- **Nav files are all passed to every run.** Order does not matter. Use a merged broadcast file (e.g. `BRDC`) or
  one file per system; a missing system silently yields no satellites of that system.
- **Argument order.** Options with several values (`--rover`, `--nav`, `--points`) consume everything up to the
  next option, so put the survey file first, as above, or end the list with another option.
- Check which file was used per point in the `source` output column.

### RTKLIB options

Built-in defaults: static mode, L1+L2, forward filter, 15 deg mask, GPS+Galileo+BeiDou, broadcast iono and
Saastamoinen troposphere, continuous ambiguity resolution (threshold 3, GLONASS AR off, BeiDou AR on).
They are layered, later ones win:

1. built-in defaults,
2. `--conf FILE`: any RTKLIB `.conf`, loaded on top of the defaults,
3. the shortcut flags below,
4. `--opt KEY=VALUE` (repeatable): any RTKLIB option by its `.conf` key.

| Option | RTKLIB key | Example |
|---|---|---|
| `--systems` | `pos1-navsys` | `GR` for GPS+GLONASS (letters `G R E C J S I`) |
| `--freq` | `pos1-frequency` | `l1`, `l1+l2`, `l1+l2+l5` |
| `--elmask` | `pos1-elmask`, `pos2-arelmask` | `10` |
| `--arthres` | `pos2-arthres` | `2.5` (lower accepts fixes more easily) |
| `--gloar` | `pos2-gloarmode` | `off`, `on`, `autocal` |
| `--opt` | any | `--opt pos1-tropopt=est-ztd` |

`--save-conf FILE` writes the effective configuration so a run can be reproduced with plain `rnx2rtkp`.
Any RTKLIB `.conf` key is valid for `--opt`/`--conf`; use `--save-conf` once to see all keys and their effective
values. Typical static tweaks: `--opt pos2-armode=fix-and-hold`, `--opt pos1-tropopt=est-ztd` (long baselines),
`--opt pos1-ionoopt=dual-freq` (very long baselines), `--arthres 2` / `--elmask 10` (more fixes, less strict).
`--exe PATH` selects a specific `rnx2rtkp` binary. The `--systems` choice must match what the rover tracks
(e.g. the Stonex S80G has no Galileo/BeiDou, so use `--systems GR`).

## Warnings

`stopgo` prints `stopgo: warning: ...` (and the Python API raises a `UserWarning`) when windows are dropped
(empty after `--trim`, or missing times in the survey) and when `--points` names a point that is not in the survey.
Re-occupied points (same name twice) are kept as separate rows.

## Output columns

| Column | `extract` | `static` |
|---|---|---|
| `name, start, end, ant_h` | point, GPST window, antenna height | same |
| `source` | `trajectory` | rover file used |
| `Q, ratio, ns` | - | RTKLIB quality (1 fix, 2 float), AR ratio, satellites |
| `fixed` | all used epochs are fixed | `Q == 1` |
| `n_epochs, fix_pct, n_used` | epochs in the window, % fixed, epochs averaged | - |
| `lat, lon, h_ant` | mean position of the antenna (ellipsoidal height) | final-epoch position |
| `sd_e, sd_n, sd_u` | scatter of the averaged epochs [m] | RTKLIB formal std of the final epoch [m] |
| `h_ground` | `h_ant - ant_h` | same |
| `d2d_field, dh_field` | horizontal and height difference to the controller's own (SINGLE) coordinates, when available | same |

The two `sd` flavours differ in meaning: compare them across points of the same command, not between commands.
With `-o`, the CSV keeps full precision (9 decimals).

## Python API

```python
from pathlib import Path

from gnsskit import header_llh, read_pos
from gnsskit.stopgo import (
    STATIC_CONFIG, add_ground_and_checks, extract_from_trajectory,
    occupation_windows, process_static, read_survey,
)

occ = read_survey("project/ronconi.PD")        # Stonex .PD or Emlid .csv; read_stonex / read_emlid directly
w = occupation_windows(occ, trim_s=5)          # adds GPST start/end

# 1) average a kinematic trajectory
pos = read_pos(["rover/a.pos", "rover/b.pos"], fmt="llh")   # time-sorted, `t` in GPST
res = extract_from_trajectory(w, pos, fix_only=True)        # one `kinematic.average` per window

# 2) or run static rnx2rtkp per window
base = Path("base/base.23O")
cfg = STATIC_CONFIG.updated(navsys="GR").with_base_llh(*header_llh(base))
# RtkConfig.from_file(conf, STATIC_CONFIG) starts from a .conf; see rtklib.md for all options
rovers = sorted(Path("rover").glob("*.23O"))   # several files: expand globs yourself
navs = sorted(Path("base").glob("*.23P")) + sorted(Path("rover").glob("*.nav"))
res = process_static(w, rovers, base, navs, cfg, progress=print)

res = add_ground_and_checks(res, w)            # h_ground, d2d_field, dh_field
```

| Module | Contents |
|---|---|
| `gnsskit.stopgo.receivers` | `read_survey` (by extension), `read_stonex`, `read_emlid`, `read_stonex_points` / `read_stonex_epochs` (raw `.PD` tables) |
| `gnsskit.stopgo.survey` | `occupation_windows`, `assign_rover`, `extract_from_trajectory`, `process_static`, `add_ground_and_checks`, `STATIC_CONFIG` |

The RTKLIB side (`RtkConfig`, `run_rnx2rtkp`, `solve_static`, `read_pos`, `rinex_span`, `header_llh`, `navsys_mask`) and
the averaging (`kinematic.average`) are the shared gnsskit functions. Not to be confused with `gnsskit.read_occupations`,
which derives occupations from RINEX files ([rinex.md](rinex.md)), not from a survey controller.

## Adding support for another receiver

`stopgo` only needs one thing from a survey: **when each point was occupied**. A reader turns the controller's
export into a table of occupations; everything else (`windows`, `extract`, `static`) is receiver-independent.
`read_stonex` (SQLite project) and `read_emlid` (CSV export) are the reference implementations.

Write `read_<vendor>(path: Path) -> pd.DataFrame` in `gnsskit/stopgo/receivers.py`, one row per point, and add its
file extension to the `READERS` dict (dispatch is by extension; if the new export is also a `.csv`, look at the
header columns instead).

| Column | Required | Meaning |
|---|---|---|
| `name` | yes | point name (string) |
| `t0_utc`, `t1_utc` | yes | start and end of the occupation, **naive UTC** `datetime64` |
| `ant_h` | yes | antenna height [m], the value to subtract from the solution height to reach the ground |
| `n_logged` | yes | number of epochs logged (shown by `stopgo windows`) |
| `field_lat`, `field_lon`, `field_h` | optional | the controller's own coordinates (ellipsoidal height); all three enable the `d2d_field`/`dh_field` checks |
| `code` | optional | point code |

Check against your receiver's data:
- **Time system.** Controllers log UTC or local time; `stopgo` converts UTC to GPST by adding the leap seconds
  (18 s, `--leap` to change). A wrong offset shifts every window and shows up as empty or unfixed points.
- **Antenna height.** Make sure it is the height the solution refers to. If the kinematic `.pos` was already
  reduced to the ground by the processing software, run `extract` with `--ant-h 0`.
- **Heights.** `field_h` must be ellipsoidal, like the RTKLIB output. Orthometric heights make `dh_field` meaningless.
- **Deleted or test points.** Drop them in the reader (Stonex: `DeleteSign = 0`).
- **No averaging windows exported?** Derive them from whatever the receiver does log (per-epoch records with a
  point id, event marks, point-collection start/stop times).

Add a test with a tiny inline fixture (see `tests/stopgo/test_stopgo_emlid.py`): column names, UTC conversion, sort order.
Compare `extract` and `static` with the vendor's own post-processed coordinates if it provides them; this catches
time-offset and antenna-height mistakes quickly.

## Troubleshooting

- **All points empty / "no rover data".** The windows are outside the file span: run `windows` and compare with the
  RINEX/`.pos` time range; check `--leap`.
- **Points float in `static`.** Short windows (30 s) on a long baseline often cannot fix. Try `--arthres`, a longer
  window (less `--trim`), more systems, or use `extract` on a kinematic solution that has converged beforehand.
- **Heights off by the antenna height.** The `.pos` may already be reduced to the ground: use `--ant-h 0`
  (see the sample READMEs for examples of both cases).
- **`rnx2rtkp` not found.** See the install hints in the README.
