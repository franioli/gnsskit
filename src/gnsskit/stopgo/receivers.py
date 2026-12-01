"""Occupation tables of stop-and-go surveys: Stonex Cube-a projects and Emlid Flow exports.

Every reader returns one row per point with `name`, `t0_utc`, `t1_utc`, `n_logged`, `ant_h`
and the field solution `field_lat`, `field_lon`, `field_h`. To add a receiver, write a reader
returning that table and register it in `READERS`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pandas as pd


def _connect(pd_file: Path | str) -> sqlite3.Connection:
    pd_file = Path(pd_file)
    if not pd_file.is_file():
        raise FileNotFoundError(pd_file)
    return sqlite3.connect(f"file:{pd_file}?mode=ro", uri=True)


def read_stonex_points(pd_file: Path) -> pd.DataFrame:
    """Surveyed points with the field (onboard) solution at ground level."""
    q = """SELECT NAME AS name, CODE AS code, GPSID AS gps_id,
                  Latitude AS field_lat, Longitude AS field_lon, Altitude AS field_h,
                  North AS north, East AS east
           FROM Point WHERE DeleteSign = 0"""
    with closing(_connect(pd_file)) as con:
        return pd.read_sql(q, con)


def read_stonex_epochs(pd_file: Path) -> pd.DataFrame:
    """All epochs logged during point occupations (antenna-level positions, UTC time)."""
    q = """SELECT ID AS gps_id, UTCDate, UTCTime,
                  WGS84Latitude AS lat, WGS84Longitude AS lon, WGS84Altitude AS h_ant,
                  Antenna_AntennaHeight AS ant_h, Pos_State AS solution
           FROM GPSBackup"""
    with closing(_connect(pd_file)) as con:
        ep = pd.read_sql(q, con)
    ep["t_utc"] = pd.to_datetime(ep.pop("UTCDate") + " " + ep.pop("UTCTime"))
    return ep


def read_stonex(pd_file: Path) -> pd.DataFrame:
    """One row per point: UTC occupation window, epoch count, antenna height, field solution."""
    win = (
        read_stonex_epochs(pd_file)
        .groupby("gps_id")
        .agg(
            t0_utc=("t_utc", "min"),
            t1_utc=("t_utc", "max"),
            n_logged=("t_utc", "size"),
            ant_h=("ant_h", "first"),
        )
    )
    occ = read_stonex_points(pd_file).merge(win, left_on="gps_id", right_index=True)
    return occ.sort_values("t0_utc").reset_index(drop=True)


def _utc(s: pd.Series) -> pd.Series:
    """Parse 'YYYY-MM-DD hh:mm:ss.s UTC+02:00' into naive UTC."""
    t = pd.to_datetime(s.str.replace(" UTC", "", regex=False), format="ISO8601", utc=True)
    return t.dt.tz_localize(None)


def read_emlid(csv: Path) -> pd.DataFrame:
    """One row per point: UTC averaging window, sample count, antenna height, field solution."""
    df = pd.read_csv(csv, dtype={"Name": str, "Code": str}, keep_default_na=False, na_values=[""])
    if (df["Antenna height units"].dropna() != "m").any():
        raise ValueError("antenna height must be in metres")
    occ = pd.DataFrame(
        {
            "name": df["Name"],
            "code": df["Code"].fillna(""),
            "t0_utc": _utc(df["Averaging start"]),
            "t1_utc": _utc(df["Averaging end"]),
            "n_logged": df["Samples"],
            "ant_h": df["Antenna height"],
            "field_lat": df["Latitude"],
            "field_lon": df["Longitude"],
            "field_h": df["Ellipsoidal height"],
        }
    )
    return occ.sort_values("t0_utc").reset_index(drop=True)


READERS: dict[str, Callable[[Path], pd.DataFrame]] = {".pd": read_stonex, ".csv": read_emlid}


def read_survey(path: Path | str) -> pd.DataFrame:
    """Occupations from a Stonex `.PD` project or an Emlid Flow `.csv` export (by file extension).

    Raises:
        ValueError: If the extension is not supported.
    """
    path = Path(path)
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ValueError(f"unsupported survey file {path} (use {' or '.join(READERS)})")
    return reader(path)
