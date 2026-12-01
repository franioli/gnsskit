"""Reduce the raw stop-and-go datasets to the files in `data/`.

Usage:
    python prepare_data.py emlid RAW_DIR [OUT_DIR]
    python prepare_data.py stonex RAW_DIR [OUT_DIR]
    python prepare_data.py antex IGS20_ATX [OUT_FILE]

RAW_DIR is a dataset folder with `project/`, `rover/`, `base/` (and for Emlid `reference/`), as in
the README of the example. Only what `stopgo` needs is kept:

- the points with a usable coordinate (`EMLID_POINTS`, `STONEX_POINTS`);
- RINEX observations: the occupation windows only (plus a second), at the raw 1 s rate, GPS, Galileo and
  BeiDou, code and phase of the two frequencies RTKLIB uses by default (`SYSTEMS`, `BANDS`);
- navigation files: the broadcast messages of those systems around the survey;
- the `.pos` trajectory: the windows at 1 Hz;
- the Stonex project: the two tables `stopgo` reads;
- the receiver antenna calibrations of the three antennas from the full IGS20 ANTEX file (`antex`).
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

import pandas as pd

from gnsskit import read_header, read_pos, trim_rinex, write_pos
from gnsskit.stopgo import occupation_windows, read_survey

HERE = Path(__file__).parent
SYSTEMS = "GEC"  # the default of `stopgo static`; fewer systems give the smallest files but other solutions
NAV_SUFFIX = {
    "G": "n",
    "R": "g",
    "E": "l",
    "C": "f",
}  # SONP navigation file of each system (C also has J, I, S)
INTERVAL = 1.0  # s: the raw rate. Decimating (2-5 s) changes the float solutions, so it is not done
PAD = pd.Timedelta(seconds=INTERVAL)  # kept around each window: the file must cover every window
NAV_MARGIN = pd.Timedelta(hours=1)  # ephemerides kept before the first and after the last window
BANDS = {
    "G": "12",
    "E": "17",
    "C": "127",
}  # l1+l2 per system: L1/L2, E1/E5b, B1I/B2I (B1I is band 1 in RINEX 3.02, 2 in 3.04)
SOLUTION_INTERVAL = 1.0  # s, kinematic .pos
EMLID_POINTS = ["1001", "1003", "1004", "1005"]  # of the 7 points: fixed, float and a 2-minute one
STONEX_POINTS = [
    "1001",
    "1008",
]  # of the 4: the only ones with a fixed static or kinematic solution
ANTENNAS = [
    "STXSA1200       STXR",
    "STXS999         NONE",
    "EML_REACH_RS2+  NONE",
]  # base, 2 rovers
ANTEX_FREQUENCIES = (
    "G01",
    "G02",
    "E01",
    "E07",
    "C01",
    "C02",
    "C07",
)  # l1+l2 of GPS, Galileo, BeiDou


def merge_windows(
    windows: pd.DataFrame, pad: pd.Timedelta = PAD
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Occupation windows widened by `pad`, with the overlapping ones joined."""
    spans: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for s, e in sorted(zip(windows.start - pad, windows.end + pad, strict=True)):
        if spans and s <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], e))
        else:
            spans.append((s, e))
    return spans


def drop_observations(header: list[str], body: list[str]) -> tuple[list[str], list[str]]:
    """Keep only the code (C) and phase (L) observations of the `BANDS` of each system.

    Doppler, signal strength and the other frequencies are not used by `stopgo static` (default
    options), and they are most of a RINEX 3 file. Rewrites the `SYS / # / OBS TYPES` records and the
    observation lines (16 characters per observation after the 3-character satellite id).
    """
    types: dict[str, list[str]] = {}
    for ln in header:
        if "SYS / # / OBS TYPES" in ln:
            if ln[0] != " ":
                system = ln[0]
                types[system] = []
            types[system] += ln[7:60].split()
    kept = {
        g: [i for i, c in enumerate(t) if c[0] in "CL" and c[1] in BANDS.get(g, "")]
        for g, t in types.items()
    }
    new_header, done = [], False
    for ln in header:
        if "SYS / # / OBS TYPES" not in ln:
            new_header.append(ln)
        elif not done:  # write all the records at the first one
            for g, idx in kept.items():
                codes = [types[g][i] for i in idx]
                for k in range(0, len(codes), 13):
                    first = f"{g}  {len(codes):3d}" if k == 0 else " " * 6
                    new_header.append(
                        f"{first}{''.join(f' {c}' for c in codes[k : k + 13]):<54}SYS / # / OBS TYPES\n"
                    )
            done = True
    new_body = []
    for ln in body:
        if ln.startswith(">") or ln[0] not in kept:
            new_body.append(ln)
            continue
        text = ln.rstrip("\n").ljust(3 + 16 * len(types[ln[0]]))
        fields = "".join(text[3 + 16 * i : 3 + 16 * (i + 1)] for i in kept[ln[0]])
        new_body.append(f"{text[:3]}{fields}".rstrip() + "\n")
    return new_header, new_body


def trim_windows(
    src: Path, dst: Path, spans: list[tuple[pd.Timestamp, pd.Timestamp]], interval: float
) -> Path:
    """RINEX observations of the given time spans only, one file (epochs of other times are dropped)."""
    with tempfile.TemporaryDirectory() as tmp:
        parts = [
            trim_rinex(src, Path(tmp) / f"{i}.obs", s, e, interval, systems=SYSTEMS)
            for i, (s, e) in enumerate(spans)
        ]
        lines = parts[0].read_text().splitlines(keepends=True)
        last = [
            ln for ln in parts[-1].read_text().splitlines(keepends=True) if "TIME OF LAST OBS" in ln
        ]
        header_end = next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln) + 1
        header = [last[0] if "TIME OF LAST OBS" in ln else ln for ln in lines[:header_end]]
        body = lines[header_end:]
        for p in parts[1:]:
            text = p.read_text().splitlines(keepends=True)
            body += text[next(i for i, ln in enumerate(text) if "END OF HEADER" in ln) + 1 :]
    header, body = drop_observations(header, body)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(header + body))
    return dst


def trim_nav(src: Path, dst: Path, start: pd.Timestamp, end: pd.Timestamp) -> Path:
    """RINEX 3 navigation messages of `SYSTEMS` with a reference time within [start, end].

    A record is the satellite line plus 7 lines (GPS, Galileo, BeiDou, QZSS) or 3 lines (GLONASS, SBAS).
    """
    lines = src.read_text().splitlines(keepends=True)
    n_head = next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln) + 1
    out = lines[:n_head]
    i = n_head
    while i < len(lines):
        n = 4 if lines[i][0] in "RS" else 8
        rec = lines[i : i + n]
        y, mo, d, h, mi, s = (int(v) for v in rec[0][4:23].split())
        t = pd.Timestamp(year=y, month=mo, day=d, hour=h, minute=mi, second=s)
        if rec[0][0] in SYSTEMS and start <= t <= end:
            out += rec
        i += n
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(out))
    return dst


def trim_pos(src: Path, dst: Path, spans: list[tuple[pd.Timestamp, pd.Timestamp]]) -> Path:
    """Epochs of a kinematic .pos inside the spans, at `SOLUTION_INTERVAL`."""
    pos = read_pos(src, fmt="llh")
    inside = pd.Series(False, index=pos.index)
    for s, e in spans:
        inside |= (pos.t >= s) & (pos.t <= e)
    step = max(1, round(SOLUTION_INTERVAL / pos.t.diff().dt.total_seconds().median()))
    keep = pos[inside].iloc[::step]  # every step-th epoch (the epochs are not on whole seconds)
    return write_pos(dst, keep, read_header(src))


def reduce_project(src: Path, dst: Path, points: list[str]) -> Path:
    """Copy of a Stonex Cube-a project with the given points and only the tables `stopgo` reads."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst)
    con = sqlite3.connect(dst)
    keep = {"Point", "GPSBackup"}
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if name not in keep and not name.startswith("sqlite_"):
            con.execute(f"DROP TABLE [{name}]")
    marks = ",".join("?" * len(points))
    con.execute(
        f"DELETE FROM GPSBackup WHERE ID NOT IN (SELECT GPSID FROM Point WHERE NAME IN ({marks}))",
        points,
    )
    con.execute(f"DELETE FROM Point WHERE NAME NOT IN ({marks})", points)
    con.commit()
    con.execute("VACUUM")
    con.close()
    return dst


def prepare(
    raw: Path, out: Path, survey: Path, rover_obs: Path, base_obs: Path, navs: list[Path], pos: Path
) -> None:
    """Write the reduced files of one dataset to `out` (same layout as `raw`)."""
    windows = occupation_windows(read_survey(survey))
    spans = merge_windows(windows)
    print(
        f"{len(windows)} windows, {sum((e - s).total_seconds() for s, e in spans):.0f} s in {len(spans)} spans"
    )
    trim_windows(rover_obs, out / "rover" / rover_obs.name, spans, INTERVAL)
    trim_windows(base_obs, out / "base" / base_obs.name, spans, INTERVAL)
    day = (spans[0][0], spans[-1][1])
    for nav in navs:
        trim_nav(nav, out / nav.relative_to(raw), day[0] - NAV_MARGIN, day[1] + NAV_MARGIN)
    trim_pos(pos, out / "rover" / pos.name, spans)


def base_navs(base: Path, stem: str, year: str) -> list[Path]:
    """SONP broadcast navigation files of the kept systems."""
    return [base / f"{stem}.{year}{NAV_SUFFIX[g]}" for g in SYSTEMS]


def keep_points(src: Path, dst: Path, names: list[str]) -> Path:
    """Rows of a point CSV (column `Name`) of the given points; the text of the other cells is unchanged."""
    df = pd.read_csv(src, dtype=str, keep_default_na=False)
    dst.parent.mkdir(parents=True, exist_ok=True)
    df[df["Name"].isin(names)].to_csv(dst, index=False)
    return dst


def emlid(raw: Path, out: Path) -> None:
    rover, base = raw / "rover", raw / "base"
    keep_points(
        raw / "reference" / "ventina_corrected.csv",
        out / "reference" / "ventina_corrected.csv",
        EMLID_POINTS,
    )
    survey = keep_points(
        raw / "project" / "ventina.csv", out / "project" / "ventina.csv", EMLID_POINTS
    )
    prepare(raw, out, survey, rover / "Reach_raw_20250914092007.25O",
            base / "sonp257j00.25o", [rover / "Reach_raw_20250914092007.25P", *base_navs(base, "sonp257j00", "25")],
            rover / "Reach_raw_20250914092007.pos")  # fmt: skip


def stonex(raw: Path, out: Path) -> None:
    rover, base = raw / "rover", raw / "base"
    survey = reduce_project(
        raw / "project" / "ventina_20260906.PD",
        out / "project" / "ventina_20260906.PD",
        STONEX_POINTS,
    )
    prepare(raw, out, survey, rover / "01482491.26O",
            base / "sonp249g00.26o", base_navs(base, "sonp249g00", "26"),
            rover / "01482491.pos")  # fmt: skip


def antex(src: Path, dst: Path) -> None:
    """Calibrations of `ANTENNAS` from a full ANTEX file, with the `ANTEX_FREQUENCIES` only."""
    lines = src.read_text().splitlines(keepends=True)
    out = lines[: next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln) + 1]
    i = 0
    while i < len(lines):
        if "START OF ANTENNA" in lines[i]:
            j = next(k for k in range(i, len(lines)) if "END OF ANTENNA" in lines[k])
            if lines[i + 1][:20] in ANTENNAS:
                block, k = lines[i : j + 1], 0
                while k < len(block):  # drop the frequencies that are not used
                    if (
                        "START OF FREQUENCY" in block[k]
                        and block[k].split()[0] not in ANTEX_FREQUENCIES
                    ):
                        end = next(
                            m for m in range(k, len(block)) if "END OF FREQUENCY" in block[m]
                        )
                        del block[k : end + 1]
                    else:
                        k += 1
                out += block
            i = j
        i += 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(out))


if __name__ == "__main__":
    name, raw = sys.argv[1], Path(sys.argv[2])
    if name == "antex":
        antex(raw, Path(sys.argv[3]) if len(sys.argv) > 3 else HERE / "data" / "antex.atx")
    else:
        out = Path(sys.argv[3]) if len(sys.argv) > 3 else HERE / "data" / name
        {"emlid": emlid, "stonex": stonex}[name](raw, out)
