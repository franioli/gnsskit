"""Camera positions as a Metashape reference file (Reference pane > Import Reference)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ["label", "lon", "lat", "alt", "acc_E", "acc_N", "acc_h", "Q"]


def write_metashape_reference(
    labels: Sequence[str], pos: pd.DataFrame, path: Path | str, min_acc: float = 0.03
) -> Path:
    """Write one position per image as a comma-separated text file.

    The header line starts with `#`, so Metashape skips it (map the columns in the import
    dialog). Coordinates are geographic degrees and ellipsoidal metres, as in `pos`.

    Args:
        labels: Image names as Metashape knows them (usually the file name with extension).
        pos: llh table with one row per label: lat, lon, h, sdn, sde, sdu and Q (e.g.
            `kinematic.interpolate` output).
        path: Output file.
        min_acc: Floor of the accuracies [m]; the formal RTKLIB values are optimistic.

    Returns:
        The path.

    Raises:
        ValueError: If labels and rows differ in number.
    """
    if len(labels) != len(pos):
        raise ValueError(f"{len(labels)} labels but {len(pos)} positions")
    ref = pd.DataFrame(
        {
            "label": list(labels),
            "lon": pos["lon"].to_numpy(),
            "lat": pos["lat"].to_numpy(),
            "alt": pos["h"].to_numpy(),
            "acc_E": np.maximum(pos["sde"].to_numpy(), min_acc),
            "acc_N": np.maximum(pos["sdn"].to_numpy(), min_acc),
            "acc_h": np.maximum(pos["sdu"].to_numpy(), min_acc),
            "Q": pos["Q"].to_numpy().astype(int),
        }
    )
    lines = ["# " + ",".join(COLUMNS)]
    lines += [
        f"{r.label},{r.lon:.9f},{r.lat:.9f},{r.alt:.4f},{r.acc_E:.3f},{r.acc_N:.3f},{r.acc_h:.3f},{r.Q}"
        for r in ref.itertuples(index=False)
    ]
    path = Path(path)
    path.write_text("\n".join(lines) + "\n")
    return path
