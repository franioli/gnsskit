"""Kinematic (PPK) processing: DJI Mavic 3E -> Emlid Reach M2 base.

The base position is the static solution of `../static/static_processing.py`. The drone
trajectory is computed with rnx2rtkp (forward + backward combined), then interpolated at
the photo times listed in the DJI `.MRK` file and compared with the positions stored by DJI.

Usage:
    python kinematic_processing.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from gnsskit import read_pos, run_rnx2rtkp, write_pos
from gnsskit.dji import PPK_CONFIG, build_events, compare_mrk, read_mrk
from gnsskit.rtklib import read_header

HERE = Path(__file__).parent
DATA = HERE / "data"
OUT = HERE / "output"
BASE_POSITION = HERE.parent / "static" / "output" / "reach_m2_position.csv"


def main() -> None:
    """Run rnx2rtkp, summarise the trajectory and compare it with the MRK positions."""
    if not BASE_POSITION.exists():
        raise SystemExit(f"{BASE_POSITION} not found: run ../static/static_processing.py first")
    base = pd.read_csv(BASE_POSITION).iloc[0]
    cfg = PPK_CONFIG.with_base_llh(base.lat, base.lon, base.height)

    pos_file = run_rnx2rtkp(
        DATA / "drone.obs", DATA / "reach_m2.26o", [DATA / "drone.nav", DATA / "reach_m2.26p"],
        cfg, OUT / "drone.pos",
    )  # fmt: skip
    pos_file.with_name(f"{pos_file.stem}_events.pos").unlink(missing_ok=True)  # empty events
    pos = read_pos(pos_file)
    if pos.empty:
        raise SystemExit("no solution: check the base position and the navigation files")

    print(f"epochs: {len(pos)}  {pos.t.iloc[0]} -> {pos.t.iloc[-1]} GPST")
    print(
        "Q counts (1 = fixed, 2 = float, 5 = single):",
        pos.Q.value_counts().sort_index().to_dict(),
    )
    fixed = pos[pos.Q == 1]
    print(f"fixed: {len(fixed) / len(pos) * 100:.1f} %, median sd n/e/u [mm]: "
          f"{fixed.sdn.median() * 1e3:.1f} / {fixed.sde.median() * 1e3:.1f} / "
          f"{fixed.sdu.median() * 1e3:.1f}")  # fmt: skip

    mrk = read_mrk(DATA / "drone.mrk")
    events, skipped = build_events(pos, mrk, offsets=False)  # trajectory interpolated at the photos
    write_pos(OUT / "drone_events.pos", events, read_header(pos_file))
    events.drop(columns=["age", "gps_s"]).to_csv(OUT / "photo_positions.csv", index=False)
    print(
        f"{len(events)} photo positions -> {OUT / 'photo_positions.csv'} ({len(skipped)} outside)"
    )

    # DJI stores its own positions, computed against another base: a constant offset is expected
    d = compare_mrk(pos, mrk[~mrk["n"].isin(skipped)])[["dE", "dN", "dU"]]
    print("PPK - MRK [m]   mean / std")
    for name in d:
        print(f"  {name}: {d[name].mean():+.3f} / {np.std(d[name]):.3f}")


if __name__ == "__main__":
    main()
