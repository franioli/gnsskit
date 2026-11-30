# Plots

Need the `plot` extra (matplotlib). Each function saves a PNG if `out` is given and returns
the matplotlib figure.

```python
from gnsskit import plot_baselines, plot_occupations, plot_pos, plot_visibility
```

| Function | Shows |
|---|---|
| `plot_visibility(files, "visibility.png")` | satellites tracked over time, one panel per RINEX file (as in RTKPLOT) |
| `plot_occupations(occ, "map.png", stations={...})` | where, when and with which receiver each point was occupied; `occ` from `read_occupations` |
| `plot_baselines(df, "network.png", fixed={...})` | the baseline network as arrows base -> rover; `df` from `baselines_to_df` |
| `plot_pos("rover.pos", "rover.png")` | an RTKLIB solution, static or kinematic, llh / xyz / enu |

```python
from pathlib import Path
from gnsskit import find_rinex_obs, plot_occupations, plot_visibility, read_occupations

files = find_rinex_obs([Path("example/static-network/obs")])
plot_visibility(files, "visibility.png")
occ = read_occupations(files)
occ = occ[occ.point != "MIL3"]
plot_occupations(occ, "map.png", stations={"MIL3": (4421979.9187, 718518.3650, 4524921.2364)},
                 basemap=False)   # True: OpenStreetMap tiles, needs internet
```

`plot_baselines(df, ..., fixed={"MIL3": xyz})` needs the ECEF position of the fixed points
to place the network. The scripts `obs_stats.py` and `occupation_map.py` wrap the first two.
