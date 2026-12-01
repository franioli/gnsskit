"""Stop-and-go processing: occupation windows -> per-point coordinates.

Instrument-agnostic: `windows` is any DataFrame with columns
name, start, end (GPST), ant_h and optionally field_lat/field_lon/field_h.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Sequence
from pathlib import Path

import pandas as pd

from ..kinematic import average
from ..refsys import GPST_UTC_OFFSET_S, enu_diff, utc_to_gpst
from ..rinex import rinex_span
from ..rtklib import RtkConfig
from ..static import solve_static


def occupation_windows(
    occ: pd.DataFrame, trim_s: int = 0, leap_s: int = GPST_UTC_OFFSET_S
) -> pd.DataFrame:
    """Add GPST `start`/`end` to UTC occupations, trimming `trim_s` at both ends."""
    w = occ.copy()
    w["start"] = utc_to_gpst(w.t0_utc, leap_s) + pd.Timedelta(seconds=trim_s)
    w["end"] = utc_to_gpst(w.t1_utc, leap_s) - pd.Timedelta(seconds=trim_s)
    ok = w.end > w.start  # also False for missing times
    if not ok.all():
        warnings.warn(
            f"{(~ok).sum()} window(s) dropped (empty after trimming or missing times): "
            + ", ".join(w.loc[~ok, "name"].astype(str)),
            stacklevel=2,
        )
    return w[ok].reset_index(drop=True)


def assign_rover(
    start: pd.Timestamp,
    end: pd.Timestamp,
    spans: dict[Path, tuple[pd.Timestamp, pd.Timestamp]],
) -> Path | None:
    """Rover file fully covering [start, end], if any."""
    return next(
        (p for p, (s, e) in spans.items() if s is not None and s <= start and e >= end),
        None,
    )


def _base_row(w: pd.Series) -> dict:
    return {"name": w["name"], "start": w.start, "end": w.end, "ant_h": w.ant_h}


def process_static(
    windows: pd.DataFrame,
    rovers: Sequence[Path],
    base: Path,
    nav: Sequence[Path],
    config: RtkConfig,
    exe: str = "rnx2rtkp",
    progress: Callable[[str], None] | None = None,
) -> pd.DataFrame:
    """Static rnx2rtkp solution for each window."""
    spans = {r: rinex_span(r) for r in rovers}
    rows = []
    for _, w in windows.iterrows():
        rover = assign_rover(w.start, w.end, spans)
        row = _base_row(w) | {"source": rover.name if rover else None}
        sol = solve_static(rover, base, nav, config, w.start, w.end, exe) if rover else None
        if sol is not None:
            row |= {
                "Q": int(sol.Q),
                "fixed": bool(sol.Q == 1),
                "ratio": sol.ratio,
                "ns": int(sol.ns),
                "lat": sol.lat,
                "lon": sol.lon,
                "h_ant": sol.h,
                "sd_e": sol.sde,
                "sd_n": sol.sdn,
                "sd_u": sol.sdu,
            }
        if progress:
            progress(
                f"{w['name']}: "
                + (
                    f"Q={row['Q']} ratio={row['ratio']:.1f}"
                    if sol is not None
                    else "no rover data"
                    if rover is None
                    else "no solution"
                )
            )
        rows.append(row)
    return pd.DataFrame(rows)


def extract_from_trajectory(
    windows: pd.DataFrame, pos: pd.DataFrame, fix_only: bool = True
) -> pd.DataFrame:
    """Average kinematic .pos epochs (llh, from `read_pos`) falling in each window."""
    rows = []
    for _, w in windows.iterrows():
        avg = average(pos, w.start, w.end, fix_only)
        row = _base_row(w) | {"source": "trajectory"} | avg
        row = {"h_ant" if k == "h" else k: v for k, v in row.items()}  # same order, h renamed
        rows.append(row)
    return pd.DataFrame(rows)


def add_ground_and_checks(res: pd.DataFrame, windows: pd.DataFrame) -> pd.DataFrame:
    """Ground height and differences w.r.t. the field solution (if available in `windows`)."""
    out = res.copy()
    if "h_ant" not in out:
        return out
    out["h_ground"] = out.h_ant - out.ant_h
    field_cols = ["field_lat", "field_lon", "field_h"]
    if set(field_cols) <= set(windows.columns):
        # a re-occupied point appears twice: pair the n-th result with the n-th window of that name
        out["_k"] = out.groupby("name").cumcount()
        fields = windows[["name", *field_cols]].assign(_k=windows.groupby("name").cumcount())
        out = out.merge(fields, on=["name", "_k"], how="left").drop(columns="_k")
        e, n, _ = enu_diff(out.lat, out.lon, out.h_ant, out.field_lat, out.field_lon, out.h_ant).T
        out["d2d_field"] = (e**2 + n**2) ** 0.5
        out["dh_field"] = out.h_ground - out.field_h
        out = out.drop(columns=field_cols)
    return out


# Static, dual-frequency, short-baseline (GPS+Galileo+BeiDou, GLONASS AR off).
# Built from `empty()` so that only the options below are written to the .conf file.
STATIC_CONFIG = RtkConfig.empty().updated(
    posmode="static",
    frequency="l1+l2",
    soltype="forward",
    elmask=15.0,
    snrmask_r=False,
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
    rover_anttype="",
    base_anttype="",
    solformat="llh",
)
