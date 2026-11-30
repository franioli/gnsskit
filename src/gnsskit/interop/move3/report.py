"""Parse MOVE3 HTML adjustment reports (``*.out1.html``, ...) into tidy pandas tables.

Works for terrestrial, GNSS-only (DX/DY/DZ baselines) and combined networks, free or
constrained: the tables are read by section title and their columns follow what MOVE3 prints.

    summary     one row: counts, degrees of freedom, test settings, F and chi-square tests,
                variance components
    points      adjusted coordinates, standard deviations, absolute standard ellipses (one row
                per station; coordinate columns as printed: X/Y/Z or X/Y/H)
    obs_tests   one row per observation: reliability (MDB, redundancy, BNR), w-test, and the
                residuals from the ADJUSTED OBSERVATIONS section when present

    from gnsskit import read_move3_report
    rep = read_move3_report("move3/project.out1.html")
    rep["points"], rep["obs_tests"], rep["summary"]

Command line: ``gnsskit-move3 report folder [-o results]`` writes the CSVs of every report found.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd

Tables = list[tuple[str, list[list[str]]]]

# observation codes of the TEST OF OBSERVATIONS table (terrestrial and GNSS)
OBS_TYPES = {
    "R0": "direction",
    "S0": "distance",
    "Z0": "zenith",
    "A0": "azimuth",
    "DX": "dX",
    "DY": "dY",
    "DZ": "dZ",
    "DV": "baseline",
}
COORD_NAMES = {"X East": "X", "Y North": "Y", "Height": "H"}

# summary rows -> column names; unlisted rows of the count blocks are kept as n_<block>_<row>
SUMMARY_NAMES = {
    "Number of (partly) known stations": "n_known_stations",
    "Number of unknown stations": "n_unknown_stations",
    "Directions": "n_directions",
    "Distances": "n_distances",
    "Zenith angles": "n_zenith",
    "Azimuths": "n_azimuths",
    "GNSS/GPS coordinate differences": "n_gnss_obs",
    "Known coordinates": "n_known_coords",
    "OBSERVATIONS total": "n_obs",
    "Coordinates": "n_unk_coords",
    "Orientations": "n_unk_orient",
    "Scale factors": "n_unk_scale",
    "UNKNOWNS total": "n_unknowns",
    "Degrees of freedom": "dof",
    "Number of iterations": "iterations",
    "Max coord correction in last iteration": "max_corr",
    "Alfa (multi dimensional)": "alpha_multi",
    "Alfa 0 (one dimensional)": "alpha0",
    "Beta": "beta",
    "Critical value W-test": "w_crit",
    "Critical value T-test (3 dimensional)": "t_crit_3d",
    "Critical value T-test (2 dimensional)": "t_crit_2d",
    "Critical value F-test": "F_crit",
    "F-test": "F_test",
    "Lower Bound": "chi2_lower",
    "Upper Bound": "chi2_upper",
    "Chi-Square Test": "chi2_test",
}
RESULTS = ("Accepted", "Rejected", "Passed", "Failed")


class _Tables(HTMLParser):
    """Collect every <table> as rows of cell texts, tagged with the last section title."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: Tables = []
        self._title, self._in_a, self._a_text = "", False, ""
        self._rows: list[list[str]] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "a":
            self._in_a, self._a_text = True, ""
        elif tag == "table":
            self._rows = []
        elif tag == "tr" and self._rows is not None:
            self._rows.append([])
        elif tag in ("td", "th") and self._rows is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_a:
            self._in_a = False
            if re.match(
                r"[A-Z]{3,}( [A-Z]+)*", self._a_text.strip()
            ):  # "ADJUSTED COORDINATES (...)"
                self._title = self._a_text.strip()
        elif tag in ("td", "th") and self._cell is not None and self._rows is not None:
            if not self._rows:
                self._rows.append([])
            self._rows[-1].append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "table" and self._rows is not None:
            self.tables.append((self._title, [r for r in self._rows if any(r)]))
            self._rows = None

    def handle_data(self, data: str) -> None:
        if self._in_a:
            self._a_text += data
        if self._cell is not None:
            self._cell.append(data)


def read_html(path: Path | str) -> str:
    """Read a report, which MOVE3 writes in UTF-16."""
    raw = Path(path).read_bytes()
    enc = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    return raw.decode(enc, errors="replace")


def _num(s: str) -> float | None:
    try:
        return float(s.replace(",", "."))
    except (ValueError, AttributeError):
        return None


def _slug(s: str) -> str:
    return re.sub(r"\W+", "_", s.lower()).strip("_")


def _section(tables: Tables, title: str) -> list[list[str]]:
    """Rows of the first table whose section title starts with `title`."""
    return next((rows for t, rows in tables if t.startswith(title)), [])


def parse_summary(html: str, tables: Tables) -> dict:
    """Header block (counts, adjustment, testing) and variance component analysis."""
    raw: dict[str, str] = {}
    m = re.search(
        r'class="MOVE3Header">([^<]+)<br>(\d{2}-\d{2}-\d{4} \d{2}:\d{2}:\d{2})</p>\s*<br>\s*<p>([^<]*)',
        html,
    )
    summary: dict = {}
    if m:  # third line, e.g. "3D free network -- Projection : None -- Ellipsoid : WGS 84"
        summary = {
            "project": m.group(1).strip(),
            "datetime": m.group(2),
            "model": m.group(3).strip(),
        }

    block, counts = "", {}
    for title, rows in tables:
        if title:  # the header tables come before the first collapsible section
            break
        for r in rows:
            if len(r) == 1 and r[0].isupper():
                block = r[0]
            elif len(r) >= 2 and r[0]:
                key = f"{block} total" if r[0] == "Total" else r[0]
                raw[key] = r[1]
                if len(r) > 2 and r[2] in RESULTS:
                    raw[f"{key} result"] = r[2]
                if block in ("STATIONS", "OBSERVATIONS", "UNKNOWNS"):
                    counts[key] = block
                if m2 := re.match(r"\((\d+) baselines?\)", r[2] if len(r) > 2 else ""):
                    summary["n_baselines"] = int(m2.group(1))

    for key, val in raw.items():
        if key in SUMMARY_NAMES:
            summary[SUMMARY_NAMES[key]] = _num(val)
        elif key in counts and not key.endswith("total"):
            summary[f"n_{_slug(counts[key])}_{_slug(key)}"] = _num(val)
    for test, name in (("F-test", "F"), ("Chi-Square Test", "chi2")):
        summary[f"{name}_result"] = raw.get(f"{test} result")
    conf = next((k for k in raw if k.startswith("Chi-Square Test (")), None)
    summary["chi2_confidence"] = _num(re.search(r"\(([\d.]+)%\)", conf)[1]) if conf else None

    for r in _section(tables, "VARIANCE COMPONENT ANALYSIS")[1:]:
        if len(r) >= 3:
            summary[f"var_{_slug(r[0])}"], summary[f"red_{_slug(r[0])}"] = _num(r[1]), _num(r[2])
    return summary


def parse_points(tables: Tables) -> pd.DataFrame:
    """Adjusted coordinates with standard deviations, merged with the absolute standard ellipses."""
    rows, station = [], None
    for r in _section(tables, "ADJUSTED COORDINATES")[1:]:
        if len(r) < 6:
            continue
        station = r[0] or station  # the station name is blank after its first component
        rows.append(
            {"station": station, "comp": COORD_NAMES.get(r[1], _slug(r[1]).upper()),
             "value": _num(r[2]), "known": r[3] == "*", "corr": _num(r[4]), "sd": _num(r[5])}
        )  # fmt: skip
    if not rows:
        return pd.DataFrame()
    coords = pd.DataFrame(rows)
    order = coords.station.unique()
    wide = coords.pivot(index="station", columns="comp", values=["value", "sd", "corr"])
    wide.columns = [c if v == "value" else f"{c}_{v}" for v, c in wide.columns]
    wide["known"] = coords.groupby("station").known.any()
    ell = [
        {"station": r[0], "ell_A": _num(r[1]), "ell_B": _num(r[2]), "ell_AB": _num(r[4]),
         "ell_phi_gon": _num(r[6]), "sd_H_ell": _num(r[7])}
        for r in _section(tables, "ABSOLUTE STANDARD ELLIPSES")[1:]
        if len(r) >= 8
    ]  # fmt: skip
    if ell:
        wide = wide.join(pd.DataFrame(ell).set_index("station"))
    return wide.loc[order].reset_index()


def parse_obs_tests(tables: Tables) -> pd.DataFrame:
    """TEST OF OBSERVATIONS (MDB, MDBn, redundancy [%], BNR, w-test) plus adjusted residuals."""
    rows = []
    for r in _section(tables, "TEST OF OBSERVATIONS")[1:]:
        if len(r) < 9 or r[0] not in OBS_TYPES:
            continue
        rows.append(
            {"code": r[0], "type": OBS_TYPES[r[0]], "station": r[1], "target": r[2],
             "MDB": _num(r[3]), "MDB_unit": r[4], "MDBn": _num(r[5]), "red_pct": _num(r[6]),
             "BNR": _num(r[7]), "w_test": _num(r[8]), "est_err": _num(r[9]) if len(r) > 9 else None,
             "t_test": _num(r[10]) if len(r) > 10 else None}
        )  # fmt: skip
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # same observations, same order, in ADJUSTED OBSERVATIONS (repeated baselines get a counter)
    adj = pd.DataFrame(
        [
            {"code": r[0], "station": r[1], "target": r[2], "adj_obs": _num(r[3]),
             "resid": _num(r[4]), "resid_enh": _num(r[5]), "sd_adj": _num(r[6])}
            for r in _section(tables, "ADJUSTED OBSERVATIONS")[1:]
            if len(r) >= 7 and r[0] in OBS_TYPES
        ]
    )  # fmt: skip
    if adj.empty:
        return df
    key = ["code", "station", "target"]
    df["_n"], adj["_n"] = df.groupby(key).cumcount(), adj.groupby(key).cumcount()
    return df.merge(adj, on=[*key, "_n"], how="left").drop(columns="_n")


def read_move3_report(path: Path | str) -> dict:
    """Parse one report into {'summary': dict, 'points': DataFrame, 'obs_tests': DataFrame}."""
    html = read_html(path)
    p = _Tables()
    p.feed(html)
    obs = parse_obs_tests(p.tables)
    summary = parse_summary(html, p.tables)
    if not obs.empty and summary.get("w_crit") is not None:
        summary["n_rejected"] = int((obs.w_test.abs() > summary["w_crit"]).sum())
        summary["max_abs_w"] = obs.w_test.abs().max()
        summary["min_red_pct"] = obs.red_pct.min()
    return {"summary": summary, "points": parse_points(p.tables), "obs_tests": obs}


def read_move3_folder(folder: Path | str) -> dict[str, pd.DataFrame]:
    """Parse every ``*.out*.html`` under `folder` into summary, points and obs_tests tables.

    Each table has the columns ``file`` (relative path) and ``run`` (N of ``.outN.html``) first.
    """
    folder = Path(folder)
    summaries, points, tests = [], [], []
    for f in sorted(folder.glob("**/*.out*.html")):
        rep = read_move3_report(f)
        run = re.search(r"\.out(\d+)\.html$", f.name, flags=re.IGNORECASE)
        key = {"file": str(f.relative_to(folder)), "run": int(run[1]) if run else None}
        summaries.append({**key, **rep["summary"]})
        if not rep["points"].empty:
            points.append(rep["points"].assign(**key))
        if not rep["obs_tests"].empty:
            tests.append(rep["obs_tests"].assign(**key))
    out = {
        "summary": pd.DataFrame(summaries),
        "points": pd.concat(points, ignore_index=True) if points else pd.DataFrame(),
        "obs_tests": pd.concat(tests, ignore_index=True) if tests else pd.DataFrame(),
    }
    first = ["file", "run"]
    return {
        k: df[first + [c for c in df.columns if c not in first]] if not df.empty else df
        for k, df in out.items()
    }
