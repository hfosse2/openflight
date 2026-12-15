"""Camera-metrics validation harness (C2): synthetic pairing + tolerance gates.

The harness reuses compare_trackman's loaders, so the fixtures here are a
minimal OpenFlight JSONL session log and a minimal TrackMan-shaped CSV —
enough to exercise pairing, the good-pairs-only rule, per-metric deltas, the
quality-gate audit, and the CI exit code without any hardware or real session.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ANALYSIS = _REPO_ROOT / "scripts" / "analysis"
if str(_ANALYSIS) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS))

import validate_camera_metrics as vcm  # noqa: E402

CSV_HEADER = [
    "Club",
    "Shot Number",
    "Ball Speed",
    "Club Speed",
    "Launch Direction",
    "Attack Angle",
    "Club Path",
]


def write_session(path: Path, shots: list[dict]) -> None:
    lines = []
    for i, shot in enumerate(shots):
        entry = {
            "ts": f"2026-05-18T12:00:{i:02d}.000000",
            "type": "shot_detected",
            "shot_number": i + 1,
            "club": "7-iron",
            "ball_speed_mph": 145.0,
            "club_speed_mph": 90.0,
            **shot,
        }
        lines.append(json.dumps(entry))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_trackman(path: Path, rows: list[list]) -> None:
    content = ",".join(CSV_HEADER) + "\n"
    for i, row in enumerate(rows):
        # Shot Number is authoritative for pairing order when the CSV has no
        # timestamps; renumber by position so fixtures cannot drift.
        numbered = list(row)
        numbered[1] = i + 1
        content += ",".join(str(value) for value in numbered) + "\n"
    path.write_text(content, encoding="utf-8")


def tm_row(launch_dir: float, attack: float, club_path: float, ball: float = 145.0) -> list:
    return ["7-iron", 1, ball, 90.0, launch_dir, attack, club_path]


def run(tmp_path: Path, session_shots: list[dict], tm_rows: list[list], extra_args: list[str] | None = None):
    session = tmp_path / "session.jsonl"
    trackman = tmp_path / "trackman.csv"
    report = tmp_path / "report.json"
    write_session(session, session_shots)
    write_trackman(trackman, tm_rows)
    args = [
        "--session", str(session),
        "--trackman", str(trackman),
        "--json", str(report),
        *(extra_args or []),
    ]
    rc = vcm.main(args)
    result = json.loads(report.read_text(encoding="utf-8"))
    return rc, result


class TestWithinTolerance:
    def test_clean_session_passes(self, tmp_path):
        shots = [
            {
                "experimental_camera_horizontal_deg": 1.0,
                "experimental_fused_attack_angle_deg": -1.0,
                "experimental_fused_club_path_deg": 0.5,
                "experimental_camera_horizontal_status": "camera_assisted_experimental_agreement",
                "experimental_fused_status": "chained_high",
            },
            {
                "experimental_camera_horizontal_deg": 2.0,
                "experimental_fused_attack_angle_deg": 1.0,
                "experimental_fused_club_path_deg": -0.5,
                "experimental_camera_horizontal_status": "camera_assisted_experimental_agreement",
                "experimental_fused_status": "chained_experimental",
            },
        ]
        rows = [tm_row(0.5, -2.0, 2.0), tm_row(1.5, -0.5, 1.0)]

        rc, result = run(tmp_path, shots, rows)

        assert rc == 0
        assert result["pairs_good"] == 2
        for key in ("horizontal", "attack", "path"):
            assert result["metrics"][key]["status"] == "pass", key
        assert result["status_audit"]["horizontal"] == {
            "camera_assisted_experimental_agreement": 2
        }

    def test_declined_camera_is_audited_not_failed(self, tmp_path):
        shots = [
            {
                # The camera withheld; only the radar value stands. There is
                # nothing to compare, and that must not fail the run.
                "launch_angle_horizontal": 1.2,
                "experimental_camera_horizontal_status": (
                    "camera_withheld_fallback_iwr:withheld_jackknife_instability"
                ),
                "experimental_fused_status": "rejected_no_stable_clubhead",
            },
        ]
        rows = [tm_row(0.5, -2.0, 2.0)]

        rc, result = run(tmp_path, shots, rows)

        assert rc == 0
        assert result["metrics"]["horizontal"]["status"] == "no-data"
        assert result["metrics"]["horizontal"]["camera_absent"] == 1
        assert result["status_audit"]["delivery"] == {"rejected_no_stable_clubhead": 1}

    def test_session_without_any_camera_data_passes(self, tmp_path):
        shots = [{}, {}]
        rows = [tm_row(0.5, -2.0, 2.0), tm_row(1.0, -1.0, 1.0)]

        rc, result = run(tmp_path, shots, rows)

        assert rc == 0
        assert all(result["metrics"][k]["status"] == "no-data" for k in ("horizontal", "attack", "path"))
        assert result["status_audit"]["horizontal"] == {"absent": 2}


class TestViolations:
    def test_attack_angle_out_of_tolerance_fails(self, tmp_path):
        shots = [{"experimental_camera_horizontal_deg": 1.0, "experimental_fused_attack_angle_deg": 0.0}]
        rows = [tm_row(0.5, 5.0, 2.0)]

        rc, result = run(tmp_path, shots, rows)

        assert rc == 1
        assert result["metrics"]["attack"]["status"] == "fail"
        assert result["metrics"]["attack"]["violations"] == [-5.0]
        # The camera produced no club-path value for this shot.
        assert result["metrics"]["path"]["camera_absent"] == 1

    def test_tolerance_flag_can_absolve_a_borderline_delta(self, tmp_path):
        shots = [{"experimental_fused_attack_angle_deg": 0.0}]
        rows = [tm_row(0.5, 2.5, 2.0)]

        rc_default, _ = run(tmp_path, shots, rows)
        rc_relaxed, _ = run(tmp_path, shots, rows, extra_args=["--attack-tol", "3"])

        assert rc_default == 1
        assert rc_relaxed == 0

    def test_ball_speed_mismatch_pairs_are_excluded(self, tmp_path):
        # The TrackMan ball speed is 15 mph away: pair_shots flags the pair as
        # a mismatch, and a mispair must never contribute camera deltas.
        shots = [{"experimental_camera_horizontal_deg": 1.0}]
        rows = [tm_row(0.5, -2.0, 2.0, ball=160.0)]

        rc, result = run(tmp_path, shots, rows)

        assert rc == 0
        assert result["pairs_good"] == 0
        assert result["metrics"]["horizontal"]["status"] == "no-data"


class TestReport:
    def test_format_report_covers_metrics_and_audit(self, tmp_path):
        shots = [{"experimental_fused_status": "chained_high", "experimental_fused_club_path_deg": 0.5}]
        rows = [tm_row(0.5, -2.0, 1.0)]

        _rc, result = run(tmp_path, shots, rows)
        text = vcm.format_report(result)

        assert "Camera metrics validation" in text
        assert "Camera club path" in text
        assert "Quality-gate audit" in text
        assert "chained_high ×1" in text