# Example: static baselines and network adjustment

A small GNSS network of three points (A1, A2, A3) measured with two receivers in four
sessions, tied to the permanent station MIL3. The data were collected on 2026-11-05 for the
course *Surveying and data processing* 2026-27 at Politecnico di Milano. The baselines are
processed with RTKLIB, checked with loop closures and adjusted as a network.

## Instruments and setup

- **Rovers:** two Leica GX1230GG receivers (serials 471456 and 471458) with LEIAX1202GG
  antennas, dual frequency GPS + GLONASS, logging at 10 Hz (471456) and 1 Hz (471458).
  Antenna heights are in the RINEX headers (1.48-1.60 m).
- **Reference:** MIL3, a permanent station of the [SPIN GNSS](https://www.spingnss.it)
  network (Stonex SC2200 receiver, STXSA1200 STXR antenna, 1 Hz, GPS + GLONASS + Galileo),
  used as the known point of the network.
- **Survey:** points A1, A2, A3 lie 90-600 m from each other and from MIL3. In each
  15-minute session two points are occupied at the same time:

| Session | GPST (local = +1 h) | Points |
|---|---|---|
| s1 | 09:48-10:03 | A1, A2 |
| s2 | 10:03-10:18 | A1, A2 (no re-setup of the antennas) |
| s3 | 10:41-10:56 | A2, A3 |
| s4 | 11:17-11:32 | A1, A3 |

  A1 and A2 are occupied again in later sessions, and the same receiver does not always
  occupy the same point (the receiver serial is in each RINEX header). Together with MIL3, which observes all the time, the sessions give 7 baselines
  and 6 loops (see `network_baseline_computation.ipynb`).

## Notebooks

Run them in this order, from this folder, with `gnsskit` installed with the network extra
(`pip install -e '.[network]'` from the repository root). `rnx2rtkp` must be on your PATH
(RTKLIB demo5 is recommended).

1. [network_baseline_computation.ipynb](network_baseline_computation.ipynb) runs RTKLIB on
   the 7 baselines, converts them to a local east-north-up frame centred on MIL3, checks the
   loop closures and exports a MOVE3 project (optional, see `docs/interop.md`).
2. [network_adjustment.ipynb](network_adjustment.ipynb) adjusts the ENU baselines by least
   squares with MIL3 fixed: stochastic model, global test, redundancy, normalised residuals
   and adjusted coordinates (ENU, ECEF, UTM 32N).

## Data

| Folder / file | Content |
|---|---|
| `obs/` | Observations, RINEX 3: `<session>_<point>.26o` for the rovers and `MIL3.26o` (09:45-11:35 GPST), all at 5 s |
| `nav/` | Broadcast navigation of MIL3: `.26n` GPS, `.26g` GLONASS, `.26l` Galileo. The same files are used for every baseline |
| `aux/igs20_reduced.atx` | IGS antenna models: the satellites active on the day and the two receiver antennas. Reduced for the example: get the full `igs20.atx` from <https://files.igs.org/pub/station/general/igs20.atx> |
| `rtklib.conf` | RTKLIB options written by the first notebook: static, L1+L2, broadcast orbits |
| `prepare_data.py` | How `obs/`, `nav/` and `aux/` were made from the raw survey files |
| `output/` | Output of the notebooks (not in the repository) |

The raw files were reduced to keep the repository small: observations decimated to 5 s,
BeiDou and QZSS removed (RTKLIB uses GPS, GLONASS and Galileo here), the rover marker names
set to the point names. The baselines computed from these files differ by less than 2 mm
from those computed from the raw 1 Hz and 10 Hz data.

The MIL3 data come from the SPIN GNSS network (Regione Piemonte, Regione Lombardia and
Regione Autonoma Valle d'Aosta).
