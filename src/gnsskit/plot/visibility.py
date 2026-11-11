"""Satellite visibility of RINEX observation files, as in RTKPLOT."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from ..rinex import read_visibility

if TYPE_CHECKING:
    from matplotlib.figure import Figure


def plot_visibility(
    obs_files: Sequence[Path | str],
    out: Path | str | None = None,
    dpi: int = 150,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    common_xlim: bool = True,
) -> Figure:
    """Satellite visibility plot (as in RTKPLOT), one panel per observation file.

    Needs matplotlib. Colours: GPS blue, GLONASS red, Galileo green, BeiDou orange.

    Args:
        obs_files: RINEX 3 observation files.
        out: If given, the figure is also saved to this path.
        dpi: Resolution of the saved figure.
        start: Plot only from this time on, in the time system of the files (GPST).
            None for the start of the data.
        end: Plot only up to this time, same time system. None for the end of the data.
        common_xlim: Give all the panels the same time axis, from the first to the last epoch
            of all the files (within `start`/`end`), so that the common windows line up.
            If False each panel spans its own data.

    Returns:
        The matplotlib figure.
    """
    try:
        import matplotlib.dates as mdates
        from matplotlib.figure import Figure
        from matplotlib.lines import Line2D
    except ImportError as e:  # pragma: no cover
        raise ImportError("plot_visibility needs matplotlib: pip install 'gnsskit[plot]'") from e

    visibility = []
    for path in obs_files:
        vis = read_visibility(path)
        keep = pd.Series(True, index=vis.index)
        if start is not None:
            keep &= vis.t >= start
        if end is not None:
            keep &= vis.t <= end
        visibility.append(vis[keep])

    def xlim(times: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        """Axis range: `start`/`end` if given, else the first and last epoch."""
        if times.empty and (start is None or end is None):
            return None
        lo = start if start is not None else times.min()
        hi = end if end is not None else times.max()
        return lo, hi

    common = xlim(pd.concat([v.t for v in visibility])) if common_xlim else None

    colors = {"G": "tab:blue", "R": "tab:red", "E": "tab:green", "C": "tab:orange",
              "J": "tab:purple", "S": "tab:gray", "I": "tab:brown"}  # fmt: skip
    names = {"G": "GPS", "R": "GLONASS", "E": "Galileo", "C": "BeiDou", "J": "QZSS",
             "S": "SBAS", "I": "NavIC"}  # fmt: skip
    fig = Figure(figsize=(12, 3.5 * len(obs_files)))  # no pyplot: no GUI backend needed
    axes = fig.subplots(len(obs_files), 1, squeeze=False)
    for ax, path, vis in zip(axes[:, 0], obs_files, visibility):
        sats = sorted(vis.sat.unique())
        for i, sat in enumerate(sats):
            t = vis.t[vis.sat == sat]
            ax.plot(t, [i] * len(t), "|", ms=3, color=colors[sat[0]])
        ax.set_yticks(range(len(sats)), sats, fontsize=5)
        limits = common if common_xlim else xlim(vis.t)
        if limits is not None and limits[0] < limits[1]:
            ax.set_xlim(*limits)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax.set_xlabel("GPST", fontsize=7, loc="right")
        span = f"{vis.t.min():%H:%M:%S} - {vis.t.max():%H:%M:%S}" if len(vis) else "no data"
        site = ", ".join(name for _, name in vis.attrs["markers"]) or vis.attrs["marker"]
        ax.set_title(f"{Path(path).name} [{site}]  {span}  ({len(sats)} sats)", fontsize=9)
        for t0, name in vis.attrs["markers"]:  # new site occupations inside the data
            if t0 is not None and (limits is None or limits[0] <= t0 <= limits[1]):
                ax.axvline(t0, color="k", ls="--", lw=1)
                ax.annotate(name, (t0, 1), xycoords=("data", "axes fraction"), xytext=(3, -3),
                            textcoords="offset points", va="top", fontsize=7, weight="bold")  # fmt: skip
        ax.grid(alpha=0.3)
        if vis.empty:
            continue
        ax.axvspan(vis.t.min(), vis.t.max(), color="0.5", alpha=0.08, lw=0)  # file span

        # satellites tracked per epoch, on a right-hand axis
        n_sats = vis.groupby("t").size()
        ax_n = ax.twinx()
        ax_n.plot(n_sats.index, n_sats.to_numpy(), color="k", lw=0.8, alpha=0.6)
        ax_n.set_ylim(0, 1.15 * n_sats.max())
        ax_n.set_ylabel("sats per epoch", fontsize=7)
        ax_n.tick_params(labelsize=6)

        # sampling and tracking of the plotted window
        epochs = n_sats.index.to_series()
        step = epochs.diff().dt.total_seconds()
        interval = step.median() if len(epochs) > 1 else float("nan")
        gaps = int((step > 1.5 * interval).sum()) if len(epochs) > 1 else 0
        per_sys = " ".join(
            f"{s}{sum(x[0] == s for x in sats)}" for s in sorted({x[0] for x in sats})
        )
        info = (
            f"interval {interval:g} s, {len(epochs)} epochs, {gaps} gaps\n"
            f"sats {per_sys}, per epoch {n_sats.min()}-{n_sats.max()} (mean {n_sats.mean():.1f})"
        )
        ax.text(0.005, 0.98, info, transform=ax.transAxes, va="top", ha="left", fontsize=6,
                bbox={"boxstyle": "round", "fc": "white", "ec": "0.7", "alpha": 0.85})  # fmt: skip

    used = sorted({s[0] for v in visibility for s in v.sat.unique()}, key=list(colors).index)
    handles = [Line2D([], [], color=colors[s], lw=3, label=names[s]) for s in used]
    handles.append(Line2D([], [], color="k", lw=0.8, alpha=0.6, label="sats per epoch"))
    fig.legend(handles=handles, loc="upper center", ncol=len(handles), fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.25 / fig.get_figheight()))
    if out is not None:
        fig.savefig(out, dpi=dpi)
    return fig
