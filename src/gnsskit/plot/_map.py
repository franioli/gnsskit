"""Shared pieces of the map plots: style, map tiles, axes and label placement (private)."""

from __future__ import annotations

import math
import urllib.request
import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from ..refsys import ENUFrame

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from matplotlib.transforms import Bbox

# validated categorical palette, fixed order (one color per category, never cycled)
CATEGORICAL = [
    "#2a78d6",
    "#eb6834",
    "#1baf7a",
    "#eda100",
    "#e87ba4",
    "#008300",
    "#6250d6",
    "#e34948",
]
SHAPES = ["o", "s", "D", "v", "p", "h", "X", "P"]
SHAPE_SCALE = {"o": 1.0, "s": 0.9, "D": 0.85, "v": 1.25, "p": 1.05, "h": 1.0, "X": 1.0, "P": 1.0}
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3dd"

OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_USER_AGENT = "gnsskit (+https://github.com/franioli/gnsskit)"
OSM_CACHE = Path.home() / ".cache" / "gnsskit" / "tiles"
MAX_TILES = 40  # be polite with the tile servers


def categorical_colors(values: Sequence[str], fixed: dict | None = None) -> dict:
    """Color of each value: the categorical palette in order, or one hue if more than 8."""
    if len(values) <= len(CATEGORICAL):
        colors = {v: CATEGORICAL[i] for i, v in enumerate(values)}
    else:  # too many categories: one hue, light to dark in sorted order
        from matplotlib import colormaps

        ramp = colormaps["Blues"]
        colors = {v: ramp(0.35 + 0.65 * i / (len(values) - 1)) for i, v in enumerate(values)}
    colors.update({str(k): v for k, v in (fixed or {}).items()})
    return colors


def _tile_xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Web Mercator tile coordinates (fractional) of a point (lat, lon [deg]) at zoom z."""
    n = 2**z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def _tile_latlon(x: float, y: float, z: int) -> tuple[float, float]:
    """Latitude and longitude [deg] of the tile coordinates (x, y) at zoom z."""
    n = 2**z
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), x / n * 360 - 180


def _fetch_tile(url: str, user_agent: str, cache: Path, z: int, x: int, y: int) -> np.ndarray:
    """One map tile as an RGB array, from the cache or downloaded."""
    from PIL import Image  # installed with matplotlib

    f = cache / str(z) / str(x) / f"{y}.png"
    if not f.exists():
        req = urllib.request.Request(url.format(z=z, x=x, y=y), headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    return np.asarray(Image.open(f).convert("RGB"))


def _tile_image(
    frame: ENUFrame, lo: np.ndarray, hi: np.ndarray, url: str, user_agent: str, cache: Path
) -> tuple[np.ndarray, list[float]]:
    """Map image covering the east-north box lo-hi [m] and its extent in east-north.

    Over a few kilometres the Web Mercator grid of the tiles is, within centimetres, a
    uniformly scaled east-north grid, so the image is placed by its corners only.
    """
    lat0, _, h0 = frame.llh
    lat, lon, _ = frame.enu_to_llh(np.array([[lo[0], lo[1], 0.0], [hi[0], hi[1], 0.0]]))
    tile_m = (hi[0] - lo[0]) / 4  # about 4 tiles across the map
    z = int(np.clip(round(math.log2(40075016.686 * math.cos(math.radians(lat0)) / tile_m)), 1, 18))
    x0, y0 = (int(v) for v in _tile_xy(lat[1], lon[0], z))  # north-west corner
    x1, y1 = (int(v) for v in _tile_xy(lat[0], lon[1], z))  # south-east corner
    if (x1 - x0 + 1) * (y1 - y0 + 1) > MAX_TILES:
        raise ValueError("too many tiles")
    img = np.vstack(
        [
            np.hstack([_fetch_tile(url, user_agent, cache, z, x, y) for x in range(x0, x1 + 1)])
            for y in range(y0, y1 + 1)
        ]
    )
    (n_lat, w_lon), (s_lat, e_lon) = _tile_latlon(x0, y0, z), _tile_latlon(x1 + 1, y1 + 1, z)
    nw = frame.llh_to_enu(n_lat, w_lon, h0)
    se = frame.llh_to_enu(s_lat, e_lon, h0)
    return img, [nw[0], se[0], se[1], nw[1]]


def map_figure(xy: np.ndarray, origin_name: str, pad: float = 0.35) -> tuple[Figure, Axes, float]:
    """Figure with one east-north map axes around the points xy [m], sized on them.

    Returns the figure, the axes (limits set, with `pad` x span of room for the labels) and
    the marker size [points], proportional to the map size.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    span = max(float(np.ptp(xy, axis=0).max()), 1.0)
    lo, hi = xy.min(axis=0) - pad * span, xy.max(axis=0) + pad * span
    width = 11.0
    fig = Figure(figsize=(width, max(5.0, width * (hi[1] - lo[1]) / (hi[0] - lo[0])) + 1.2))
    FigureCanvasAgg(fig)  # no pyplot: no GUI backend needed
    ax = fig.subplots()
    style_map_axes(ax, origin_name)
    ax.set_xlim(lo[0], hi[0])
    ax.set_ylim(lo[1], hi[1])
    ax_w, ax_h = ax.get_position().size * fig.get_size_inches() * 72
    ms = float(np.clip(min(ax_w, ax_h) / 45, 10, 20))
    return fig, ax, ms


def style_map_axes(ax: Axes, origin_name: str) -> None:
    """Equal scale, recessive grid and axes, east/north labels."""
    ax.set_aspect("equal")
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ax.spines.values():
        side.set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.set_xlabel(f"east of {origin_name} [m]", color=MUTED)
    ax.set_ylabel(f"north of {origin_name} [m]", color=MUTED)


def add_basemap(
    ax: Axes, frame: ENUFrame | None, url: str, user_agent: str, cache: Path | str
) -> None:
    """Map tiles under the current limits of an east-north axes; a warning if not available."""
    if frame is None:
        warnings.warn("basemap needs geographic positions: map without tiles", stacklevel=3)
        return
    lo = np.array([ax.get_xlim()[0], ax.get_ylim()[0]])
    hi = np.array([ax.get_xlim()[1], ax.get_ylim()[1]])
    try:
        img, extent = _tile_image(frame, lo, hi, url, user_agent, Path(cache))
    except (OSError, ValueError) as e:  # no internet, server error, too many tiles
        warnings.warn(f"basemap not available ({e}): map without tiles", stacklevel=3)
        return
    ax.imshow(0.55 * img / 255 + 0.45, extent=extent, interpolation="bilinear", zorder=0)
    ax.set_xlim(lo[0], hi[0])
    ax.set_ylim(lo[1], hi[1])
    ax.text(0.995, 0.005, "© OpenStreetMap contributors" if url == OSM_TILES else "map tiles",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=7, color=MUTED,
            bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.8})  # fmt: skip


def place_labels(
    ax: Axes, labels: list[tuple[str, np.ndarray, float]], ms: float, mid: np.ndarray | None = None
) -> None:
    """Draw the labels (text, xy, width of the marker row [points]) without overlaps.

    Call it last, with the layout fixed: the existing texts, the legend and the marker rows
    are obstacles; each label goes in a free direction, away from `mid` if possible.
    """
    from matplotlib.transforms import Bbox

    fig = ax.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    px = fig.dpi / 72
    obstacles = [a.get_tightbbox(renderer).padded(2) for a in ax.texts]
    if ax.get_legend() is not None:
        obstacles.append(ax.get_legend().get_window_extent(renderer).padded(2))
    for _, xy, row in labels:
        x, y = ax.transData.transform(xy)
        obstacles.append(
            Bbox.from_extents(x - row * px / 2, y - ms * px / 2, x + row * px / 2, y + ms * px / 2)
        )
    if mid is None:
        mid = np.mean([xy for _, xy, _ in labels], axis=0)
    for text, xy, row in labels:
        d = np.asarray(xy) - mid
        away = d / np.hypot(*d) if np.hypot(*d) > 0 else np.array([0.0, 1.0])
        obstacles.append(_place_label(ax, text, xy, away, row, ms, obstacles))


def _place_label(ax: Axes, text: str, xy: np.ndarray, away: np.ndarray, row_pt: float, ms: float,
                 obstacles: list[Bbox]) -> Bbox:  # fmt: skip
    """Label in the best of 8 directions around a row of markers; returns its box.

    Directions are tried from `away`; the first one inside the axes and without overlaps
    with the obstacles is taken, else the one with the least overlap (going out of the axes
    counts more).
    """
    from matplotlib.transforms import Bbox

    renderer = ax.figure.canvas.get_renderer()
    inside = ax.get_window_extent(renderer)
    base = np.arctan2(away[1], away[0])
    best = None
    for step in (0, 1, -1, 2, -2, 3, -3, 4):
        a = base + step * np.pi / 4
        c, s = np.cos(a), np.sin(a)
        ann = ax.annotate(
            text, xy, xytext=(c * (row_pt / 2 + 8), s * (0.6 * ms + 8)), textcoords="offset points",
            fontsize=8.5, family="monospace", color=INK, multialignment="left",
            ha="left" if c > 0.3 else "right" if c < -0.3 else "center",
            va="bottom" if s > 0.3 else "top" if s < -0.3 else "center",
            bbox={"boxstyle": "round,pad=0.4", "fc": "white", "ec": GRID}, zorder=6,
        )  # fmt: skip
        box = ann.get_tightbbox(renderer).padded(2)
        clipped = Bbox.intersection(box, inside)
        out_area = box.width * box.height - (clipped.width * clipped.height if clipped else 0)
        overlap = sum(b.width * b.height for o in obstacles if (b := Bbox.intersection(box, o)))
        score = overlap + 10 * out_area
        if best is None or score < best[0]:
            if best is not None:
                best[1].remove()
            best = (score, ann, box)
        else:
            ann.remove()
        if score == 0:
            break
    return best[2]
