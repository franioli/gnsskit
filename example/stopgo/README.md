# Example: stop-and-go surveys, Emlid Reach RS2+ and Stonex S999

Per-point coordinates from two stop-and-go surveys at the Ventina glacier (Valmalenco), with the
`stopgo` command or its Python API (`gnsskit.stopgo`, see [docs/stopgo.md](../../docs/stopgo.md)). In a
stop-and-go survey the rover is carried from point to point and stays a few minutes on each; the survey
controller logs *when*, and RTKLIB gives *where*. Both rovers are processed against the permanent
station SONP (Sondrio) of the SPIN3 network, 13 km away.

| Dataset | Rover and survey file | Points | Occupation |
|---|---|---|---|
| `data/emlid` | Emlid Reach RS2+ (2025-09-14), Emlid Flow export `.csv`, antenna height 1.934 m | 1001, 1003, 1004, 1005 (of 7) | 2-6 min |
| `data/stonex` | Stonex S999 (2026-09-06), Cube-a project `.PD`, antenna height 2.073 m | 1001, 1008, 1009, 1004 (of 7) | 2 min |

## Run

```bash
python emlid_processing.py      # RTKLIB `rnx2rtkp` must be on your PATH
python stonex_processing.py
```

Each script reads the occupation windows, computes the points in two ways and compares them:

- **static**: one static `rnx2rtkp` solution per window (`process_static`), against SONP;
- **kinematic**: the mean of the epochs of a kinematic `.pos` inside each window (`extract_from_trajectory`).

The Emlid points are also compared with Emlid Studio's own post-processed coordinates. The tables are
written to `output/<dataset>_static.csv` and `output/<dataset>_kinematic.csv`.

The same steps from the command line (`$D` is `data/emlid` or `data/stonex`):

```sh
D=data/emlid
stopgo windows $D/project/ventina.csv
stopgo extract $D/project/ventina.csv $D/rover/Reach_raw_20250914092007.pos
stopgo static  $D/project/ventina.csv --rover $D/rover/Reach_raw_20250914092007.25O \
    --base $D/base/sonp257j00.25o --nav $D/base/sonp257j00.25{n,l,f} $D/rover/Reach_raw_20250914092007.25P

D=data/stonex
stopgo windows $D/project/ventina_20260906.PD
stopgo extract $D/project/ventina_20260906.PD $D/rover/01482491.pos --ant-h 0
stopgo static  $D/project/ventina_20260906.PD --rover $D/rover/01482491.26O \
    --base $D/base/sonp249g00.26o --nav $D/base/sonp249g00.26{n,l,f}
```

## Results

**Emlid.** Static fixes 1001, 1004 and 1005 (ratio 3.2 to 5.2); 1003 stays float (ratio 1.1). The kinematic
means agree with `reference/ventina_corrected.csv` to within 0.5 mm: the reference is the same kinematic
solution averaged over the same windows. The static ground heights are 7 to 15 cm below the kinematic ones,
and the horizontal positions agree to a few millimetres at the fixed points. The cause of the height offset is
not identified: it appears against SONP in both samples, and estimating the zenith delay makes it worse on
these short windows.

**Stonex.** The two methods disagree on purpose, which makes the sample useful. The kinematic `.pos` fixes 1001
only (the other three points have no fixed epochs, so they are left empty); the static windows of 120 s fix 1008
only (ratio 5.3), and the float static solutions are several metres off. A float result in a 2-minute window
should not be used: compare `fixed`, `ratio` and the standard deviations before trusting a point.
The `.pos` comes from an Emlid Reach base that is not included; its heights are already reduced to the ground, so
the kinematic windows use `ant_h = 0` (`--ant-h 0` on the command line).

## Data (`data/<dataset>/`)

| File | Content |
|---|---|
| `project/` | The survey file: point names, occupation windows (UTC or local time as logged), antenna height, field solution (SINGLE, 1-2 m: not a quality reference) |
| `rover/*.25O`, `rover/*.26O` | Rover RINEX observations, **only the epochs of the occupation windows**, 1 s |
| `rover/*.25P` | Navigation messages recorded by the Emlid receiver (Emlid only) |
| `rover/*.pos` | Kinematic solution (RTKLIB `.pos`, GPST, llh) from Emlid Studio, in the windows only, 1 Hz |
| `base/sonp*.{25,26}o` | SONP observations (1 s), the same epochs as the rover. **Base**; its position is read from the header |
| `base/sonp*.{25,26}{n,l,f}` | SONP broadcast navigation (GPS, Galileo, BeiDou), 1 hour around the survey |
| `reference/ventina_corrected.csv` | Emlid only: Emlid Studio's post-processed points |

The raw datasets are about 180 MB in total. To keep this example at 6 MB, `prepare_data.py` reduced them without
changing the results (the static solutions of the reduced files are identical to those of the full data):

- only the epochs of the occupation windows are kept (about 20 minutes for Emlid, 8 for Stonex);
- only GPS, Galileo and BeiDou (the default of `stopgo static`), and only the code and phase observations on the
  two frequencies RTKLIB uses (no Doppler, signal strength or third frequency);
- navigation files cut to the survey time, `.pos` files to the windows;
- the Stonex project keeps the two tables `stopgo` reads;
- the Emlid survey keeps 4 of its 7 points.

Decimating the observations to 2 s or more was tested and **not** done: it changes the float solutions and can
change which windows are fixed.

`prepare_data.py emlid RAW_DIR` and `prepare_data.py stonex RAW_DIR` repeat the reduction. `RAW_DIR` is the full
dataset folder (`project/`, `rover/`, `base/`, with `reference/` for Emlid). Details of the receivers, the
RINEX files and the reduction are in the script.
