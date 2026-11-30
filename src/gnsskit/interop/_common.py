"""Helpers shared by the writers of the interop module."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from ..static.baseline import BaselineResult, read_baselines

CRLF = "\r\n"  # MOVE3 and StarNet are Windows programs: use CRLF line endings
MAX_NAME_LEN = 16  # station names (MOVE3 spec 1.1); applied to every writer


def prepare_baselines(
    baselines: Sequence[BaselineResult] | Path | str, rename: Mapping[str, str] | None
) -> list[BaselineResult]:
    """Load baselines from a CSV if needed, rename stations and validate the names."""
    bls = read_baselines(baselines) if isinstance(baselines, (str, Path)) else list(baselines)
    if not bls:
        raise ValueError("no baselines to export")
    rename = rename or {}
    bls = [
        replace(b, base=rename.get(b.base, b.base), rover=rename.get(b.rover, b.rover)) for b in bls
    ]
    for name in {n for b in bls for n in (b.base, b.rover)}:
        if len(name) > MAX_NAME_LEN or "  " in name or " " in name.strip():
            raise ValueError(
                f"invalid MOVE3 station name {name!r}: max {MAX_NAME_LEN} characters, no spaces"
            )
    return bls
