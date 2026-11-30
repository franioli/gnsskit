# RINEX observation files

RINEX 3 observation files (`.26o`, `.obs`). All functions are in `gnsskit` and read the file
directly; none needs RTKLIB.

## Inspect

```python
from pathlib import Path
from gnsskit import find_rinex_obs, obs_summary, rinex_span, satellite_stats, signal_stats

files = find_rinex_obs([Path("example/static-network/obs")])  # files and/or folders

first, last = rinex_span(files[0])      # GPST of the first and last epoch
obs_summary(files[0])                   # dict: span, interval, gaps, markers, satellites
satellite_stats(files[0])               # per satellite: epochs, completeness
signal_stats(files[0])                  # per observation code: completeness, SNR
```

`header_xyz(file)` and `header_llh(file)` return the antenna position of the header.
`scripts/obs_stats.py` does all this for many files at once and writes CSV tables.

## Trim and decimate

```python
import pandas as pd
from gnsskit import trim_rinex

trim_rinex(
    "MIL3.26o", "out/MIL3_short.26o",
    start=pd.Timestamp("2026-11-05 10:00"),   # GPST, inclusive; None = from the start
    end=pd.Timestamp("2026-11-05 10:30"),
    interval=30,                              # keep epochs at multiples of 30 s
    systems="GRE",                            # drop other constellations (BeiDou, QZSS)
    marker="MIL3",                            # new MARKER NAME (optional)
)
```

The header (`INTERVAL`, first/last epoch, satellite counts) is updated and event records
are dropped. With `use_convbin=True`, RTKLIB `convbin` is tried first.
`scripts/trim_rinex.py` is the command-line version, also able to cut one file per surveyed
point.

## Survey occupations

For a survey with many files (point, receiver and session per file):

```python
from gnsskit import read_occupations, sessions_from_overlap, flag_stale_headers

occ = read_occupations(files)            # point, receiver, first, last, x, y, z per file
occ = read_occupations(files, name_pattern=r"(?P<session>s\d+)_(?P<point>[^_.]+)")
flag_stale_headers(occ)                  # header position of another point (not updated)
sessions_from_overlap(occ)               # number the observing windows from the times
```

Point and receiver come from the file name if `name_pattern` has the groups `point`,
`receiver`, `session`, otherwise from the header (or the marker typed on site, for Leica).
The table feeds `plot_occupations` ([plot.md](plot.md)).
