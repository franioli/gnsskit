# Kinematic trajectories

Process a moving rover against a base with `RtkConfig.kinematic()` and `run_rnx2rtkp`
([rtklib.md](rtklib.md)), then sample the solution. The full case (a drone with photo
events) is [example/kinematic](../example/kinematic/README.md).

```python
from gnsskit import RtkConfig, interpolate, read_pos, run_rnx2rtkp
from gnsskit.kinematic import average

conf = RtkConfig.kinematic().updated(frequency="l1+l2", solformat="llh")
conf = conf.with_base_llh(lat, lon, h)          # base position, if not in the base header
pos = read_pos(run_rnx2rtkp(rover, base, [nav], conf, "output/rover.pos"))
```

## Position at given times

```python
from gnsskit import GPS_EPOCH

gps_s = (event_times - GPS_EPOCH).dt.total_seconds().to_numpy()   # GPST of the events
at_events = interpolate(pos, gps_s)             # linear interpolation of the trajectory
```

Times are seconds since the GPS epoch, as in the `gps_s` column of `read_pos`, which avoids
week roll-over problems.

## Offsetting positions

```python
from gnsskit import offset_llh

camera = offset_llh(at_events, north, east, up)   # lever arm in metres, scalar or one per row
```

Use it to move antenna positions to the camera. For DJI drones see [dji.md](dji.md).

## Mean position over a window

```python
average(pos, start, end, fix_only=True)
# {'n_epochs', 'fix_pct', 'n_used', 'lat', 'lon', 'h', 'sd_e', 'sd_n', 'sd_u', ...}
```

Use it for a stop of a stop-and-go survey (`pos` must be in llh format).

The `stopgo` command and `extract_from_trajectory` ([stopgo.md](stopgo.md)) call it once per occupation window.
