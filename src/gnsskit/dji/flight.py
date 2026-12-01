"""DJI RTK drone flight: files, PPK settings, per-photo positions (events) and quality control."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..kinematic import interpolate, offset_llh
from ..refsys import SECONDS_PER_WEEK, enu_diff
from ..rtklib import RtkConfig, pos_summary, read_pos, write_pos
from ..rtklib.pos import Q_NAMES

# Kinematic, dual-frequency, short-baseline (GPS+Galileo+BeiDou, GLONASS AR off), forward+backward.
# Built from `empty()` so that only the options below are written to the .conf file.
PPK_CONFIG = RtkConfig.empty().updated(
    posmode="kinematic",
    frequency="l1+l2",
    soltype="combined",
    elmask=15.0,
    snrmask_r=False,
    snrmask_b=False,
    dynamics=False,
    ionoopt="brdc",
    tropopt="saas",
    sateph="brdc",
    navsys="GEC",
    armode="continuous",
    gloarmode="off",
    bdsarmode=True,
    arthres=3.0,
    arlockcnt=0,
    arelmask=15.0,
    timeinterp=True,
    rover_postype="llh",
    rover_anttype="",
    base_anttype="",
    base_antdel=(0.0, 0.0, 0.0),
    solformat="llh",
    outhead=True,
    outopt=True,
    timesys="gpst",
    timeform="hms",
    timendec=3,
    degform="deg",
    height="ellipsoidal",
    geoid="internal",
)


# =============================================================================
# Files of a flight
# =============================================================================


@dataclass(frozen=True)
class Flight:
    """Files of one flight; `mrk` is None if the folder has no `*_Timestamp.MRK`."""

    obs: Path
    nav: Path
    mrk: Path | None

    @property
    def stem(self) -> Path:
        """Output prefix next to the rover RINEX: `<flight>_PPKOBS`."""
        return self.obs.with_suffix("")


def find_flights(paths: list[Path]) -> list[Flight]:
    """Flights found under the given folders (searched recursively) or given as `*_PPKOBS.obs` files.

    Each flight needs a `*_PPKNAV.nav` beside its observations; the MRK is optional.
    """
    obs_files: list[Path] = []
    for p in paths:
        obs_files += [p] if p.is_file() else sorted(p.rglob("*_PPKOBS.obs"))
    if not obs_files:
        raise FileNotFoundError("no *_PPKOBS.obs found in the given paths")
    flights = []
    for obs in obs_files:
        prefix = obs.name.removesuffix("_PPKOBS.obs")
        nav = obs.with_name(f"{prefix}_PPKNAV.nav")
        if not nav.exists():
            raise FileNotFoundError(f"missing navigation file {nav}")
        mrk = obs.with_name(f"{prefix}_Timestamp.MRK")
        flights.append(Flight(obs, nav, mrk if mrk.exists() else None))
    return flights


def _mrk_value(key: str, line: str) -> float:
    m = re.search(rf"([-+]?[\d.]+),{key}\b", line)
    if m is None:
        raise ValueError(f"field '{key}' not found in MRK line: {line.strip()}")
    return float(m.group(1))


def read_mrk(path: Path | str) -> pd.DataFrame:
    """Read a DJI `*_Timestamp.MRK` file (one line per photo).

    Columns: `n` photo number, `gps_s` exposure time (s since the GPS epoch), `off_n/off_e/off_v`
    camera-antenna offsets [m] as listed by DJI, `lat/lon/h` the DJI position, `q` DJI quality flag.
    """
    rows = []
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        f = line.split()
        week = int(re.search(r"\[(\d+)\]", line).group(1))  # type: ignore[union-attr]
        rows.append(
            {
                "n": int(f[0]),
                "gps_s": week * SECONDS_PER_WEEK + float(f[1]),
                "off_n": _mrk_value("N", line) / 1000,
                "off_e": _mrk_value("E", line) / 1000,
                "off_v": _mrk_value("V", line) / 1000,
                "lat": _mrk_value("Lat", line),
                "lon": _mrk_value("Lon", line),
                "h": _mrk_value("Ellh", line),
                "q": int(_mrk_value("Q", line)),
            }
        )
    if not rows:
        raise ValueError(f"{path}: no photo lines found")
    return pd.DataFrame(rows)


def read_trajectory(path: Path | str) -> pd.DataFrame:
    """Read a decimal-degree llh `.pos` file (trajectory or events).

    Raises:
        ValueError: If the file is not in llh format or has only a header.
    """
    pos = read_pos(path)
    if pos.attrs["format"] != "llh":
        raise ValueError(f"{path}: need out-solformat=llh, got {pos.attrs['format']}")
    if pos.empty:
        raise ValueError(
            f"{path} has no data lines (no solution epochs, only a header). "
            "Give the trajectory <flight>_PPKOBS.pos, not the empty <flight>_PPKOBS_events.pos "
            "written by rnx2rtkp."
        )
    return pos


def read_base_position(path: Path | str) -> tuple[float, float, float]:
    """Base (lat, lon, h) from a CSV with a header and one row: lat [deg], lon [deg], h [m]."""
    df = pd.read_csv(path)
    if len(df) < 1 or df.shape[1] < 3:
        raise ValueError(f"{path}: expected a header and one row with lat, lon, height")
    lat, lon, h = df.iloc[0, :3].astype(float)
    return lat, lon, h


# =============================================================================
# Per-photo positions (events)
# =============================================================================


def build_events(
    pos: pd.DataFrame, mrk: pd.DataFrame, offsets: bool = True
) -> tuple[pd.DataFrame, list[int]]:
    """Positions at the photos inside the trajectory, plus the numbers of the photos skipped.

    The trajectory is interpolated at the MRK exposure times (`kinematic.interpolate`). With
    `offsets`, the MRK antenna-to-camera offsets are applied as Emlid Studio does (reproduced
    to within 3 mm on a test flight): N added to the northing, E to the easting, V subtracted
    from the ellipsoidal height.
    """
    inside = (
        (mrk["gps_s"] >= pos["gps_s"].iloc[0]) & (mrk["gps_s"] <= pos["gps_s"].iloc[-1])
    ).to_numpy()
    skipped = mrk["n"][~inside].tolist()
    m = mrk[inside]
    ev = interpolate(pos, m["gps_s"].to_numpy())
    if offsets:
        ev = offset_llh(ev, m["off_n"].to_numpy(), m["off_e"].to_numpy(), -m["off_v"].to_numpy())
    ev.insert(0, "n", m["n"].to_numpy())
    return ev, skipped


def write_events(path: Path, ev: pd.DataFrame, header: list[str], source: str) -> Path:
    """Write an events file in the layout of Emlid Studio: the `.pos` header, one line per photo."""
    lines = [f"% program   : gnsskit.dji (interpolated from {source})"]
    lines += [ln for ln in header if not ln.startswith("% program")]
    return write_pos(path, ev, lines)


# =============================================================================
# Quality control
# =============================================================================


def compare_mrk(pos: pd.DataFrame, mrk: pd.DataFrame) -> pd.DataFrame:
    """PPK minus MRK (DJI) position at each photo: `interpolate` output plus `n`, dE, dN, dU [m].

    The camera offsets are not removed.
    """
    ev = interpolate(pos, mrk["gps_s"].to_numpy())
    ev.insert(0, "n", mrk["n"].to_numpy())
    ev[["dE", "dN", "dU"]] = enu_diff(
        ev["lat"], ev["lon"], ev["h"], mrk["lat"], mrk["lon"], mrk["h"]
    )
    return ev


def _summary_lines(pos: pd.DataFrame) -> list[str]:
    s = pos_summary(pos)
    n = s["n_epochs"]
    out = [f"epochs: {n}   {s['start']} -> {s['end']} GPST"]
    for q, c in s["q_counts"].items():
        out.append(f"  Q={q} ({Q_NAMES.get(q, '?')}): {c} ({100 * c / n:.1f}%)")
    out.append(
        f"rate (median dt): {s['dt_median']:.3f} s   max gap: {s['dt_max']:.2f} s   "
        f"gaps > 1 s: {s['n_gaps']}"
    )
    out += [f"  gap {dt:.1f} s at {t}" for t, dt in s["gaps"]]
    if "fix_sd" in s:
        out.append("fixed-epoch std (m)      median   95%     max")
        for c, p in s["fix_sd"].items():
            out.append(f"  {c}                    {p[0]:.3f}   {p[1]:.3f}   {p[2]:.3f}")
        out.append(f"fixed-epoch ratio: median {s['ratio_median']:.1f}, min {s['ratio_min']:.1f}")
    out.append(f"satellites: min {s['ns_min']}, median {s['ns_median']:.0f}")
    out.append(
        "base age (s) histogram: " + ", ".join(f"{k:+.1f}:{v}" for k, v in s["age_hist"].items())
    )
    return out


def _mrk_lines(ev: pd.DataFrame) -> list[str]:
    out = [
        f"MRK events: {len(ev)}   Q at events: {ev['Q'].value_counts().sort_index().to_dict()}",
        "PPK - MRK (m)   mean     std     min     max   [camera offsets of a few cm not removed]",
    ]
    for c in ("dE", "dN", "dU"):
        out.append(
            f"  {c}           {ev[c].mean():+.3f}  {ev[c].std():.3f}  {ev[c].min():+.3f}  {ev[c].max():+.3f}"
        )
    half = ev.index >= len(ev) // 2
    for c in ("dE", "dN", "dU"):
        out.append(
            f"  {c} 1st half {ev[c][~half].mean():+.3f} / 2nd half {ev[c][half].mean():+.3f}"
        )
    out.append(
        "expected: a roughly constant offset (difference between the two bases) with a std of a few cm; "
        "a drift along the flight or a std above ~5 cm points to a processing problem"
    )
    bad = ev[ev["Q"] != 1]
    if len(bad):
        out.append(
            "non-fixed events (photo n, Q): "
            + ", ".join(f"{n}:{q}" for n, q in zip(bad["n"], bad["Q"]))
        )
    return out


def plot_vs_mrk(ev: pd.DataFrame, out: Path | str):
    """Plot PPK - MRK (dE, dN, dU of `compare_mrk`) against the photo number. Needs matplotlib."""
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ImportError as e:  # pragma: no cover
        raise ImportError("plot_vs_mrk needs matplotlib: pip install 'gnsskit[plot]'") from e
    fig = Figure(figsize=(9, 4))
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    for c in ("dE", "dN", "dU"):
        ax.plot(ev["n"], ev[c], ".", label=c)
    ax.set(xlabel="photo number", ylabel="PPK - MRK (m)")
    ax.legend()
    fig.savefig(out, dpi=130, bbox_inches="tight")
    return fig


def run_qc(pos: pd.DataFrame, mrk: pd.DataFrame | None, out_dir: Path, name: str) -> str:
    """Write `<out_dir>/<name>.txt` (and the plots, if matplotlib is installed); return the report."""
    lines = [f"== {name}"] + _summary_lines(pos)
    ev = None
    if mrk is not None:
        ev = compare_mrk(pos, mrk)
        lines += ["", "== vs MRK (DJI positions)"] + _mrk_lines(ev)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / name
    try:
        from ..plot import plot_pos

        plot_pos(pos, f"{stem}_pos.png")
        if ev is not None:
            plot_vs_mrk(ev, f"{stem}_vs_mrk.png")
        lines += ["", f"plots written: {stem}_*.png"]
    except ImportError:
        lines += ["", "matplotlib not installed: plots skipped (pip install 'gnsskit[plot]')"]
    text = "\n".join(lines)
    Path(f"{stem}.txt").write_text(text + "\n")
    return text
