"""DJI RTK drones: PPK trajectory, per-photo positions (events) and image geotagging.

The trajectory is computed with `gnsskit.rtklib` and sampled with `gnsskit.kinematic`; this
package adds what is specific to DJI (MRK files, image names and XMP tags). The command line
program is `djippk` (see `docs/dji.md`).
"""

from .flight import (
    PPK_CONFIG,
    Flight,
    build_events,
    compare_mrk,
    find_flights,
    plot_vs_mrk,
    read_base_position,
    read_mrk,
    read_trajectory,
    run_qc,
    write_events,
)
from .geotag import check_match, exposure_times, list_images, write_exif

__all__ = [
    "PPK_CONFIG",
    "Flight",
    "build_events",
    "check_match",
    "compare_mrk",
    "exposure_times",
    "find_flights",
    "list_images",
    "plot_vs_mrk",
    "read_base_position",
    "read_mrk",
    "read_trajectory",
    "run_qc",
    "write_events",
    "write_exif",
]
