"""Export of static baselines to a StarNet GPS vector file (``NAME.gps``).

StarNet (MicroSurvey) reads it as its GPS vector input ("GPS Vector Data"); MOVE3 imports it
too (Import/export > Import GNSS/GPS file, Manufacturer Other, StarNet). Pure stdlib + numpy.

    from gnsskit import write_starnet
    write_starnet("baselines.csv", "out/", "MY", rename={"mil": "MIL3"})

Command line: ``gnsskit-starnet baselines.csv --outdir out``.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..static.baseline import BaselineResult
from ._common import CRLF, prepare_baselines


def write_starnet(
    baselines: Sequence[BaselineResult] | Path | str,
    outdir: Path | str,
    project: str = "project",
    *,
    m0: float = 10.0,
    rename: Mapping[str, str] | None = None,
) -> Path:
    """Write a StarNet NAME.gps file, also importable in MOVE3 (Import/export > GNSS/GPS).

    G0 label, G1 from-to dXYZ, G2 variances, G3 covariances. The format has no M0 field, so
    covariances are scaled by `m0`**2. No station coordinates: enter them in MOVE3 afterwards.

    Returns:
        The written file.
    """
    bls = prepare_baselines(baselines, rename)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    lines = [".GPS WEIGHT COVARIANCE"]
    for b in bls:
        c = b.cov * m0**2
        lines += [
            "G0  '" + f"{project} {b.session} {b.base}-{b.rover}".replace("  ", " "),
            f"G1  {b.base}-{b.rover}  " + "  ".join(f"{v:.4f}" for v in b.dxyz),
            f"G2  {c[0, 0]:.6E}  {c[1, 1]:.6E}  {c[2, 2]:.6E}",
            f"G3  {c[0, 1]:.6E}  {c[0, 2]:.6E}  {c[1, 2]:.6E}",
        ]
    path = out / f"{project}.gps"
    path.write_text(CRLF.join(lines) + CRLF, newline="")
    return path


def main(argv: Sequence[str] | None = None) -> None:
    """Command line: `gnsskit-starnet baselines.csv ...`."""
    ap = argparse.ArgumentParser(description="Export RTKLIB baselines to a StarNet .gps file.")
    ap.add_argument("csv", type=Path, help="baselines CSV written by write_baselines")
    ap.add_argument("--outdir", type=Path, default=Path("."), help="output folder")
    ap.add_argument("--project", default="project", metavar="NAME", help="name of NAME.gps")
    ap.add_argument(
        "--m0", type=float, default=10.0,
        help="multiplication factor of the baseline standard deviations (default: %(default)s)",
    )  # fmt: skip
    ap.add_argument("--rename", nargs="*", default=[], metavar="OLD=NEW", help="e.g. mil=MIL3")
    a = ap.parse_args(argv)
    if any("=" not in r for r in a.rename):
        ap.error("--rename expects OLD=NEW pairs, e.g. --rename mil=MIL3")
    rename = dict(r.split("=", 1) for r in a.rename)
    print(f"wrote {write_starnet(a.csv, a.outdir, a.project, m0=a.m0, rename=rename)}")
