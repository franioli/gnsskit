"""Map of the occupations of a survey: where, when and with which receiver."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from ..refsys import ENUFrame, gpst_to_local
from ..rinex import flag_stale_headers, sessions_from_overlap
from ._map import (
    GRID,
    INK,
    MUTED,
    OSM_CACHE,
    OSM_TILES,
    OSM_USER_AGENT,
    SHAPE_SCALE,
    SHAPES,
    add_basemap,
    categorical_colors,
    map_figure,
    place_labels,
)

if TYPE_CHECKING:
    from matplotlib.figure import Figure


def _merge(en: np.ndarray, tol: float) -> np.ndarray:
    """Cluster number of each point: points closer than tol are one cluster (single linkage)."""
    label = np.arange(len(en))
    for i in range(len(en)):
        for j in range(i + 1, len(en)):
            if np.hypot(*(en[i] - en[j])) < tol:
                label[label == label[j]] = label[i]
    return label


def plot_occupations(
    occupations: pd.DataFrame,
    out: Path | str | None = None,
    *,
    origin: Sequence[float] | None = None,
    stations: Mapping[str, Sequence[float]] | None = None,
    group_by: str = "auto",
    merge_tol: float = 15.0,
    shape_by: str = "receiver",
    color_by: str = "session",
    shapes: Mapping[object, str] | None = None,
    colors: Mapping[object, str] | None = None,
    links: str | None = "overlap",
    min_overlap: float = 300.0,
    time: str = "gpst",
    tz: str = "Europe/Rome",
    title: str | None = None,
    basemap: bool = False,
    tile_url: str = OSM_TILES,
    user_agent: str = OSM_USER_AGENT,
    cache_dir: Path | str = OSM_CACHE,
    dpi: int = 150,
) -> Figure:
    """Map of the occupations of a survey: where, when and with which receiver.

    The spatial companion of `plot_visibility`. Every occupation is a marker in a local
    east-north frame, its shape given by `shape_by` (default the receiver) and its color by
    `color_by` (default the session). Occupations of the same location are drawn side by side
    and listed in one label (point, session, receiver, first-last epoch), so repeated
    occupations, also with different receivers, are all visible. Lines join the locations
    observed together. Works with one receiver (no lines), two, or more at the same time.

    Needs matplotlib.

    Args:
        occupations: Table from `gnsskit.rinex.read_occupations` (or built by hand), with
            `point`, `receiver`, `session`, `first`, `last`, `x`, `y`, `z`; rows without a
            position are skipped.
        out: If given, the figure is also saved to this path.
        origin: Origin of the east-north frame, ECEF [m]. Default: the first station, else
            the mean of the positions.
        stations: Reference stations drawn as triangles: name -> ECEF [m].
        group_by: How occupations make a location: "point" (same point name; header
            positions of other points, see `flag_stale_headers`, are ignored and marked),
            "distance" (closer than `merge_tol`) or "auto" ("point" if every occupation has a
            point name).
        merge_tol: Distance [m] for "distance" and for the stale-header check.
        shape_by: Column giving the marker shape.
        color_by: Column giving the marker color. If it is "session" and the table has no
            sessions, they are numbered from the times (`sessions_from_overlap`). More than 8
            values: a single-hue scale in sorted order.
        shapes: Fixed marker of some values of `shape_by`, e.g. to keep them across maps.
        colors: Fixed color of some values of `color_by`.
        links: Lines between locations: "overlap" (observed at the same time, at least
            `min_overlap` s), "session" (same session), "star" (each location to the first
            station) or None.
        min_overlap: Minimum common time [s] for "overlap" and the derived sessions.
        time: Time of the labels: "gpst" (as in the files) or "local" (`tz`).
        tz: Time zone of `time="local"`.
        title: Title of the map.
        basemap: Draw map tiles (OpenStreetMap by default) under the markers. Needs internet
            the first time; tiles are cached in `cache_dir`. If they cannot be loaded the map
            is drawn without them, with a warning.
        tile_url: Tile URL template with {z}, {x}, {y}.
        user_agent: User-Agent of the tile requests (required by the OpenStreetMap policy).
        cache_dir: Folder of the tile cache.
        dpi: Resolution of the saved figure.

    Returns:
        The matplotlib figure.
    """
    try:
        from matplotlib.lines import Line2D
        from matplotlib.transforms import offset_copy
    except ImportError as e:  # pragma: no cover
        raise ImportError("plot_occupations needs matplotlib: pip install 'gnsskit[plot]'") from e

    occ = occupations.dropna(subset=["x", "y", "z"]).reset_index(drop=True).copy()
    if occ.empty:
        raise ValueError("no occupation with a position")
    stations = dict(stations or {})
    xyz = occ[["x", "y", "z"]].to_numpy(float)
    if origin is None:
        origin = next(iter(stations.values())) if stations else xyz.mean(axis=0)
    frame = ENUFrame.from_ecef(origin)
    en = frame.to_enu(xyz)[:, :2]
    st_en = {k: frame.to_enu(np.asarray(v, float))[:2] for k, v in stations.items()}

    # sessions from the times, if the table has none
    if color_by == "session" and occ["session"].isna().all():
        occ["session"] = [f"w{k}" for k in sessions_from_overlap(occ, min_overlap)]

    # locations: by point name, or by distance
    if group_by == "auto":
        group_by = "point" if occ["point"].notna().all() else "distance"
    if group_by == "point":
        occ["stale"] = flag_stale_headers(occ, merge_tol)
        keys = occ["point"].to_numpy()
    elif group_by == "distance":
        occ["stale"] = None
        keys = _merge(en, merge_tol)
    else:
        raise ValueError("group_by must be 'point', 'distance' or 'auto'")
    centre = {}
    for k in dict.fromkeys(keys):
        rows = (keys == k) & occ["stale"].isna().to_numpy()
        rows = rows if rows.any() else keys == k  # all stale: use them anyway
        centre[k] = en[rows].mean(axis=0)
    locations = {k: occ.index[keys == k].tolist() for k in centre}
    loc_of = dict(zip(occ.index, keys))

    # styles: fixed categories, never cycled
    shape_values = sorted(occ[shape_by].dropna().astype(str).unique())
    shape_of = {v: SHAPES[i % len(SHAPES)] for i, v in enumerate(shape_values)}
    shape_of.update({str(k): v for k, v in (shapes or {}).items()})
    color_values = sorted(occ[color_by].dropna().astype(str).unique())
    color_of = categorical_colors(color_values, dict(colors or {}))

    def style(i: int) -> tuple[str, object]:
        s, c = occ.at[i, shape_by], occ.at[i, color_by]
        return shape_of.get(str(s), "o"), color_of.get(str(c), MUTED)

    all_xy = np.array(list(centre.values()) + list(st_en.values()))
    fig, ax, ms = map_figure(all_xy, next(iter(stations)) if stations else "origin")
    if basemap:
        add_basemap(ax, frame, tile_url, user_agent, cache_dir)

    # lines between locations
    pairs: dict[tuple, list[str]] = {}
    if links in ("overlap", "session"):
        for a in range(len(occ)):
            for b in range(a + 1, len(occ)):
                la, lb = loc_of[a], loc_of[b]
                if la == lb:
                    continue
                if links == "overlap":
                    common = min(occ.at[a, "last"], occ.at[b, "last"]) - max(
                        occ.at[a, "first"], occ.at[b, "first"]
                    )
                    together = common.total_seconds() >= min_overlap
                else:
                    together = (
                        pd.notna(occ.at[a, "session"])
                        and occ.at[a, "session"] == occ.at[b, "session"]
                    )
                if together:
                    tags = pairs.setdefault(tuple(sorted((la, lb), key=str)), [])
                    for tag in {str(occ.at[a, "session"]), str(occ.at[b, "session"])}:
                        if tag not in ("None", "nan") and tag not in tags:
                            tags.append(tag)
        for (la, lb), tags in pairs.items():
            a, b = centre[la], centre[lb]
            ax.plot(*zip(a, b), color=MUTED, linewidth=1, zorder=1)
            if tags:
                ax.annotate(", ".join(sorted(tags)), (a + b) / 2, color=MUTED, fontsize=8, ha="center",
                            va="center", bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none"},
                            zorder=2)  # fmt: skip
    elif links == "star":
        if not st_en:
            raise ValueError("links='star' needs stations")
        s0 = next(iter(st_en.values()))
        for c in centre.values():
            ax.plot(*zip(s0, c), color=MUTED, linewidth=1, zorder=1)
    elif links is not None:
        raise ValueError("links must be 'overlap', 'session', 'star' or None")

    for name, xy in st_en.items():
        ax.plot(*xy, marker="^", markersize=1.3 * ms, color=INK, markeredgecolor="white", zorder=4)
        ax.annotate(name, xy, xytext=(0, -0.9 * ms), textcoords="offset points", ha="center", va="top",
                    fontsize=9, color=INK,
                    bbox={"boxstyle": "round,pad=0.3", "fc": "white", "ec": "none", "alpha": 0.85})  # fmt: skip

    # markers side by side, in the order of the label lines
    labels = []
    flagged = False
    for k, rows in locations.items():
        rows = sorted(rows, key=lambda i: occ.at[i, "first"])
        xy = centre[k]
        for n, i in enumerate(rows):
            marker, color = style(i)
            dx = (n - (len(rows) - 1) / 2) * 1.25 * ms
            ax.plot(*xy, marker=marker, markersize=ms * SHAPE_SCALE.get(marker, 1.0), color=color,
                    markeredgecolor="white", markeredgewidth=0.15 * ms, zorder=5,
                    transform=offset_copy(ax.transData, fig=fig, x=dx, y=0, units="points"))  # fmt: skip
        lines = []
        for i in rows:
            first, last = occ.at[i, "first"], occ.at[i, "last"]
            if time == "local":
                first, last = gpst_to_local(first, tz), gpst_to_local(last, tz)
            first, last = first.round("min"), last.round("min")
            fields = [occ.at[i, c] for c in ("point", "session", "receiver")]
            text = "  ".join(f"{v}" for v in fields if pd.notna(v))
            text += f"  {first:%H:%M}-{last:%H:%M}"
            if pd.notna(occ.at[i, "stale"]):
                text += f" ! header at {occ.at[i, 'stale']}"
                flagged = True
            lines.append(text)
        labels.append(("\n".join(lines), xy, len(rows) * 1.25 * ms))

    handles = [Line2D([], [], marker=shape_of[v], linestyle="", markersize=ms * SHAPE_SCALE.get(shape_of[v], 1.0),
                      color=MUTED, markeredgecolor="white", label=v) for v in shape_values]  # fmt: skip
    if len(color_values) <= 8:
        handles += [Line2D([], [], marker="o", linestyle="", markersize=ms, color=color_of[v],
                           markeredgecolor="white", label=f"{color_by} {v}" if v.isdigit() else v)
                    for v in color_values]  # fmt: skip
    if pairs or links == "star":
        handles.append(Line2D([], [], color=MUTED, linewidth=1,
                              label="observed together" if links != "star" else "from the station"))  # fmt: skip
    ax.legend(handles=handles, loc="upper left", fontsize=9, labelcolor=INK, facecolor="white",
              edgecolor=GRID, framealpha=0.9)  # fmt: skip

    note = (
        f"times: first-last epoch ({f'local time, {tz}' if time == 'local' else 'GPST'}); "
        f"marker shape: {shape_by}, color: {color_by}"
    )
    if flagged:
        note += "\n! header at X: the header holds the position of point X (not updated by the receiver)"
    if title:
        ax.set_title(title, loc="left", fontsize=13, color=INK)
    fig.text(0.01, 0.01, note, fontsize=8, color=MUTED, va="bottom")
    fig.tight_layout(rect=(0, 0.04 + 0.02 * flagged, 1, 1))
    place_labels(ax, labels, ms, mid=all_xy.mean(axis=0))

    if out is not None:
        fig.savefig(out, dpi=dpi)
    return fig
