# gnsskit documentation

gnsskit processes GNSS data with RTKLIB (`rnx2rtkp`) and adjusts the results. It is a set of
plain functions around pandas DataFrames and a few dataclasses; every function has a
docstring with its arguments (`help(gnsskit.read_pos)`).

| Page | Topic | Main functions |
|---|---|---|
| [rinex.md](rinex.md) | Inspect, trim and decimate RINEX observation files, survey occupations | `obs_summary`, `trim_rinex`, `read_occupations` |
| [rtklib.md](rtklib.md) | RTKLIB options, running `rnx2rtkp`, reading `.pos` files | `RtkConfig`, `run_rnx2rtkp`, `read_pos` |
| [static.md](static.md) | Static baselines, loop closures, network adjustment | `process_baseline`, `loop_closures`, `adjust_network` |
| [kinematic.md](kinematic.md) | Trajectories: interpolation at given times, averages | `interpolate`, `average`, `offset_llh` |
| [stopgo.md](stopgo.md) | Stop-and-go surveys from Stonex / Emlid projects, `stopgo` CLI | `read_survey`, `process_static`, `extract_from_trajectory` |
| [rtklib-guide.md](rtklib-guide.md) | Guide to RTKLIB options, AR ratio, `convbin`, `str2str` | - |
| [dji.md](dji.md) | DJI drone PPK, per-photo positions, image geotagging, `djippk` CLI | `read_mrk`, `build_events`, `write_exif` |
| [refsys.md](refsys.md) | Time systems, ECEF / geodetic / local ENU | `to_gpst`, `ENUFrame`, `ecef_to_llh` |
| [plot.md](plot.md) | Visibility, occupation, baseline and `.pos` plots | `plot_visibility`, `plot_baselines`, `plot_pos` |
| [interop.md](interop.md) | MOVE3 projects, StarNet files, SINEX, GeoJSON, Metashape, MOVE3 report tables | `write_move3`, `write_starnet`, `write_sinex`, `write_geojson`, `write_metashape_reference`, `read_move3_report` |

Command-line tools are in [../scripts](../scripts/README.md) and a complete worked example in
[../example/static-network](../example/static-network/README.md).

## Install

```sh
pip install gnsskit              # numpy, pandas: RINEX tools, .pos reading, baselines, closures
pip install 'gnsskit[network]'   # + scipy, pyproj: network adjustment, UTM tables
pip install 'gnsskit[plot]'      # + matplotlib: plots
pip install 'gnsskit[all]'       # everything
```

`rnx2rtkp` ([RTKLIB demo5](https://github.com/rtklibexplorer/RTKLIB)) is needed only to run
RTKLIB; see the main [README](../README.md#rtklib-required-separately).

## Conventions

- **Times** are naive pandas Timestamps in **GPST** unless stated. `to_gpst` and
  `gpst_to_local` convert from and to UTC and local time.
- **Coordinates** are ECEF in metres unless stated. Baselines are `base -> rover`
  vectors with a 3x3 covariance in m².
- **Point names** stay strings (`"063604"`, not 63604): read CSV tables with
  `dtype={"base": str, "rover": str}`.
- **Paths** can be `str` or `pathlib.Path`.

## Typical workflow

```
RINEX  ->  trim_rinex          (window, decimation)                  rinex.md
       ->  RtkConfig           (processing options)                  rtklib.md
       ->  process_baseline    (rnx2rtkp per baseline)               static.md
       ->  loop_closures       (consistency check)                   static.md
       ->  adjust_network      (least squares, fixed points)         static.md
       ->  write_move3         (optional, other software)            interop.md
```
