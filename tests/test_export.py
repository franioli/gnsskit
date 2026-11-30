from pathlib import Path

import pytest

from gnsskit import write_move3, write_starnet
from gnsskit.static import read_baselines

CSV = Path(__file__).parent / "data" / "baselines.csv"
ORIGIN = ("1005", 4421979.9187, 718518.3650, 4524921.2364)


def test_write_move3_files(tmp_path: Path) -> None:
    gco, obs, prj = write_move3(CSV, tmp_path, "p", ORIGIN, fix_origin=True)
    n = len(read_baselines(CSV))
    assert obs.read_bytes().count(b"\r\nDX  ") == n
    assert b"M0  10.0" in obs.read_bytes()
    assert gco.read_text().count("*") == 3  # fixed origin only
    assert b"GPSCoordType        XYZ" in prj.read_bytes()


def test_starnet_scales_covariance(tmp_path: Path) -> None:
    path = write_starnet(CSV, tmp_path, "p", m0=2.0)
    first = read_baselines(CSV)[0]
    g2 = next(line for line in path.read_text().splitlines() if line.startswith("G2"))
    assert float(g2.split()[1]) == pytest.approx(first.cov[0, 0] * 4)


def test_rename_and_validation(tmp_path: Path) -> None:
    write_move3(CSV, tmp_path, "p", ("ORG", *ORIGIN[1:]), rename={"1005": "ORG"})
    with pytest.raises(ValueError, match="invalid MOVE3 station name"):
        write_starnet(CSV, tmp_path, rename={"1005": "a" * 17})
    with pytest.raises(ValueError, match="not connected"):
        write_move3(CSV, tmp_path, "p", ("nowhere", 0.0, 0.0, 0.0))
