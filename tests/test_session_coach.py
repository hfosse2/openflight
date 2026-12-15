"""Session coach: shot loading, insight generation, trend logic, CLI."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ANALYSIS = _REPO_ROOT / "scripts" / "analysis"
if str(_ANALYSIS) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS))

import session_coach as sc  # noqa: E402


def _shot(**kw) -> dict:
    base = {
        "shot_number": None,
        "club": None,
        "ball_speed": None,
        "club_speed": None,
        "smash": None,
        "launch_h": None,
        "spin": None,
        "carry": None,
        "lateral": None,
    }
    base.update(kw)
    return base


def _write_session(path: Path, entries: list) -> None:
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")


# -----------------------------------------------------------------
# Loading
# -----------------------------------------------------------------


def test_load_shots_extracts_and_falls_back(tmp_path: Path) -> None:
    session = tmp_path / "s.jsonl"
    _write_session(
        session,
        [
            {
                "type": "shot_detected",
                "data": {
                    "shot_number": 1,
                    "club": "driver",
                    "ball_speed_mph": 150.0,
                    "carry_spin_adjusted": 270.0,
                },
            },
            {"type": "ignored", "data": {}},
            {
                "type": "shot_detected",
                "data": {
                    "shot_number": 2,
                    "club": "driver",
                    "ball_speed_mph": 145.0,
                    "total_yards": 260.0,
                },
            },
        ],
    )
    shots = sc.load_shots(session)
    assert len(shots) == 2
    assert shots[0]["carry"] == 270.0
    assert shots[1]["carry"] == 260.0  # total_yards fallback


# -----------------------------------------------------------------
# Math helpers
# -----------------------------------------------------------------


def test_slope() -> None:
    assert sc._slope([0, 1, 2], [0, 2, 4]) == 2.0
    assert sc._slope([0, 1], [1, 1]) == 0.0
    assert sc._slope([0], [1]) is None


# -----------------------------------------------------------------
# Insights
# -----------------------------------------------------------------


def test_insights_omitted_without_data() -> None:
    # A single shot with nothing recorded: only the summary survives.
    insights = sc.build_insights([_shot()])
    assert len(insights) == 1
    assert "Summary" in insights[0]


def test_insights_full_set() -> None:
    shots = [
        _shot(
            club="driver",
            ball_speed=150.0 + i,
            carry=250.0 + i * 2,
            lateral=1.0,
            smash=1.45,
            spin=2500,
            launch_h=0.5,
            shot_number=i + 1,
        )
        for i in range(10)
    ]
    text = "\n".join(sc.build_insights(shots))
    for expected in (
        "Summary",
        "Carry trend",
        "Dispersion",
        "Direction",
        "Smash consistency",
        "Spin consistency",
        "Best shot",
    ):
        assert expected in text


def test_trend_direction_labels() -> None:
    rising = [_shot(carry=200.0 + i * 5, shot_number=i + 1) for i in range(8)]
    assert "warm-up" in "\n".join(sc.build_insights(rising))
    falling = [_shot(carry=300.0 - i * 5, shot_number=i + 1) for i in range(8)]
    assert "fatigue" in "\n".join(sc.build_insights(falling))


def test_per_club_breakdown() -> None:
    shots = [
        _shot(club="driver", ball_speed=150.0, carry=270.0, shot_number=1),
        _shot(club="7-iron", ball_speed=120.0, carry=165.0, shot_number=2),
    ]
    text = "\n".join(sc.build_insights(shots))
    assert "Per club" in text
    assert "driver" in text and "7-iron" in text


# -----------------------------------------------------------------
# CLI
# -----------------------------------------------------------------


def test_main_end_to_end(tmp_path: Path) -> None:
    session = tmp_path / "s.jsonl"
    _write_session(
        session,
        [
            {
                "type": "shot_detected",
                "data": {
                    "shot_number": i + 1,
                    "club": "driver",
                    "ball_speed_mph": 150.0,
                    "carry_spin_adjusted": 250.0 + i,
                    "lateral_yards": 1.0,
                    "smash_factor": 1.45,
                    "spin_rpm": 2500,
                    "launch_angle_horizontal": 0.5,
                },
            }
            for i in range(10)
        ],
    )
    out = tmp_path / "insights.json"
    rc = sc.main(["--session", str(session), "--json", str(out)])
    assert rc == 0
    assert len(json.loads(out.read_text())["insights"]) > 0


def test_main_missing_session_exit_2(tmp_path: Path) -> None:
    assert sc.main(["--session", str(tmp_path / "nope.jsonl")]) == 2


def test_main_empty_session_exit_2(tmp_path: Path) -> None:
    session = tmp_path / "empty.jsonl"
    session.write_text("", encoding="utf-8")
    assert sc.main(["--session", str(session)]) == 2
