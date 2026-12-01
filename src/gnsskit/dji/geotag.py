"""DJI images: match them to the per-photo events and write the positions into their EXIF/XMP tags.

Needs the external program exiftool for the XMP exposure times and for writing the tags.
"""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from ..refsys import gps_seconds

IMG_RE = re.compile(r"^DJI_(\d{14})_(\d{4})_([A-Z])\.(jpe?g|dng)$", re.IGNORECASE)
NAME_TOL_S = 1.5  # file names have 1 s resolution
EXPOSURE_TOL_S = 0.01  # events are written to 1 ms


def list_images(folder: Path | str, suffix: str = "V") -> pd.DataFrame:
    """Images `DJI_<time>_<NNNN>_<suffix>.*` in a folder, sorted by number.

    Columns: `n` photo number, `t_name` time from the file name (camera clock, 1 s), `name`, `path`.
    """
    rows = []
    for p in sorted(Path(folder).iterdir()):
        m = IMG_RE.match(p.name)
        if m and m.group(3).upper() == suffix.upper():
            rows.append(
                (
                    int(m.group(2)),
                    pd.to_datetime(m.group(1), format="%Y%m%d%H%M%S"),
                    p.name,
                    p,
                )
            )
    return (
        pd.DataFrame(rows, columns=["n", "t_name", "name", "path"])
        .sort_values("n")
        .reset_index(drop=True)
    )


def exposure_times(paths: list[Path]) -> np.ndarray | None:
    """Exposure time of each image (s since GPS epoch) from the DJI XMP tag, or None if unavailable.

    The tag is named UTCAtExposure but its value is in GPS time: it matches the MRK time to the microsecond.
    """
    exe = shutil.which("exiftool")
    if exe is None or not paths:
        return None
    proc = subprocess.run(
        [exe, "-j", "-XMP-drone-dji:UTCAtExposure", *map(str, paths)],
        check=False,
        capture_output=True,
        text=True,
    )
    rows = {
        Path(r["SourceFile"]).name: r.get("UTCAtExposure") for r in json.loads(proc.stdout or "[]")
    }
    values = [rows.get(p.name) for p in paths]
    if any(v is None for v in values):
        return None
    t = pd.to_datetime(pd.Series(values), format="%Y:%m:%d %H:%M:%S.%f")
    return gps_seconds(t).to_numpy()


def check_match(
    img: pd.DataFrame, ev: pd.DataFrame, exposure_s: np.ndarray | None = None
) -> list[str]:
    """Problems between images and events (empty list if they match).

    Structure: one image per number, numbers 1..N, N equal to the number of events. Timing: the XMP exposure time
    of each image must equal its event time; without XMP, the time between consecutive photos in the file names
    must equal the one between the events.
    """
    if img.empty:
        return ["no images found (check the folder and --suffix)"]
    problems = []
    dup = img["n"][img["n"].duplicated()].unique()
    if len(dup):
        problems.append(f"more than one image for numbers {dup.tolist()[:10]} (e.g. JPG and DNG)")
    if len(img) != len(ev):
        problems.append(
            f"{len(img)} images but {len(ev)} events (events skipped because outside the trajectory?)"
        )
    missing = sorted(set(range(1, int(img["n"].max()) + 1)) - set(img["n"]))
    if missing:
        problems.append(f"image numbers missing: {missing[:20]}")
    if problems:
        return problems

    ev_s = ev["gps_s"].to_numpy()
    if exposure_s is not None:
        bad = np.where(np.abs(exposure_s - ev_s) > EXPOSURE_TOL_S)[0]
        for i in bad[:10]:
            problems.append(
                f"photo {img['n'][i]}: exposure time in the image differs from the event by {exposure_s[i] - ev_s[i]:+.3f} s"
            )
    else:
        d_name = img["t_name"].diff().dt.total_seconds().to_numpy()[1:]
        bad = np.where(np.abs(d_name - np.diff(ev_s)) > NAME_TOL_S)[0]
        for i in bad[:10]:
            problems.append(
                f"time between photos {img['n'][i]} and {img['n'][i + 1]}: {d_name[i]:.0f} s in file names, "
                f"{np.diff(ev_s)[i]:.1f} s in events"
            )
    return problems


def exiftool_args(path: Path, r: pd.Series) -> list[str]:
    """exiftool arguments (numeric values) setting the EXIF GPS tags and the DJI XMP position and RTK std tags."""
    return [
        f"-GPSLatitude={abs(r['lat']):.9f}",
        f"-GPSLatitudeRef={'N' if r['lat'] >= 0 else 'S'}",
        f"-GPSLongitude={abs(r['lon']):.9f}",
        f"-GPSLongitudeRef={'E' if r['lon'] >= 0 else 'W'}",
        f"-GPSAltitude={abs(r['h']):.4f}",
        f"-GPSAltitudeRef={0 if r['h'] >= 0 else 1}",
        f"-XMP-drone-dji:GPSLatitude={r['lat']:.9f}",
        f"-XMP-drone-dji:GPSLongitude={r['lon']:.9f}",
        f"-XMP-drone-dji:AbsoluteAltitude={r['h']:.4f}",
        f"-XMP-drone-dji:RtkStdLat={r['sdn']:.5f}",
        f"-XMP-drone-dji:RtkStdLon={r['sde']:.5f}",
        f"-XMP-drone-dji:RtkStdHgt={r['sdu']:.5f}",
        str(path),
    ]


def write_exif(paths: list[Path], ev: pd.DataFrame, out_dir: Path | None = None) -> list[Path]:
    """Write the event positions into images with one exiftool run, and return the tagged files.

    Tags: EXIF GPS latitude, longitude, altitude (ellipsoidal height) and the DJI XMP position and RTK std tags,
    the same ones Emlid Studio writes. With `out_dir` the images are first copied there (same file names) and
    only the copies are tagged; with `out_dir=None` the input images are modified in place. No `*_original`
    backups are created.
    """
    exe = shutil.which("exiftool")
    if exe is None:
        raise FileNotFoundError(
            "exiftool not found on PATH; it is needed to write image tags (https://exiftool.org)"
        )
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        if out_dir.resolve() == paths[0].resolve().parent:
            raise ValueError(
                f"{out_dir} is the image folder: choose another folder, or overwrite the images explicitly"
            )
        targets = [Path(shutil.copy2(p, out_dir / p.name)) for p in paths]
    else:
        targets = list(paths)
    # exiftool options go in every command: -common_args would apply to the last command only
    opts = ["-n", "-P", "-m", "-overwrite_original"]
    lines: list[str] = []
    for path, (_, r) in zip(targets, ev.iterrows()):
        lines += ([] if not lines else ["-execute"]) + opts + exiftool_args(path, r)
    with tempfile.TemporaryDirectory() as tmp:
        argfile = Path(tmp) / "args.txt"
        argfile.write_text("\n".join(lines) + "\n")
        proc = subprocess.run(
            [exe, "-@", str(argfile)], check=False, capture_output=True, text=True
        )
    if proc.returncode != 0 or "error" in proc.stderr.lower():
        raise RuntimeError(f"exiftool failed: {(proc.stderr or proc.stdout).strip()[-500:]}")
    return targets
