import stat
from pathlib import Path

import pytest

pytest_plugins = ["dji.dji_fixtures", "stopgo.stopgo_fixtures"]

DATA = Path(__file__).parent / "data"

LLH_COLS = (
    "latitude(deg) longitude(deg)  height(m)   Q  ns   sdn(m)   sde(m)   sdu(m)  sdne(m)"
    "  sdeu(m)  sdun(m) age(s)  ratio"
)


def llh_header(tsys: str = "GPST") -> str:
    return f"% program   : RTKLIB test\n% ref pos   : 46.0 9.0 2000.0\n%\n%  {tsys}  {LLH_COLS}\n"


def llh_line(t: str, lat: float, lon: float, h: float, q: int, ratio: float = 10.0) -> str:
    return (
        f"2026/09/06 {t}   {lat:.9f}  {lon:.9f}  {h:.4f}   {q}  15   0.0040   0.0030"
        f"   0.0090  -0.0010  -0.0010   0.0010   0.00  {ratio:.1f}\n"
    )


@pytest.fixture
def fake_rnx2rtkp(tmp_path: Path) -> str:
    """An 'rnx2rtkp' that writes a one-epoch llh .pos to the -o path and the -k conf next to it."""
    pos = tmp_path / "fake.pos"
    pos.write_text(llh_header() + llh_line("12:00:00.000", 46.0, 9.0, 2000.0, 1))
    exe = tmp_path / "fake_rnx2rtkp"
    exe.write_text(
        "#!/bin/sh\n"
        'while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out="$2"; [ "$1" = "-k" ] && conf="$2"; shift; done\n'
        f'cp "{pos}" "$out"\ncp "$conf" "$out.conf"\n'
    )
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(exe)


@pytest.fixture
def rnx(tmp_path: Path) -> Path:
    """3 epochs at 1 s, a 4 s gap, an event record and a blank satellite record."""
    f = tmp_path / "o.26O"
    f.write_text(
        "TEST                                                        MARKER NAME\n"
        "                                                            END OF HEADER\n"
        "> 2026 11 04 09 00  0.0000000  0  2\nG01  1.0\nR02  2.0\n"
        "> 2026 11 04 09 00  1.0000000  0  2\nG01  1.0\nE03  3.0\n"
        "> 2026 11 04 09 00  1.5000000  3  1\nCOMMENT\n"
        "> 2026 11 04 09 00  2.0000000  0  2\nG01  1.0\nG02\n"
        "> 2026 11 04 09 00  6.0000000  0  1\nG01  1.0\n"
    )
    return f


MIL = (4421979.9187, 718518.3650, 4524921.2364)  # ECEF of a reference station [m]


def write_obs(
    path: Path,
    start_min: int,
    minutes: int,
    offset: tuple[float, float, float] | None = (0.0, 0.0, 0.0),
    marker: str = "AUTO_0001",
    receiver: str = "LEICA GS14",
    events: tuple[tuple[int, str], ...] = (),
) -> Path:
    """Minimal RINEX 3 file: one epoch per minute from 09:00 + start_min, one satellite.

    `offset` [m] is added to MIL for APPROX POSITION XYZ (None: no position); `events` are
    site occupations (minute, marker name) written before that minute's epoch.
    """
    head = [f"{marker:<60}MARKER NAME", f"{'1':<20}{receiver:<20}{'1.0':<20}REC # / TYPE / VERS"]
    if offset is not None:
        x, y, z = (m + o for m, o in zip(MIL, offset))
        head.append(f"{x:14.4f}{y:14.4f}{z:14.4f}{'':<18}APPROX POSITION XYZ")
    head.append(f"{'':<60}END OF HEADER")
    body = []
    named = dict(events)
    for k in range(start_min, start_min + minutes):
        if k in named:
            body += [f">{'':<30}3  1", f"{named[k]:<60}MARKER NAME"]
        h, m = divmod(k, 60)
        body += [f"> 2026 11 04 {9 + h:02d} {m:02d}  0.0000000  0  1", "G01  1.0"]
    path.write_text("\n".join(head + body) + "\n")
    return path
