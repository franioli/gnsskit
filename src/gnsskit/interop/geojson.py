"""Export of a network adjustment to GeoJSON (RFC 7946), readable by QGIS and web maps.

One FeatureCollection with a Point per station (adjusted and held) and a LineString per
baseline. Coordinates are WGS84 [lon, lat, ellipsoidal height]. Standard library + numpy.

    from gnsskit import write_geojson
    write_geojson(adj, "network.geojson")
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from ..refsys import WGS84, ecef_to_enu_matrix, ecef_to_llh

if TYPE_CHECKING:  # the adjustment needs scipy: import it only for the annotations
    from ..static.network import Adjustment


def _llh(xyz: np.ndarray) -> list[float]:
    lat, lon, h = ecef_to_llh(*xyz, ellipsoid=WGS84)
    return [round(float(lon), 9), round(float(lat), 9), round(float(h), 3)]


def write_geojson(adj: Adjustment, path: Path | str) -> Path:
    """Write the adjusted network as a GeoJSON FeatureCollection.

    Point properties: `name`, `fixed`, ECEF `X`, `Y`, `Z` [m] and the standard deviations
    `sd_E`, `sd_N`, `sd_U` [m] in the local east-north-up frame (0 for held points).
    LineString properties: `kind` = "baseline", `session`, `from`, `to`, `length_m`.

    Args:
        adj: Result of `adjust_network`.
        path: Output file.

    Returns:
        The written file.
    """
    xyz = {**dict(zip(adj.unknowns, adj.xyz, strict=True)), **adj.fixed}
    feats = []
    for i, (name, p) in enumerate(xyz.items()):
        lat, lon, _ = ecef_to_llh(*p, ellipsoid=WGS84)
        if i < len(adj.unknowns):  # propagate the 3x3 block to east-north-up
            R = ecef_to_enu_matrix(float(lat), float(lon))
            sd = np.sqrt(np.diag(R @ adj.Cxx[3 * i : 3 * i + 3, 3 * i : 3 * i + 3] @ R.T))
        else:
            sd = np.zeros(3)
        props = {"name": name, "fixed": name in adj.fixed}
        props |= dict(zip("XYZ", map(float, p), strict=True))
        props |= {f"sd_{k}": round(float(s), 5) for k, s in zip("ENU", sd, strict=True)}
        feats.append(_feature({"type": "Point", "coordinates": _llh(p)}, props))
    for b in adj.baselines:
        line = {"type": "LineString", "coordinates": [_llh(xyz[b.base]), _llh(xyz[b.rover])]}
        length = float(np.linalg.norm(xyz[b.rover] - xyz[b.base]))
        props = {"kind": "baseline", "session": b.session, "from": b.base, "to": b.rover}
        props["length_m"] = round(length, 3)
        feats.append(_feature(line, props))
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1))
    return out


def _feature(geometry: dict, properties: dict) -> dict:
    return {"type": "Feature", "geometry": geometry, "properties": properties}
