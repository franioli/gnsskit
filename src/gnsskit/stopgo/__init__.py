"""Stop-and-go surveys: per-point coordinates from Stonex and Emlid projects (command `stopgo`).

The occupation windows come from the receiver project (`read_survey`); the coordinates come from
a static RTKLIB solution per window (`process_static`) or from the mean of a kinematic
trajectory (`extract_from_trajectory`). See `docs/stopgo.md`.
"""

from .receivers import read_emlid, read_stonex, read_survey
from .survey import (
    STATIC_CONFIG,
    add_ground_and_checks,
    assign_rover,
    extract_from_trajectory,
    occupation_windows,
    process_static,
)

__all__ = [
    "STATIC_CONFIG",
    "add_ground_and_checks",
    "assign_rover",
    "extract_from_trajectory",
    "occupation_windows",
    "process_static",
    "read_emlid",
    "read_stonex",
    "read_survey",
]
