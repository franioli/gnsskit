import shutil
from pathlib import Path

import pandas as pd
import pytest

from gnsskit import RtkConfig
from gnsskit.stopgo import cli
from gnsskit.stopgo import survey as processing


def test_windows_command(pd_file: Path, tmp_path: Path) -> None:
    out = tmp_path / "w.csv"
    assert cli.main(["windows", str(pd_file), "-o", str(out), "--points", "P2"]) == 0
    assert list(pd.read_csv(out)["name"]) == ["P2"]


def test_static_requires_base_position(pd_file: Path) -> None:
    with pytest.raises(SystemExit):
        cli.main(["static", str(pd_file), "--rover", "r", "--base", "b", "--nav", "n"])


def test_static_config_flags(
    pd_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(processing, "rinex_span", lambda p: (None, None))
    monkeypatch.setattr(cli, "find_rnx2rtkp", lambda exe: exe)  # no RTKLIB needed here
    conf = tmp_path / "eff.conf"
    cli.main(
        [
            "static",
            str(pd_file),
            "--rover",
            "r",
            "--base",
            "b",
            "--nav",
            "n",
            "--base-pos",
            "46",
            "9",
            "2300",
            "--systems",
            "GE",
            "--elmask",
            "10",
            "--opt",
            "pos1-snrmask_r=on",
            "--save-conf",
            str(conf),
        ]
    )
    opts = RtkConfig.from_file(conf, RtkConfig.empty()).options
    assert (
        opts["pos1-navsys"] == "9"
        and float(opts["pos1-elmask"]) == 10
        and float(opts["pos2-arelmask"]) == 10
    )
    assert opts["pos1-snrmask_r"] == "on" and opts["ant2-pos3"] == "2300.0"
    assert float(opts["pos2-arthres"]) == 3  # default untouched


def test_bad_systems_is_a_usage_error(pd_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(
            ["static", str(pd_file), "--rover", "r", "--base", "b", "--nav", "n", "--systems", "GX"]
        )
    assert "--systems" in capsys.readouterr().err


def test_unknown_point_warns(pd_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["windows", str(pd_file), "--points", "P1", "NOPE"])
    assert "points not in the survey: NOPE" in capsys.readouterr().err


def test_static_without_rnx2rtkp(
    pd_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shutil, "which", lambda exe: None)
    with pytest.raises(SystemExit):
        cli.main(
            [
                "static",
                str(pd_file),
                "--rover",
                "r",
                "--base",
                "b",
                "--nav",
                "n",
                "--base-pos",
                "46",
                "9",
                "2300",
            ]
        )
    assert "rnx2rtkp" in capsys.readouterr().err
