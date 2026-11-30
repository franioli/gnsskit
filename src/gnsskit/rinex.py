"""RINEX 3 observation files: header and time span, trimming, quality inspection, occupations."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from .refsys import GRS80, Ellipsoid, ecef_to_llh

SYSTEMS = "GRECJSI"  # RINEX satellite system letters
OBS_SUFFIX = re.compile(r"\.(\d\d[oO]|obs)$")  # observation files: .26O, .26o, .obs


# =============================================================================
# Record parsing (private)
# =============================================================================


def _epoch_time(line: str) -> pd.Timestamp:
    """Timestamp of a RINEX 3 epoch record (the text after `>`)."""
    y, mo, d, h, mi, s = line.split()[:6]
    return pd.Timestamp(int(y), int(mo), int(d), int(h), int(mi)) + pd.Timedelta(seconds=float(s))


def _header_time(t: pd.Timestamp) -> str:
    sec = t.second + t.microsecond / 1e6
    return f"{t.year:6d}{t.month:6d}{t.day:6d}{t.hour:6d}{t.minute:6d}{sec:13.7f}     GPS"


# =============================================================================
# Header and time span
# =============================================================================


def rinex_span(obs: Path | str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """First and last epoch of a RINEX 3 observation file.

    Event records without a timestamp are skipped. The epochs are returned as written in the
    file (GPST for GPS-based files).

    Args:
        obs: RINEX 3 observation file.

    Returns:
        (first, last) epoch.

    Raises:
        ValueError: If no epoch is found.
    """
    first = last = None
    with Path(obs).open() as f:
        for line in f:
            if not line.startswith(">"):
                continue
            try:
                last = _epoch_time(line[1:])
            except ValueError:
                continue
            if first is None:
                first = last
    if first is None or last is None:
        raise ValueError(f"no RINEX 3 epochs found in {obs}")
    return first, last


def _header_position(obs: Path | str) -> tuple[tuple[float, float, float] | None, float]:
    """APPROX POSITION XYZ (None if missing or zero) and vertical ANTENNA: DELTA H of a header."""
    xyz, dh = None, 0.0
    with Path(obs).open() as f:
        for line in f:
            if "APPROX POSITION XYZ" in line:
                xyz = tuple(map(float, line[:42].split()))
            elif "ANTENNA: DELTA H/E/N" in line:
                dh = float(line[:14])
            elif "END OF HEADER" in line:
                break
    if xyz is None or xyz == (0.0, 0.0, 0.0):
        return None, dh
    return xyz, dh


def header_xyz(obs: Path | str) -> np.ndarray:
    """Approximate position from the RINEX header (`APPROX POSITION XYZ`), ECEF [m].

    This is the receiver's own estimate, usually a few metres off, and some receivers keep
    the position of the previous point (see `flag_stale_headers`). The antenna height is
    not added.

    Args:
        obs: RINEX observation file.

    Returns:
        (3,) ECEF coordinates [m].

    Raises:
        ValueError: If there is no valid (non-zero) APPROX POSITION XYZ.
    """
    xyz, _ = _header_position(obs)
    if xyz is None:
        raise ValueError(f"no valid APPROX POSITION XYZ in {obs}")
    return np.array(xyz)


def header_llh(obs: Path | str, ellipsoid: Ellipsoid = GRS80) -> tuple[float, float, float]:
    """Antenna position from the RINEX header, as geodetic lat, lon and ellipsoidal height.

    Uses `APPROX POSITION XYZ` plus the vertical `ANTENNA: DELTA H/E/N`, if present.

    Args:
        obs: RINEX observation file.
        ellipsoid: Reference ellipsoid of the conversion.

    Returns:
        (lat [deg], lon [deg], height [m]).

    Raises:
        ValueError: If there is no valid (non-zero) APPROX POSITION XYZ.
    """
    xyz, dh = _header_position(obs)
    if xyz is None:
        raise ValueError(f"no valid APPROX POSITION XYZ in {obs}")
    lat, lon, h = ecef_to_llh(xyz[0], xyz[1], xyz[2], ellipsoid)
    return float(lat), float(lon), float(h) + dh


# =============================================================================
# Trimming and decimation
# =============================================================================


def _filter_header(header: list[str], systems: str | None) -> list[str]:
    """Drop the stale satellite statistics and the `SYS / ...` records of removed systems."""
    out = []
    system = ""  # system of the last `SYS /` record: continuation lines start with a blank
    for line in header:
        label = line[60:].strip()
        if label in ("# OF SATELLITES", "PRN / # OF OBS"):
            continue
        if systems is not None and label.startswith("SYS /"):
            system = line[0] if line[0] != " " else system
            if system not in systems:
                continue
        out.append(line)
    return out


def _convbin_trim(
    src: Path,
    dst: Path,
    start: pd.Timestamp | None,
    end: pd.Timestamp | None,
    interval: float | None,
    systems: str | None = None,
) -> bool:
    """Trim with RTKLIB `convbin`; False if it is not installed or fails."""
    exe = shutil.which("convbin")
    if exe is None:
        return False
    with src.open() as f:
        version = f.readline()[:9].strip()
    cmd = [exe, "-r", "rinex", "-v", version, "-od", "-os"]  # keep Doppler and SNR
    for s in SYSTEMS if systems is not None else "":
        if s not in systems:
            cmd += ["-y", s]  # exclude system
    if end is not None:
        # convbin excludes the epoch at -te, and truncates it
        end += pd.Timedelta(seconds=1)
    for flag, t in (("-ts", start), ("-te", end)):
        if t is not None:
            cmd += [flag, t.strftime("%Y/%m/%d"), t.strftime("%H:%M:%S")]
    if interval is not None:
        cmd += ["-ti", str(interval)]
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.tmp")  # an existing dst is only replaced on success
    proc = subprocess.run([*cmd, "-o", str(tmp), str(src)], check=False, capture_output=True)
    ok = proc.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0
    if ok:
        tmp.replace(dst)
    else:
        tmp.unlink(missing_ok=True)
    return ok


def trim_rinex(
    src: Path | str,
    dst: Path | str,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    interval: float | None = None,
    use_convbin: bool = False,
    marker: str | None = None,
    systems: str | None = None,
) -> Path:
    """Write a RINEX 3 observation file trimmed to [start, end], decimated and filtered.

    The pure-Python path drops event records without a timestamp, updates the `INTERVAL`,
    `TIME OF FIRST OBS` and `TIME OF LAST OBS` header lines, drops the optional
    `# OF SATELLITES` and `PRN / # OF OBS` records (no longer valid) and copies the rest of
    the header unchanged. RTKLIB `convbin` writes its own header instead, drops QZSS, and
    excludes the epoch at `end`; it is run with `end` + 1 s, so with data above 1 Hz and no
    `interval` it may keep epochs up to 1 s after `end`.

    Args:
        src: Input RINEX 3 observation file.
        dst: Output file; parent directories are created.
        start: First epoch to keep, GPST. None for the start of the file.
        end: Last epoch to keep, GPST. None for the end of the file.
        interval: Keep the epochs whose time within the day is a multiple of this [s].
            None keeps every epoch.
        use_convbin: Try RTKLIB `convbin` first (it must be on PATH) and fall back to the
            Python implementation if it is missing or fails.
        marker: New `MARKER NAME` for the header. None keeps the original. Ignored by
            `convbin`, which writes its own header.
        systems: Satellite systems to keep, e.g. "GRE" (letters of `SYSTEMS`). None keeps
            all. The other systems are removed from the observations and from the
            `SYS / ...` header records, and the satellite count of each epoch is updated.

    Returns:
        The output path.

    Raises:
        ValueError: If no epoch is kept.
    """
    if use_convbin and _convbin_trim(Path(src), Path(dst), start, end, interval, systems):
        return Path(dst)
    step_ms = None if interval is None else round(interval * 1000)
    header: list[str] = []
    body: list[str] = []
    epochs: list[pd.Timestamp] = []
    keep = False
    epoch_line = -1  # index in body of the current observation epoch record, -1 if none
    nsat = 0

    def close_epoch() -> None:
        # RINEX 3 epoch record: number of satellites in columns 33-35
        if epoch_line >= 0:
            rec = body[epoch_line]
            body[epoch_line] = f"{rec[:32]}{nsat:3d}{rec[35:]}"

    with Path(src).open() as f:
        in_header = True
        for line in f:
            if in_header:
                header.append(line)
                in_header = "END OF HEADER" not in line
                continue
            if line.startswith(">"):
                if systems is not None:
                    close_epoch()
                epoch_line = -1
                try:
                    t = _epoch_time(line[1:])
                except ValueError:  # event record: dropped together with its lines
                    keep = False
                    continue
                ms = round((t - t.normalize()).total_seconds() * 1000)
                keep = (
                    (start is None or t >= start)
                    and (end is None or t <= end)
                    and (step_ms is None or ms % step_ms == 0)
                )
                if keep:
                    epochs.append(t)
                    if line[31] in "01":  # observations follow (not special records)
                        epoch_line, nsat = len(body), 0
                    body.append(line)
                continue
            if keep:
                if epoch_line >= 0 and systems is not None:
                    if line[0] not in systems:
                        continue
                    nsat += 1
                body.append(line)
    if systems is not None:
        close_epoch()
    if not epochs:
        raise ValueError(f"{src}: no epochs kept")
    header = _filter_header(header, systems)

    def field(value: str, label: str) -> str:
        return f"{value:<60}{label}\n"

    for i, line in enumerate(header):
        if interval is not None and "INTERVAL" in line:
            header[i] = field(f"{interval:10.3f}", "INTERVAL")
        elif marker is not None and "MARKER NAME" in line:
            header[i] = field(marker, "MARKER NAME")
        elif "TIME OF FIRST OBS" in line:
            header[i] = field(_header_time(epochs[0]), "TIME OF FIRST OBS")
        elif "TIME OF LAST OBS" in line:
            header[i] = field(_header_time(epochs[-1]), "TIME OF LAST OBS")
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(header + body))
    return dst


# =============================================================================
# Quality inspection: satellite visibility, gaps, summary
# =============================================================================


def read_visibility(obs: Path | str) -> pd.DataFrame:
    """Satellites tracked at each epoch of a RINEX 3 observation file.

    A satellite counts as tracked if its record has at least one non-blank observation.
    Event records (epoch flag 2-6) are skipped and counted in `attrs["n_events"]`. The marker
    names are collected from the header and from the events inside the data: receivers such
    as Leica write the point name typed on site as a new site occupation (flag 3) followed by
    a `MARKER NAME` line, while the header holds an automatic name.

    Args:
        obs: RINEX 3 observation file.

    Returns:
        DataFrame with columns `t` (epoch, as written in the file) and `sat` (e.g. "G05"),
        one row per tracked satellite and epoch. `attrs` holds `marker` (header MARKER NAME,
        or the file name if missing), `markers` (list of (start, name): every marker name in
        file order, start None for the header one, else the first epoch after the event) and
        `n_events`.
    """
    times: list[pd.Timestamp] = []
    sats: list[str] = []
    marker, n_events = Path(obs).stem, 0
    markers: list[tuple[pd.Timestamp | None, str]] = []
    pending: str | None = None  # marker name of an event, until the next epoch
    t = None
    with Path(obs).open() as f:
        for line in f:
            if "END OF HEADER" in line:
                break
            if "MARKER NAME" in line[60:] and line[:60].strip():
                marker = line[:60].strip()
                markers.append((None, marker))
        for line in f:
            if line.startswith(">"):
                if line[31:32] not in ("0", "1"):  # 0 ok, 1 power failure before: both data
                    t = None
                    n_events += 1
                    continue
                t = _epoch_time(line[1:])
                if pending is not None:
                    markers.append((t, pending))
                    pending = None
            elif t is None and "MARKER NAME" in line[60:] and line[:60].strip():
                pending = line[:60].strip()
            elif t is not None and line[:1] in SYSTEMS and line[3:].strip():
                times.append(t)
                sats.append(line[:3])
    df = pd.DataFrame({"t": times, "sat": sats})
    df.attrs.update(marker=marker, markers=markers, n_events=n_events)
    return df


def obs_summary(obs: Path | str, gap_factor: float = 1.5) -> dict[str, object]:
    """Summary of a RINEX 3 observation file: time span, sampling, gaps and satellites.

    Args:
        obs: RINEX 3 observation file.
        gap_factor: An epoch spacing larger than `gap_factor` times the median interval
            is a gap.

    Returns:
        Dict with `marker` (header MARKER NAME), `markers` (all the marker names, header and
        site-occupation events, in file order), `first`, `last`, `duration_s`, `interval_s`,
        `n_epochs`,
        `n_gaps`, `max_gap_s`, `n_events`, `mean_sats` (per epoch) and `n_sats` (unique
        satellites per system).

    Raises:
        ValueError: If the file has no observation epochs.
    """
    vis = read_visibility(obs)
    if vis.empty:
        raise ValueError(f"no RINEX 3 observations found in {obs}")
    epochs = pd.Series(vis.t.unique())
    step = epochs.diff().dropna().dt.total_seconds()
    interval = float(step.median()) if len(step) else float("nan")
    gaps = step[step > gap_factor * interval] if len(step) else step
    return {
        "marker": vis.attrs["marker"],
        "markers": [name for _, name in vis.attrs["markers"]],
        "first": epochs.iloc[0],
        "last": epochs.iloc[-1],
        "duration_s": float((epochs.iloc[-1] - epochs.iloc[0]).total_seconds()),
        "interval_s": interval,
        "n_epochs": len(epochs),
        "n_gaps": len(gaps),
        "max_gap_s": float(gaps.max()) if len(gaps) else 0.0,
        "n_events": vis.attrs["n_events"],
        "mean_sats": float(len(vis) / len(epochs)),
        "n_sats": vis.groupby(vis.sat.str[0]).sat.nunique().to_dict(),
    }


def find_rinex_obs(paths: Sequence[Path | str]) -> list[Path]:
    """RINEX observation files from a mix of files and folders.

    Files are kept as given. A folder is replaced by the observation files directly inside it
    (names ending in `.YYo`, `.YYO` or `.obs`, sorted by name; subfolders are not searched), so
    navigation files next to them are ignored.

    Args:
        paths: Observation files and/or folders.

    Returns:
        The observation files, in the order of `paths`.
    """
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if OBS_SUFFIX.search(f.name))
        else:
            files.append(p)
    return files


def read_obs_types(obs: Path | str) -> dict[str, list[str]]:
    """Observation codes of each satellite system, in file order (`SYS / # / OBS TYPES`).

    Args:
        obs: RINEX 3 observation file.

    Returns:
        {system letter: [codes]}, e.g. {"G": ["C1C", "L1C", "D1C", "S1C", ...]}.
    """
    types: dict[str, list[str]] = {}
    system = ""
    with Path(obs).open() as f:
        for line in f:
            if "END OF HEADER" in line:
                break
            if line[60:].startswith("SYS / # / OBS TYPES"):
                if line[0] != " ":  # first line of a system; the others continue its list
                    system = line[0]
                    types[system] = []
                types[system] += line[7:60].split()
    return types


def satellite_stats(obs: Path | str) -> pd.DataFrame:
    """Tracking statistics of every satellite of a RINEX 3 observation file.

    Args:
        obs: RINEX 3 observation file.

    Returns:
        DataFrame indexed by satellite with first and last epoch tracked, `n_epochs` (epochs
        tracked), `of_file` (n_epochs / epochs of the file) and `of_arc` (n_epochs / epochs
        between its first and last, which is below 1 if the satellite was lost and regained).
    """
    vis = read_visibility(obs)
    epochs = np.sort(vis.t.unique())
    g = vis.groupby("sat").t
    df = pd.DataFrame({"first": g.min(), "last": g.max(), "n_epochs": g.size()})
    arc = np.searchsorted(epochs, df["last"].to_numpy(), "right") - np.searchsorted(
        epochs, df["first"].to_numpy(), "left"
    )
    df["of_file"] = df.n_epochs / len(epochs)
    df["of_arc"] = df.n_epochs / arc
    return df


def signal_stats(obs: Path | str) -> pd.DataFrame:
    """Completeness and signal strength of every observation code of each system.

    Args:
        obs: RINEX 3 observation file.

    Returns:
        DataFrame indexed by (system, code) with `n_obs` (non-blank values),
        `completeness` (n_obs / satellite records of that system: how often the satellite
        has the code when it is tracked) and `mean_snr` (mean of the S codes in the unit of
        the file, normally dB-Hz; NaN for the other codes).
    """
    types = read_obs_types(obs)
    n_rec = dict.fromkeys(types, 0)
    n_obs = {(s, c): 0 for s, codes in types.items() for c in codes}
    snr = {k: 0.0 for k in n_obs if k[1][0] == "S"}
    valid = False
    with Path(obs).open() as f:
        for line in f:
            if "END OF HEADER" in line:
                break
        for line in f:
            if line.startswith(">"):
                valid = line[31:32] == "0"  # skip event records
            elif valid and line[:1] in types:
                s = line[0]
                n_rec[s] += 1
                for k, code in enumerate(types[s]):
                    field = line[3 + 16 * k : 17 + 16 * k]
                    if field.strip():
                        n_obs[s, code] += 1
                        if code[0] == "S":
                            snr[s, code] += float(field)
    rows = [
        {
            "system": s,
            "code": c,
            "n_obs": n,
            "completeness": n / n_rec[s] if n_rec[s] else np.nan,
            "mean_snr": snr[s, c] / n if (s, c) in snr and n else np.nan,
        }
        for (s, c), n in n_obs.items()
    ]
    return pd.DataFrame(rows).set_index(["system", "code"])


# =============================================================================
# Occupations: who observed where and when
# =============================================================================

OCCUPATION_COLUMNS = ["file", "point", "receiver", "session", "first", "last", "x", "y", "z"]


def _header_receiver(obs: Path | str) -> str | None:
    """Receiver type from `REC # / TYPE / VERS` (None if blank)."""
    with Path(obs).open() as f:
        for line in f:
            if "REC # / TYPE / VERS" in line[60:]:
                return line[20:40].strip() or None
            if "END OF HEADER" in line:
                break
    return None


def read_occupations(
    obs_files: Sequence[Path | str],
    name_pattern: str | re.Pattern[str] | None = None,
    meta: Mapping[str, Mapping[str, object]] | None = None,
    positions: Mapping[str, Sequence[float]] | None = None,
) -> pd.DataFrame:
    r"""Table of the occupations of a survey: point, receiver, session, time span and position.

    One row per observation file, or more if a file holds several site occupations (two or
    more site-occupation events in the data, as in stop-and-go surveys): it is split at the
    events and each part takes the event's marker name as point.

    Each field comes from the first source that has it:

    - point: `meta`, then the `point` group of `name_pattern`, then the marker name typed
      on site (an event in the data, as written by Leica receivers), then the header
      MARKER NAME;
    - receiver: `meta`, then the `receiver` group of `name_pattern`, then the header
      `REC # / TYPE / VERS`;
    - session: `meta`, then the `session` group of `name_pattern`, else missing (see
      `sessions_from_overlap` to derive sessions from the times);
    - position: `positions[point]`, else the header APPROX POSITION XYZ (NaN if missing).

    Other named groups of `name_pattern` and other `meta` keys become extra columns. The
    table can be edited (e.g. to fix a point name) before it is plotted with
    `gnsskit.plot.plot_occupations`.

    Args:
        obs_files: RINEX 3 observation files.
        name_pattern: Regular expression searched in the file names, with named groups
            among `point`, `receiver`, `session` (and any other), e.g.
            `r"g(?P<group>\d+)_(?P<session>s\d+)_(?P<point>[^_]+)_(?P<receiver>[^.]+)"`.
            Files that do not match keep the other sources.
        meta: Field book: file name -> {"point": ..., "receiver": ..., "session": ..., ...}.
        positions: Better coordinates of the points (e.g. adjusted): point -> ECEF [m].

    Returns:
        DataFrame with columns file, point, receiver, session, first, last (epochs as in
        the files, GPST), x, y, z (ECEF [m]) and the extra columns, sorted by first epoch.
    """
    pattern = re.compile(name_pattern) if isinstance(name_pattern, str) else name_pattern
    rows = []
    for path in obs_files:
        path = Path(path)
        vis = read_visibility(path)
        if vis.empty:
            continue
        info: dict[str, object] = {}
        m = pattern.search(path.name) if pattern is not None else None
        if m is not None:
            info.update({k: v for k, v in m.groupdict().items() if v is not None})
        if meta is not None:
            info.update(meta.get(path.name, {}))
        info.setdefault("receiver", _header_receiver(path))
        xyz, _ = _header_position(path)

        # site occupations inside the data: split the file if there are two or more
        events = [(t, name) for t, name in vis.attrs["markers"] if t is not None]
        if len(events) >= 2:
            starts = [vis.t.min()] + [t for t, _ in events]
            names = [info.get("point", vis.attrs["marker"])] + [name for _, name in events]
            ends = [t for t, _ in events] + [vis.t.max() + pd.Timedelta(seconds=1)]
            parts = [(n, vis.t[(vis.t >= a) & (vis.t < b)]) for n, a, b in zip(names, starts, ends)]
            parts = [(n, t) for n, t in parts if len(t)]
        else:
            point = info.get("point", events[0][1] if events else vis.attrs["marker"])
            parts = [(point, vis.t)]

        for point, t in parts:
            row = {**info, "file": path.name, "point": point, "first": t.min(), "last": t.max()}
            pos = positions.get(point) if positions is not None else None
            x, y, z = pos if pos is not None else xyz if xyz is not None else (np.nan,) * 3
            rows.append({**row, "x": float(x), "y": float(y), "z": float(z)})

    table = pd.DataFrame(rows)
    for c in OCCUPATION_COLUMNS:
        if c not in table:
            table[c] = None
    extra = [c for c in table.columns if c not in OCCUPATION_COLUMNS]
    table = table[OCCUPATION_COLUMNS + extra]
    return table.sort_values("first", kind="stable").reset_index(drop=True)


def sessions_from_overlap(occupations: pd.DataFrame, min_overlap: float = 300.0) -> pd.Series:
    """Number the observing windows of a survey from the times of its occupations.

    Two occupations belong to the same window if they overlap by at least `min_overlap`
    seconds, also through others (connected groups). Windows are numbered 1, 2, ... in time
    order. With a single receiver every occupation is its own window.

    Args:
        occupations: Table with `first` and `last` (e.g. from `read_occupations`).
        min_overlap: Minimum common time [s] of two occupations observed together.

    Returns:
        Window number of each occupation (same index as the table).
    """
    first, last = occupations["first"], occupations["last"]
    idx = list(occupations.index)
    parent = {i: i for i in idx}

    def root(i: object) -> object:
        while parent[i] != i:
            i = parent[i]
        return i

    for a in range(len(idx)):
        for b in range(a + 1, len(idx)):
            i, j = idx[a], idx[b]
            common = (min(last[i], last[j]) - max(first[i], first[j])).total_seconds()
            if common >= min_overlap:
                parent[root(i)] = root(j)
    start = {}
    for i in idx:  # window start = its earliest occupation
        r = root(i)
        start[r] = min(start.get(r, first[i]), first[i])
    number = {r: k + 1 for k, r in enumerate(sorted(start, key=start.get))}
    return pd.Series([number[root(i)] for i in idx], index=occupations.index, name="window")


def flag_stale_headers(occupations: pd.DataFrame, tol: float = 15.0) -> pd.Series:
    """Occupations whose header position is that of another point.

    Some receivers do not update `APPROX POSITION XYZ` when moved: the file of point B then
    holds the position of the previous point A. An occupation is flagged if it is more than
    `tol` metres from the median position of its own point and within `tol` of the median
    of another point. A point occupied only with a stale header cannot be detected.

    Args:
        occupations: Table with `point`, `x`, `y`, `z` (e.g. from `read_occupations`).
        tol: Distance [m] within which two positions are the same place.

    Returns:
        The name of the point whose position the header holds, or None (same index).
    """
    xyz = occupations[["x", "y", "z"]].to_numpy(float)
    medians = {
        p: np.nanmedian(xyz[(occupations["point"] == p).to_numpy()], axis=0)
        for p in occupations["point"].dropna().unique()
    }
    flags = []
    for k, p in enumerate(occupations["point"]):
        flag = None
        if p in medians and np.linalg.norm(xyz[k] - medians[p]) > tol:
            near = [q for q, c in medians.items() if q != p and np.linalg.norm(xyz[k] - c) <= tol]
            flag = near[0] if near else None
        flags.append(flag)
    return pd.Series(flags, index=occupations.index, name="stale_header")
