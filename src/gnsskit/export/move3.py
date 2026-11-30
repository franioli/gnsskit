"""Export static baselines to MOVE3 (native project or StarNet .gps file).

Pure numpy/stdlib: no extra dependencies. The input is the list of `BaselineResult` from
`process_baseline` / `read_baselines`, or the path of the CSV written by `write_baselines`.
Format reference: MOVE3 File Specification, section 1.1.

    from gnsskit.export import write_move3
    write_move3("baselines.csv", "move3/", "myproject", origin=("MIL3", 4421979.9, 718518.4, 4524921.2),
                rename={"mil": "MIL3"})

Command line: `gnsskit-move3 native|starnet baselines.csv ...` (see `-h`).
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np

from ..static.baseline import BaselineResult, read_baselines

CRLF = "\r\n"  # MOVE3 is a Windows program: use CRLF line endings
MAX_NAME_LEN = 16  # station names (spec 1.1)


def _prepare(
    baselines: Sequence[BaselineResult] | Path | str, rename: Mapping[str, str] | None
) -> list[BaselineResult]:
    """Load baselines from a CSV if needed, rename stations and validate the names."""
    bls = read_baselines(baselines) if isinstance(baselines, (str, Path)) else list(baselines)
    if not bls:
        raise ValueError("no baselines to export")
    rename = rename or {}
    bls = [
        replace(b, base=rename.get(b.base, b.base), rover=rename.get(b.rover, b.rover)) for b in bls
    ]
    for name in {n for b in bls for n in (b.base, b.rover)}:
        if len(name) > MAX_NAME_LEN or "  " in name or " " in name.strip():
            raise ValueError(
                f"invalid MOVE3 station name {name!r}: max {MAX_NAME_LEN} characters, no spaces"
            )
    return bls


def approx_coords(
    bls: Sequence[BaselineResult], origin: Mapping[str, np.ndarray]
) -> dict[str, np.ndarray]:
    """Propagate approximate coordinates from the origin station along the baselines.

    Raises:
        ValueError: If a station is not connected to the origin.
    """
    xyz = dict(origin)
    todo = True
    while todo:
        todo = False
        for b in bls:
            if b.base in xyz and b.rover not in xyz:
                xyz[b.rover] = xyz[b.base] + b.dxyz
                todo = True
            elif b.rover in xyz and b.base not in xyz:
                xyz[b.base] = xyz[b.rover] - b.dxyz
                todo = True
    stations = {n for b in bls for n in (b.base, b.rover)}
    if unreachable := sorted(stations - xyz.keys()):
        raise ValueError(f"stations not connected to the origin {list(origin)}: {unreachable}")
    return xyz


def _write_native(
    bls: Sequence[BaselineResult],
    origin: Mapping[str, np.ndarray],
    fix_origin: bool,
    project: str,
    m0: float,
    outdir: Path,
) -> list[Path]:
    """MOVE3 GCO + OBS; precision as sd/correlations plus M0 factor (spec 1.1.4)."""

    def head(kind: str) -> str:
        return f"MOVE3 V4.5.1 {kind} file\n$\n{project}\n$\n"

    xyz = approx_coords(bls, origin)
    gco = head("GCO") + "COORDINATES XYZ\n$\n"
    for name, p in xyz.items():
        star = "*" if fix_origin and name in origin else " "  # '*' = known (fixed) coordinate
        gco += f"{name:<16}" + "".join(f"{v:16.4f}{star}" for v in p) + "\n"
    gco += "$\n"
    obs = head("OBS") + "ANGLEUNIT GON\n$\n\n"
    for b in bls:
        s = np.sqrt(np.diag(b.cov))
        c = b.cov / np.outer(s, s)
        obs += (
            f"DX  {b.base:<14}{b.rover:<14}"
            + "".join(f"{v:14.4f}" for v in b.dxyz)
            + "  ".join(  # fields need at least two spaces between them (spec 1.1)
                [
                    "",
                    f"{s[0]:.4f}",
                    f"{c[0, 1]:.3f}",
                    f"{s[1]:.4f}",
                    f"{c[0, 2]:.3f}",
                    f"{c[1, 2]:.3f}",
                    f"{s[2]:.4f}",
                    "M0",
                    f"{m0}",
                ]
            )
            + "\n"
        )
    obs += "$\n"  # files must end with a block separator
    paths = []
    for ext, text in (("gco", gco), ("obs", obs)):
        paths.append(outdir / f"{project}.{ext}")
        paths[-1].write_text(text.replace("\n", CRLF), newline="")
    return paths


# MOVE3 project file; _write_prj sets the name (3rd record) and the PRJ_KEYS below
PRJ_TEMPLATE = """MOVE3 V4.5.1    PRJ file
$
test_reteA_gr2
$ INCLUDED FILE TYPES
TerCoord            YES
GPSCoord            YES
TerObserv           YES
GPSObserv           YES
GeoidModel          NO
FeatureCode         NONE
ProjectType         DEFAULT
$ GEOMETRY PARAMETERS
Dimension           3
Projection          NONE
ProjName            
LonOriginCM         
LatOrigin           
StandPar1           
StandPar2           
SkewAzimuth         
ProjScaleFac        
FalseEasting        
FalseNorthing       
Ellipsoid           BESSEL_1841
SemiMajAx               6377397.1550
InvFlatt               299.152812800
TransProj           NONE
GPSCoordType        XYZ
$ ADJUSTMENT PARAMETERS
AdjDesign           ADJUST
Phase               1
InnerConstraint     FALSE
AngleUnit           GON
LinearUnit          m  1.0000000000000  meter
IterMax             3
Epsilon             0.0001
Delta               1.0e-006
CovMatrix           NONE
APostVarFac         DONOT
VarComponent        NONE
VarIterMax          5
VarEpsilon          0.0100
FilterFreeStations  FALSE
EstAddTrf           FREENET
$ PRECISION AND TESTING PARAMETERS
Sigma0              1.0e+000
Alfa0               0.0010
Beta                    0.80
ConfidenceLevel1D   0.683
ConfidenceLevel2D   0.394
C0                    0.000
C1                    1.000
DataSnooping             NO
DataSnoopingFTestHigh        2.000
DataSnoopingFTestLow         0.500
DataSnoopingMaxRemovals         25
DataSnoopingMinRedundancy    51.00
$ DEFAULT STANDARD DEVIATIONS
SigmaAbsR                 0.00100
SigmaRelR                 0.00000
SigmaAbsS                  0.0100
SigmaRelS                     0.0
SigmaAbsZ                 0.00100
SigmaRelZ                 0.00000
SigmaAbsA                 0.00100
SigmaRelA                 0.00000
SigmaDHA                     0.00
SigmaDHB                     1.00
SigmaDHC                     0.00
SigmaShiftVectorEN         0.0100
SigmaShiftVectorH          0.0100
SigmaLocalCoordEN          0.0100
SigmaLocalCoordH           0.0100
SigmaAbsDX                 0.0100
SigmaRelDX                    1.0
SigmaAbsX                  0.0100
SigmaLatLon                0.0100
SigmaHgt                  0.01000
SigmaXYZ                   0.0100
SigmaCentr                 0.0000
SigmaInstr                0.00000
SigmaTape                  0.0100
SigmaOrthogonal            0.0100
SigmaDistLine              0.0150
SigmaAngle                0.10000
SigmaIdealXY               0.0000
SigmaIdealH                0.0000
SigmaGeoidAbs              0.0000
SigmaGeoidRel              0.0000
$ ADDITIONAL PARAMETERS
ScaleFac0      FREE   1.0000000
ScaleFac1      FREE   1.0000000
ScaleFac2      FREE   1.0000000
ScaleFac3      FREE   1.0000000
ScaleFac4      FREE   1.0000000
ScaleFac5      FREE   1.0000000
ScaleFac6      FREE   1.0000000
ScaleFac7      FREE   1.0000000
ScaleFac8      FREE   1.0000000
ScaleFac9      FREE   1.0000000
VertRefr0      FIXED   0.13
VertRefr1      FIXED   0.13
VertRefr2      FIXED   0.13
VertRefr3      FIXED   0.13
VertRefr4      FIXED   0.13
VertRefr5      FIXED   0.13
VertRefr6      FIXED   0.13
VertRefr7      FIXED   0.13
VertRefr8      FIXED   0.13
VertRefr9      FIXED   0.13
AzimOffs0      FIXED        0.00000
AzimOffs1      FIXED        0.00000
AzimOffs2      FIXED        0.00000
AzimOffs3      FIXED        0.00000
AzimOffs4      FIXED        0.00000
AzimOffs5      FIXED        0.00000
AzimOffs6      FIXED        0.00000
AzimOffs7      FIXED        0.00000
AzimOffs8      FIXED        0.00000
AzimOffs9      FIXED        0.00000
GPSTrfTX            FREE             0.0000       0.0000
GPSTrfTY            FREE             0.0000       0.0000
GPSTrfTZ            FREE             0.0000       0.0000
GPSTrfRX            FREE            0.00000      0.00000
GPSTrfRY            FREE            0.00000      0.00000
GPSTrfRZ            FREE            0.00000      0.00000
GPSTrfSc            FREE       1.0000000000   0.0000000000
LocalTrfType        NONE
$ PRINT OUTPUT SWITCHES
PrProjConst         YES
PrInpCoords         YES
PrAddParms          YES
PrInpObsv           YES
PrAdjCoords         YES
PrExtReliab         NO
PrAbsStandEll       YES
PrRelStandEll       YES
PrTestCoords        YES
PrErrCoords         YES
PrAdjParms          YES
PrAdjObsv           YES
PrTestObsv          YES
PrErrObsv           YES
LogFile             XML
$
"""

# .prj keys needed for a GPS-only XYZ project (spec 1.1.1); everything else comes from the template
PRJ_KEYS = {
    "TerCoord": "NO",
    "GPSCoord": "YES",
    "TerObserv": "NO",
    "GPSObserv": "YES",
    "Projection": "NONE",
    "Ellipsoid": "WGS84",
    "SemiMajAx": "    6378137.0000",
    "InvFlatt": "   298.257223563",
    "GPSCoordType": "XYZ",
    "AngleUnit": "GON",
}


def _write_prj(project: str, outdir: Path) -> Path:
    """Write PROJECT.prj from PRJ_TEMPLATE, setting the project name and PRJ_KEYS."""
    lines = PRJ_TEMPLATE.splitlines()
    lines[2] = project  # third record of the header is the project name
    for i, line in enumerate(lines):
        key = line.split(maxsplit=1)[0] if line.strip() else ""
        if key in PRJ_KEYS:
            lines[i] = f"{key:<20}{PRJ_KEYS[key]}"
    path = outdir / f"{project}.prj"
    path.write_text(CRLF.join(lines) + CRLF, newline="")
    return path


def write_move3(
    baselines: Sequence[BaselineResult] | Path | str,
    outdir: Path | str,
    project: str,
    origin: tuple[str, float, float, float],
    *,
    fix_origin: bool = False,
    m0: float = 10.0,
    rename: Mapping[str, str] | None = None,
) -> list[Path]:
    """Write a complete native MOVE3 project: PROJECT.gco, PROJECT.obs, PROJECT.prj.

    Args:
        baselines: Baselines, or the CSV written by `write_baselines`.
        outdir: Output folder, created if missing. Use a fresh one: MOVE3 overwrites the
            files when an empty project is saved.
        project: Project name (max 30 characters), used for the file names and headers.
        origin: (station, X, Y, Z) with known ECEF coordinates [m], e.g. the base from the
            RINEX header. The other stations get approximate coordinates along the baselines.
        fix_origin: Mark the origin as known ('*') in the .gco.
        m0: Multiplication factor of the baseline standard deviations (RTKLIB sigmas are
            optimistic; written as 'M0 f' on each baseline).
        rename: Station renaming {old: new}, applied before `origin` is looked up.

    Returns:
        The written files [.gco, .obs, .prj].
    """
    bls = _prepare(baselines, rename)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    org = {origin[0]: np.array(origin[1:], dtype=float)}
    return [*_write_native(bls, org, fix_origin, project, m0, out), _write_prj(project, out)]


def write_starnet(
    baselines: Sequence[BaselineResult] | Path | str,
    outdir: Path | str,
    project: str = "project",
    *,
    m0: float = 10.0,
    rename: Mapping[str, str] | None = None,
) -> Path:
    """Write a StarNet NAME.gps file, imported into MOVE3 with Import/export > GNSS/GPS.

    G0 label, G1 from-to dXYZ, G2 variances, G3 covariances. The format has no M0 field, so
    covariances are scaled by `m0`**2. No station coordinates: enter them in MOVE3 afterwards.

    Returns:
        The written file.
    """
    bls = _prepare(baselines, rename)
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
    """Command line: `gnsskit-move3 native|starnet baselines.csv ...`."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("csv", type=Path, help="baselines CSV written by write_baselines")
    common.add_argument("--outdir", type=Path, default=Path("."), help="output folder")
    common.add_argument(
        "--m0", type=float, default=10.0,
        help="multiplication factor of the baseline standard deviations (default: %(default)s)",
    )  # fmt: skip
    common.add_argument(
        "--rename", nargs="*", default=[], metavar="OLD=NEW", help="rename stations, e.g. mil=MIL3"
    )
    ap = argparse.ArgumentParser(
        description="Export RTKLIB baselines (ECEF + covariance) to MOVE3."
    )
    sub = ap.add_subparsers(dest="format", required=True, metavar="{native,starnet}")
    nat = sub.add_parser("native", parents=[common], help="PROJECT.gco + .obs + .prj")
    nat.add_argument("--project", required=True, metavar="NAME", help="project name")
    nat.add_argument(
        "--origin", required=True, nargs=4, metavar=("NAME", "X", "Y", "Z"),
        help="station with known ECEF coordinates [m]",
    )  # fmt: skip
    nat.add_argument("--fix_origin", action="store_true", help="write the origin as fixed")
    sn = sub.add_parser("starnet", parents=[common], help="StarNet NAME.gps file")
    sn.add_argument("--project", default="project", metavar="NAME", help="name of NAME.gps")
    a = ap.parse_args(argv)

    if any("=" not in r for r in a.rename):
        ap.error("--rename expects OLD=NEW pairs, e.g. --rename mil=MIL3")
    rename = dict(r.split("=", 1) for r in a.rename)
    if a.format == "native":
        o = a.origin
        paths = write_move3(a.csv, a.outdir, a.project, (o[0], *map(float, o[1:])),
                            fix_origin=a.fix_origin, m0=a.m0, rename=rename)  # fmt: skip
    else:
        paths = [write_starnet(a.csv, a.outdir, a.project, m0=a.m0, rename=rename)]
    print("wrote " + ", ".join(map(str, paths)))
