# Example: stop-and-go surveys, Emlid Reach RS2+ and Stonex S999

Per-point coordinates from two stop-and-go surveys at the Ventina glacier (Valmalenco), with the
`stopgo` command or its Python API (`gnsskit.stopgo`, see [docs/stopgo.md](../../docs/stopgo.md)). In a
stop-and-go survey the rover is carried from point to point and stays a few minutes on each; the survey
controller logs *when*, and RTKLIB gives *where*. Both rovers are processed against the permanent
station SONP (Sondrio) of the SPIN3 network.

> [!WARNING]
> **These are challenging data, not optimal study cases.** They were acquired during a UAV survey for the
> Servizio Glaciologico Lombardo on the Ventina glacier, as a by-product: the occupations are short (2 to 6
> minutes), the base is 13 km away and **2 km lower** than the points (SONP at 372 m, the points at 2300 to
> 2500 m), so a large part of the static solutions stay float. Use the example to learn the workflow and to
> see how to judge a point (`fixed`, `ratio`, standard deviations), not as a benchmark of the accuracy of
> either method.

| Dataset | Rover and survey file | Points | Occupation |
|---|---|---|---|
| `data/emlid` | Emlid Reach RS2+ (2025-09-14), Emlid Flow export `.csv`, antenna height 1.934 m | 1001, 1003, 1004, 1005 (of 7) | 2-6 min |
| `data/stonex` | Stonex S999 (2026-09-06), Cube-a project `.PD`, antenna height 2.073 m | 1001, 1008 (of 4) | 2 min |

Points whose coordinates could not be estimated reliably by either method were removed (see
[Data](#data-data)). The static solutions use the receiver antenna calibrations in `data/antex.atx`.

## Run

```bash
python emlid_processing.py      # RTKLIB `rnx2rtkp` must be on your PATH
python stonex_processing.py
```

Each script reads the occupation windows, computes the points in two ways and compares them:

- **static**: one static `rnx2rtkp` solution per window (`process_static`), against SONP, with the antenna
  calibrations of the rover and of the base;
- **kinematic**: the mean of the epochs of a kinematic `.pos` inside each window (`extract_from_trajectory`).

The Emlid points are also compared with Emlid Studio's own post-processed coordinates. The tables are
written to `output/<dataset>_static.csv` and `output/<dataset>_kinematic.csv`.

The same steps from the command line (`$D` is `data/emlid` or `data/stonex`). The antenna options go in
`--opt`; the antenna names are the ANTEX ones (type padded to 16 characters, then the radome):

```sh
D=data/emlid
stopgo windows $D/project/ventina.csv
stopgo extract $D/project/ventina.csv $D/rover/Reach_raw_20250914092007.pos
stopgo static  $D/project/ventina.csv --rover $D/rover/Reach_raw_20250914092007.25O \
    --base $D/base/sonp257j00.25o --nav $D/base/sonp257j00.25{n,l,f} $D/rover/Reach_raw_20250914092007.25P \
    --opt file-rcvantfile=data/antex.atx --opt pos1-posopt2=on \
    --opt "ant1-anttype=EML_REACH_RS2+  NONE" --opt "ant2-anttype=STXSA1200       STXR"

D=data/stonex
stopgo windows $D/project/ventina_20260906.PD
stopgo extract $D/project/ventina_20260906.PD $D/rover/01482491.pos --ant-h 0
stopgo static  $D/project/ventina_20260906.PD --rover $D/rover/01482491.26O \
    --base $D/base/sonp249g00.26o --nav $D/base/sonp249g00.26{n,l,f} \
    --opt file-rcvantfile=data/antex.atx --opt pos1-posopt2=on \
    --opt "ant1-anttype=STXS999         NONE" --opt "ant2-anttype=STXSA1200       STXR"
```

## Results

**Emlid.** Static fixes 1001, 1004 and 1005 (ratio 3.1 to 6.1); 1003 stays float (ratio 1.0) and is 0.3 to
0.8 m from the kinematic position. The kinematic means fix all four points and agree with
`reference/ventina_corrected.csv` to within 0.5 mm: the reference is the same kinematic solution averaged over
the same windows, so this checks the code, not the accuracy. At the fixed points the static positions agree with
the kinematic ones to a few millimetres horizontally, but their **heights are 9 to 14 cm lower**.

**Stonex.** The two methods disagree on purpose. The kinematic `.pos` fixes 1001 only; the static window of 1001
(120 s) stays float and is several metres off. Static fixes 1008 only (ratio 4.7), where the kinematic
`.pos` has no fixed epoch, so it is left empty. The `.pos` comes from an Emlid Reach base that is not included; its
heights are already reduced to the ground, so the kinematic windows use `ant_h = 0` (`--ant-h 0`).

**What was tried for the height offset.** Because the points are about 2 km above the base, an unmodelled
atmospheric delay is a natural suspect. On these windows (static only; the kinematic `.pos` is not
reprocessed):

| Static settings | Emlid | Stonex |
|---|---|---|
| default (Saastamoinen troposphere, broadcast ionosphere) | 1001, 1004, 1005 fixed; heights 7 to 15 cm low | 1008 fixed (ratio 5.3) |
| **+ antenna calibrations (used here)** | same points fixed, higher ratios (1004: 5.2 to 6.1, 1005: 3.5 to 5.8); heights 9 to 14 cm low | 1008 fixed (ratio 4.7) |
| + estimated zenith delay (`est-ztd`, also with gradients) | 1003 fixed, but 1001 float and 4 m off; 1003 and 1005 25 cm *above* the kinematic ones | all float, 1001 tens of metres off |
| + estimated ionosphere (`est-stec`), or ionosphere-free | all float | all float |

Estimating the troposphere or the ionosphere does not help in windows of 2 to 6 minutes: there is too little
data to separate the delay from the height and the ambiguities, so the result moves by tens of centimetres
or loses the fix, and it does not converge towards the kinematic heights. The remaining differences between
5-minute static and kinematic heights at this baseline (about ±10 to 25 cm in these trials) are therefore best
read as the uncertainty of the static method here. We have no independent truth: the kinematic solution, which
tracks continuously through the whole session and has its ambiguities resolved before each stop, is more
reliable, and the reference file only repeats it.

## Data (`data/`)

| File | Content |
|---|---|
| `emlid/`, `stonex/` | One folder per survey, with the files below |
| `antex.atx` | Receiver antenna calibrations from IGS20 (ANTEX 1.4): STXSA1200 STXR (base), EML_REACH_RS2+ NONE and STXS999 NONE (rovers), the frequencies used only |
| `project/` | The survey file: point names, occupation windows (UTC or local time as logged), antenna height, field solution (SINGLE, 1-2 m: not a quality reference) |
| `rover/*.25O`, `rover/*.26O` | Rover RINEX observations, **only the epochs of the occupation windows**, 1 s |
| `rover/*.25P` | Navigation messages recorded by the Emlid receiver (Emlid only) |
| `rover/*.pos` | Kinematic solution (RTKLIB `.pos`, GPST, llh) from Emlid Studio, in the windows only, 1 Hz |
| `base/sonp*.{25,26}o` | SONP observations (1 s), the same epochs as the rover. **Base**; its position is read from the header |
| `base/sonp*.{25,26}{n,l,f}` | SONP broadcast navigation (GPS, Galileo, BeiDou), 1 hour around the survey |
| `emlid/reference/ventina_corrected.csv` | Emlid Studio's post-processed points |

**Removed points.** Emlid: 1002, 1006 and 1007 (kept 4 of 7 to keep the example small; they behave like the
others). Stonex: 1009 and 1004, which have neither a fixed static solution (float, metres off) nor a fixed
kinematic one (no fixed epoch), so no coordinate can be estimated well with either method. (One setting,
ionosphere-free plus an estimated zenith delay, did fix 1009 with ratio 4.1, but the same setting is 1 to 2 m off
on the Emlid data, so it was not adopted.)

The raw datasets are about 180 MB in total. To keep this example at 5.5 MB, `prepare_data.py` reduced them
without changing the results (the static solutions of the reduced files are identical to those of the full data):

- only the epochs of the occupation windows are kept (about 20 minutes for Emlid, 4 for Stonex);
- only GPS, Galileo and BeiDou (the default of `stopgo static`), and only the code and phase observations on the
  two frequencies RTKLIB uses (no Doppler, signal strength or third frequency);
- navigation files cut to the survey time, `.pos` files to the windows;
- the Stonex project keeps the two tables `stopgo` reads.

Decimating the observations to 2 s or more was tested and **not** done: it changes the float solutions and can
change which windows are fixed.

`prepare_data.py emlid RAW_DIR`, `prepare_data.py stonex RAW_DIR` and `prepare_data.py antex IGS20_ATX` repeat the
reduction. `RAW_DIR` is the full dataset folder (`project/`, `rover/`, `base/`, with `reference/` for Emlid) and
`IGS20_ATX` the full [IGS20 ANTEX file](https://files.igs.org/pub/station/general/igs20.atx). Details are in the
script.
