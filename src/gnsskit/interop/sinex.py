"""Export of a network adjustment to SINEX 2.02 (station coordinates + covariance).

SINEX is the IERS/IGS exchange format for station coordinates with their full covariance
matrix. Format reference: SINEX 2.02 (IERS, 2006-12-01), blocks FILE/REFERENCE, SITE/ID,
SOLUTION/EPOCHS, SOLUTION/STATISTICS, SOLUTION/ESTIMATE, SOLUTION/APRIORI and
SOLUTION/MATRIX_ESTIMATE (L COVA). Pure numpy/stdlib: no extra dependencies.

    from gnsskit import write_sinex
    write_sinex(adj, "network.snx", agency="POL", rename={"mil": "MIL3"})
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from ..refsys import GPST_UTC_OFFSET_S, ecef_to_llh

if TYPE_CHECKING:  # the adjustment needs scipy: import it only for the annotations
    from ..static.network import Adjustment

MAX_CODE_LEN = 4  # site code is A4 in SINEX
VERSION = "2.02"
UNDEF = "-"


def _time(t: pd.Timestamp | datetime) -> str:
    """YY:DDD:SSSSS (year, day of year, seconds of day), 12 characters."""
    t = pd.Timestamp(t)
    sod = t.hour * 3600 + t.minute * 60 + int(t.second)
    return f"{t.year % 100:02d}:{t.dayofyear:03d}:{sod:05d}"


def _fortran_e(v: float, width: int, decimals: int) -> str:
    """Fortran `E<width>.<decimals>`: 0.ddd...E+XX, leading zero dropped if it does not fit."""
    mant, exp = f"{abs(v):.{decimals - 1}E}".split("E")
    digits = mant.replace(".", "")
    e = 0 if float(mant) == 0 else int(exp) + 1
    s = f"{'-' if v < 0 else ''}0.{digits}E{e:+03d}"
    if len(s) > width:
        s = s.replace("0.", ".", 1)
    return s.rjust(width)


def _dms(deg: float, signed: bool) -> str:
    """Degrees (I3), minutes (I2), seconds (F4.1); only the degrees carry the sign."""
    tenths = round(abs(deg) * 36000)  # work in 0.1" to avoid 60.0" after rounding
    d, rest = divmod(tenths, 36000)
    m, s10 = divmod(rest, 600)
    d = -d if signed and deg < 0 else d
    return f"{d:3d} {m:2d} {s10 / 10:4.1f}"


def _epochs(adj: Adjustment) -> tuple[str, str, str]:
    """Start, end and mean solution epochs from the baselines (GPST -> UTC)."""
    t = pd.Series([pd.Timestamp(b.epoch) for b in adj.baselines])
    t = t - pd.Timedelta(seconds=GPST_UTC_OFFSET_S)
    return _time(t.min()), _time(t.max()), _time(t.min() + (t.max() - t.min()) / 2)


def _codes(adj: Adjustment, rename: Mapping[str, str] | None) -> dict[str, str]:
    """Point name -> 4-character SINEX site code, for unknown then fixed points."""
    rename = rename or {}
    codes = {p: rename.get(p, p) for p in [*adj.unknowns, *adj.fixed]}
    bad = [c for c in codes.values() if len(c) > MAX_CODE_LEN or not c or " " in c]
    if bad:
        raise ValueError(
            f"invalid SINEX site code(s) {bad}: max {MAX_CODE_LEN} characters, no spaces "
            "(use `rename`)"
        )
    if len(set(codes.values())) < len(codes):
        raise ValueError("duplicate SINEX site codes after renaming")
    return codes


def write_sinex(
    adj: Adjustment,
    path: Path | str,
    *,
    agency: str = "XXX",
    description: str = "gnsskit static network adjustment",
    contact: str | None = None,
    rename: Mapping[str, str] | None = None,
    created: datetime | None = None,
) -> Path:
    """Write the adjusted coordinates and their covariance matrix as a SINEX 2.02 file.

    The parameters are STAX/STAY/STAZ of the adjusted points (constraint code 2) followed
    by the held points (code 0, standard deviation 0, listed in SOLUTION/APRIORI). The
    covariance of `adj` is the cofactor matrix already scaled by the a-posteriori variance
    factor, so VARIANCE FACTOR is written as 1 and the factor itself goes in a comment.

    Args:
        adj: Result of `adjust_network`.
        path: Output file.
        agency: 3-character agency code of the file creator and the data provider.
        description: Text of the DESCRIPTION record (60 characters).
        contact: Optional e-mail written in a CONTACT record.
        rename: Point renaming {old: new}: SINEX site codes have at most 4 characters.
        created: Creation time in UTC. Default: now.

    Returns:
        The written file.

    Raises:
        ValueError: If a site code is longer than 4 characters or duplicated.
    """
    if len(agency) != 3:
        raise ValueError(f"agency must have 3 characters, not {agency!r}")
    codes = _codes(adj, rename)
    names = [*adj.unknowns, *adj.fixed]
    xyz = np.vstack([adj.xyz, *adj.fixed.values()]) if adj.fixed else adj.xyz
    n_unk, n_par = len(adj.unknowns), 3 * len(names)
    cov = np.zeros((n_par, n_par))
    cov[: 3 * n_unk, : 3 * n_unk] = adj.Cxx
    sd = np.sqrt(np.diag(cov))
    start, end, mean = _epochs(adj)
    now = _time(created or datetime.now(timezone.utc))
    p = 3 * n_unk  # parameters adjusted; the rest is fixed

    def code(name: str) -> str:
        return f"{codes[name]:<4}"

    lines = [
        f"%=SNX {VERSION} {agency} {now} {agency} {start} {end} P {n_par:05d} 0 S",
        f"* a-posteriori variance factor already applied to the covariance: {adj.sigma_v_hat:.4f}",
        "+FILE/REFERENCE",
        f" {'DESCRIPTION':<18} {description:<60.60}".rstrip(),
        f" {'OUTPUT':<18} {'station coordinates and covariance (ECEF)':<60}".rstrip(),
        *([f" {'CONTACT':<18} {contact:<60.60}".rstrip()] if contact else []),
        f" {'SOFTWARE':<18} {'gnsskit ' + version('gnsskit'):<60}".rstrip(),
        f" {'INPUT':<18} {f'{len(adj.baselines)} GNSS baselines':<60}".rstrip(),
        "-FILE/REFERENCE",
        "+SITE/ID",
        "*CODE PT __DOMES__ T _STATION DESCRIPTION__ APPROX_LON_ APPROX_LAT_ _APP_H_",
    ]
    lat, lon, h = ecef_to_llh(*xyz.T)
    for i, name in enumerate(names):
        lines.append(
            f" {code(name)} A  {UNDEF * 9} P {name:<22.22} {_dms(lon[i] % 360, False)}"
            f" {_dms(lat[i], True)} {h[i]:7.1f}"
        )
    lines += [
        "-SITE/ID",
        "+SOLUTION/EPOCHS",
        "*CODE PT SOLN T _DATA_START_ __DATA_END__ _MEAN_EPOCH_",
        *(f" {code(n)} A    1 P {start} {end} {mean}" for n in names),
        "-SOLUTION/EPOCHS",
        "+SOLUTION/STATISTICS",
        f" {'NUMBER OF OBSERVATIONS':<30} {float(adj.n):22.15f}",
        f" {'NUMBER OF UNKNOWNS':<30} {float(adj.m):22.15f}",
        f" {'NUMBER OF DEGREES OF FREEDOM':<30} {float(adj.dof):22.15f}",
        f" {'SQUARE SUM OF RESIDUALS (VTPV)':<30} {adj.sigma_v_hat * adj.dof:22.15f}",
        f" {'VARIANCE FACTOR':<30} {1.0:22.15f}",
        "-SOLUTION/STATISTICS",
    ]

    est, apr = [], []
    for k in range(n_par):
        i = k // 3
        t = f"STA{'XYZ'[k % 3]}"
        fixed = k >= p
        row = (
            f" {k + 1:5d} {t:<6} {code(names[i])} A    1 {mean} m    {'0' if fixed else '2'}"
            f" {_fortran_e(xyz[i, k % 3], 21, 15)} {_fortran_e(sd[k], 11, 6)}"
        )
        est.append(row)
        if fixed:
            apr.append(row)  # same layout; the apriori value of a held point is its estimate
    lines += ["+SOLUTION/ESTIMATE", *est, "-SOLUTION/ESTIMATE"]
    if apr:
        lines += ["+SOLUTION/APRIORI", *apr, "-SOLUTION/APRIORI"]

    lines.append("+SOLUTION/MATRIX_ESTIMATE L COVA")
    for r in range(n_par):  # lower triangle, three elements per line
        for c0 in range(0, r + 1, 3):
            vals = cov[r, c0 : min(c0 + 3, r + 1)]
            lines.append(
                f" {r + 1:5d} {c0 + 1:5d}" + "".join(f" {_fortran_e(v, 21, 14)}" for v in vals)
            )
    lines += ["-SOLUTION/MATRIX_ESTIMATE L COVA", "%ENDSNX"]

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", newline="")
    return out
