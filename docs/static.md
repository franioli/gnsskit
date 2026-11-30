# Static baselines and network adjustment

The pipeline of [example/static-network](../example/static-network/README.md): baselines with
RTKLIB, loop closures, least-squares adjustment. The adjustment needs the `network` extra
(`scipy`, `pyproj`).

## 1. Baselines

A `BaselineResult` is the ECEF vector `base -> rover` with its covariance and quality
(`q`, `ns`, `ratio`, fixed percentage of the epochs). `BaselineResult`, `read_baselines`,
`write_baselines` and `extract_baseline` are in `gnsskit.static`.

```python
from pathlib import Path
from gnsskit import baselines_to_df, process_baseline, rinex_span
from gnsskit.static import write_baselines

obs, nav = Path("obs"), sorted(Path("nav").glob("MIL3.26?"))
results = []
for session, base, rover in [("s1", "MIL3", "A1"), ("s2", "A1", "A2")]:
    base_obs, rover_obs = obs / f"{session}_{base}.26o", obs / f"{session}_{rover}.26o"
    (b0, b1), (r0, r1) = rinex_span(base_obs), rinex_span(rover_obs)
    results.append(process_baseline(
        rover, base, rover_obs, base_obs, nav, conf,      # conf: RtkConfig (rtklib.md)
        out=f"output/{session}_{base}-{rover}.pos",
        start=max(b0, r0), end=min(b1, r1),              # common time span
        session=session,
    ))
results = [r for r in results if r]          # None if RTKLIB gave no solution

write_baselines(results, "output/baselines.csv")   # read_baselines() loads it back
df = baselines_to_df(results)                      # one row per baseline
```

`r.is_good(min_ratio=3, min_sats=6)` tells if a baseline is fixed and reliable. A single
rover solution over a window is `solve_static(rover, base, nav, conf, start, end)`.

## 2. Local frame

Rotate baselines to east-north-up before closures or adjustment in a local frame
(`dENU = R dXYZ`, `C_ENU = R C R^T`):

```python
from dataclasses import replace
import numpy as np
from gnsskit import ENUFrame

R = ENUFrame.from_ecef(np.array([4421979.9187, 718518.3650, 4524921.2364])).rotation
enu = [replace(b, dxyz=R @ b.dxyz, cov=R @ b.cov @ R.T) for b in results]
```

## 3. Loop closures

```python
from gnsskit import loop_closures

loop_closures(results)                         # ECEF: columns dx, dy, dz, closure [m]
loop_closures(enu, axes=("E", "N", "U"))       # same on the ENU baselines
```

One row per triangle, largest misclosure first. It should be a few centimetres at most for
short baselines; a large value points to a bad baseline.

## 4. Network adjustment

```python
from gnsskit.static.network import adjust_network, coordinate_table, residual_table

good = [b for b in results if b.is_good()]
adj = adjust_network(good, fixed={"MIL3": (4421979.9187, 718518.3650, 4524921.2364)})

adj.sigma_v_hat          # a-posteriori variance factor, ~1 if the model is right
coordinate_table(adj)    # ECEF, geographic, UTM and standard deviations of every point
residual_table(adj)      # residuals, redundancy and normalised residual per observation
```

`stochastic` selects the error model: `"rtklib_scaled"` (default, RTKLIB covariance times
`k_s`), `"rtklib"` (formal covariance, too optimistic) or `"apriori"` (`sigma_h`, `sigma_v`
as constant + ppm of the length). `adj` also holds the matrices (`A`, `Q`, `Cxx`, `R`, ...)
used by the notebook `network_adjustment.ipynb`, which shows the same computation step by
step; `weighted_least_squares(A, Q, y0, b)` is the bare solver.

## 5. Export

`write_move3(results, "move3/", "project", origin=("MIL3", X, Y, Z))`: see
[interop.md](interop.md).
