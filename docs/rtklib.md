# RTKLIB: options, running, solutions

## RtkConfig

An immutable dataclass with the `rnx2rtkp` options as typed fields (Literal values are
checked). Anything RTKLIB understands but is not a field goes in `extra`.

```python
from pathlib import Path
from gnsskit import RtkConfig

conf = RtkConfig(
    posmode="static", frequency="l1+l2", soltype="forward",
    elmask=15.0, ionoopt="brdc", tropopt="saas", sateph="brdc",
    navsys="GRE",                       # letters G R E C J S I
    armode="continuous", gloarmode="off", arthres=3.0,
    rover_anttype="*", base_anttype="*",   # antenna type and height from the RINEX header
    base_postype="rinexhead",              # base position from the base RINEX header
    satantfile=Path("aux/igs20.atx"), rcvantfile=Path("aux/igs20.atx"),
    solformat="xyz",                       # ECEF position + covariance
)
conf.write("rtklib.conf")                # RTKLIB .conf file
```

| Method | Use |
|---|---|
| `RtkConfig.kinematic()` | starting point for kinematic (PPK) processing |
| `RtkConfig.from_file("x.conf")` | load an existing RTKLIB file (unknown keys go to `extra`) |
| `conf.updated(elmask=10.0)` | copy with changed fields |
| `conf.with_options({"pos2-armode": "fix-and-hold"})` | copy with raw RTKLIB keys |
| `conf.with_base_llh(lat, lon, h)` | copy with a base at a given position |
| `navsys_mask("GRE")` | the RTKLIB bit mask of a string of systems |

## Running rnx2rtkp

```python
from gnsskit import run_rnx2rtkp

pos_file = run_rnx2rtkp(
    rover_obs, base_obs, [nav_gps, nav_glo, nav_gal], conf, "output/rover.pos",
    start=pd.Timestamp("2026-11-05 10:00"), end=pd.Timestamp("2026-11-05 10:15"),  # GPST, optional
)
```

It returns the `.pos` path (RTKLIB also writes `*_events.pos`). If `rnx2rtkp` is not on
`PATH`, the error says how to install it. For baselines use `process_baseline`
([static.md](static.md)), which also extracts the result.

For choosing the options see the [RTKLIB guide](rtklib-guide.md).

## Reading

```python
from gnsskit import read_pos, read_ref_pos, read_header

pos = read_pos("output/rover.pos")   # one or several files, sorted by time
pos.head()                           # t (GPST), gps_s, Q, ns, ratio, sd columns, position columns
read_ref_pos("output/rover.pos")     # base position of the `% ref pos` header line
```

The position columns follow `out-solformat`: `x, y, z` (xyz), `lat, lon, h` (llh) or
`e, n, u` (enu); `Q` is 1 fixed, 2 float, 5 single. `pos_covariance(row)` builds the 3x3
covariance of an epoch from its standard-deviation columns.

`pos_summary(pos)` returns the quality statistics of an llh solution as a dict (Q counts, epoch
gaps, standard deviation and ratio of the fixed epochs, satellites, base age). `write_pos(path,
pos, header)` writes an llh table back as a `.pos` file, with the header lines of `read_header`.
