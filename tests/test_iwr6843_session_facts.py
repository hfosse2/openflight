"""Tests for openflight.iwr6843.session_facts."""

from __future__ import annotations

import json
from pathlib import Path

from openflight.iwr6843.session_facts import (
    TriggerCounts,
    index_by_shot,
    is_practice_swing,
    load_entries,
    trigger_counts,
)


def write_jsonl(tmp_path, lines: str) -> Path:
    path = tmp_path / "session.jsonl"
    path.write_text(lines, encoding="utf-8")
    return path


class TestLoadEntries:
    def test_returns_entries_and_malformed_count(self, tmp_path):
        path = write_jsonl(
            tmp_path,
            json.dumps({"type": "session_start"})
            + "\n"
            + "not json{\n"
            + "\n"
            + json.dumps([1, 2, 3])
            + "\n"
            + json.dumps({"type": "shot_detected"})
            + "\n",
        )
        entries, malformed = load_entries(path)
        assert [entry["type"] for entry in entries] == ["session_start", "shot_detected"]
        assert malformed == 2

    def test_empty_file(self, tmp_path):
        entries, malformed = load_entries(write_jsonl(tmp_path, ""))
        assert entries == []
        assert malformed == 0


class TestIndexByShot:
    def test_indexes_one_type_last_wins_dups_counted(self):
        entries = [
            {"type": "iwr6843_capture", "shot_number": 1, "which": "first"},
            {"type": "shot_detected", "shot_number": 1},
            {"type": "iwr6843_capture", "shot_number": 1, "which": "last"},
            {"type": "iwr6843_capture", "shot_number": 2},
        ]
        index, duplicates = index_by_shot(entries, "iwr6843_capture")
        assert index[1]["which"] == "last"
        assert index[2]["shot_number"] == 2
        assert duplicates == 1
        assert 1 in index and 2 in index

    def test_missing_type_is_empty(self):
        index, duplicates = index_by_shot([{"type": "shot_detected"}], "iwr6843_capture")
        assert index == {}
        assert duplicates == 0


def trigger(accepted: bool, trigger_type: str = "iwr6843", reason: str = "") -> dict:
    return {
        "type": "trigger_event",
        "accepted": accepted,
        "trigger_type": trigger_type,
        "reason": reason,
    }


class TestTriggerCounts:
    def test_outcomes_types_and_reasons(self):
        entries = [
            trigger(True),
            trigger(True, trigger_type="sound"),
            trigger(False, reason="no ball flight"),
            {"type": "shot_detected", "shot_number": 1},
        ]
        counts = trigger_counts(entries)
        assert counts == TriggerCounts(
            total=3,
            accepted=2,
            rejected=1,
            by_type={"iwr6843": 2, "sound": 1},
            reject_reasons={"no ball flight": 1},
        )

    def test_missing_fields_get_labels(self):
        entries = [
            {"type": "trigger_event", "accepted": False},
            {"type": "trigger_event", "accepted": True},
        ]
        counts = trigger_counts(entries)
        assert counts.total == 2
        assert counts.accepted == 1
        assert counts.rejected == 1
        assert counts.by_type == {"unknown": 2}
        assert counts.reject_reasons == {"unspecified": 1}

    def test_no_triggers_is_zeros(self):
        counts = trigger_counts([{"type": "shot_detected"}])
        assert counts == TriggerCounts()


class TestIsPracticeSwing:
    def test_shot_flag_or_capture_no_ball_decision(self):
        """The kiosk's shot-level flag and the board's no-ball decision on
        the capture both mark a practice swing. The capture source matters
        when --iwr6843-no-ball-practice is off and the shot flag stays unset."""
        assert is_practice_swing({"practice_swing": True}, {}) is True
        assert is_practice_swing({"practice_swing": False}, {"no_ball": {"practice_swing": True}})
        assert is_practice_swing({}, {"no_ball": {"practice_swing": True}}) is True
        assert is_practice_swing({"practice_swing": True}, {"no_ball": {"practice_swing": False}})

    def test_absent_or_malformed_sources_are_not_practice(self):
        assert is_practice_swing({}, {}) is False
        assert is_practice_swing({"practice_swing": False}, {}) is False
        assert is_practice_swing({}, {"no_ball": None}) is False
        assert is_practice_swing({}, {"no_ball": "garbage"}) is False
        assert is_practice_swing({}, {"no_ball": {"practice_swing": None}}) is False
