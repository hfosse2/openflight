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
                    "no_ball": shot.get("no_ball"),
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


# One cohort per accounting branch: published, invalid dump, missing oracle
# HLA, practice swing, unpaired oracle shot.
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
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "", "16.0"),
    (4, "2026-12-10T19:01:00.000Z", "7 Iron", 88.0, 66.0, "0.5 R", "12.0"),
]

# Sign miss (oracle +4.5 vs displayed -4.0), a straight shot (+1.0), and a
# dead-zone shot (-2.5, between the 2 deg and 3 deg thresholds).
SIGN_STRAIGHT_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "hla": -4.0,
        "vla_source": "radar",
        "hla_source": "radar",
    },
    {
        "number": 2,
        "seconds": 20,
        "ball": 95.0,
        "hla": 2.0,
        "vla_source": "radar",
        "hla_source": "radar",
    },
    {
        "number": 3,
        "seconds": 40,
        "ball": 102.0,
        "hla": -2.5,
        "vla_source": "estimated",
        "hla_source": "radar",
    },
]

SIGN_STRAIGHT_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "4.5 R", "18.0"),
    (2, "2026-12-10T19:00:20.000Z", "7 Iron", 95.0, 70.0, "1.0 R", "14.0"),
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "2.5 L", "16.0"),
]

# A practice swing the board measured and the kiosk published as radar-sourced.
PRACTICE_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "practice": True,
        "capture": "p_001.l3dump",
        "vla_source": "radar",
        "hla_source": "radar",
        "hla": 4.0,
    },
]

PRACTICE_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "4.5 R", "18.0"),
]

# Displayed 0.0 and -0.0 against a positive and a negative oracle sign, plus
# one genuinely matching sign as the control.
ZERO_SIGN_SHOTS = [
    {"number": 1, "seconds": 0, "ball": 100.0, "hla": 0.0, "hla_source": "radar"},
    {"number": 2, "seconds": 20, "ball": 95.0, "hla": -0.0, "hla_source": "radar"},
    {"number": 3, "seconds": 40, "ball": 102.0, "hla": -4.5, "hla_source": "radar"},
]

ZERO_SIGN_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "4.5 R", "18.0"),
    (2, "2026-12-10T19:00:20.000Z", "7 Iron", 95.0, 70.0, "4.5 L", "14.0"),
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "4.5 L", "16.0"),
]

FALSE_ACCEPTANCE_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "practice": True,
        "capture": "fa_001.l3dump",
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
        "ball": 95.0,
        "capture": "fa_002.l3dump",
        "vla_source": "estimated",
        "hla_source": "estimated",
        "no_ball": {"ops_ball_fits": False, "practice_swing": True},
    },
    {
        "number": 3,
        "seconds": 40,
        "ball": 102.0,
        "capture": "fa_003.l3dump",
        "vla_source": "radar",
        "hla_source": "radar",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 16.0, "implausible": False, "fallback": False},
                "horizontal_launch": {"value": -2.0, "implausible": False, "fallback": False},
            },
        },
        "lcmf_status": "accepted",
        "lcmf": 16.0,
        "host_hla": -0.5,
        "host_hla_status": "hlcmf_v1_accepted",
    },
]

FALSE_ACCEPTANCE_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "1.0 R", "18.0"),
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "1.0 R", "16.0"),
]

PAIRED_COMPARISON_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "capture": "pc_001.l3dump",
        "vla": 15.0,
        "hla": -1.0,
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
        "ball": 95.0,
        "capture": "pc_002.l3dump",
        "vla": 14.0,
        "hla": -2.0,
        "vla_source": "radar",
        "hla_source": "radar",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 14.0, "implausible": False, "fallback": False},
                "horizontal_launch": {"value": -2.0, "implausible": False, "fallback": False},
            },
        },
        "lcmf_status": "accepted",
        "lcmf": 13.0,
        "host_hla": -1.5,
        "host_hla_status": "hlcmf_v1_accepted",
    },
    {
        "number": 3,
        "seconds": 40,
        "ball": 102.0,
        "capture": "pc_003.l3dump",
        "vla": 16.0,
        "hla": -1.0,
        "vla_source": "estimated",
        "hla_source": "estimated",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 16.0, "implausible": False, "fallback": False},
                "horizontal_launch": {"value": -1.0, "implausible": False, "fallback": False},
            },
        },
        "lcmf_status": "hlcmf_v1_low_coherence",
        "lcmf": None,
    },
    {
        "number": 4,
        "seconds": 60,
        "ball": 70.0,
        "practice": True,
        "capture": "pc_004.l3dump",
        "vla": 16.0,
        "hla": -1.0,
        "vla_source": "radar",
        "hla_source": "radar",
        "onboard": {
            "verdict": "valid",
            "metrics": {
                "vertical_launch": {"value": 16.0, "implausible": False, "fallback": False},
                "horizontal_launch": {"value": -1.0, "implausible": False, "fallback": False},
            },
        },
        "lcmf_status": "accepted",
        "lcmf": 15.0,
        "host_hla": -0.5,
        "host_hla_status": "hlcmf_v1_accepted",
    },
]

PAIRED_COMPARISON_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "1.0 R", "18.0"),
    (2, "2026-12-10T19:00:20.000Z", "7 Iron", 95.0, 70.0, "", "12.0"),
    (3, "2026-12-10T19:00:40.000Z", "7 Iron", 102.0, 76.0, "1.0 R", "16.0"),
    (4, "2026-12-10T19:01:00.000Z", "7 Iron", 70.0, 66.0, "1.0 R", "14.0"),
]

ALL_ORACLE_MISSING_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "capture": "am_001.l3dump",
        "vla": 15.0,
        "hla": -1.0,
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
]

ALL_ORACLE_MISSING_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "", "18.0"),
]

CORRECTED_FRAME_SHOTS = [
    {
        "number": 1,
        "seconds": 0,
        "ball": 100.0,
        "capture": "cf_001.l3dump",
        "vla": 25.0,  # published: raw 15.0 + 10 deg tilt correction
        "hla": 1.5,  # published: raw -1.0 + 2.5 deg azimuth offset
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
]

CORRECTED_FRAME_ORACLE = [
    (1, "2026-12-10T19:00:00.000Z", "7 Iron", 100.0, 75.0, "1.5 R", "18.0"),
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

    def test_malformed_line_is_skipped_not_fatal(self, tool, tmp_path):
        """A truncated JSONL line is counted and skipped; the rest of the
        session still pairs and reports instead of aborting."""
        session = session_log(tmp_path / "m.jsonl", SHOTS)
        text = session.read_text(encoding="utf-8")
        session.write_text("{ truncated\n" + text, encoding="utf-8")
        oracle = swingsync(tmp_path / "m.csv", ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        assert report["malformed_lines"] == 1
        assert report["pairing"]["paired"] == 3
        assert report["funnel"]["ops_shots"] == 4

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
        """The frozen §5.3 denominator: real shots with an oracle value are
        eligible; only radar-sourced displayed angles publish."""
        end = cohort(tool, tmp_path)["end_to_end"]
        assert end["practice_excluded"] == 1
        assert end["vla"]["eligible"] == 4
        assert end["vla"]["published"] == 2
        assert end["vla"]["missing_oracle"] == 0
        assert end["vla"]["ratio"] == pytest.approx(0.5)
        assert end["hla"]["eligible"] == 3
        assert end["hla"]["published"] == 1
        assert end["hla"]["missing_oracle"] == 1
        assert end["hla"]["ratio"] == pytest.approx(1 / 3)

    def test_empty_oracle_gives_none_ratios(self, tool, tmp_path):
        """No oracle: nothing is eligible, but the valid dumps still exist."""
        session = session_log(tmp_path / "session_y.jsonl", SHOTS)
        oracle = swingsync(tmp_path / "empty.csv", [])
        report = tool.build_report(session, oracle, match_window_s=3.0)
        assert report["funnel"]["reference_shots"] == 0
        assert report["end_to_end"]["vla"]["ratio"] is None
        assert report["end_to_end"]["hla"]["ratio"] is None
        assert report["valid_capture"]["valid_dumps"] == 2


class TestValidCaptureCoverage:
    def test_accepted_over_valid_dumps(self, tool, tmp_path):
        """Shot 1 accepts everything; shot 3's onboard VLA is a tee fallback
        and its host measurement was never logged (--debug off)."""
        valid = cohort(tool, tmp_path)["valid_capture"]
        assert valid["valid_dumps"] == 2  # shots 1 and 3; shot 2's dump is short
        assert valid["onboard_vla"]["accepted"] == 1
        assert valid["onboard_hla"]["accepted"] == 2
        assert valid["host_vla"]["accepted"] == 1
        assert valid["host_hla"]["accepted"] == 1
        assert valid["onboard_vla"]["ratio"] == pytest.approx(0.5)
        assert valid["onboard_hla"]["ratio"] == pytest.approx(1.0)


class TestErrorStatistics:
    def test_error_records_score_only_radar_sources(self, tool):
        """Radar sources score per metric; a radar source with no displayed
        value scores nothing."""
        shots = [
            rb.SessionShot(
                session_id="s",
                number=1,
                time_local=T0,
                ball_speed_mph=100.0,
                capture=None,
                tee_bin=None,
                logged={
                    "displayed_vla_deg": 19.0,
                    "displayed_hla_deg": -1.0,
                    "displayed_vla_source": "radar",
                    "displayed_hla_source": "camera",
                },
            ),
            rb.SessionShot(
                session_id="s",
                number=2,
                time_local=T0,
                ball_speed_mph=95.0,
                capture=None,
                tee_bin=None,
                logged={
                    "displayed_vla_deg": 15.0,
                    "displayed_hla_deg": 2.0,
                    "displayed_vla_source": "estimated",
                    "displayed_hla_source": "radar",
                },
            ),
            rb.SessionShot(
                session_id="s",
                number=3,
                time_local=T0,
                ball_speed_mph=90.0,
                capture=None,
                tee_bin=None,
                logged={
                    "displayed_vla_deg": None,
                    "displayed_hla_deg": None,
                    "displayed_vla_source": "radar",
                    "displayed_hla_source": "radar",
                },
            ),
        ]
        tms = [
            rb.TrackmanShot(
                number=n,
                time_utc=T0,
                club="7 Iron",
                ball_speed_mph=ball,
                club_speed_mph=75.0,
                vertical_launch_deg=vla,
                horizontal_launch_deg=hla,
                spin_rpm=None,
                club_path_deg=None,
                angle_of_attack_deg=None,
                carry_yd=None,
            )
            for n, ball, vla, hla in (
                (1, 100.0, 18.0, 1.0),
                (2, 95.0, 14.0, -1.0),
                (3, 90.0, 16.0, 0.5),
            )
        ]
        pairing = rb.Pairing(
            pairs=list(zip(shots, tms)), offset_s=0.0, unpaired_session=[], unpaired_trackman=[]
        )
        errors = tool.error_records(pairing)
        assert [error.errors for error in errors] == [
            {"vertical_launch_deg": 1.0},
            {"horizontal_launch_deg": 3.0},
        ]

    def test_error_records_by_club_groups(self, tool):
        """Groups follow CLUB_GROUPS order; unclassifiable clubs stay under
        "unclassified" so no shot disappears."""

        def shot(number: int) -> rb.SessionShot:
            return rb.SessionShot(
                session_id="s",
                number=number,
                time_local=T0,
                ball_speed_mph=100.0,
                capture=None,
                tee_bin=None,
                logged={
                    "displayed_vla_deg": 19.0,
                    "displayed_hla_deg": None,
                    "displayed_vla_source": "radar",
                    "displayed_hla_source": None,
                },
            )

        clubs = {1: "driver", 2: "7 Iron", 3: "Pitching Wedge", 4: "Putter"}
        shots = [shot(n) for n in clubs]
        tms = [
            rb.TrackmanShot(
                number=n,
                time_utc=T0,
                club=club,
                ball_speed_mph=100.0,
                club_speed_mph=75.0,
                vertical_launch_deg=18.0,
                horizontal_launch_deg=None,
                spin_rpm=None,
                club_path_deg=None,
                angle_of_attack_deg=None,
                carry_yd=None,
            )
            for n, club in clubs.items()
        ]
        pairing = rb.Pairing(
            pairs=list(zip(shots, tms)), offset_s=0.0, unpaired_session=[], unpaired_trackman=[]
        )
        groups = tool.error_records_by_club(pairing)
        assert list(groups) == ["wedge", "mid iron", "driver", "unclassified"]
        assert all(len(errors) == 1 for errors in groups.values())
        assert groups["driver"][0].errors == {"vertical_launch_deg": 1.0}

    def test_accuracy_fields_in_report(self, tool, tmp_path):
        """VLA scores the two radar-sourced shots; HLA scores all three."""
        session = session_log(tmp_path / "ss.jsonl", SIGN_STRAIGHT_SHOTS)
        oracle = swingsync(tmp_path / "ss.csv", SIGN_STRAIGHT_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        fields = {row["field"]: row for row in report["accuracy"]["fields"]}
        assert fields["vertical_launch_deg"]["count"] == 2
        assert fields["vertical_launch_deg"]["bias"] == pytest.approx(3.3)
        assert fields["horizontal_launch_deg"]["count"] == 3
        assert fields["horizontal_launch_deg"]["bias"] == pytest.approx(-2.5)
        assert fields["horizontal_launch_deg"]["mae"] == pytest.approx((8.5 + 1.0) / 3)
        # The whole fixture is 7 Irons: one mid-iron group, same numbers.
        by_club = report["accuracy"]["by_club"]
        assert list(by_club) == ["mid iron"]
        club_fields = {row["field"]: row for row in by_club["mid iron"]}
        assert club_fields["vertical_launch_deg"]["count"] == 2
        assert club_fields["horizontal_launch_deg"]["count"] == 3

    def test_sign_and_straight_cohorts(self, tool, tmp_path):
        """Oracle +4.5 vs displayed -4.0 misses the sign gate; +1.0 is the
        straight cohort; -2.5 joins neither."""
        session = session_log(tmp_path / "ss.jsonl", SIGN_STRAIGHT_SHOTS)
        oracle = swingsync(tmp_path / "ss.csv", SIGN_STRAIGHT_ORACLE)
        sign = tool.build_report(session, oracle, match_window_s=3.0)["accuracy"]["sign_straight"]
        assert sign["sign_total"] == 1
        assert sign["sign_correct"] == 0
        assert sign["straight_count"] == 1
        assert sign["straight_median_abs_deg"] == pytest.approx(1.0)
        assert sign["straight_median_signed_deg"] == pytest.approx(1.0)

    def test_practice_swing_stays_out_of_accuracy_cohorts(self, tool, tmp_path):
        """A paired radar-sourced practice swing belongs to the non-shot
        accounting, not the end-to-end accuracy cohorts: no error rows, no
        sign cohort, and the coverage section counts it as practice."""
        session = session_log(tmp_path / "p.jsonl", PRACTICE_SHOTS)
        oracle = swingsync(tmp_path / "p.csv", PRACTICE_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        assert all(row["count"] == 0 for row in report["accuracy"]["fields"])
        assert report["accuracy"]["by_club"] == {}
        sign = report["accuracy"]["sign_straight"]
        assert sign["sign_total"] == 0
        assert sign["sign_correct"] == 0
        assert report["end_to_end"]["practice_excluded"] == 1
        assert report["end_to_end"]["vla"]["eligible"] == 0

    def test_zero_displayed_hla_fails_the_sign_gate(self, tool, tmp_path):
        """Displayed 0.0 (or -0.0) has no direction, so it cannot validate a
        nonzero oracle sign in either direction; a matching nonzero sign still
        passes."""
        session = session_log(tmp_path / "z.jsonl", ZERO_SIGN_SHOTS)
        oracle = swingsync(tmp_path / "z.csv", ZERO_SIGN_ORACLE)
        sign = tool.build_report(session, oracle, match_window_s=3.0)["accuracy"]["sign_straight"]
        assert sign["sign_total"] == 3
        assert sign["sign_correct"] == 1

    def test_format_report_includes_accuracy(self, tool, tmp_path):
        text = tool.format_report(cohort(tool, tmp_path))
        assert "radar-sourced angle error" in text
        assert "vertical_launch_deg" in text
        assert "club group: mid iron" in text
        assert "sign correctness" in text
        assert "straight shots" in text


class TestFalseAcceptanceControl:
    def test_published_and_estimator_ghosts_on_practice_swings(self, tool, tmp_path):
        """Shot 1 is a shot-level practice swing published as radar-sourced
        with both estimators accepting; shot 2 is a capture-only practice
        swing that never pairs; shot 3 is a real shot the control excludes."""
        session = session_log(tmp_path / "fa.jsonl", FALSE_ACCEPTANCE_SHOTS)
        oracle = swingsync(tmp_path / "fa.csv", FALSE_ACCEPTANCE_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        assert report["pairing"]["paired"] == 2
        assert report["pairing"]["unpaired_session"] == 1
        assert report["false_acceptance"] == {
            "practice_total": 2,
            "vla_published": 1,
            "hla_published": 1,
            "onboard_vla_accepted": 1,
            "onboard_hla_accepted": 1,
            "host_vla_accepted": 1,
            "host_hla_accepted": 1,
        }

    def test_format_report_includes_false_acceptance(self, tool, tmp_path):
        session = session_log(tmp_path / "fa.jsonl", FALSE_ACCEPTANCE_SHOTS)
        oracle = swingsync(tmp_path / "fa.csv", FALSE_ACCEPTANCE_ORACLE)
        text = tool.format_report(tool.build_report(session, oracle, match_window_s=3.0))
        assert "non-shot false acceptance" in text
        assert "practice swings" in text


class TestPairedComparison:
    def _comparison(self, tool, tmp_path) -> dict:
        session = session_log(tmp_path / "pc.jsonl", PAIRED_COMPARISON_SHOTS)
        oracle = swingsync(tmp_path / "pc.csv", PAIRED_COMPARISON_ORACLE)
        return tool.build_report(session, oracle, match_window_s=3.0)["paired_comparison"]

    def test_common_subset_scores_both_estimators_and_the_delta(self, tool, tmp_path):
        """The subset is the shots both estimators accepted: shot 3's host
        rejection and shot 4's practice flag drop out; shot 2's blank oracle
        HLA is missing-oracle, not an error."""
        comparison = self._comparison(tool, tmp_path)
        vla = comparison["vertical_launch_deg"]
        assert (vla["common"], vla["scored"], vla["missing_oracle"]) == (2, 2, 0)
        onboard = next(row for row in vla["onboard"] if row["field"] == "vertical_launch_deg")
        host = next(row for row in vla["host"] if row["field"] == "vertical_launch_deg")
        delta = next(row for row in vla["delta"] if row["field"] == "vertical_launch_deg")
        assert (onboard["count"], onboard["bias"], onboard["mae"]) == (
            2,
            pytest.approx(-0.5),
            pytest.approx(2.5),
        )
        assert (host["count"], host["bias"], host["mae"]) == (
            2,
            pytest.approx(0.0),
            pytest.approx(1.0),
        )
        assert (delta["count"], delta["bias"], delta["mae"]) == (
            2,
            pytest.approx(-0.5),
            pytest.approx(1.5),
        )
        hla = comparison["horizontal_launch_deg"]
        assert (hla["common"], hla["scored"], hla["missing_oracle"]) == (2, 1, 1)
        hla_onboard = next(row for row in hla["onboard"] if row["field"] == "horizontal_launch_deg")
        hla_host = next(row for row in hla["host"] if row["field"] == "horizontal_launch_deg")
        hla_delta = next(row for row in hla["delta"] if row["field"] == "horizontal_launch_deg")
        assert hla_onboard["bias"] == pytest.approx(-2.0)
        assert hla_host["bias"] == pytest.approx(-1.5)
        assert hla_delta["bias"] == pytest.approx(-0.5)

    def test_no_common_subset_is_all_zeros(self, tool, tmp_path):
        """No shot has both estimators accepting: every block is zero."""
        session = session_log(tmp_path / "pc2.jsonl", [PAIRED_COMPARISON_SHOTS[2]])
        oracle = swingsync(tmp_path / "pc2.csv", PAIRED_COMPARISON_ORACLE[:1])
        comparison = tool.build_report(session, oracle, match_window_s=3.0)["paired_comparison"]
        for block in comparison.values():
            assert (block["common"], block["scored"], block["missing_oracle"]) == (0, 0, 0)
            assert all(
                row["count"] == 0 for row in block["onboard"] + block["host"] + block["delta"]
            )

    def test_format_report_includes_paired_comparison(self, tool, tmp_path):
        session = session_log(tmp_path / "pc.jsonl", PAIRED_COMPARISON_SHOTS)
        oracle = swingsync(tmp_path / "pc.csv", PAIRED_COMPARISON_ORACLE)
        text = tool.format_report(tool.build_report(session, oracle, match_window_s=3.0))
        assert "host vs onboard" in text
        assert "onboard error vs oracle" in text
        assert "delta: onboard minus host" in text

    def test_format_notes_when_every_oracle_value_is_missing(self, tool, tmp_path):
        """common > 0 but scored == 0 means every oracle value is missing:
        the report says that, instead of the field-stats placeholder about a
        field mismatch. The delta needs no oracle, so its stats still render."""
        session = session_log(tmp_path / "am.jsonl", ALL_ORACLE_MISSING_SHOTS)
        oracle = swingsync(tmp_path / "am.csv", ALL_ORACLE_MISSING_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        text = tool.format_report(report)
        assert "horizontal_launch_deg onboard error vs oracle: no scored shots" in text
        assert "horizontal_launch_deg host error vs oracle: no scored shots" in text
        assert "vertical_launch_deg onboard error vs oracle" in text
        hla = report["paired_comparison"]["horizontal_launch_deg"]
        assert (hla["common"], hla["scored"], hla["missing_oracle"]) == (1, 0, 1)
        delta_row = next(row for row in hla["delta"] if row["field"] == "horizontal_launch_deg")
        assert delta_row["count"] == 1

    def test_comparison_scores_the_published_corrected_frame(self, tool, tmp_path):
        """The board measures with azimuth offset 0 and the configured tilt;
        the kiosk adds those corrections only when publishing (server.py),
        and the logged host measurement is already corrected (runtime.py).
        The comparison must score the radar-sourced displayed values, not the
        raw onboard metrics, or tilt/azimuth leak into errors and the delta:
        raw scoring would give VLA bias -3.0 and delta -2.0 instead."""
        session = session_log(tmp_path / "cf.jsonl", CORRECTED_FRAME_SHOTS)
        oracle = swingsync(tmp_path / "cf.csv", CORRECTED_FRAME_ORACLE)
        comparison = tool.build_report(session, oracle, match_window_s=3.0)["paired_comparison"]
        vla = comparison["vertical_launch_deg"]
        onboard = next(row for row in vla["onboard"] if row["field"] == "vertical_launch_deg")
        delta = next(row for row in vla["delta"] if row["field"] == "vertical_launch_deg")
        assert onboard["bias"] == pytest.approx(7.0)
        assert delta["bias"] == pytest.approx(8.0)
        hla = comparison["horizontal_launch_deg"]
        hla_onboard = next(row for row in hla["onboard"] if row["field"] == "horizontal_launch_deg")
        hla_delta = next(row for row in hla["delta"] if row["field"] == "horizontal_launch_deg")
        assert hla_onboard["bias"] == pytest.approx(0.0)
        assert hla_delta["bias"] == pytest.approx(2.0)


class TestBootstrapCis:
    def test_cis_are_deterministic_and_bracket_the_point_estimates(self, tool, tmp_path):
        """Fixed seed: the same session yields the same CIs (§14.4's
        deterministic report), and each interval brackets the point
        estimate it qualifies."""
        session = session_log(tmp_path / "b.jsonl", SIGN_STRAIGHT_SHOTS)
        oracle = swingsync(tmp_path / "b.csv", SIGN_STRAIGHT_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        again = tool.build_report(session, oracle, match_window_s=3.0)
        assert report["bootstrap"] == again["bootstrap"]
        point = {row["field"]: row["bias"] for row in report["accuracy"]["fields"]}
        for field in ("vertical_launch_deg", "horizontal_launch_deg"):
            lo, hi = report["bootstrap"][field]["bias"]
            assert lo <= point[field] <= hi
        sign = report["bootstrap"]["sign_correct_rate"]["rate"]
        assert 0.0 <= sign[0] <= sign[1] <= 1.0

    def test_single_shot_cohort_collapses_to_a_point(self, tool):
        """One error in the cohort: every resample is that error, so each
        CI is the point statistic itself; empty cohorts stay None."""
        shot = rb.SessionShot(
            session_id="s",
            number=1,
            time_local=T0,
            ball_speed_mph=100.0,
            capture=None,
            tee_bin=None,
            logged={
                "displayed_vla_deg": 19.0,
                "displayed_hla_deg": None,
                "displayed_vla_source": "radar",
                "displayed_hla_source": None,
            },
        )
        tm = rb.TrackmanShot(
            number=1,
            time_utc=T0,
            club="7 Iron",
            ball_speed_mph=100.0,
            club_speed_mph=75.0,
            vertical_launch_deg=18.0,
            horizontal_launch_deg=None,
            spin_rpm=None,
            club_path_deg=None,
            angle_of_attack_deg=None,
            carry_yd=None,
        )
        pairing = rb.Pairing(
            pairs=[(shot, tm)], offset_s=0.0, unpaired_session=[], unpaired_trackman=[]
        )
        section = tool.bootstrap_cis(pairing)
        assert section["vertical_launch_deg"] == {
            "bias": [1.0, 1.0],
            "mae": [1.0, 1.0],
            "rmse": [1.0, 1.0],
            "p90_abs": [1.0, 1.0],
        }
        assert section["horizontal_launch_deg"] is None
        assert section["delta_vertical_launch_deg"] is None
        assert section["sign_correct_rate"] is None

    def test_delta_cis_bracket_the_delta_bias(self, tool, tmp_path):
        session = session_log(tmp_path / "b2.jsonl", PAIRED_COMPARISON_SHOTS)
        oracle = swingsync(tmp_path / "b2.csv", PAIRED_COMPARISON_ORACLE)
        report = tool.build_report(session, oracle, match_window_s=3.0)
        delta_bias = next(
            row["bias"]
            for row in report["paired_comparison"]["vertical_launch_deg"]["delta"]
            if row["field"] == "vertical_launch_deg"
        )
        lo, hi = report["bootstrap"]["delta_vertical_launch_deg"]["bias"]
        assert lo <= delta_bias <= hi

    def test_format_report_includes_bootstrap(self, tool, tmp_path):
        session = session_log(tmp_path / "b.jsonl", SIGN_STRAIGHT_SHOTS)
        oracle = swingsync(tmp_path / "b.csv", SIGN_STRAIGHT_ORACLE)
        text = tool.format_report(tool.build_report(session, oracle, match_window_s=3.0))
        assert "bootstrap 95% CIs" in text
        assert "sign_correct_rate" in text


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
