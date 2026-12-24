"""Shared parsing of kiosk ``session_*.jsonl`` logs for analysis tools.

The session summary and the acceptance report need the same facts out of a
session log: the raw entries, the per-shot index of capture entries, and the
trigger-event counts. This module is that shared foundation; it reports what
the log says and judges nothing about shot quality or coverage.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


def load_entries(path: Path) -> tuple[list[dict], int]:
    """Return (entries, malformed_line_count); unparseable lines are skipped."""
    entries: list[dict] = []
    malformed = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if isinstance(entry, dict):
                entries.append(entry)
            else:
                malformed += 1
    return entries, malformed


def is_practice_swing(shot: dict, capture: dict) -> bool:
    """The shot's practice-swing flag: the kiosk's shot-level flag, or the
    board's no-ball decision recorded on the capture for when
    --iwr6843-no-ball-practice is off and the shot flag stays unset."""
    no_ball = capture.get("no_ball")
    return bool(shot.get("practice_swing")) or bool(
        isinstance(no_ball, dict) and no_ball.get("practice_swing")
    )


def index_by_shot(entries: list[dict], entry_type: str) -> tuple[dict, int]:
    """Index entries of one type by shot_number; the last one wins, dups counted."""
    index: dict = {}
    duplicates = 0
    for entry in entries:
        if entry.get("type") != entry_type:
            continue
        number = entry.get("shot_number")
        if number in index:
            duplicates += 1
        index[number] = entry
    return index, duplicates


@dataclass(frozen=True)
class TriggerCounts:
    """One session's ``trigger_event`` entries, by outcome, type, and reason."""

    total: int = 0
    accepted: int = 0
    rejected: int = 0
    by_type: dict[str, int] = field(default_factory=dict)
    reject_reasons: dict[str, int] = field(default_factory=dict)


def trigger_counts(entries: list[dict]) -> TriggerCounts:
    """Count trigger events: total, accepted, rejected, by trigger type, and
    the rejection reasons. An entry without ``accepted`` counts as rejected;
    a missing type or reason is labelled ``unknown``/``unspecified``."""
    by_type: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    accepted = 0
    for entry in entries:
        if entry.get("type") != "trigger_event":
            continue
        by_type[entry.get("trigger_type") or "unknown"] += 1
        if entry.get("accepted"):
            accepted += 1
        else:
            reasons[entry.get("reason") or "unspecified"] += 1
    total = sum(by_type.values())
    return TriggerCounts(
        total=total,
        accepted=accepted,
        rejected=total - accepted,
        by_type=dict(by_type),
        reject_reasons=dict(reasons),
    )


__all__ = [
    "TriggerCounts",
    "index_by_shot",
    "is_practice_swing",
    "load_entries",
    "trigger_counts",
]
