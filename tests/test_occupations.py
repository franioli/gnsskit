from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import MIL, write_obs

from gnsskit.rinex import flag_stale_headers, read_occupations, sessions_from_overlap

PATTERN = r"g(?P<group>\d+)_(?P<session>s\d+)_(?P<point>[^_]+)_(?P<receiver>[^.]+)"
T0 = pd.Timestamp("2026-11-04 09:00")


def test_read_occupations_from_file_names(tmp_path: Path) -> None:
    a = write_obs(tmp_path / "g1_s2_A1_gs14.26o", 30, 20, (100.0, 0.0, 0.0))
    b = write_obs(tmp_path / "g1_s1_A2_s999.26O", 0, 20, (0.0, 100.0, 0.0))
    occ = read_occupations([a, b], name_pattern=PATTERN)
    assert list(occ.columns[:9]) == [
        "file",
        "point",
        "receiver",
        "session",
        "first",
        "last",
        "x",
        "y",
        "z",
    ]
    assert occ.point.tolist() == ["A2", "A1"]  # sorted by first epoch
    assert occ.session.tolist() == ["s1", "s2"] and occ.receiver.tolist() == ["s999", "gs14"]
    assert occ.group.tolist() == ["1", "1"]  # extra group -> extra column
    assert occ["first"][1] == T0 + pd.Timedelta(minutes=30)
    assert occ["last"][1] == T0 + pd.Timedelta(minutes=49)
    assert occ.x[1] == pytest.approx(MIL[0] + 100.0)


def test_read_occupations_from_header_and_typed_name(tmp_path: Path) -> None:
    plain = write_obs(tmp_path / "x.26o", 0, 5, marker="B7", receiver="TRIMBLE R10")
    leica = write_obs(tmp_path / "y.26o", 0, 5, offset=None, events=((0, "A3"),))
    occ = read_occupations([plain, leica]).set_index("file")
    assert occ.loc["x.26o", "point"] == "B7" and occ.loc["x.26o", "receiver"] == "TRIMBLE R10"
    assert occ.loc["y.26o", "point"] == "A3"  # name typed on site wins over the header
    assert occ.session.isna().all() and np.isnan(occ.loc["y.26o", "x"])


def test_read_occupations_splits_stop_and_go(tmp_path: Path) -> None:
    f = write_obs(tmp_path / "rover.26o", 0, 20, events=((0, "P1"), (10, "P2")))
    occ = read_occupations([f], positions={"P2": MIL})
    assert occ.point.tolist() == ["P1", "P2"]
    assert occ["last"][0] == T0 + pd.Timedelta(minutes=9)
    assert occ["first"][1] == T0 + pd.Timedelta(minutes=10)
    assert occ.x[1] == pytest.approx(MIL[0])  # given position, not the header


def test_read_occupations_meta_wins(tmp_path: Path) -> None:
    f = write_obs(tmp_path / "g1_s1_A1_gs14.26o", 0, 5)
    meta = {f.name: {"point": "A9", "operator": "Ada"}}
    occ = read_occupations([f], name_pattern=PATTERN, meta=meta)
    assert occ.point[0] == "A9" and occ.operator[0] == "Ada" and occ.session[0] == "s1"


def test_sessions_from_overlap() -> None:
    t = lambda m: T0 + pd.Timedelta(minutes=m)
    occ = pd.DataFrame(
        {
            "first": [t(0), t(1), t(2), t(30), t(31), t(60), t(19)],
            "last": [
                t(20),
                t(21),
                t(20),
                t(50),
                t(50),
                t(70),
                t(31),
            ],  # last: 1 min with the 2nd window
        }
    )
    # three receivers together, two later, one alone; 1 min of overlap is not enough
    assert sessions_from_overlap(occ).tolist() == [1, 1, 1, 3, 3, 4, 2]


def test_flag_stale_headers() -> None:
    a1, a2 = np.array(MIL) + [500.0, 0, 0], np.array(MIL) + [580.0, -50, 0]
    xyz = [a1, a1 + 2, a1 - 2, a2, a2 + 3, a1 + 1]  # the last A2 holds the position of A1
    occ = pd.DataFrame(xyz, columns=["x", "y", "z"]).assign(point=["A1"] * 3 + ["A2"] * 3)
    flags = flag_stale_headers(occ)
    assert flags.isna().tolist() == [True] * 5 + [False] and flags[5] == "A1"
