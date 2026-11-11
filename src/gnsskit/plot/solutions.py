"""Plots of RTKLIB solutions: baseline networks and .pos files (as in RTKPLOT)."""

from __future__ import annotations

import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from ..refsys import ENUFrame
from ..rtklib.pos import POS_SD_COLS, read_pos
from ._map import (
    GRID,
    INK,
    MUTED,
    OSM_CACHE,
    OSM_TILES,
    OSM_USER_AGENT,
    add_basemap,
    categorical_colors,
    map_figure,
    place_labels,
    style_map_axes,
)

if TYPE_CHECKING:
    from matplotlib.figure import Figure

# RTKLIB solution quality (Q column) and its color, as in RTKPLOT
QUALITY = {
    1: ("fix", "#1baf7a"),
    2: ("float", "#eda100"),
    3: ("SBAS", "#e87ba4"),
    4: ("DGPS", "#2a78d6"),
    5: ("single", "#e34948"),
    6: ("PPP", "#6250d6"),
}


# =============================================================================
# Baseline network
# =============================================================================


def _chain_positions(vectors: pd.DataFrame, known: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Positions of all the points reachable from the known ones through the baselines."""
    pos = dict(known)
    changed = True
    while changed:
        changed = False
        for row in vectors.itertuples():
            d = np.array([row.e, row.n, row.u])
            if row.base in pos and row.rover not in pos:
                pos[row.rover] = pos[row.base] + d
                changed = True
            elif row.rover in pos and row.base not in pos:
                pos[row.base] = pos[row.rover] - d
                changed = True
    return pos


def plot_baselines(
    baselines: pd.DataFrame,
    out: Path | str | None = None,
    *,
    fixed: Mapping[str, Sequence[float]],
    positions: Mapping[str, Sequence[float]] | None = None,
    enu: bool = False,
    color_by: str = "session",
    colors: Mapping[object, str] | None = None,
    lengths: bool = True,
    ellipse_scale: float | None = None,
    title: str | None = None,
    basemap: bool = False,
    tile_url: str = OSM_TILES,
    user_agent: str = OSM_USER_AGENT,
    cache_dir: Path | str = OSM_CACHE,
    dpi: int = 150,
) -> Figure:
    """Map of a baseline network: every baseline as an arrow from base to rover.

    Repeated baselines (same two points, e.g. in different sessions) are drawn side by side.
    Line style shows the RTKLIB solution: solid fixed (Q = 1), dashed otherwise. The points
    are placed with `positions`, or by chaining the baselines from the fixed points (good for
    a map: the misclosures are millimetres).

    Needs matplotlib.

    Args:
        baselines: Table of baselines (`gnsskit.static.baselines_to_df`, or a CSV of it), with
            base, rover, dx, dy, dz and optionally session, Q, length and cov_xx ... cov_zz.
        out: If given, the figure is also saved to this path.
        fixed: Known points drawn as triangles: name -> ECEF [m]. The first is the origin of
            the east-north frame.
        positions: Positions of the other points, ECEF [m] (e.g. adjusted); default: chained
            from the fixed points.
        enu: The vectors (and covariances) are already east, north, up in the frame of the
            first fixed point, instead of ECEF.
        color_by: Column giving the arrow color (default session; missing: one color).
        colors: Fixed color of some values of `color_by`.
        lengths: Write the length of every baseline next to it.
        ellipse_scale: Draw the horizontal 1-sigma error ellipse of each baseline at its
            rover end, enlarged by this factor (e.g. 2000: a 1 mm sigma is drawn as 2 m).
            Needs the covariance columns. None: no ellipses.
        title: Title of the map.
        basemap: Map tiles under the network (see `plot_occupations`).
        tile_url: Tile URL template with {z}, {x}, {y}.
        user_agent: User-Agent of the tile requests.
        cache_dir: Folder of the tile cache.
        dpi: Resolution of the saved figure.

    Returns:
        The matplotlib figure.
    """
    try:
        from matplotlib.lines import Line2D
        from matplotlib.patches import Ellipse
        from matplotlib.transforms import offset_copy
    except ImportError as e:  # pragma: no cover
        raise ImportError("plot_baselines needs matplotlib: pip install 'gnsskit[plot]'") from e

    if not fixed:
        raise ValueError("plot_baselines needs at least one fixed point")
    bl = baselines.reset_index(drop=True).copy()
    bl["base"], bl["rover"] = bl["base"].astype(str), bl["rover"].astype(str)
    origin_name, origin = next(iter(fixed.items()))
    frame = ENUFrame.from_ecef(origin)
    d = bl[["dx", "dy", "dz"]].to_numpy(float)
    bl[["e", "n", "u"]] = d if enu else frame.vector_to_enu(d)

    known = {str(k): frame.to_enu(np.asarray(v, float)) for k, v in fixed.items()}
    if positions is not None:
        known.update({str(k): frame.to_enu(np.asarray(v, float)) for k, v in positions.items()})
    pos = _chain_positions(bl, known)
    reached = bl["base"].isin(pos) & bl["rover"].isin(pos)
    if not reached.all():
        lost = sorted(set(bl.loc[~reached, "base"]) | set(bl.loc[~reached, "rover"]) - set(pos))
        warnings.warn(f"points not connected to a fixed point, skipped: {lost}", stacklevel=2)
        bl = bl[reached].reset_index(drop=True)

    has = {c: c in bl and bl[c].notna().any() for c in (color_by, "Q", "session", "cov_xx")}
    values = sorted(bl[color_by].dropna().astype(str).unique()) if has[color_by] else []
    color_of = categorical_colors(values, dict(colors or {}))

    xy = np.array([p[:2] for p in pos.values()])
    fig, ax, ms = map_figure(xy, origin_name)
    if basemap:
        add_basemap(ax, frame, tile_url, user_agent, cache_dir)

    # arrows: repeated baselines of a pair side by side
    pair = bl.apply(lambda r: tuple(sorted((r["base"], r["rover"]))), axis=1)
    for key, idx in bl.groupby(pair).groups.items():
        a, b = pos[key[0]][:2], pos[key[1]][:2]
        normal = np.array([-(b - a)[1], (b - a)[0]]) / max(np.hypot(*(b - a)), 1e-9)
        tags = []
        for k, i in enumerate(idx):
            r = bl.loc[i]
            off = (k - (len(idx) - 1) / 2) * 0.45 * ms * normal
            tr = offset_copy(ax.transData, fig=fig, x=off[0], y=off[1], units="points")
            color = color_of.get(str(r[color_by]), INK) if has[color_by] else INK
            fixed_sol = not has["Q"] or r["Q"] == 1
            ax.annotate("", xy=pos[r["rover"]][:2], xycoords=tr, xytext=pos[r["base"]][:2], textcoords=tr,
                        arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.6,
                                    "linestyle": "-" if fixed_sol else (0, (4, 2)),
                                    "shrinkA": 0.6 * ms, "shrinkB": 0.6 * ms, "mutation_scale": 12},
                        zorder=3)  # fmt: skip
            tag = str(r["session"]) if has["session"] else ""
            if lengths:
                length = (
                    r["length"]
                    if "length" in r and pd.notna(r["length"])
                    else np.linalg.norm(r[["e", "n", "u"]].astype(float))
                )
                tag = f"{tag}  {length:.3f} m".strip()
            if tag:
                tags.append(tag)
            if ellipse_scale is not None and has["cov_xx"]:
                c = np.array([[r["cov_xx"], r["cov_xy"], r["cov_xz"]],
                              [r["cov_xy"], r["cov_yy"], r["cov_yz"]],
                              [r["cov_xz"], r["cov_yz"], r["cov_zz"]]], dtype=float)  # fmt: skip
                c_en = (c if enu else frame.cov_to_enu(c))[:2, :2]
                w, v = np.linalg.eigh(c_en)
                angle = np.degrees(np.arctan2(v[1, 1], v[0, 1]))
                ax.add_patch(Ellipse(pos[r["rover"]][:2], 2 * ellipse_scale * np.sqrt(w[1]),
                                     2 * ellipse_scale * np.sqrt(w[0]), angle=angle, fill=False,
                                     color=color, lw=1, zorder=4, transform=tr))  # fmt: skip
        if tags:
            ax.annotate("\n".join(tags), (a + b) / 2, color=MUTED, fontsize=7.5, ha="center", va="center",
                        family="monospace", multialignment="left",
                        bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.85},
                        zorder=2)  # fmt: skip

    # points: fixed as triangles, the others as circles
    labels = []
    for name, p in pos.items():
        is_fixed = name in {str(k) for k in fixed}
        ax.plot(*p[:2], marker="^" if is_fixed else "o", markersize=(1.3 if is_fixed else 0.9) * ms,
                color=INK, markeredgecolor="white", markeredgewidth=0.15 * ms, zorder=5)  # fmt: skip
        labels.append((name, p[:2], ms))

    handles = [Line2D([], [], color=color_of[v], lw=1.6, label=f"{color_by} {v}" if v.isdigit() else v)
               for v in values if len(values) <= 8]  # fmt: skip
    if has["Q"]:
        handles += [Line2D([], [], color=MUTED, lw=1.6, label="fixed (Q = 1)"),
                    Line2D([], [], color=MUTED, lw=1.6, linestyle=(0, (4, 2)), label="not fixed")]  # fmt: skip
    handles += [
        Line2D([], [], marker="^", linestyle="", color=INK, markersize=ms, label="fixed point")
    ]
    ax.legend(handles=handles, loc="upper left", fontsize=9, labelcolor=INK, facecolor="white",
              edgecolor=GRID, framealpha=0.9)  # fmt: skip
    note = "arrows from base to rover"
    if lengths:
        note += "; labels: session and length"
    if ellipse_scale is not None and has["cov_xx"]:
        note += f"; ellipses: horizontal 1-sigma of each baseline, enlarged {ellipse_scale:g} times"
    if positions is None:
        note += "; points placed by chaining the baselines from the fixed points"
    if title:
        ax.set_title(title, loc="left", fontsize=13, color=INK)
    fig.text(0.01, 0.01, note, fontsize=8, color=MUTED, va="bottom")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    place_labels(ax, labels, ms, mid=xy.mean(axis=0))

    if out is not None:
        fig.savefig(out, dpi=dpi)
    return fig


# =============================================================================
# .pos solutions (RTKPLOT-like)
# =============================================================================


def _pos_enu(
    pos: pd.DataFrame, ref: Sequence[float] | None
) -> tuple[np.ndarray, np.ndarray, ENUFrame | None]:
    """East, north, up [m] and their standard deviations of every epoch, and the frame.

    xyz and llh files go to the frame at `ref` (default: mean of the best epochs, the
    lowest Q); enu files are already relative to their base and have no frame.
    """
    fmt = pos.attrs.get("format", "llh")
    sd = pos[POS_SD_COLS[fmt]].to_numpy(float)
    if fmt == "enu":
        return pos[["e", "n", "u"]].to_numpy(float), np.abs(sd[:, :3]), None
    if fmt == "llh":
        from ..refsys import llh_to_ecef

        xyz = np.column_stack(
            llh_to_ecef(pos["lat"].to_numpy(), pos["lon"].to_numpy(), pos["h"].to_numpy())
        )
        sd_enu = np.abs(sd[:, [1, 0, 2]])  # sdn, sde, sdu -> e, n, u
    else:
        xyz = pos[["x", "y", "z"]].to_numpy(float)
        s1, s2, s3, s12, s23, s31 = sd.T
        c12, c23, c31 = (np.sign(v) * v**2 for v in (s12, s23, s31))
        cov = np.stack([np.stack([s1**2, c12, c31], -1), np.stack([c12, s2**2, c23], -1),
                        np.stack([c31, c23, s3**2], -1)], axis=1)  # fmt: skip
    if ref is None:
        best = pos["Q"] == pos["Q"].min()
        ref = xyz[best.to_numpy()].mean(axis=0)
    frame = ENUFrame.from_ecef(ref)
    if fmt == "xyz":
        sd_enu = np.sqrt(np.abs(np.diagonal(frame.cov_to_enu(cov), axis1=1, axis2=2)))
    return frame.to_enu(xyz), sd_enu, frame


def plot_pos(
    pos: pd.DataFrame | Path | str | Sequence[Path | str],
    out: Path | str | None = None,
    *,
    ref: Sequence[float] | None = None,
    sd_band: bool = True,
    focus: bool = True,
    title: str | None = None,
    basemap: bool = False,
    tile_url: str = OSM_TILES,
    user_agent: str = OSM_USER_AGENT,
    cache_dir: Path | str = OSM_CACHE,
    dpi: int = 150,
) -> Figure:
    """RTKPLOT-like view of an RTKLIB solution (static or kinematic .pos).

    Left: the ground track (east-north), colored by solution quality. Right: east, north and
    up against time, with the formal 1-sigma band, and the satellites and the ambiguity
    ratio. Positions are relative to `ref`; for static data, the scatter around the mean.

    Needs matplotlib.

    Args:
        pos: A `read_pos` table, or .pos file(s) to read (llh, xyz or enu format).
        out: If given, the figure is also saved to this path.
        ref: Reference position, ECEF [m] (e.g. the known point). Default: the mean of the
            best-quality epochs. Ignored for enu files (already relative to their base).
        sd_band: Shade the formal standard deviation of RTKLIB around each coordinate.
        focus: Axis ranges on the best-quality epochs (as zooming RTKPLOT on the fixed
            solution), so that a few float or single epochs do not flatten them; the
            epochs left outside are counted. False: ranges on all the epochs.
        title: Title of the figure.
        basemap: Map tiles under the ground track (useful for kinematic data; not for enu
            files). See `plot_occupations`.
        tile_url: Tile URL template with {z}, {x}, {y}.
        user_agent: User-Agent of the tile requests.
        cache_dir: Folder of the tile cache.
        dpi: Resolution of the saved figure.

    Returns:
        The matplotlib figure.
    """
    try:
        import matplotlib.dates as mdates
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from matplotlib.lines import Line2D
    except ImportError as e:  # pragma: no cover
        raise ImportError("plot_pos needs matplotlib: pip install 'gnsskit[plot]'") from e

    if not isinstance(pos, pd.DataFrame):
        pos = read_pos(pos)
    if pos.empty:
        raise ValueError("no solution epochs")
    pos = pos.reset_index(drop=True)
    enu, sd, frame = _pos_enu(pos, ref)
    t, q = pos["t"], pos["Q"].astype(int)
    present = [k for k in QUALITY if (q == k).any()]

    fig = Figure(figsize=(14, 8))
    FigureCanvasAgg(fig)
    grid = fig.add_gridspec(4, 2, width_ratios=[1, 1.35], hspace=0.12, wspace=0.18)
    track = fig.add_subplot(grid[:, 0])
    series = [fig.add_subplot(grid[0, 1])]
    series += [fig.add_subplot(grid[i, 1], sharex=series[0]) for i in (1, 2, 3)]

    # ground track
    style_map_axes(track, "reference" if frame is not None else "base")
    track.plot(enu[:, 0], enu[:, 1], color=GRID, lw=0.8, zorder=1)
    for k in present:
        m = (q == k).to_numpy()
        track.scatter(
            enu[m, 0], enu[m, 1], s=8, color=QUALITY[k][1], lw=0, zorder=2, rasterized=True
        )
    best = (q == q.min()).to_numpy()
    shown = best if focus else np.ones(len(q), bool)
    span = max(float(np.ptp(enu[shown, :2], axis=0).max()), 0.02)
    centre = (enu[shown, :2].min(axis=0) + enu[shown, :2].max(axis=0)) / 2
    track.set_xlim(centre[0] - 0.6 * span, centre[0] + 0.6 * span)
    track.set_ylim(centre[1] - 0.6 * span, centre[1] + 0.6 * span)
    if basemap:
        add_basemap(track, frame, tile_url, user_agent, cache_dir)

    # east, north, up against time
    for ax, k, name in zip(series, range(3), ("east", "north", "up")):
        if sd_band:
            ax.fill_between(
                t, enu[:, k] - sd[:, k], enu[:, k] + sd[:, k], color=GRID, lw=0, zorder=1
            )
        for c in present:
            m = (q == c).to_numpy()
            ax.scatter(t[m], enu[m, k], s=4, color=QUALITY[c][1], lw=0, zorder=2, rasterized=True)
        lo, hi = enu[shown, k].min(), enu[shown, k].max()
        pad = max(0.15 * (hi - lo), 0.005)
        ax.set_ylim(lo - pad, hi + pad)
        ax.set_ylabel(f"{name} [m]", color=MUTED, fontsize=9)

    # satellites and ratio
    ax_ns = series[3]
    ax_ns.step(t, pos["ns"], where="post", color=INK, lw=0.9)
    ax_ns.set_ylabel("satellites", color=MUTED, fontsize=9)
    ax_ns.set_ylim(0, pos["ns"].max() * 1.15)
    ax_r = ax_ns.twinx()
    ax_r.plot(t, pos["ratio"].clip(lower=0.1), color=MUTED, lw=0.9)
    ax_r.axhline(3, color=MUTED, lw=0.8, linestyle=(0, (4, 2)))
    ax_r.set_yscale("log")
    ax_r.set_ylabel("ratio", color=MUTED, fontsize=9)
    ax_r.tick_params(colors=MUTED, labelsize=8)

    for ax in series:
        ax.grid(color=GRID, linewidth=0.8)
        ax.tick_params(colors=MUTED, labelsize=8)
        for side in ax.spines.values():
            side.set_color(GRID)
        if ax is not ax_ns:
            ax.tick_params(labelbottom=False)
    ax_ns.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    ax_ns.set_xlabel("GPST", color=MUTED, fontsize=9)

    # statistics
    fix_pct = 100 * (q == 1).mean()
    dur = (t.iloc[-1] - t.iloc[0]).total_seconds()
    stats = (
        f"{len(pos)} epochs, {dur / 60:.1f} min, fixed {fix_pct:.0f} %\n"
        f"std E N U ({QUALITY.get(int(q.min()), ('?',))[0]}): "
        + " ".join(f"{1e3 * enu[best, k].std():.1f}" for k in range(3))
        + " mm"
    )
    outside = np.zeros(len(q), bool)
    for ax, k in zip(series, range(3)):
        lo, hi = ax.get_ylim()
        outside |= (enu[:, k] < lo) | (enu[:, k] > hi)
    if outside.any():
        stats += f"\n{outside.sum()} epochs outside the axes (ranges on the {QUALITY.get(int(q.min()), ('best',))[0]} epochs)"
    track.text(0.02, 0.02, stats, transform=track.transAxes, fontsize=8, color=INK, va="bottom",
               bbox={"boxstyle": "round,pad=0.3", "fc": "white", "ec": GRID, "alpha": 0.9}, zorder=6)  # fmt: skip

    handles = [Line2D([], [], marker="o", linestyle="", color=QUALITY[k][1], label=f"{QUALITY[k][0]} (Q = {k})")
               for k in present]  # fmt: skip
    if sd_band:
        handles.append(Line2D([], [], color=GRID, lw=6, label="formal 1-sigma"))
    handles += [Line2D([], [], color=INK, lw=0.9, label="satellites"),
                Line2D([], [], color=MUTED, lw=0.9, label="ratio (dashed: 3)")]  # fmt: skip
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), fontsize=9, frameon=False,
               labelcolor=INK)  # fmt: skip
    if title:
        fig.suptitle(title, x=0.01, y=0.995, ha="left", fontsize=13, color=INK)
    fig.subplots_adjust(left=0.06, right=0.95, top=0.92, bottom=0.07)

    if out is not None:
        fig.savefig(out, dpi=dpi)
    return fig
