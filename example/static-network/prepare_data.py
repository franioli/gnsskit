"""Build the reduced dataset of the example from the raw survey files.

Usage:
    python prepare_data.py RAW_DIR

RAW_DIR holds the raw files of the 2026-11-05 survey:
    rinex/g2_<session>_<point>_<receiver>.26o   Leica rovers (1 Hz and 10 Hz)
    rinex/mil3309i00.26[ognl]                   MIL3 (SPIN GNSS), 08:00-12:00 GPST at 1 Hz
    igs20.atx                                   full IGS antenna file

Writes, next to this script:
    obs/<session>_<point>.26o  obs/MIL3.26o    decimated to 5 s, GPS + GLONASS + Galileo only
    nav/MIL3.26n .26g .26l                     broadcast navigation, shared by all the baselines
    aux/igs20_reduced.atx                      satellites active on the day + the 3 antenna types
"""

from __future__ import annotations

import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from gnsskit import trim_rinex

HERE = Path(__file__).parent
INTERVAL = 5.0  # s
SYSTEMS = "GRE"  # BeiDou and QZSS are dropped: not processed, and they double the base file
DAY = datetime(2026, 11, 5)
MIL_START, MIL_END = pd.Timestamp("2026-11-05 09:45"), pd.Timestamp("2026-11-05 11:35")  # GPST
RECEIVER_ANTENNAS = ("LEIAX1202GG     NONE", "STXSA1200       STXR")  # rovers, MIL3


def reduce_atx(src: Path, dst: Path) -> None:
    """Keep the header, the GPS/GLONASS/Galileo satellites valid on DAY and RECEIVER_ANTENNAS."""

    def valid(block: list[str], tag: str) -> datetime | None:
        line = next((ln for ln in block if tag in ln[60:]), None)
        return None if line is None else datetime(*(int(float(v)) for v in line.split()[:5]))

    def keep(block: list[str]) -> bool:
        line = next(ln for ln in block if "TYPE / SERIAL NO" in ln[60:])
        if line[:20].rstrip() in RECEIVER_ANTENNAS:
            return True
        if line[20] not in SYSTEMS:  # receiver antennas have a blank serial here
            return False
        start, end = valid(block, "VALID FROM"), valid(block, "VALID UNTIL")
        return (start is None or start <= DAY) and (end is None or end >= DAY)

    out, block, in_header = [], [], True
    for line in src.read_text().splitlines(keepends=True):
        if in_header:
            out.append(line)
            in_header = "END OF HEADER" not in line
            continue
        block.append(line)
        if "END OF ANTENNA" in line:
            if keep(block):
                out += block
            block = []
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(out))
    found = sum("TYPE / SERIAL NO" in ln and ln[:20].rstrip() in RECEIVER_ANTENNAS for ln in out)
    assert found == len(RECEIVER_ANTENNAS), f"receiver antennas missing from {src}"


def main(raw: Path) -> None:
    """Write obs/, nav/ and aux/ from RAW_DIR."""
    rinex = raw / "rinex"
    for src in sorted(rinex.glob("g2_*.26o")):
        session, point = re.match(r"g2_(s\d)_([^_]+)_", src.name).groups()
        dst = trim_rinex(src, HERE / "obs" / f"{session}_{point}.26o", interval=INTERVAL,
                         marker=point, systems=SYSTEMS)  # fmt: skip
        print(f"{src.name} -> {dst.relative_to(HERE)}")
    trim_rinex(rinex / "mil3309i00.26o", HERE / "obs/MIL3.26o", MIL_START, MIL_END, INTERVAL,
               systems=SYSTEMS)  # fmt: skip
    (HERE / "nav").mkdir(exist_ok=True)
    for ext in "ngl":  # GPS, GLONASS, Galileo
        shutil.copy(rinex / f"mil3309i00.26{ext}", HERE / f"nav/MIL3.26{ext}")
    reduce_atx(raw / "igs20.atx", HERE / "aux/igs20_reduced.atx")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
