"""Plots: RINEX visibility, occupation maps, baseline networks and RTKLIB solutions.

Needs matplotlib (`pip install 'gnsskit[plot]'`), imported only when a plot is made, so the
rest of gnsskit works without it. The data come from the other modules (`gnsskit.rinex`,
`gnsskit.rtklib`, `gnsskit.static`); this package only draws.
"""

from .occupations import plot_occupations
from .solutions import plot_baselines, plot_pos
from .visibility import plot_visibility

__all__ = ["plot_baselines", "plot_occupations", "plot_pos", "plot_visibility"]
