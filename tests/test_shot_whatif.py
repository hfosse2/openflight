"""What-if ballistics sandbox: sweep parsing, base conditions, CLI.

The physics itself is openflight.ballistics (tested separately); these tests
cover the sandbox around it — offset generation, manual/session base merging,
sweep application, and the CLI exit codes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ANALYSIS = _REPO_ROOT / "scripts" / "analysis"
if str(_ANALYSIS) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS))

import shot_whatif as sw  # noqa: E402


def _ns(**kw) -> argparse.Namespace:
    defaults = {"ball_speed": None, "launch": None, "hlaunch": None, "spin": None, "axis": None}
    defaults.update(kw)
    return argparse.Namespace(**defaults)


# -----------------------------------------------------------------
# Sweep offsets
# -----------------------------------------------------------------


def test_sweep_offsets_inclusive() -> None:
    assert sw._sweep_offsets(-500, 500, 250) == [-500.0, -250.0, 0.0, 250.0, 500.0]
    assert sw._sweep_offsets(0, 2, 1) == [0.0, 1.0, 2.0]
    # Reversed bounds are swapped, not dropped.
    assert sw._sweep_offsets(2, -2, 2) == [-2.0, 0.0, 2.0]


def test_sweep_offsets_bad_step() -> None:
    with pytest.raises(SystemExit):
        sw._sweep_offsets(0, 10, 0)


# -----------------------------------------------------------------
# Base conditions
# -----------------------------------------------------------------


def test_base_conditions_manual() -> None:
    lc = sw._base_conditions(_ns(ball_speed=150.0, launch=12.0, spin=2500.0), None)
    assert lc.ball_speed_mph == 150.0
    assert lc.launch_angle_v == 12.0
    assert lc.spin_rpm == 2500.0
    assert lc.launch_angle_h == 0.0
    assert lc.spin_axis_deg == 0.0


def test_base_conditions_session_with_override() -> None:
    data = {
        "ball_speed_mph": 140.0,
        "launch_angle_vertical": 11.0,
        "spin_rpm": 2500.0,
        "launch_angle_horizontal": 1.0,
    }
    lc = sw._base_conditions(_ns(spin=3000.0), data)
    assert lc.ball_speed_mph == 140.0  # from session
    assert lc.spin_rpm == 3000.0  # manual override wins
    assert lc.launch_angle_h == 1.0


def test_base_conditions_missing_required() -> None:
    with pytest.raises(SystemExit):
        sw._base_conditions(_ns(ball_speed=150.0), None)  # no launch, no spin


def test_base_conditions_rejects_zero_speed() -> None:
    with pytest.raises(SystemExit):
        sw._base_conditions(_ns(ball_speed=0.0, launch=12.0, spin=2500.0), None)


# -----------------------------------------------------------------
# CLI
# -----------------------------------------------------------------


def test_main_manual_sweep_json(tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    rc = sw.main(
        [
            "--ball-speed",
            "150",
            "--launch",
            "12",
            "--spin",
            "2500",
            "--sweep",
            "spin",
            "-500",
            "500",
            "250",
            "--json",
            str(out),
        ]
    )
    assert rc == 0
    payload = json.loads(out.read_text())
    assert payload["baseline"]["carry_yd"] > 0
    assert len(payload["sweeps"]["spin"]["results"]) == 5


def test_sweep_zero_offset_matches_baseline(tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    sw.main(
        [
            "--ball-speed",
            "150",
            "--launch",
            "12",
            "--spin",
            "2500",
            "--sweep",
            "spin",
            "0",
            "0",
            "1",
            "--json",
            str(out),
        ]
    )
    payload = json.loads(out.read_text())
    zero = payload["sweeps"]["spin"]["results"][0]
    assert zero["carry_yd"] == payload["baseline"]["carry_yd"]


def test_sweep_physics_responds(tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    sw.main(
        [
            "--ball-speed",
            "150",
            "--launch",
            "12",
            "--spin",
            "2500",
            "--sweep",
            "launch",
            "-3",
            "3",
            "3",
            "--json",
            str(out),
        ]
    )
    apexes = [r["apex_yd"] for r in json.loads(out.read_text())["sweeps"]["launch"]["results"]]
    # Higher launch -> higher apex, monotonically in this range.
    assert apexes == sorted(apexes)
    assert apexes[0] < apexes[-1]


def test_main_unknown_param_exit_2() -> None:
    rc = sw.main(
        [
            "--ball-speed",
            "150",
            "--launch",
            "12",
            "--spin",
            "2500",
            "--sweep",
            "bogus",
            "0",
            "10",
            "1",
        ]
    )
    assert rc == 2


def test_main_missing_required_exit_2() -> None:
    assert sw.main(["--ball-speed", "150"]) == 2


def test_main_session_shot(tmp_path: Path) -> None:
    session = tmp_path / "session.jsonl"
    entry = {
        "ts": "2026-05-18T12:00:00",
        "type": "shot_detected",
        "shot_number": 3,
        "data": {
            "shot_number": 3,
            "club": "driver",
            "ball_speed_mph": 150.0,
            "launch_angle_vertical": 12.0,
            "spin_rpm": 2500.0,
            "launch_angle_horizontal": 1.0,
        },
    }
    session.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    out = tmp_path / "report.json"
    rc = sw.main(
        [
            "--session",
            str(session),
            "--shot",
            "3",
            "--sweep",
            "speed",
            "-5",
            "5",
            "5",
            "--json",
            str(out),
        ]
    )
    assert rc == 0
    assert json.loads(out.read_text())["base"]["ball_speed_mph"] == 150.0
