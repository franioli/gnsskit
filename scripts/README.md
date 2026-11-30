# Scripts

Command-line tools on top of gnsskit. Run them from this folder; the examples use the
[static-network](../example/static-network) dataset. Each script has `-h` and a docstring
with all the options.

| Script | What it does |
|---|---|
| `obs_stats.py` | Summary table (and optionally per-satellite and per-signal tables) of RINEX files, plus the satellite visibility plot `visibility.png` |
| `occupation_map.py` | Map of the point occupations from the header positions, `occupation_map.png` |
| `trim_rinex.py` | Cut a RINEX file by time window, split it, or split it per point of a StoneX project; optional decimation and constellation filter |

MOVE3 export is not a script: use `gnsskit-move3` / `gnsskit-starnet` (see [docs/interop.md](../docs/interop.md)).

## Examples

```sh
# statistics and visibility of every file; times of --start/--end in local time
python obs_stats.py ../example/static-network/obs --sats -o stats \
    --start "2026-11-05 10:45" --end "2026-11-05 12:35" --time local

# map of the occupations; MIL3 is a reference station, its own file is not an occupation
python occupation_map.py ../example/static-network/obs \
    --station MIL3 4421979.9187 718518.3650 4524921.2364 -o map

# 30 minutes of MIL3, GPS only, 30 s
python trim_rinex.py ../example/static-network/obs/MIL3.26o --start "2026-11-05 10:00" \
    --end "2026-11-05 10:30" --name test --interval 30 --systems G -o trimmed
```

In the map of the example, the label of A3 in session s3 is marked `! header at A1`: that
receiver was not updated and its header still holds the position of A1, so the script
ignores it and uses the position of the other occupations of A3.

`occupation_map.py` needs no file naming convention: points and receivers come from the
headers and the sessions (`w1`, `w2`, ...) from the overlap of the times. With `--pattern`
you can read them from the file names instead, e.g. `--pattern '(?P<session>s\d+)_(?P<point>[^_.]+)'`
to get the sessions `s1`...`s4`.
