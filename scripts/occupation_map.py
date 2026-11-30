r"""Map of the occupations of a GNSS survey, from the approximate positions in the RINEX headers.

Usage:
    python occupation_map.py ../example/static-network/obs \
        --station MIL3 4421979.9187 718518.3650 4524921.2364
    python occupation_map.py folder1 folder2 --time local --basemap

Each occupation is a marker (shape = receiver, color = session) at the APPROX POSITION XYZ
of its header, in a local east-north frame; the occupations of the same point are listed in
one label, and lines join the points observed at the same time. Headers holding the position
of another point (receiver not updated) are marked "! header at <point>". The map is the
spatial companion of visibility.png (obs_stats.py) and is saved as occupation_map.png in
each folder (or in -o).

Point and receiver are read from the headers (MARKER NAME and receiver type, or the marker
typed on site in the data) and the sessions (w1, w2, ...) from the overlap of the observation
times, so no file naming convention is needed. To use the names of the files instead, give a
regex with named groups `point`, `session`, `receiver` in --pattern, e.g.
`(?P<session>s\d+)_(?P<point>[^_.]+)\.\d\d[oO]$` for s1_A1.26o: the sessions are then s1, s2...

--station draws a reference station as a triangle and leaves its own observation file out
of the occupations. --basemap draws OpenStreetMap tiles under the map (needs internet; the
plain map is drawn if they cannot be downloaded). The work is done by gnsskit
(read_occupations, plot_occupations).
"""

import argparse
from pathlib import Path

from gnsskit import find_rinex_obs, plot_occupations, read_occupations


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folders", nargs="+", type=Path, help="folders with the observation files")
    parser.add_argument(
        "--pattern", help="regex on the file names to read point, session, receiver (optional)"
    )
    parser.add_argument(
        "--station",
        action="append",
        nargs=4,
        default=[],
        metavar=("NAME", "X", "Y", "Z"),
        help="reference station, ECEF [m] (repeatable)",
    )
    parser.add_argument(
        "--time",
        choices=["gpst", "local"],
        default="gpst",
        help="time system of the labels (default gpst, as in visibility.png)",
    )
    parser.add_argument(
        "--merge",
        type=float,
        default=15.0,
        help="tolerance [m] to recognise a header holding another point (default 15)",
    )
    parser.add_argument("--basemap", action="store_true", help="OpenStreetMap background")
    parser.add_argument("-o", "--out", type=Path, help="output folder (default: each input folder)")
    a = parser.parse_args()

    stations = {n: tuple(map(float, xyz)) for n, *xyz in a.station}
    for d in a.folders:
        occ = read_occupations(find_rinex_obs([d]), name_pattern=a.pattern)
        occ = occ[~occ.point.isin(stations)]  # the stations are drawn separately
        if occ.empty:
            print(f"{d}: no observation files")
            continue
        out = (a.out or d) / "occupation_map.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        plot_occupations(
            occ,
            out,
            stations=stations,
            merge_tol=a.merge,
            time=a.time,
            title=d.resolve().name,
            basemap=a.basemap,
        )
        print(f"saved {out}")


if __name__ == "__main__":
    main()
