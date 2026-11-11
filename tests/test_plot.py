from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import MIL, write_obs

from gnsskit.plot import plot_baselines, plot_occupations, plot_pos, plot_visibility
from gnsskit.rinex import read_occupations

pytest.importorskip("matplotlib")

PATTERN = r"(?P<session>s\d+)_(?P<point>[^_]+)_(?P<receiver>[^.]+)"


def test_plot_visibility(rnx: Path, tmp_path: Path) -> None:

    out = tmp_path / "vis.png"
    plot_visibility([rnx, rnx], out)
    assert out.stat().st_size > 0


def test_plot_visibility_window_and_common_axis(rnx: Path, tmp_path: Path) -> None:

    import matplotlib.dates as mdates

    late = tmp_path / "late.26O"  # same data shifted by 1 h
    late.write_text(rnx.read_text().replace("> 2026 11 04 09", "> 2026 11 04 10"))
    t0, t1 = pd.Timestamp("2026-11-04 09:00:00"), pd.Timestamp("2026-11-04 10:00:06")
    common = plot_visibility([rnx, late]).axes
    assert common[0].get_xlim() == common[1].get_xlim()  # both span 09:00:00 - 10:00:06
    assert common[0].get_xlim() == pytest.approx(mdates.date2num([t0, t1]))
    own = plot_visibility([rnx, late], common_xlim=False).axes
    assert own[0].get_xlim()[1] == pytest.approx(mdates.date2num(t0 + pd.Timedelta(seconds=6)))
    window = plot_visibility(
        [rnx, late], start=t0 + pd.Timedelta(seconds=1), end=t0 + pd.Timedelta(seconds=2)
    )
    assert "09:00:01 - 09:00:02" in window.axes[0].get_title()
    assert "no data" in window.axes[1].get_title()


@pytest.fixture
def network(tmp_path: Path) -> pd.DataFrame:
    """Two sessions with two receivers; in s2 the s999 header still holds the A2 position."""
    a1, a2, a3 = (500.0, 0.0, 0.0), (580.0, -50.0, 0.0), (590.0, -140.0, 0.0)
    files = [
        write_obs(tmp_path / "s1_A1_gs14.26o", 0, 20, a1),
        write_obs(tmp_path / "s1_A2_s999.26O", 0, 20, a2),
        write_obs(tmp_path / "s2_A1_gs14.26o", 30, 20, a1),
        write_obs(tmp_path / "s2_A3_s999.26O", 30, 20, a2),  # stale header
        write_obs(tmp_path / "s3_A3_gs14.26o", 60, 20, a3),
    ]
    return read_occupations(files, name_pattern=PATTERN)


def labels(fig) -> str:
    return "\n".join(t.get_text() for t in fig.axes[0].texts)


def test_plot_occupations(network: pd.DataFrame, tmp_path: Path) -> None:
    out = tmp_path / "map.png"
    fig = plot_occupations(network, out, stations={"mil": MIL}, title="network A")
    assert out.stat().st_size > 0
    text = labels(fig)
    assert "A3  s2  s999  09:30-09:49 ! header at A2" in text  # drawn at A3, flagged
    assert "s1" in text and "mil" in text


def test_plot_occupations_single_receiver_without_sessions(network: pd.DataFrame) -> None:
    occ = network.assign(session=None, receiver="gs14")
    fig = plot_occupations(occ, links="overlap", group_by="distance", time="local")
    text = labels(fig)
    assert "A1  w1  gs14  10:00-10:19" in text  # 09:00 GPST = 09:59:42 CET, to the minute
    assert "w2" in text  # sessions numbered from the times


def test_plot_occupations_star_needs_stations(network: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="stations"):
        plot_occupations(network, links="star")


def test_plot_occupations_basemap_falls_back(network: pd.DataFrame, tmp_path: Path) -> None:
    with pytest.warns(UserWarning, match="basemap not available"):
        fig = plot_occupations(network, basemap=True, tile_url="http://127.0.0.1:9/{z}/{x}/{y}.png",
                               cache_dir=tmp_path / "tiles")  # fmt: skip
    assert not fig.axes[0].images  # plain map


# =============================================================================
# Baselines and .pos solutions
# =============================================================================

DATA = Path(__file__).parent / "data"
REF_1005 = (4428814.9484, 859166.7316, 4493637.0158)  # ref pos of xyz_static.pos


@pytest.fixture
def baselines() -> pd.DataFrame:
    return pd.read_csv(DATA / "baselines.csv", dtype={"base": str, "rover": str})


def arrows(fig) -> int:
    return sum(a.arrow_patch is not None for a in fig.axes[0].texts)


def test_plot_baselines(baselines: pd.DataFrame, tmp_path: Path) -> None:
    out = tmp_path / "bl.png"
    fig = plot_baselines(baselines, out, fixed={"1005": REF_1005}, ellipse_scale=1000)
    assert out.stat().st_size > 0
    assert arrows(fig) == len(baselines)
    texts = "\n".join(t.get_text() for t in fig.axes[0].texts)
    assert "063604" in texts and "S1  5174.908 m" in texts
    assert len(fig.axes[0].patches) == len(baselines)  # one error ellipse per baseline


def test_plot_baselines_skips_unconnected(baselines: pd.DataFrame) -> None:
    lone = pd.DataFrame([{"base": "X1", "rover": "X2", "dx": 1.0, "dy": 0.0, "dz": 0.0}])
    with pytest.warns(UserWarning, match="X1"):
        fig = plot_baselines(pd.concat([baselines, lone]), fixed={"1005": REF_1005})
    assert arrows(fig) == len(baselines)


def test_plot_pos_from_file(tmp_path: Path) -> None:
    out = tmp_path / "pos.png"
    fig = plot_pos(DATA / "xyz_static.pos", out, ref=REF_1005)
    assert out.stat().st_size > 0
    assert len(fig.axes) == 6  # track, east, north, up, satellites + ratio
    stats = fig.axes[0].texts[-1].get_text()
    assert "4 epochs" in stats and "fixed 25 %" in stats


def test_plot_pos_kinematic_focus_on_fixed() -> None:
    t = pd.date_range("2026-11-04 09:00", periods=60, freq="1s")
    e = np.linspace(0.0, 50.0, 60)  # 50 m track to the east, two single epochs 30 m off
    pos = pd.DataFrame({"t": t, "e": e, "n": 0.01 * np.sin(e), "u": np.zeros(60), "Q": 1,
                        "ns": 12, "sde": 0.01, "sdn": 0.01, "sdu": 0.02, "sden": 0.0,
                        "sdnu": 0.0, "sdue": 0.0, "age": 0.0, "ratio": 10.0})  # fmt: skip
    pos.loc[[10, 11], ["n", "Q"]] = [30.0, 5]
    pos.attrs["format"] = "enu"
    fig = plot_pos(pos)
    assert "2 epochs outside the axes" in fig.axes[0].texts[-1].get_text()
    assert fig.axes[2].get_ylim()[1] < 1.0  # north range on the fixed epochs
    with pytest.warns(UserWarning, match="geographic"):
        plot_pos(pos, basemap=True)  # enu: relative to an unknown base
