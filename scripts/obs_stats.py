"""Statistics and satellite-visibility plot of RINEX 3 observation files.

Usage:
    python obs_stats.py file.26O                  # one file
    python obs_stats.py a.26O b.26O               # several files
    python obs_stats.py rinex_folder              # all observation files in a folder
    python obs_stats.py rinex_folder --sats --signals
    python obs_stats.py rinex_folder -o stats     # save the outputs in ./stats
    python obs_stats.py rinex_folder --start "2026-11-05 10:00" --end "2026-11-05 11:00" --time local
    python obs_stats.py rinex_folder --no-common-xrange   # each plot panel on its own time range

The tables are printed and saved as CSV, with the satellite visibility plot (visibility.png),
in the folder of the RINEX files (their common parent folder if they are in different
folders), or in -o. The marker names include the point names typed on the receiver, which
some receivers (e.g. Leica) write inside the data instead of the header.
"""

import argparse
import os
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from gnsskit import (
    find_rinex_obs,
    gpst_to_local,
    obs_summary,
    plot_visibility,
    satellite_stats,
    signal_stats,
    to_gpst,
)


def stack(files: list[Path], stats: Callable[[Path], pd.DataFrame]) -> pd.DataFrame:
    """Per-file statistics tables stacked in one table with a leading `file` column."""
    return pd.concat({f.name: stats(f) for f in files}, names=["file"]).reset_index()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("paths", nargs="+", type=Path, help="observation files and/or folders")
    parser.add_argument(
        "--sats", action="store_true", help="also compute the per-satellite statistics"
    )
    parser.add_argument(
        "--signals",
        action="store_true",
        help="also compute completeness and SNR per signal",
    )
    parser.add_argument("--start", help="plot from this time, e.g. '2026-11-04 10:00'")
    parser.add_argument("--end", help="plot up to this time")
    parser.add_argument(
        "--time",
        choices=["gpst", "utc", "local"],
        default="gpst",
        help="time system of --start/--end (local = Europe/Rome); default gpst",
    )
    parser.add_argument(
        "--common-xrange",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="same time axis for all the plots, to see the common windows (default: yes)",
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        help="folder where the tables are saved as CSV (and the plot, default: same folder as input files)",
    )
    a = parser.parse_args()

    files = find_rinex_obs(a.paths)
    if not files:
        parser.error("no observation files found")

    summaries = {f: obs_summary(f) for f in files}
    files = sorted(files, key=lambda f: summaries[f]["first"])  # by start time, for all outputs
    summary = pd.DataFrame([summaries[f] for f in files], index=[f.name for f in files])
    summary["markers"] = summary.markers.map(", ".join)  # header + site occupations
    summary["n_sats"] = summary.n_sats.map(
        lambda d: " ".join(f"{k}{v}" for k, v in sorted(d.items()))
    )
    for k in (
        "first",
        "last",
    ):  # GPST as in the file, plus local civil time (Europe/Rome)
        summary[f"{k}_local"] = gpst_to_local(summary[k])
    summary = summary.rename(columns={"first": "first_gpst", "last": "last_gpst"})
    times = ["first_gpst", "last_gpst", "first_local", "last_local"]
    first = ["markers", *times]
    summary = summary[[*first, *summary.columns.difference([*first, "marker"], sort=False)]]
    tables = {"summary": summary.rename_axis("file").reset_index()}
    if a.sats:
        tables["satellites"] = stack(files, satellite_stats)
    if a.signals:
        tables["signals"] = stack(files, signal_stats)

    for name, table in tables.items():
        print(f"\n{name}")
        print(table.to_string(index=False, float_format=lambda x: f"{x:.3f}"))

    if a.out is None:  # folder of the RINEX files (common parent if they are in several)
        a.out = Path(os.path.commonpath([f.resolve().parent for f in files]))

    a.out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(a.out / f"{name}.csv", index=False)
    print(f"\nsaved {', '.join(f'{n}.csv' for n in tables)} in {a.out}")

    out = a.out / "visibility.png"
    start = to_gpst(a.start, a.time) if a.start else None
    end = to_gpst(a.end, a.time) if a.end else None
    plot_visibility(files, out, start=start, end=end, common_xlim=a.common_xrange)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
