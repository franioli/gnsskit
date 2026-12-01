from pathlib import Path

import pytest

from gnsskit import RtkConfig, read_pos
from gnsskit.stopgo.survey import STATIC_CONFIG
from stopgo.stopgo_fixtures import POS_HEADER, pos_line


def test_default_config_is_static_and_minimal() -> None:
    o = STATIC_CONFIG.with_base_llh(46.0, 9.0, 2300.0).options
    assert (
        o["pos1-posmode"] == "static"
        and o["pos1-navsys"] == "41"
        and o["pos1-soltype"] == "forward"
    )
    assert o["ant2-postype"] == "llh" and o["ant2-pos3"] == "2300.0"
    assert "pos1-posopt1" not in o and not STATIC_CONFIG.has_base_position  # only the old options


def test_conf_file_on_top_of_defaults_and_flags_on_top_of_conf(tmp_path: Path) -> None:
    f = tmp_path / "a.conf"
    f.write_text("# comment\npos1-elmask        =10  # (deg)\nfoo-bar=baz\n")
    cfg = RtkConfig.from_file(f, STATIC_CONFIG)
    assert cfg.options["pos1-elmask"] == "10" and cfg.options["foo-bar"] == "baz"
    assert cfg.options["pos1-posmode"] == "static"  # default kept
    assert cfg.updated(elmask=20).options["pos1-elmask"] == "20"  # a flag wins over the file


def test_read_trajectory_rejects_ecef(tmp_path: Path) -> None:
    ecef = tmp_path / "x.pos"
    ecef.write_text(
        "%  GPST   x-ecef(m)   y-ecef(m)   z-ecef(m)\n"
        + "2026/09/06 08:00:00  1 2 3  1  15  0 0 0 0 0 0  0.0 1.0\n"
    )
    with pytest.raises(ValueError, match="xyz"):
        read_pos(ecef, fmt="llh")
    ok = tmp_path / "ok.pos"
    ok.write_text(POS_HEADER + pos_line("08:00:00", 46, 9, 100, 1))
    assert len(read_pos(str(ok), fmt="llh")) == 1
