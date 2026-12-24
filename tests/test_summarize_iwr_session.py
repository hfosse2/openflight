"""Tests for scripts/analysis/summarize_iwr_session.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "analysis" / "summarize_iwr_session.py"


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("summarize_iwr_session", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module by name
    spec.loader.exec_module(module)
    return module


def write_jsonl(path: Path, lines: list[str]) -> Path:
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return path


def entry_line(entry: dict) -> str:
    return json.dumps(entry)


SESSION_START = {
    "ts": "2026-12-23T10:11:12",
    "type": "session_start",
    "session_id": "20261223_101112",
    "start_time": "2026-12-23T10:11:12",
    "radar_port": "/dev/ttyAMA0",
    "firmware_version": "1.0.6",
    "camera_enabled": False,
    "camera_model": None,
    "config": {},
    "mode": "rolling-buffer",
    "trigger_type": "self",
    "session_uuid": "0131224a-9ac0-466a-8900-4e23e578cee5",
    "format_version": 2,
    "app_version": "1.4.0",
}


def onboard_packet(verdict="valid", vla_label="MEASURED", vla_value=12.1):
    return {
        "version": 2,
        "shot_id": 5,
        "verdict": verdict,
        "impact_source": "gate",
        "impact_timestamp_us": 123456,
        "club_points": 9,
        "ball_points": 4,
        "smash": 1.42,
        "impact_fit": {"verdict": "consistent", "no_lock": False},
        "quality": ["ball_locked"],
        "domains": {"club": 0.9, "ball": 0.95, "angle": 0.6, "spin": 0.0},
        "metrics": {
            "vertical_launch": {
                "value": vla_value,
                "confidence": 0.6,
                "label": vla_label,
                "measured": vla_label == "MEASURED",
                "radial_only": False,
                "implausible": False,
                "fallback": False,
                "usable": vla_label != "-",
            },
            "horizontal_launch": {
                "value": None,
                "confidence": 0.0,
                "label": "-",
                "measured": False,
                "radial_only": False,
                "implausible": False,
                "fallback": False,
                "usable": False,
            },
            "ball_speed": {
                "value": 63.5,
                "confidence": 0.95,
                "label": "MEASURED",
                "measured": True,
                "radial_only": True,
                "implausible": False,
                "fallback": False,
                "usable": True,
            },
        },
    }


def shot_entry(
    number,
    *,
    vla_source="radar",
    hla_source="radar",
    onboard=None,
    practice=False,
    club="7i",
):
    return {
        "ts": "2026-12-23T10:12:00",
        "type": "shot_detected",
        "shot_number": number,
        "ball_speed_mph": 142.1,
        "club_speed_mph": 100.2,
        "club_speed_source": "ops",
        "club": club,
        "mode": "rolling-buffer",
        "launch_angle_vertical": 12.3 if vla_source == "radar" else None,
        "launch_angle_vertical_source": vla_source,
        "launch_angle_vertical_confidence": 0.8 if vla_source == "radar" else None,
        "launch_angle_horizontal": -1.2 if hla_source == "radar" else None,
        "launch_angle_horizontal_source": hla_source,
        "launch_angle_horizontal_confidence": 0.7 if hla_source == "radar" else None,
        "practice_swing": practice,
        "iwr6843_onboard": onboard,
        "iwr6843_ops_check": None,
    }


MEASUREMENT = {
    "estimator": "lcmf_v1",
    "status": "accepted",
    "launch_angle_deg": 12.0,
    "raw_angle_deg": 12.4,
    "angle_correction_deg": -0.4,
    "components_deg": {"two8": 12.0},
    "n_snapshots": 12,
    "n_frames": 6,
    "component_std_deg": 0.3,
    "channels_used": ["two8", "four4"],
    "single_channel": False,
    "tracker_quality": "ok",
    "track_speed_mph": 140.0,
    "track_rms_bins": 0.4,
    "track_inliers": 11,
    "track_span_s": 0.03,
    "impact_t_s": 0.02,
    "tdm_sign_used": 1,
    "horizontal_deg": -1.1,
    "horizontal_raw_deg": -1.3,
    "horizontal_confidence": 0.95,
    "horizontal_status": "hlcmf_v1_accepted",
    "effective_tdm_tau_s": 0.001,
    "effective_loop_period_s": 0.001,
}

TRIGGER_AIM = {
    "aim": "measured",
    "dest_source": "fire_record",
    "dest_bin": 36,
    "locked_bin": 36,
    "tape_bin": 36,
    "trigger_bin": 36,
    "follow_lead_bins": 1,
    "offset_m": 0.0,
    "range_bias_m": 0.066,
    "range_correction_m": -0.005,
    "mismatch_bins": 0,
}


def capture_entry(
    number,
    *,
    path="/srv/dumps/shot.l3dump",
    bytes_=733164,
    error=None,
    measurement=MEASUREMENT,
    fire=True,
    aim=TRIGGER_AIM,
    no_ball=None,
):
    return {
        "ts": "2026-12-23T10:12:01",
        "type": "iwr6843_capture",
        "shot_number": number,
        "shot_timestamp": 1.0,
        "trigger_timestamp": 0.9968,
        "trigger_delta_ms": -3.2,
        "capture_path": path,
        "capture_bytes": bytes_,
        "dump_duration_s": 0.048,
        "capture_error": error,
        "ball_speed_source": "ops243",
        "ball_speed_mph": 142.1,
        "measurement": measurement,
        "club_path": None,
        "temperature_report": None,
        "fire_record": {"valid": True, "locked_bin": 36} if fire else None,
        "trigger_aim": aim,
        "no_ball": no_ball,
    }


OPS_CHECK = {
    "type": "iwr_ops_comparison",
    "shot_number": 1,
    "timestamp": "2026-12-23T10:12:02",
    "club": "7i",
    "capture_format": None,
    "verdict": "valid",
    "ops_ball_speed_mph": 142.1,
    "ops_club_speed_mph": 100.2,
    "iwr_ball_speed_mph": 140.0,
    "iwr_ball_confidence": 0.9,
    "iwr_club_speed_mph": 99.0,
    "iwr_club_confidence": 0.8,
    "impact_range_m": 1.6,
    "ball_delta_mph": -2.1,
    "club_delta_mph": -1.2,
    "ball_percent": 0.985,
    "club_percent": 0.988,
    "ball_tolerance_pct": 3.0,
    "club_tolerance_pct": 3.0,
    "ball_agreement": "agree",
    "club_agreement": "agree",
}


def trigger_entry(accepted: bool, trigger_type: str = "iwr6843", reason: str = "") -> dict:
    return {
        "ts": "2026-12-23T10:11:59",
        "type": "trigger_event",
        "trigger_type": trigger_type,
        "accepted": accepted,
        "reason": reason,
        "latency_ms": 0.01,
    }


def three_shot_session_lines():
    return [
        entry_line(SESSION_START),
        entry_line(trigger_entry(True)),
        entry_line(shot_entry(1, onboard=onboard_packet())),
        entry_line(capture_entry(1)),
        entry_line(dict(OPS_CHECK)),
        entry_line(trigger_entry(True)),
        entry_line(
            shot_entry(
                2,
                vla_source="estimated",
                hla_source="estimated",
                onboard=onboard_packet(verdict="partial", vla_label="-", vla_value=None),
            )
        ),
        entry_line(
            capture_entry(
                2,
                path=None,
                bytes_=0,
                error="no capture matched the OPS impact timestamp",
                measurement=None,
                fire=False,
                aim=None,
                no_ball={"verdict": {}, "ops_ball_fits": False, "practice_swing": True},
            )
        ),
        entry_line(trigger_entry(False, reason="no ball flight")),
        entry_line(shot_entry(3, vla_source="estimated", hla_source="estimated")),
    ]


def summarize_lines(tool, tmp_path, lines, name="session_20261223_101112_home.jsonl"):
    path = write_jsonl(tmp_path / name, lines)
    entries, malformed = tool.load_entries(path)
    return tool.summarize_session(path, entries, malformed)


class TestKioskSession:
    def test_counts_and_joined_rows(self, tool, tmp_path):
        report = summarize_lines(tool, tmp_path, three_shot_session_lines())
        assert report["format"] == "kiosk_session"
        assert report["session"]["session_id"] == "20261223_101112"
        counts = report["counts"]
        assert counts["shots"] == 3
        assert counts["practice_swings"] == 1
        assert counts["capture_entries"] == 2
        assert counts["zero_byte_captures"] == 1
        assert counts["triggers_total"] == 3
        assert counts["triggers_accepted"] == 2
        assert counts["triggers_rejected"] == 1
        assert counts["trigger_types"] == {"iwr6843": 3}
        assert counts["trigger_reject_reasons"] == {"no ball flight": 1}
        assert counts["capture_error"] == {
            "none": 1,
            "no capture matched the OPS impact timestamp": 1,
        }
        assert counts["host_vla_status"] == {"accepted": 1, "no_measurement": 2}
        assert counts["host_hla_status"] == {"hlcmf_v1_accepted": 1, "none": 2}
        assert counts["onboard_verdict"] == {"valid": 1, "partial": 1, "no_onboard": 1}
        assert counts["onboard_vla_label"] == {"MEASURED": 1, "-": 1, "none": 1}
        assert counts["displayed_vla_source"] == {"radar": 1, "estimated": 2}
        assert counts["trigger_aim_source"] == {"measured": 1}
        assert counts["ops_ball_agreement"] == {"agree": 1, "none": 2}
        assert counts["fire_records"] == 1

        row1, row2, row3 = report["shots"]
        assert row1["capture"]["path"] == "/srv/dumps/shot.l3dump"
        assert row1["host"]["status"] == "accepted"
        assert row1["host"]["horizontal_status"] == "hlcmf_v1_accepted"
        assert row1["onboard"]["vertical_launch"]["label"] == "MEASURED"
        assert row1["onboard"]["domain_angle_confidence"] == 0.6
        assert row1["capture"]["trigger_aim"]["aim"] == "measured"
        assert row1["ops_check"]["ball_agreement"] == "agree"
        assert row2["host"] is None
        assert row2["capture"]["present"] is True
        assert row2["practice_swing"] is True
        assert row3["capture"]["present"] is False
        assert row3["onboard"] is None

    def test_orphan_capture_row(self, tool, tmp_path):
        lines = [
            entry_line(SESSION_START),
            entry_line(capture_entry(7)),
        ]
        report = summarize_lines(tool, tmp_path, lines)
        counts = report["counts"]
        assert counts["shots"] == 0
        assert counts["orphan_captures"] == 1
        assert len(report["shots"]) == 1
        assert report["shots"][0]["orphan_capture"] is True
        assert report["shots"][0]["shot_number"] == 7
        assert report["shots"][0]["ball_speed_mph"] is None

    def test_duplicate_capture_last_wins(self, tool, tmp_path):
        lines = [
            entry_line(shot_entry(1)),
            entry_line(capture_entry(1, path="/first.l3dump")),
            entry_line(capture_entry(1, path="/second.l3dump")),
        ]
        report = summarize_lines(tool, tmp_path, lines)
        assert report["counts"]["duplicate_capture_entries"] == 1
        assert report["shots"][0]["capture"]["path"] == "/second.l3dump"

    def test_malformed_lines_counted_not_fatal(self, tool, tmp_path):
        lines = three_shot_session_lines()
        lines.insert(1, "not json{")
        lines.insert(2, "[1, 2, 3]")
        report = summarize_lines(tool, tmp_path, lines)
        assert report["malformed_lines"] == 2
        assert report["counts"]["shots"] == 3

    def test_empty_file_no_crash(self, tool, tmp_path):
        report = summarize_lines(tool, tmp_path, [])
        assert report["format"] == "kiosk_session"
        assert report["counts"]["shots"] == 0
        assert report["counts"]["triggers_total"] == 0
        assert report["shots"] == []

    def test_single_channel_accepted_counted(self, tool, tmp_path):
        single = dict(MEASUREMENT, single_channel=True, channels_used=["two8"])
        lines = [
            entry_line(shot_entry(1)),
            entry_line(capture_entry(1, measurement=single)),
        ]
        report = summarize_lines(tool, tmp_path, lines)
        assert report["counts"]["single_channel_accepted"] == 1

    def test_bin_mismatch_counted(self, tool, tmp_path):
        aim = dict(TRIGGER_AIM, mismatch_bins=2)
        lines = [
            entry_line(shot_entry(1)),
            entry_line(capture_entry(1, aim=aim)),
        ]
        report = summarize_lines(tool, tmp_path, lines)
        assert report["counts"]["trigger_bin_mismatch_shots"] == 1


CALIBRATION_LINES = [
    entry_line(
        {
            "type": "iwr6843_calibration_start",
            "outdir": "/tmp/sess",
            "shots_requested": 20,
            "club": "7i",
            "cfg": "config/x.cfg",
            "cal": "/home/pi/.config/openflight/iwr6843_calibration.json",
            "tee_m": 1.575,
            "net_m": 8.0,
            "tee_range_m": 1.602,
        }
    ),
    entry_line(
        {
            "type": "iwr6843_calibration_shot",
            "shot_number": 1,
            "timestamp": "2026-12-23T10:00:00",
            "club": "7i",
            "ball_speed_mph": 140.0,
            "club_speed_mph": 99.0,
            "iwr_capture_path": "/tmp/sess/shot1.l3dump",
            "iwr_capture_error": None,
            "lcmf_status": "accepted",
            "launch_angle_deg": 11.8,
            "component_std_deg": 0.3,
            "track_speed_mph": 139.0,
            "track_rms_bins": 0.4,
            "track_inliers": 10,
            "track_start_range_m": 1.6,
        }
    ),
    entry_line(
        {
            "type": "iwr6843_calibration_summary",
            "shots": 1,
            "accepted_shots": 1,
            "coverage": 1.0,
            "median_launch_angle_deg": 11.8,
        }
    ),
    entry_line(
        {
            "type": "iwr6843_calibration_shot",
            "shot_number": 2,
            "timestamp": "2026-12-23T10:00:09",
            "club": "7i",
            "ball_speed_mph": 138.0,
            "club_speed_mph": None,
            "iwr_capture_path": None,
            "iwr_capture_error": "no capture matched the OPS impact timestamp",
            "lcmf_status": None,
            "launch_angle_deg": None,
            "component_std_deg": None,
            "track_speed_mph": None,
            "track_rms_bins": None,
            "track_inliers": None,
            "track_start_range_m": None,
        }
    ),
    entry_line(
        {
            "type": "iwr6843_calibration_summary",
            "shots": 2,
            "accepted_shots": 1,
            "coverage": 0.5,
            "median_launch_angle_deg": 11.8,
        }
    ),
]


class TestCalibrationSession:
    def test_calibration_summary(self, tool, tmp_path):
        report = summarize_lines(
            tool, tmp_path, CALIBRATION_LINES, name="calibration_session.jsonl"
        )
        assert report["format"] == "calibration_session"
        assert report["setup"]["club"] == "7i"
        assert report["setup"]["tee_range_m"] == 1.602
        counts = report["counts"]
        assert counts["shots"] == 2
        assert counts["accepted"] == 1
        assert counts["lcmf_status"] == {"accepted": 1, "none": 1}
        assert counts["capture_error"] == {
            "none": 1,
            "no capture matched the OPS impact timestamp": 1,
        }
        assert report["summary"]["coverage"] == 0.5
        assert report["shots"][0]["accepted"] is True
        assert report["shots"][1]["accepted"] is False


class TestOutput:
    def test_json_report_written(self, tool, tmp_path):
        session = write_jsonl(tmp_path / "session.jsonl", three_shot_session_lines())
        out = tmp_path / "report.json"
        code = tool.main([str(session), "--json", str(out)])
        assert code == 0
        data = json.loads(out.read_text(encoding="utf-8"))
        assert len(data["sessions"]) == 1
        assert data["sessions"][0]["counts"]["shots"] == 3

    def test_missing_file_exits_nonzero(self, tool, tmp_path, capsys):
        code = tool.main([str(tmp_path / "nope.jsonl")])
        assert code == 1
        assert "error" in capsys.readouterr().err

    def test_mixed_paths_continue_after_failure(self, tool, tmp_path, capsys):
        session = write_jsonl(tmp_path / "session.jsonl", three_shot_session_lines())
        code = tool.main([str(tmp_path / "nope.jsonl"), str(session)])
        assert code == 1
        out = capsys.readouterr().out
        assert "kiosk_session" in out

    def test_kiosk_report_text(self, tool, tmp_path):
        report = summarize_lines(tool, tmp_path, three_shot_session_lines())
        text = tool.format_report(report)
        assert "kiosk_session" in text
        assert "triggers 3  accepted 2  rejected 1" in text
        assert "trigger reject reasons: no ball flight=1" in text
        assert "host VLA status: accepted=1" in text
        assert "no capture matched the OPS impact timestamp=1" in text

    def test_calibration_report_text(self, tool, tmp_path):
        report = summarize_lines(
            tool, tmp_path, CALIBRATION_LINES, name="calibration_session.jsonl"
        )
        text = tool.format_report(report)
        assert "calibration_session" in text
        assert "setup: club=7i" in text
        assert "shots 2  accepted 1" in text
