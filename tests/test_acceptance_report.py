"""Tests for scripts/analysis/acceptance_report.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from openflight.iwr6843 import reference_build as rb

SCRIPT = Path(__file__).parents[1] / "scripts" / "analysis" / "acceptance_report.py"

T0 = datetime(2026, 12, 10, 19, 0, 0)  # oracle UTC of shot 1
SKEW_S = 3795.0  # Pi local minus oracle UTC

HEADER = (
    "Shot number,Date,Classification,Club type,Club name,Carry,Club speed,Ball speed,"
    "Horizontal Launch Angle,Vertical Launch angle,Backspin,Club path,Angle of attack"
)


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("acceptance_report", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def swingsync(path: Path, shots: list[tuple]) -> Path:
    """shots: (number, utc_iso, club, ball, club_speed, hla_cell, vla_cell)."""
    lines = [HEADER, ",,,,,[m],[mph],[mph],[°],[°],[rpm],[°],[°]"]
    for number, utc, club, ball, club_speed, hla, vla in shots:
        lines.append(
            f"{number},{utc},Fade,{club},,150.0,{club_speed},{ball},{hla},{vla},6000,2.0°,-3.0"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def session_log(path: Path, shots: list[dict], *, triggers: int = 0) -> Path:
    """shots: number, seconds (oracle clock), ball, plus optional log fields."""
    entries = []
    for shot in shots:
        stamp = (T0 + timedelta(seconds=shot["seconds"] + SKEW_S)).isoformat()
        entries.append(
            {
                "type": "shot_detected",
                "shot_number": shot["number"],
                "timestamp": stamp,
                "ball_speed_raw_mph": shot["ball"],
                "club_speed_mph": 80.0,
                "launch_angle_vertical": shot.get("vla", 19.3),
                "launch_angle_horizontal": shot.get("hla", -1.0),
                "launch_angle_vertical_source": shot.get("vla_source"),
                "launch_angle_horizontal_source": shot.get("hla_source"),
                "angle_source": "estimated",
                "club": "7-iron",
                "practice_swing": shot.get("practice", False),
                "iwr6843_onboard": shot.get("onboard", {"verdict": "partial", "ball_points": 3}),
            }
        )
        if shot.get("capture"):
            entries.append(
                {
                    "type": "iwr6843_capture",
                    "shot_number": shot["number"],
                    "capture_path": shot.get("capture_path", f"/l3dumps/{shot['capture']}"),
                    "capture_bytes": shot.get("capture_bytes", 1000),
                    "capture_error": shot.get("capture_error"),
                    "fire_record": {"source": "range", "cause": "none", "tee_bin": 36},
                    "measurement": {
                        "status": shot.get("lcmf_status"),
                        "launch_angle_deg": shot.get("lcmf"),
                        "horizontal_deg": shot.get("host_hla"),
                        "horizontal_status": shot.get("host_hla_status"),
                        "components_deg": {},
                    },
                }
            )
    for i in range(triggers):
        accepted = i < triggers - 1
        entries.append(
            {
                "type": "trigger_event",
                "trigger_type": "sound",
                "accepted": accepted,
                "reason": None if accepted else "no ball",
            }
        )
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


# One cohort exercising every accounting branch: a fully published shot, an
# estimated shot with an invalid dump, a shot missing its oracle HLA, a
# practice swing with no capture, and an unpaired oracle shot.
SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "capture": "x_001.l3dump",
        "vla_source": "radar",
        "hla_source": "radar",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 15.0, "implausible": False, "fallback": False},
                "horizontal_launch": {"value": -1.0, "implausible": False, "fallback": False},
            },
        },
        "lcmf_status": "accepted",
        "lcmf": 17.0,
        "host_hla": -0.5,
        "host_hla_status": "hlcmf_v1_accepted",
    },
    {
        "number": 2,
        "seconds": 20,
        "ball": 88.0,
        "capture": "x_002.l3dump",
        "vla_source": "estimated",
        "hla_source": "estimated",
        "capture_error": "short payload",
        "lcmf_status": "hlcmf_v1_low_coherence",
        "lcmf": None,
    },
    {
        "number": 3,
        "seconds": 40,
        "ball": 102.0,
        "capture": "x_003.l3dump",
        "vla_source": "radar",
        "hla_source": "camera",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 16.0, "implausible": False, "fallback": True},
                "horizontal_launch": {"value": -2.0, "implausible": False, "fallback": False},
            },
        },
    },
    {
        "number": 4,
        "seconds": 80,
        "ball": 70.0,
        "practice": True,
    },
]

ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "1.0 R", "18.0"),
    (2, "2026-12-10T19:00:20.000Z", "7 Iron", 95.0, 70.0, "2.5 L", "14.0"),
    # Shot 3's HLA cell is blank: a missing oracle value, not a radar failure.
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "", "16.0"),
    # Shot 4's oracle shot never pairs with a session shot.
    (4, "2026-12-10T19:01:00.000Z", "7 Iron", 88.0, 66.0, "0.5 R", "12.0"),
]


def cohort(tool, tmp_path):
    """The fixture session and oracle, paired, as one report dict."""
    session = session_log(tmp_path / "session_x.jsonl", SHOTS, triggers=5)
    oracle = swingsync(tmp_path / "swingsync.csv", ORACLE)
    return tool.build_report(session, oracle, match_window_s=3.0)


class TestPairingAndFunnel:
    def test_pairing_and_funnel_counts(self, tool, tmp_path):
        report = cohort(tool, tmp_path)
        assert report["pairing"]["paired"] == 3
        assert report["pairing"]["unpaired_session"] == 1
        assert report["pairing"]["unpaired_oracle"] == 1
        assert report["funnel"] == {
            "reference_shots": 4,
            "ops_shots": 4,
            "triggers_total": 5,
            "triggers_accepted": 4,
            "triggers_rejected": 1,
            "matched_captures": 3,
            "valid_full_dumps": 2,
        }

    def test_reference_shot_records_cover_all_three_categories(self, tool, tmp_path):
        entries, _ = tool.load_entries(session_log(tmp_path / "s.jsonl", SHOTS))
        captures, _ = tool.index_by_shot(entries, "iwr6843_capture")
        shots, _ = tool.rb.load_session(tmp_path / "s.jsonl")
        oracle = tool.rb.load_swingsync(swingsync(tmp_path / "o.csv", ORACLE))
        pairing = tool.rb.pair_by_clock(shots, oracle, match_window_s=3.0)
        records = tool.reference_shot_records(pairing)
        paired = [r for r in records if r.paired]
        unpaired_session = [r for r in records if not r.paired and r.practice_swing]
        unpaired_oracle = [r for r in records if not r.paired and not r.practice_swing]
        assert len(paired) == 3
        assert len(unpaired_session) == 1
        assert unpaired_session[0].vla_deg is None  # no oracle value: missing oracle
        assert len(unpaired_oracle) == 1
        assert unpaired_oracle[0].vla_deg == 12.0
        assert unpaired_oracle[0].displayed_vla_source is None
        published = [r for r in paired if r.displayed_vla_source == "radar"]
        assert len(published) == 2

    def test_ops_shot_records_capture_validity(self, tool):
        def shot(number: int, logged: dict) -> rb.SessionShot:
            return rb.SessionShot(
                session_id="s",
                number=number,
                time_local=T0,
                ball_speed_mph=100.0,
                capture=None,
                tee_bin=None,
                logged=logged,
            )

        captures = {
            1: {"capture_error": None, "capture_bytes": 1000, "capture_path": "/x/a.l3dump"},
            2: {"capture_error": "short payload", "capture_bytes": 500, "capture_path": "/x/b"},
            3: {"capture_error": None, "capture_bytes": 0, "capture_path": "/x/c"},
            4: {"capture_error": None, "capture_bytes": 1000, "capture_path": None},
        }
        shots = [
            shot(1, {"onboard_vla_accepted": True}),
            shot(2, {}),
            shot(3, {}),
            shot(4, {}),
            shot(5, {}),
        ]
        records = tool.ops_shot_records(shots, captures)
        assert [r.capture_present for r in records] == [True, True, True, True, False]
        assert [r.capture_valid for r in records] == [True, False, False, False, False]
        assert records[0].onboard_vla_accepted is True
        assert records[1].host_hla_accepted is False


class TestEndToEndCoverage:
    def test_eligible_published_and_missing_oracle(self, tool, tmp_path):
        end = cohort(tool, tmp_path)["end_to_end"]
        assert end["practice_excluded"] == 1
        # VLA: shots 1-3 plus the unpaired oracle shot are eligible; the
        # estimated and camera-free radar sources publish two of them.
        assert end["vla"]["eligible"] == 4
        assert end["vla"]["published"] == 2
        assert end["vla"]["missing_oracle"] == 0
        assert end["vla"]["ratio"] == pytest.approx(0.5)
        # HLA: shot 3's oracle cell is blank; only shot 1 displays radar.
        assert end["hla"]["eligible"] == 3
        assert end["hla"]["published"] == 1
        assert end["hla"]["missing_oracle"] == 1
        assert end["hla"]["ratio"] == pytest.approx(1 / 3)

    def test_empty_oracle_gives_none_ratios(self, tool, tmp_path):
        session = session_log(tmp_path / "session_y.jsonl", SHOTS)
        oracle = swingsync(tmp_path / "empty.csv", [])
        report = tool.build_report(session, oracle, match_window_s=3.0)
        assert report["funnel"]["reference_shots"] == 0
        assert report["end_to_end"]["vla"]["ratio"] is None
        assert report["end_to_end"]["hla"]["ratio"] is None
        # Valid-capture coverage is oracle-independent: the valid dumps exist
        # even with no oracle to pair against.
        assert report["valid_capture"]["valid_dumps"] == 2


class TestValidCaptureCoverage:
    def test_accepted_over_valid_dumps(self, tool, tmp_path):
        valid = cohort(tool, tmp_path)["valid_capture"]
        assert valid["valid_dumps"] == 2  # shots 1 and 3; shot 2's dump is short
        # Shot 1 accepts everything; shot 3's onboard VLA is a tee fallback
        # and its host measurement was never logged (--debug off).
        assert valid["onboard_vla"]["accepted"] == 1
        assert valid["onboard_hla"]["accepted"] == 2
        assert valid["host_vla"]["accepted"] == 1
        assert valid["host_hla"]["accepted"] == 1
        assert valid["onboard_vla"]["ratio"] == pytest.approx(0.5)
        assert valid["onboard_hla"]["ratio"] == pytest.approx(1.0)


class TestMain:
    def test_prints_report_and_writes_json(self, tool, tmp_path, capsys):
        session = session_log(tmp_path / "session_z.jsonl", SHOTS, triggers=5)
        oracle = swingsync(tmp_path / "swingsync.csv", ORACLE)
        out = tmp_path / "report.json"
        assert tool.main([str(session), "--trackman", str(oracle), "--json", str(out)]) == 0
        printed = capsys.readouterr().out
        assert "acceptance report" in printed
        assert "end-to-end coverage" in printed
        assert "valid full dumps" in printed
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["funnel"]["valid_full_dumps"] == 2
        assert data["triggers"]["total"] == 5

    def test_missing_session_file_reports_error(self, tool, tmp_path, capsys):
        oracle = swingsync(tmp_path / "swingsync.csv", ORACLE)
        rc = tool.main([str(tmp_path / "missing.jsonl"), "--trackman", str(oracle)])
        assert rc == 1
        assert "error" in capsys.readouterr().err
