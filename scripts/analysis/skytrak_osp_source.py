"""OpenSkyPlus ShotLogFile as a verification reference source.

The OpenSkyPlus fork's ``ShotLogFile`` appends one CSV row per forwarded
shot: measured ball-flight data (SkyTrak photometric: ball speed, launch
angles, spin components, spin axis, club head speed) plus *estimated* club
metrics from the GSPro4OSP constants (loft, lie, face, path, vert impact).

Only the measured columns are a reference. The estimated ones are
approximations of the same quantities OpenFlight measures independently,
so comparing against them would be circular — this loader reads measured
columns into canonical ``Shot`` fields and keeps the spin-axis / back /
side spin in ``raw`` for the axis calibration, and drops the estimated
columns entirely.

CLI usage (see validate_skytrak_osp.py for the full flow)::

    uv run python scripts/analysis/validate_skytrak_osp.py \
        --session session_logs/session_X.jsonl \
        --osp shot_log.csv [--json report.json]
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Dict, List, Optional

from compare_trackman import (
    Shot,
    _parse_timestamp,
    _to_float,
    _to_int,
    normalize_club,
)

# Columns the loader requires in the header; without them a CSV cannot be
# paired or attributed at all.
REQUIRED_COLUMNS = ("time", "shot", "club")

# Estimated columns (GSPro4OSP constants, Rela-style approximations). They
# must never become reference values; the loader drops them on the floor.
ESTIMATED_COLUMNS = ("loft", "lie", "face_to_target", "path", "vert_impact")

# GSPro club codes that OpenFlight's club normalizer cannot parse on its own.
_GSPRO_CLUB_ALIASES = {
    "dr": "driver",
    "drv": "driver",
    "pt": "",  # putting mode carries no club data
    "putting": "",
}


def normalize_osp_club(raw: Optional[str], club_map: Optional[Dict[str, str]] = None) -> str:
    """Map a GSPro club code onto OpenFlight's club vocabulary.

    An explicit ``club_map`` (CLI ``--club-map``) wins over the built-in
    alias table; everything else falls through to the shared loose
    normalizer, which already understands "7i" / "7-iron" / "pw" / "sw".
    """
    s = str(raw or "").strip()
    if club_map:
        mapped = club_map.get(s.lower())
        if mapped is not None:
            return normalize_club(mapped)
    lowered = s.lower()
    alias = _GSPRO_CLUB_ALIASES.get(lowered)
    if alias is not None:
        return normalize_club(alias)
    return normalize_club(s)


def load_skytrak_osp(path: Path, club_map: Optional[Dict[str, str]] = None) -> List[Shot]:
    """Load an OpenSkyPlus ShotLogFile CSV into canonical Shot records.

    Raises ``ValueError`` when the header lacks a required column — a CSV
    without them cannot be paired or attributed, and silently producing an
    empty reference would look like "no data" instead of "wrong file".
    """
    path = Path(path)
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ValueError(f"ShotLogFile {path} is missing columns: {missing}")

        shots: List[Shot] = []
        for row in reader:
            club = normalize_osp_club(row.get("club"), club_map)
            if not club:
                # Putting mode / unknown code: no ball data to compare.
                continue
            raw = {
                "back_spin": _to_float(row.get("back_spin")),
                "side_spin": _to_float(row.get("side_spin")),
                "spin_axis_deg": _to_float(row.get("spin_axis")),
            }
            shots.append(
                Shot(
                    source="osp",
                    shot_number=_to_int(row.get("shot")),
                    timestamp=_parse_timestamp(row.get("time")),
                    club=club,
                    ball_speed_mph=_to_float(row.get("ball_mph")),
                    club_speed_mph=_to_float(row.get("head_mph")),
                    launch_angle_vertical=_to_float(row.get("vla")),
                    launch_angle_horizontal=_to_float(row.get("hla")),
                    spin_rpm=_to_float(row.get("total_spin")),
                    raw=raw,
                )
            )
    return shots


def osp_reference_value(
    shot: Shot, field: Optional[str], raw_key: Optional[str]
) -> Optional[float]:
    """The reference value for one metric: a Shot field or a raw column."""
    if raw_key is not None:
        value = shot.raw.get(raw_key)
        return _to_float(value)
    if field is None:
        return None
    return _to_float(getattr(shot, field, None))
