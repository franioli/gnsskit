"""Stop-and-go processing: Emlid Reach RS2+ rover, points surveyed with Emlid Flow.

Each point was occupied for a few minutes and Emlid Flow logged when (`data/emlid/project`). The
coordinates are computed in two ways and compared:

- static: one `rnx2rtkp` static solution per occupation window, rover against the SONP base;
- kinematic: the mean of the epochs of an Emlid Studio kinematic `.pos` inside each window.

Both are also compared with Emlid Studio's own post-processed points.

Usage:
    python emlid_processing.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from gnsskit import enu_diff, header_llh, read_pos
from gnsskit.stopgo import (
    STATIC_CONFIG,
    add_ground_and_checks,
    extract_from_trajectory,
    occupation_windows,
    process_static,
    read_survey,
)

HERE = Path(__file__).parent
DATA = HERE / "data" / "emlid"
OUT = HERE / "output"
ANTEX = HERE / "data" / "antex.atx"  # receiver antenna calibrations (IGS20)
ROVER_ANTENNA = "EML_REACH_RS2+  NONE"
BASE_ANTENNA = "STXSA1200       STXR"  # SONP


def ground_points(res: pd.DataFrame) -> pd.DataFrame:
    """Name, latitude, longitude [deg] and ground height [m] of the solved points."""
    return res.dropna(subset=["lat"]).rename(columns={"h_ground": "h"})[["name", "lat", "lon", "h"]]


def compare(a: pd.DataFrame, b: pd.DataFrame, title: str) -> None:
    """Print the east, north and up differences [m] a - b of the points the two tables share."""
    m = a.merge(b, on="name", suffixes=("_a", "_b"))
    e, n, u = enu_diff(m.lat_a, m.lon_a, m.h_a, m.lat_b, m.lon_b, m.h_b).T
    print(f"\n{title} [m]")
    print(pd.DataFrame({"name": m.name, "dE": e, "dN": n, "dU": u}).to_string(
        index=False, float_format=lambda v: f"{v:+.3f}"))  # fmt: skip


def main() -> None:
    OUT.mkdir(exist_ok=True)
    windows = occupation_windows(read_survey(DATA / "project" / "ventina.csv"))  # GPST windows
    print(windows[["name", "start", "end", "ant_h"]].to_string(index=False))

    # static solution of each window, against the base (its position is in the RINEX header)
    base = DATA / "base" / "sonp257j00.25o"
    nav = [DATA / "rover" / "Reach_raw_20250914092007.25P"] + [
        DATA / "base" / f"sonp257j00.25{s}" for s in "nlf"
    ]
    config = STATIC_CONFIG.with_base_llh(*header_llh(base)).updated(
        rcvantfile=ANTEX, rcv_pcv=True, rover_anttype=ROVER_ANTENNA, base_anttype=BASE_ANTENNA
    )  # antenna phase-centre variations, in the static solutions only
    rover = DATA / "rover" / "Reach_raw_20250914092007.25O"
    static = add_ground_and_checks(process_static(windows, [rover], base, nav, config), windows)

    # mean of the kinematic solution inside each window; the .pos is at antenna level
    pos = read_pos(DATA / "rover" / "Reach_raw_20250914092007.pos", fmt="llh")
    kinematic = add_ground_and_checks(extract_from_trajectory(windows, pos), windows)

    for label, res, quality in (("static", static, "ratio"), ("kinematic", kinematic, "n_used")):
        res.to_csv(OUT / f"emlid_{label}.csv", index=False, float_format="%.9f")
        print(f"\n{label} (fixed: {int(res.fixed.sum())} of {len(res)})")
        print(res[["name", "fixed", quality, "h_ground", "sd_e", "sd_n", "sd_u"]]
              .to_string(index=False, float_format=lambda v: f"{v:.4f}"))  # fmt: skip

    compare(ground_points(static), ground_points(kinematic), "static - kinematic")
    ref = pd.read_csv(DATA / "reference" / "ventina_corrected.csv", dtype={"Name": str})
    ref = ref.rename(
        columns={"Name": "name", "Latitude": "lat", "Longitude": "lon", "Ellipsoidal height": "h"}
    )
    for label, res in (("static", static), ("kinematic", kinematic)):
        compare(
            ground_points(res),
            ref[["name", "lat", "lon", "h"]],
            f"{label} - Emlid Studio reference",
        )


if __name__ == "__main__":
    main()
