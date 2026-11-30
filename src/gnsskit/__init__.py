"""Shared RTKLIB-based GNSS post-processing tools."""

from importlib.metadata import version

from .interop import (
    read_move3_folder,
    read_move3_report,
    write_geojson,
    write_move3,
    write_sinex,
    write_starnet,
)
from .kinematic import interpolate
from .plot import plot_baselines, plot_occupations, plot_pos, plot_visibility
from .refsys import (
    GPS_EPOCH,
    GPST_UTC_OFFSET_S,
    GRS80,
    WGS84,
    Ellipsoid,
    ENUFrame,
    enu_diff,
    gpst_to_local,
    to_gpst,
    utc_to_gpst,
)
from .rinex import (
    find_rinex_obs,
    flag_stale_headers,
    header_llh,
    header_xyz,
    obs_summary,
    read_occupations,
    read_visibility,
    rinex_span,
    satellite_stats,
    sessions_from_overlap,
    signal_stats,
    trim_rinex,
)
from .rtklib import (
    RtkConfig,
    navsys_mask,
    read_header,
    read_pos,
    read_ref_pos,
    run_rnx2rtkp,
)
from .static import (
    baselines_to_df,
    df_to_baselines,
    loop_closures,
    process_baseline,
    solve_static,
)

__version__ = version("gnsskit")
__all__ = [
    "GPST_UTC_OFFSET_S",
    "GPS_EPOCH",
    "GRS80",
    "WGS84",
    "ENUFrame",
    "Ellipsoid",
    "RtkConfig",
    "baselines_to_df",
    "df_to_baselines",
    "enu_diff",
    "find_rinex_obs",
    "flag_stale_headers",
    "gpst_to_local",
    "header_llh",
    "header_xyz",
    "interpolate",
    "loop_closures",
    "navsys_mask",
    "obs_summary",
    "plot_baselines",
    "plot_occupations",
    "plot_pos",
    "plot_visibility",
    "process_baseline",
    "read_header",
    "read_move3_folder",
    "read_move3_report",
    "read_occupations",
    "read_pos",
    "read_ref_pos",
    "read_visibility",
    "rinex_span",
    "run_rnx2rtkp",
    "satellite_stats",
    "sessions_from_overlap",
    "signal_stats",
    "solve_static",
    "to_gpst",
    "trim_rinex",
    "utc_to_gpst",
    "write_geojson",
    "write_move3",
    "write_sinex",
    "write_starnet",
]
