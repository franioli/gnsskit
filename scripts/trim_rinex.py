"""Trim a RINEX 3 observation file by point occupations, by a time window or at a split time.

Modes (give exactly one):
    --pd project.PD         one file per surveyed point of a StoneX Cube-a project: window = first
                            and last epoch stored in GPSBackup (receiver UTC, converted to GPST)
    --start T --end T       one file for a manual window
    --split T               two files: before T and from T on

Times are in GPST unless --time utc|local is given (local = Europe/Rome). --interval decimates
the output (e.g. 5 s) and --systems keeps only some constellations (e.g. GRE), in any mode.

Output files are written next to the input file (or in -o), named
    <input name>_<window name>_<start>-<end><extension>
with start and end as GPST HHMMSS, e.g. 01483081_A2_095002-102001.26O. The window name is the
point name (--pd), --name (default "window") or part1/part2 (--split).

Usage:
    python trim_rinex.py full.26O --pd project.PD
    python trim_rinex.py full.26O --start "2026-11-04 10:50" --end "2026-11-04 11:20" --name A2
    python trim_rinex.py full.26O --split "2026-11-04 10:30" --time local [-o out_dir]
    python trim_rinex.py ../example/static-network/obs/MIL3.26o --start "2026-11-05 10:00" \
        --end "2026-11-05 10:30" --name test --interval 30 --systems G -o /tmp/trimmed
"""

import argparse
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from gnsskit import rinex_span, to_gpst, trim_rinex, utc_to_gpst


@dataclass
class Window:
    name: str
    start: pd.Timestamp  # GPST
    end: pd.Timestamp  # GPST


def read_windows(pd_path: Path) -> list[Window]:
    """Occupation windows of the non-deleted points of a Cube-a project, in GPST."""
    con = sqlite3.connect(f"file:{pd_path}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT p.NAME, MIN(b.UTCDate || ' ' || b.UTCTime), MAX(b.UTCDate || ' ' || b.UTCTime) "
        "FROM Point p JOIN GPSBackup b ON b.ID = p.GPSID "
        "WHERE p.DeleteSign = 0 GROUP BY p.ID ORDER BY p.ID"
    ).fetchall()
    return [
        Window(name, utc_to_gpst(pd.Timestamp(t0)), utc_to_gpst(pd.Timestamp(t1)))
        for name, t0, t1 in rows
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("rnx", type=Path, help="full RINEX observation file")
    parser.add_argument("--pd", type=Path, help="Cube-a project database: one file per point")
    parser.add_argument("--start", help="manual window start, e.g. '2026-11-04 10:50:00'")
    parser.add_argument("--end", help="manual window end")
    parser.add_argument("--split", help="split time: two files, before and from this time on")
    parser.add_argument(
        "--time",
        choices=["gpst", "utc", "local"],
        default="gpst",
        help="time system of --start/--end/--split (local = Europe/Rome); default gpst",
    )
    parser.add_argument("--name", default="window", help="window name of the manual window")
    parser.add_argument("--interval", type=float, help="decimate to this interval [s]")
    parser.add_argument("--systems", help="constellations to keep, e.g. GRE (default: all)")
    parser.add_argument(
        "-o", "--out", type=Path, help="output folder (default: next to the input file)"
    )
    a = parser.parse_args()

    manual = a.start is not None or a.end is not None
    if [bool(a.pd), manual, bool(a.split)].count(True) != 1 or (manual and not (a.start and a.end)):
        parser.error("give one of: --pd, both --start and --end, or --split")

    first, last = rinex_span(a.rnx)
    print(f"{a.rnx.name}: {first} -> {last} GPST")
    if a.pd:
        windows = read_windows(a.pd)
    elif a.start and a.end:
        windows = [Window(a.name, to_gpst(a.start, a.time), to_gpst(a.end, a.time))]
    else:
        t = to_gpst(a.split, a.time)
        if not first < t <= last:
            parser.error(f"split time {t} GPST is outside the file ({first} -> {last})")
        # both ends of a trimmed file are inclusive: stop part1 just before the split epoch
        windows = [
            Window("part1", first, t - pd.Timedelta(milliseconds=1)),
            Window("part2", t, last),
        ]

    out_dir = a.out or a.rnx.parent
    for w in windows:
        print(f"window {w.name}: {w.start} -> {w.end} GPST")
        span = f"{w.start:%H%M%S}-{w.end.ceil('s'):%H%M%S}"
        dst = out_dir / f"{a.rnx.stem}_{w.name}_{span}{a.rnx.suffix}"
        try:
            # keep the original marker name when splitting
            trim_rinex(a.rnx, dst, w.start, w.end, a.interval, marker=None if a.split else w.name,
                       systems=a.systems)  # fmt: skip
        except ValueError as e:
            print(f"  skipped: {e}")
            continue
        t0, t1 = rinex_span(dst)
        print(f"  {dst.name}: {t0.time()} -> {t1.time()}, {(t1 - t0).total_seconds() / 60:.1f} min")


if __name__ == "__main__":
    main()
