"""Reading RTKLIB .pos solution files."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ..refsys import GPST_UTC_OFFSET_S, gps_seconds, utc_to_gpst

# .pos output formats (`out-solformat`). Column names for the coordinates and for the
# 6 covariance terms (3 standard deviations + 3 covariances), as printed by RTKLIB.
POS_COORD_COLS = {
    "llh": ["lat", "lon", "h"],
    "xyz": ["x", "y", "z"],
    "enu": ["e", "n", "u"],
}
POS_SD_COLS = {
    "llh": ["sdn", "sde", "sdu", "sdne", "sdeu", "sdun"],
    "xyz": ["sdx", "sdy", "sdz", "sdxy", "sdyz", "sdzx"],
    "enu": ["sde", "sdn", "sdu", "sden", "sdnu", "sdue"],
}
# Solution quality (Q column) names
Q_NAMES = {1: "fix", 2: "float", 3: "SBAS", 4: "DGPS", 5: "single", 6: "PPP"}
# First coordinate label in the .pos column header -> format
POS_FORMAT_BY_HEADER = {
    "latitude(deg)": "llh",
    "x-ecef(m)": "xyz",
    "e-baseline(m)": "enu",
}


def _pos_header(path: Path) -> tuple[str, str]:
    """Time system ('GPST' or 'UTC') and coordinate format ('llh', 'xyz', 'enu') of a .pos.

    Raises ValueError for unsupported formats (e.g. degrees-minutes-seconds, JST). Without
    a column header line (out-outhead=off) the RTKLIB default is assumed: GPST, llh in deg.
    """
    with path.open() as f:
        for line in f:
            if not line.startswith("%"):
                break
            tokens = line.lstrip("% ").split()
            # The column header is the only comment line that starts with a time system
            if len(tokens) < 2 or tokens[0].upper() not in ("GPST", "UTC", "JST"):
                continue
            tsys = tokens[0].upper()
            if tsys == "JST":
                raise ValueError(f"{path}: unsupported time system JST, use GPST or UTC")
            if tokens[1] not in POS_FORMAT_BY_HEADER:
                raise ValueError(
                    f"{path}: unsupported coordinate format '{tokens[1]}', "
                    "use llh (deg), xyz or enu"
                )
            return tsys, POS_FORMAT_BY_HEADER[tokens[1]]
    return "GPST", "llh"


def read_pos(
    paths: Path | str | Sequence[Path | str],
    leap_s: int = GPST_UTC_OFFSET_S,
    fmt: str | None = None,
) -> pd.DataFrame:
    """Read one or more RTKLIB .pos files into a time-sorted DataFrame.

    The coordinate format is detected from the header: llh (lat, lon, h), xyz (x, y, z) or
    enu (e, n, u), with the matching covariance columns (see POS_SD_COLS), and stored in
    `df.attrs["format"]`. Only `out-timeform=hms` is supported. Files with no solution rows
    are skipped.

    Args:
        paths: One .pos file or a sequence of them.
        leap_s: GPST - UTC [s], used to shift UTC files to GPST.
        fmt: Required coordinate format ("llh", "xyz" or "enu"); None accepts any.

    Returns:
        DataFrame with the coordinates, Q, ns, the covariance columns, age and ratio, plus
        `t` (GPST timestamp) and `gps_s` (seconds since the GPS epoch). May be empty.

    Raises:
        ValueError: If the files mix coordinate formats, use dms or JST, or are not in `fmt`.
    """
    files = [Path(paths)] if isinstance(paths, (str, Path)) else [Path(p) for p in paths]
    headers = {p: _pos_header(p) for p in files}
    formats = {f for _, f in headers.values()}
    if len(formats) > 1:
        raise ValueError(f"cannot mix .pos coordinate formats: {sorted(formats)}")
    found = formats.pop() if formats else "llh"
    if fmt is not None and found != fmt and headers:
        raise ValueError(f"{paths}: {found} .pos files are not supported here, need {fmt}")
    fmt = found
    names = [
        "date", "time", *POS_COORD_COLS[fmt], "Q", "ns", *POS_SD_COLS[fmt], "age", "ratio"
    ]  # fmt: skip

    frames = []
    for p, (tsys, _) in headers.items():
        try:
            df = pd.read_csv(p, comment="%", sep=r"\s+", header=None, names=names)
        except pd.errors.EmptyDataError:
            continue
        df["t"] = pd.to_datetime(df.date + " " + df.time)
        if tsys == "UTC":
            df["t"] = utc_to_gpst(df["t"], leap_s)
        frames.append(df)
    if frames:
        out = pd.concat(frames, ignore_index=True).sort_values("t").reset_index(drop=True)
        out["gps_s"] = gps_seconds(out["t"])
    else:
        out = pd.DataFrame(columns=[*names, "t", "gps_s"])
    out.attrs["format"] = fmt
    return out


def read_header(path: Path | str) -> list[str]:
    """The `%` header lines of a .pos file.

    Args:
        path: RTKLIB .pos file.

    Returns:
        The header lines, without line endings.
    """
    return [ln.rstrip("\r\n") for ln in Path(path).read_text().splitlines() if ln.startswith("%")]


def read_ref_pos(path: Path | str) -> np.ndarray:
    """Base position printed in the `% ref pos` header line of an xyz .pos file.

    Args:
        path: RTKLIB .pos file written with `out-outhead=on`.

    Returns:
        (3,) ECEF coordinates [m]; for a baseline run these are the base coordinates.

    Raises:
        ValueError: If there is no `% ref pos` header line.
    """
    with Path(path).open() as f:
        for line in f:
            if not line.startswith("%"):
                break
            if line.startswith("% ref pos"):
                return np.array(line.split(":", 1)[1].split(), dtype=float)
    raise ValueError(f"{path}: no '% ref pos' header line (needs out-outhead=on)")


def pos_covariance(row: pd.Series | Mapping[str, float], fmt: str = "xyz") -> np.ndarray:
    """3x3 covariance of one .pos solution epoch from its standard-deviation columns.

    RTKLIB prints each off-diagonal term as sign(cov) * sqrt(|cov|), so it is squared back
    here. The axes follow the coordinate columns of the format: X, Y, Z for xyz; N, E, U for
    llh; E, N, U for enu.

    Args:
        row: One epoch of a `read_pos` table (any mapping with the `POS_SD_COLS[fmt]` keys).
        fmt: .pos format, "xyz", "llh" or "enu".

    Returns:
        (3, 3) covariance [m^2].
    """
    s1, s2, s3, s12, s23, s31 = (float(row[c]) for c in POS_SD_COLS[fmt])
    c12, c23, c31 = (np.sign(v) * v**2 for v in (s12, s23, s31))
    return np.array([[s1**2, c12, c31], [c12, s2**2, c23], [c31, c23, s3**2]])


def write_pos(path: Path | str, pos: pd.DataFrame, header: Sequence[str] = ()) -> Path:
    """Write an llh solution table as an RTKLIB .pos file (the counterpart of `read_pos`).

    Epochs are written in the RTKLIB layout (`out-timeform=hms`, GPST, degrees); time is rounded
    to the millisecond. Other columns of `pos` are ignored.

    Args:
        path: Output file.
        pos: llh table as returned by `read_pos` or `kinematic.interpolate`.
        header: `%` lines written first (e.g. from `read_header`).

    Returns:
        The path.

    Raises:
        ValueError: If `pos` is not in llh format.
    """
    if pos.attrs.get("format", "llh") != "llh":
        raise ValueError("write_pos needs an llh table")
    lines = list(header)
    for r in pos.itertuples():
        t = r.t.round("ms")  # round before splitting: 35.9996 s must not print as 35.000
        lines.append(
            f"{t:%Y/%m/%d %H:%M:%S}.{t.microsecond // 1000:03d}"
            f"{r.lat:15.9f}{r.lon:15.9f}{r.h:11.4f}{int(r.Q):4d}{int(r.ns):4d}"
            f"{r.sdn:9.4f}{r.sde:9.4f}{r.sdu:9.4f}{r.sdne:9.4f}{r.sdeu:9.4f}{r.sdun:9.4f}"
            f"{r.age:8.2f}{r.ratio:7.1f}"
        )
    path = Path(path)
    path.write_text("\n".join(lines) + "\n")
    return path


def pos_summary(pos: pd.DataFrame, max_gaps: int = 10) -> dict[str, object]:
    """Quality statistics of a (kinematic) llh solution.

    Args:
        pos: llh table from `read_pos`, not empty.
        max_gaps: Number of epoch gaps (> 1 s) listed in `gaps`.

    Returns:
        Dict with `n_epochs`, `start`, `end`, `q_counts` (Q -> epochs), `dt_median`, `dt_max`,
        `n_gaps` (spacing > 1 s), `gaps` (first `max_gaps` as (time, spacing [s])), `fix_sd`
        (sdn/sde/sdu -> (median, 95th percentile, max) [m] of the fixed epochs, absent without
        fixed epochs), `ratio_median` and `ratio_min` (fixed epochs), `ns_min`, `ns_median` and
        `age_hist` (base age rounded to 0.1 s -> epochs).
    """
    if pos.attrs.get("format", "llh") != "llh":
        raise ValueError("pos_summary needs an llh table")
    dt = np.diff(pos["gps_s"].to_numpy())
    out: dict[str, object] = {
        "n_epochs": len(pos),
        "start": pos["t"].iloc[0],
        "end": pos["t"].iloc[-1],
        "q_counts": {int(q): int(c) for q, c in pos["Q"].value_counts().sort_index().items()},
        "dt_median": float(np.median(dt)) if len(dt) else float("nan"),
        "dt_max": float(dt.max()) if len(dt) else float("nan"),
        "n_gaps": int((dt > 1).sum()),
        "gaps": [(pos["t"].iloc[i], float(dt[i])) for i in np.where(dt > 1)[0][:max_gaps]],
        "ns_min": int(pos["ns"].min()),
        "ns_median": float(pos["ns"].median()),
        "age_hist": {
            float(k): int(v) for k, v in pos["age"].round(1).value_counts().sort_index().items()
        },
    }
    fix = pos[pos["Q"] == 1]
    if len(fix):
        out["fix_sd"] = {
            c: tuple(float(v) for v in np.percentile(fix[c], [50, 95, 100]))
            for c in ("sdn", "sde", "sdu")
        }
        out["ratio_median"] = float(fix["ratio"].median())
        out["ratio_min"] = float(fix["ratio"].min())
    return out
