# Reference systems

`gnsskit.refsys`; `to_gpst`, `utc_to_gpst`, `gpst_to_local`, `ENUFrame`, `enu_diff` and the ellipsoids are also in
`gnsskit`. Default ellipsoid: GRS80 (`WGS84` is
available, the differences are sub-millimetre).

## Time

```python
from gnsskit import gpst_to_local, to_gpst, utc_to_gpst

utc_to_gpst(t)                              # UTC -> GPST (+18 s leap seconds)
gpst_to_local(t, tz="Europe/Rome")          # GPST -> local civil time, with DST
to_gpst("2026-11-05 10:50", "local")        # parse a GPST / UTC / local time -> GPST
```

`t` is a Timestamp or a Series. `gnsskit.refsys.gps_seconds(t)` gives seconds since the
GPS epoch.

## Space

```python
import numpy as np
from gnsskit import ENUFrame
from gnsskit.refsys import ecef_to_llh, llh_to_ecef

xyz = llh_to_ecef(45.478, 9.230, 150.0)            # geodetic [deg, deg, m] -> ECEF
lat, lon, h = ecef_to_llh(*xyz)

frame = ENUFrame.from_ecef(xyz)                    # local frame tangent at a point
frame = ENUFrame.from_llh(45.478, 9.230, 150.0)
enu = frame.to_enu(points_xyz)                     # (n, 3) ECEF -> east, north, up
xyz = frame.to_ecef(enu)
frame.rotation                                     # 3x3 ECEF -> ENU matrix R
```

Baselines are vectors: rotate them with `R @ d` and their covariances with `R @ C @ R.T`,
without translating (see [static.md](static.md)). `enu_diff` gives the ENU offsets of
points from reference points by small-difference approximation.
