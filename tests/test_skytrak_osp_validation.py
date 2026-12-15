"""OpenSkyPlus (SkyTrak) verification harness: loader, pairing, validation.

The fixtures here are a minimal OpenFlight JSONL session log and a minimal
OpenSkyPlus ShotLogFile CSV — enough to exercise the measured-columns-only
contract, the pairing rules (nearest-in-time, club match, no reuse), the
per-metric deltas and the CI exit code without any hardware.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ANALYSIS = _REPO_ROOT / "scripts" / "analysis"
if str(_ANALYSIS) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS))

import validate_skytrak_osp as vso  # noqa: E402
from compare_trackman import Shot  # noqa: E402
from skytrak_osp_source import load_skytrak_osp  # noqa: E402

CSV_HEADER = (
    "time,shot,club,head_mph,ball_mph,vla,hla,back_spin,side_spin,"
    "total_spin,spin_axis,loft,lie,face_to_target,path,vert_impact"
)


def write_osp_csv(path: Path, rows: list[str]) -> None:
    path.write_text(CSV_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")


def write_session(path: Path, shots: list[dict]) -> None:
    lines = []
    for i, shot in enumerate(shots):
        entry = {
            "ts": shot.get("ts", f"2026-05-18T12:00:{i:02d}"),
            "type": "shot_detected",
            "shot_number": i + 1,
            "data": shot.get("data", {}),
        }
        lines.append(json.dumps(entry))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def of_shot(club: str, ts: datetime, **values) -> Shot:
    return Shot(source="of", shot_number=1, timestamp=ts, club=club, **values)


def osp_shot(club: str, ts: datetime, **values) -> Shot:
    return Shot(source="osp", shot_number=1, timestamp=ts, club=club, **values)


T0 = datetime(2026, 5, 18, 12, 0, 0)


def _full_of_values() -> dict:
    return {
        "ball_speed_mph": 130.0,
        "club_speed_mph": 90.0,
        "launch_angle_vertical": 15.0,
        "launch_angle_horizontal": 1.0,
        "spin_rpm": 2500.0,
    }


# -----------------------------------------------------------------
# Loader: measured columns only
# -----------------------------------------------------------------


def test_load_reads_measured_columns(tmp_path: Path) -> None:
    csv_path = tmp_path / "osp.csv"
    write_osp_csv(
        csv_path,
        [
            "2026-05-18T12:00:00,1,dr,90.0,130.0,15.0,1.0,2400,100,2500,5,35.0,57.0,-1.0,2.0,-0.5",
        ],
    )
    shots = load_skytrak_osp(csv_path)
    assert len(shots) == 1
    shot = shots[0]
    assert shot.club == "driver"
    assert shot.ball_speed_mph == 130.0
    assert shot.club_speed_mph == 90.0
    assert shot.launch_angle_vertical == 15.0
    assert shot.launch_angle_horizontal == 1.0
    assert shot.spin_rpm == 2500.0
    assert shot.timestamp == datetime(2026, 5, 18, 12, 0, 0)
    assert shot.raw["back_spin"] == 2400.0
    assert shot.raw["side_spin"] == 100.0
    assert shot.raw["spin_axis_deg"] == 5.0


def test_estimated_columns_are_dropped(tmp_path: Path) -> None:
    """The GSPro4OSP estimated metrics must never become reference values."""
    csv_path = tmp_path / "osp.csv"
    write_osp_csv(
        csv_path,
        [
            "2026-05-18T12:00:00,1,7i,85.0,120.0,14.0,0.0,2300,50,2400,2,35.0,57.5,-2.5,3.5,-1.2",
        ],
    )
    shot = load_skytrak_osp(csv_path)[0]
    assert set(shot.raw.keys()) == {"back_spin", "side_spin", "spin_axis_deg"}
    for leaked in ("loft", "lie", "face_to_target", "path", "vert_impact"):
        assert leaked not in shot.raw
        assert getattr(shot, leaked, None) is None


def test_missing_required_columns_raises(tmp_path: Path) -> None:
    csv_path = tmp_path / "osp.csv"
    csv_path.write_text("time,ball_mph\n2026-05-18T12:00:00,130.0\n", encoding="utf-8")
    try:
        load_skytrak_osp(csv_path)
        raised = False
    except ValueError as exc:
        raised = True
        assert "shot" in str(exc)
    assert raised


def test_club_normalization_and_putting_skip(tmp_path: Path) -> None:
    csv_path = tmp_path / "osp.csv"
    write_osp_csv(
        csv_path,
        [
            "2026-05-18T12:00:00,1,dr,90.0,130.0,15.0,1.0,2400,100,2500,5,35.0,57.0,-1.0,2.0,-0.5",
            "2026-05-18T12:00:05,2,7i,85.0,120.0,14.0,0.0,2300,50,2400,2,35.0,57.5,-2.5,3.5,-1.2",
            "2026-05-18T12:00:10,3,pt,0.0,0.0,0.0,0.0,0,0,0,0,34.0,57.0,0.0,0.0,0.0",
        ],
    )
    shots = load_skytrak_osp(csv_path)
    assert [s.club for s in shots] == ["driver", "7-iron"]

    # An explicit club map wins over the built-in alias table.
    club_map = tmp_path / "club_map.json"
    club_map.write_text(json.dumps({"dr": "3-wood"}), encoding="utf-8")
    mapped = load_skytrak_osp(csv_path, json.loads(club_map.read_text()))
    assert mapped[0].club == "3-wood"


# -----------------------------------------------------------------
# Pairing rules
# -----------------------------------------------------------------


def test_pairing_nearest_in_time() -> None:
    of = [of_shot("driver", T0, ball_speed_mph=130.0)]
    osp = [
        osp_shot("driver", T0 + timedelta(seconds=2.0), ball_speed_mph=128.0),  # 2 s away
        osp_shot("driver", T0 + timedelta(seconds=0.5), ball_speed_mph=129.0),  # 0.5 s away
    ]
    pairs = vso.pair_shots(of, osp, window_s=5.0)
    assert len(pairs) == 1
    assert pairs[0].osp_shot.ball_speed_mph == 129.0
    assert pairs[0].time_delta_s == 0.5


def test_pairing_window_excludes_far_shots() -> None:
    of = [of_shot("driver", T0, ball_speed_mph=130.0)]
    osp = [osp_shot("driver", T0 + timedelta(seconds=8.0), ball_speed_mph=128.0)]
    assert vso.pair_shots(of, osp, window_s=5.0) == []


def test_pairing_requires_same_club() -> None:
    of = [of_shot("driver", T0, ball_speed_mph=130.0)]
    osp = [osp_shot("7-iron", T0, ball_speed_mph=128.0)]
    assert vso.pair_shots(of, osp, window_s=5.0) == []


def test_pairing_skips_empty_club() -> None:
    of = [of_shot("", T0, ball_speed_mph=130.0)]
    osp = [osp_shot("driver", T0, ball_speed_mph=128.0)]
    assert vso.pair_shots(of, osp, window_s=5.0) == []


def test_pairing_no_reuse() -> None:
    of = [
        of_shot("driver", T0, ball_speed_mph=130.0),
        of_shot("driver", T0 + timedelta(seconds=0.2), ball_speed_mph=131.0),
    ]
    osp = [osp_shot("driver", T0, ball_speed_mph=128.0)]
    pairs = vso.pair_shots(of, osp, window_s=5.0)
    assert len(pairs) == 1
    # Each OSP shot pairs at most once: the chronologically first
    # OpenFlight shot takes it, the second stays unpaired.
    assert pairs[0].of_shot.ball_speed_mph == 130.0


def test_pairing_skips_untimestamped() -> None:
    of = [of_shot("driver", None, ball_speed_mph=130.0)]
    osp = [osp_shot("driver", T0, ball_speed_mph=128.0)]
    assert vso.pair_shots(of, osp, window_s=5.0) == []


# -----------------------------------------------------------------
# Validation + verdict
# -----------------------------------------------------------------

TOLERANCES = {
    "ball_speed_mph": 2.5,
    "club_speed_mph": 2.0,
    "launch_angle_vertical": 2.0,
    "launch_angle_horizontal": 3.0,
    "spin_rpm": 500.0,
}


def _matched_pair(of_values: dict | None = None, osp_values: dict | None = None):
    of = of_shot("driver", T0, **(of_values or _full_of_values()))
    osp = osp_shot("driver", T0 + timedelta(seconds=0.4), **(osp_values or _full_of_values()))
    return vso.validate([of], [osp], 5.0, TOLERANCES)


def test_validate_agreeing_pair_passes() -> None:
    result = _matched_pair(
        of_values={**_full_of_values(), "ball_speed_mph": 131.0},
        osp_values=_full_of_values(),
    )
    assert result["verdict"] == "pass"
    assert result["metrics"]["ball_speed_mph"]["status"] == "pass"
    assert result["metrics"]["spin_rpm"]["n"] == 1
    assert result["pairing"]["paired"] == 1
    assert result["pairing"]["median_delta_s"] == 0.4


def test_validate_violation_fails() -> None:
    result = _matched_pair(
        of_values={**_full_of_values(), "ball_speed_mph": 138.0},
        osp_values=_full_of_values(),
    )
    assert result["verdict"] == "fail"
    summary = result["metrics"]["ball_speed_mph"]
    assert summary["status"] == "fail"
    assert summary["violations"] == [8.0]


def test_validate_no_pairs_is_no_data() -> None:
    of = of_shot("driver", T0, **_full_of_values())
    osp = osp_shot("7-iron", T0, **_full_of_values())
    result = vso.validate([of], [osp], 5.0, TOLERANCES)
    assert result["verdict"] == "no-data"
    assert result["metrics"]["ball_speed_mph"]["status"] == "no-data"


def test_validate_counts_absent_values() -> None:
    of = of_shot("driver", T0, ball_speed_mph=130.0)  # no spin, no angles
    osp = osp_shot("driver", T0, ball_speed_mph=128.0)
    result = vso.validate([of], [osp], 5.0, TOLERANCES)
    spin = result["metrics"]["spin_rpm"]
    assert spin["status"] == "no-data"
    assert spin["of_without_value"] == 1
    assert spin["osp_without_value"] == 1


def test_spin_axis_directional_agreement() -> None:
    of = of_shot(
        "driver",
        T0,
        **_full_of_values(),
        raw={"experimental_camera_spin_axis_direction": "right"},
    )
    osp = osp_shot(
        "driver",
        T0,
        **_full_of_values(),
        raw={"spin_axis_deg": 8.0},
    )
    result = vso.validate([of], [osp], 5.0, TOLERANCES)
    axis = result["spin_axis_directional"]
    assert axis["status"] == "experimental"
    assert axis["comparable"] == 1
    assert axis["agree"] == 1
    # The experimental check never gates: a directional disagreement
    # still leaves the scalar verdict pass.
    assert result["verdict"] == "pass"
    # Flipping the sign convention flips the directional result.
    flipped = vso.validate([of], [osp], 5.0, TOLERANCES, spin_axis_sign=-1.0)
    assert flipped["spin_axis_directional"]["disagree"] == 1
    assert flipped["verdict"] == "pass"


def test_spin_axis_straight_is_excluded() -> None:
    of = of_shot(
        "driver", T0, **_full_of_values(), raw={"experimental_camera_spin_axis_direction": "right"}
    )
    osp = osp_shot("driver", T0, **_full_of_values(), raw={"spin_axis_deg": 1.0})
    result = vso.validate([of], [osp], 5.0, TOLERANCES)
    axis = result["spin_axis_directional"]
    assert axis["comparable"] == 0
    assert axis["osp_straight"] == 1


# -----------------------------------------------------------------
# End-to-end CLI
# -----------------------------------------------------------------


def test_main_end_to_end_pass_and_fail(tmp_path: Path) -> None:
    session = tmp_path / "session.jsonl"
    write_session(
        session,
        [
            {
                "ts": "2026-05-18T12:00:00",
                "data": {
                    "club": "driver",
                    **_full_of_values(),
                    "experimental_camera_spin_axis_status": "ok",
                    "experimental_camera_spin_axis_direction": "right",
                },
            }
        ],
    )
    report = tmp_path / "report.json"
    pairs = tmp_path / "pairs.json"

    good = tmp_path / "osp_good.csv"
    write_osp_csv(
        good,
        [
            "2026-05-18T12:00:00,1,dr,90.0,130.0,15.0,1.0,2400,100,2500,5,35.0,57.0,-1.0,2.0,-0.5",
        ],
    )
    assert (
        vso.main(
            [
                "--session",
                str(session),
                "--osp",
                str(good),
                "--json",
                str(report),
                "--export-pairs",
                str(pairs),
            ]
        )
        == 0
    )

    payload = json.loads(report.read_text())
    assert payload["verdict"] == "pass"
    assert payload["spin_axis_directional"]["agree"] == 1
    exported = json.loads(pairs.read_text())
    assert len(exported) == 1
    assert exported[0]["osp"]["spin_axis_deg"] == 5.0
    assert exported[0]["of"]["spin_axis_direction"] == "right"

    bad = tmp_path / "osp_bad.csv"
    write_osp_csv(
        bad,
        [
            "2026-05-18T12:00:00,1,dr,90.0,145.0,15.0,1.0,2400,100,2500,5,35.0,57.0,-1.0,2.0,-0.5",
        ],
    )
    assert (
        vso.main(
            [
                "--session",
                str(session),
                "--osp",
                str(bad),
            ]
        )
        == 1
    )
