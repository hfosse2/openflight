"""Tests for the internal-sensor cross-validation harness.

All session data in this file is SYNTHETIC — unit-test fixtures only,
never field evidence. The harness's acceptance criteria are frozen
constants (pre-registered 2026-12-16); one test pins them so a future
edit cannot silently loosen the bar.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pytest

_ANALYSIS_DIR = Path(__file__).resolve().parents[1] / "scripts" / "analysis"
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

import validate_internal_sensors as vis  # noqa: E402

# ---------------------------------------------------------------------------
# Synthetic session-log helpers
# ---------------------------------------------------------------------------


def _entry(
    shot_number: int,
    club: str = "Driver",
    **fields,
) -> Dict:
    return {
        "ts": "2026-12-16T12:00:00",
        "type": "shot_detected",
        "data": {"shot_number": shot_number, "club": club, **fields},
    }


def _write_session(path: Path, entries: List[Dict]) -> Path:
    lines = [json.dumps(entry) for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _angle_record(
    shot_number: int,
    *,
    club: str = "Driver",
    iwr: Optional[float] = None,
    camera: Optional[float] = None,
    tier: Optional[str] = None,
    status: Optional[str] = None,
) -> Dict:
    data: Dict = {"shot_number": shot_number, "club": club}
    if iwr is not None:
        data["experimental_club_path_deg"] = iwr
        data["experimental_fused_club_path_deg"] = camera
    if camera is not None and iwr is None:
        data["experimental_fused_club_path_deg"] = camera
    if tier is not None:
        data["experimental_fused_club_path_confidence"] = tier
    if status is not None:
        data["experimental_club_path_status"] = status
    return {"ts": "2026-12-16T12:00:00", "type": "shot_detected", "data": data}


CLUB_PATH_SPEC = next(s for s in vis.ANGLE_SPECS if s.key == "club_path")


def _many_angle_pairs(
    n: int, *, bias: float = 0.0, spread: float = 0.2, club: str = "Driver"
) -> List[vis.AnglePair]:
    """Synthetic pairs with a known bias so criteria math is checkable."""
    pairs = []
    for i in range(n):
        delta = bias + (spread if i % 2 else -spread)
        pairs.append(
            vis.AnglePair(
                shot_number=i + 1,
                club=club,
                timestamp=None,
                iwr_deg=0.0,
                camera_deg=delta,
                delta_deg=delta,
                iwr_status="accepted_quality",
                camera_tier=None,
            )
        )
    return pairs


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def test_load_skips_non_shot_entries_and_bad_lines(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(_entry(1)),
                "not json at all",
                json.dumps({"ts": "x", "type": "camera_capture", "shot_number": 1}),
                json.dumps(_entry(2)),
                "",
            ]
        ),
        encoding="utf-8",
    )
    records = vis.load_records([path])
    assert [r.shot_number for r in records] == [1, 2]


def test_load_tolerates_flat_and_nested_entries(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    flat = {
        "ts": "2026-12-16T12:00:00",
        "type": "shot_detected",
        "shot_number": 7,
        "club": "Driver",
    }
    nested = _entry(8)
    _write_session(path, [flat, nested])
    records = vis.load_records([path])
    assert [r.shot_number for r in records] == [7, 8]
    assert all(r.club == "driver" for r in records)  # normalize_club lowercases


def test_load_handles_multiple_sessions(tmp_path: Path) -> None:
    a = _write_session(tmp_path / "a.jsonl", [_entry(1)])
    b = _write_session(tmp_path / "b.jsonl", [_entry(2, club="7-iron")])
    records = vis.load_records([a, b])
    assert len(records) == 2
    assert {r.club for r in records} == {"driver", "7-iron"}


# ---------------------------------------------------------------------------
# Pairing and delta math
# ---------------------------------------------------------------------------


def test_pairs_require_both_legs(tmp_path: Path) -> None:
    path = _write_session(
        tmp_path / "s.jsonl",
        [
            _angle_record(1, iwr=-2.0, camera=-1.0),  # both -> paired
            _angle_record(2, iwr=-2.0),  # IWR only -> skipped
            _angle_record(3, camera=-1.0),  # camera only -> skipped
        ],
    )
    records = vis.load_records([path])
    pairs = vis.build_angle_pairs(records, CLUB_PATH_SPEC)
    assert len(pairs) == 1
    assert pairs[0].shot_number == 1
    assert pairs[0].delta_deg == pytest.approx(1.0)  # camera - iwr


def test_delta_wraps_like_production(tmp_path: Path) -> None:
    # Same wrapped-angle convention as the production _angle_delta.
    assert vis.angle_delta(-179.0, 179.0) == pytest.approx(2.0)
    assert vis.angle_delta(10.0, -350.0) == pytest.approx(0.0)


def test_pair_carries_status_and_tier(tmp_path: Path) -> None:
    path = _write_session(
        tmp_path / "s.jsonl",
        [_angle_record(1, iwr=-2.0, camera=-1.5, tier="high", status="accepted_quality")],
    )
    records = vis.load_records([path])
    pair = vis.build_angle_pairs(records, CLUB_PATH_SPEC)[0]
    assert pair.iwr_status == "accepted_quality"
    assert pair.camera_tier == "high"


# ---------------------------------------------------------------------------
# Metric math (hand-computed)
# ---------------------------------------------------------------------------


def test_summarize_metrics_hand_computed() -> None:
    # deltas [1, 2, 3, 4]: median 2.5, RMSE sqrt(7.5), MAD median([1.5,.5,.5,1.5]) = 1.0
    summary = vis.summarize_deltas([1.0, 2.0, 3.0, 4.0])
    assert summary["n"] == 4
    assert summary["median_bias_deg"] == pytest.approx(2.5)
    assert summary["rmse_deg"] == pytest.approx(2.7386, abs=1e-3)
    assert summary["mad_deg"] == pytest.approx(1.0)
    assert summary["min_deg"] == 1.0
    assert summary["max_deg"] == 4.0


def test_summarize_empty() -> None:
    assert vis.summarize_deltas([]) == {"n": 0}


# ---------------------------------------------------------------------------
# Angle metric verdicts against the frozen criteria
# ---------------------------------------------------------------------------


def test_angle_metric_passes_with_enough_tight_pairs() -> None:
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB, bias=0.1, spread=0.3)
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["status"] == "pass"
    assert metric["violations"] == []
    assert metric["per_club"]["Driver"]["eligible_n"] is True


def test_angle_metric_fails_on_bias() -> None:
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB, bias=1.0, spread=0.1)
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["status"] == "fail"
    assert any("median bias" in v for v in metric["violations"])


def test_angle_metric_fails_on_rmse() -> None:
    # Zero median bias but huge spread: RMSE over tolerance.
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB, bias=0.0, spread=3.0)
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["status"] == "fail"
    assert any("RMSE" in v for v in metric["violations"])


def test_angle_metric_insufficient_below_min_pairs() -> None:
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB - 1, bias=0.1, spread=0.3)
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["status"] == "insufficient_data"
    assert metric["violations"] == []


def test_angle_metric_no_data() -> None:
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, [])
    assert metric["status"] == "no_data"


def test_per_club_grouping_and_eligibility() -> None:
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB, club="Driver") + _many_angle_pairs(
        5, club="7-iron"
    )
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["status"] == "pass"
    assert metric["per_club"]["Driver"]["eligible_n"] is True
    assert metric["per_club"]["7-iron"]["eligible_n"] is False
    assert metric["per_club"]["7-iron"]["n"] == 5


def test_iwr_accepted_fraction_mirrors_production_rule() -> None:
    pairs = _many_angle_pairs(4)
    pairs[0].iwr_status = "accepted_quality"
    pairs[1].iwr_status = "accepted_low_snr"
    pairs[2].iwr_status = "rejected_no_club_track"
    pairs[3].iwr_status = "candidate_available"
    assert vis.iwr_accepted_fraction(pairs) == pytest.approx(0.5)
    assert vis.iwr_accepted_fraction([]) is None


# ---------------------------------------------------------------------------
# Tier correlation (pre-registered rule)
# ---------------------------------------------------------------------------


def _tiered_pairs(high_err: float, exp_err: float, n_each: int = 6) -> List[vis.AnglePair]:
    pairs = []
    for i in range(n_each):
        sign = 1 if i % 2 else -1
        pairs.append(
            vis.AnglePair(
                shot_number=i,
                club="Driver",
                timestamp=None,
                iwr_deg=0.0,
                camera_deg=sign * high_err,
                delta_deg=sign * high_err,
                iwr_status=None,
                camera_tier="high",
            )
        )
        pairs.append(
            vis.AnglePair(
                shot_number=n_each + i,
                club="Driver",
                timestamp=None,
                iwr_deg=0.0,
                camera_deg=sign * exp_err,
                delta_deg=sign * exp_err,
                iwr_status=None,
                camera_tier="experimental",
            )
        )
    return pairs


def test_tier_correlation_pass_when_high_tier_is_tighter() -> None:
    result = vis.tier_correlation(_tiered_pairs(high_err=0.3, exp_err=1.2))
    assert result["status"] == "pass"


def test_tier_correlation_fails_when_inverted() -> None:
    result = vis.tier_correlation(_tiered_pairs(high_err=1.2, exp_err=0.3))
    assert result["status"] == "fail"


def test_tier_correlation_not_evaluable_with_few_samples() -> None:
    result = vis.tier_correlation(_tiered_pairs(high_err=0.3, exp_err=1.2, n_each=2))
    assert result["status"] == "not_evaluable"


def test_angle_metric_fails_on_theater_tiers() -> None:
    pairs = _many_angle_pairs(vis.MIN_PAIRS_PER_CLUB, bias=0.1, spread=0.3)
    for i, pair in enumerate(pairs):
        # Symmetric deltas keep bias ~0 and RMSE in tolerance, so the only
        # violation available is the tier rule: the "high" tier carries the
        # LARGER errors, which is exactly the theater the criterion forbids.
        pair.camera_tier = "high" if i % 2 else "experimental"
        magnitude = 1.2 if i % 2 else 0.1
        pair.delta_deg = magnitude * (1 if (i // 2) % 2 else -1)
    metric = vis.evaluate_angle_metric(CLUB_PATH_SPEC, pairs)
    assert metric["tier_correlation"]["status"] == "fail"
    assert metric["status"] == "fail"
    assert any("tiers" in v for v in metric["violations"])


# ---------------------------------------------------------------------------
# Direction pairs and verdict
# ---------------------------------------------------------------------------


def _direction_entry(
    shot_number: int,
    *,
    iwr_h: float = 1.0,
    iwr_path: float = -1.0,
    camera_direction: str = "right",
) -> Dict:
    """Synthetic shot entry carrying all three spin-axis-direction inputs."""
    return {
        "ts": "2026-12-16T12:00:00",
        "type": "shot_detected",
        "data": {
            "shot_number": shot_number,
            "club": "Driver",
            "iwr6843_horizontal_deg": iwr_h,
            "experimental_club_path_deg": iwr_path,
            "experimental_camera_spin_axis_direction": camera_direction,
        },
    }


def _direction_records(n_right: int, n_left: int, n_straight: int = 0) -> List[vis.ShotRecord]:
    entries: List[Dict] = []
    number = 0
    for _ in range(n_right):
        number += 1
        entries.append(_direction_entry(number))
    for _ in range(n_left):
        number += 1
        entries.append(_direction_entry(number, iwr_h=-1.0, iwr_path=1.0, camera_direction="left"))
    for _ in range(n_straight):
        number += 1
        entries.append(_direction_entry(number, iwr_h=0.1, iwr_path=0.0))
    return [
        vis.ShotRecord(
            shot_number=entry["data"]["shot_number"],
            club="driver",
            timestamp=None,
            data=entry["data"],
        )
        for entry in entries
    ]


def test_direction_prediction_mirrors_production_derivation() -> None:
    pairs = vis.build_direction_pairs(_direction_records(3, 0))
    assert all(p.predicted == "right" and p.agree for p in pairs)
    # sign flip inverts every prediction.
    flipped = vis.build_direction_pairs(_direction_records(3, 0), sign=-1.0)
    assert all(p.predicted == "left" and not p.agree for p in flipped)


def test_direction_straight_exclusion_and_deadband() -> None:
    pairs = vis.build_direction_pairs(_direction_records(2, 0, n_straight=5))
    assert len(pairs) == 7
    assert sum(1 for p in pairs if p.excluded_straight) == 5
    result = vis.summarize_direction(pairs)
    assert result["n"] == 2
    assert result["n_excluded_straight"] == 5


def test_direction_verdicts() -> None:
    good = vis.summarize_direction(vis.build_direction_pairs(_direction_records(30, 0)))
    assert good["status"] == "pass"
    assert good["agreement"] == pytest.approx(1.0)

    # 28 of 30 agree = 93.3% < 95% -> fail.
    mixed = vis.build_direction_pairs(_direction_records(30, 0))
    mixed[0].predicted = "left"
    mixed[0].agree = False
    mixed[1].predicted = "left"
    mixed[1].agree = False
    bad = vis.summarize_direction(mixed)
    assert bad["status"] == "fail"
    assert bad["agreement"] == round(28 / 30, 4)
    assert bad["inverted_agreement"] == round(2 / 30, 4)

    few = vis.summarize_direction(vis.build_direction_pairs(_direction_records(10, 0)))
    assert few["status"] == "insufficient_data"

    empty = vis.summarize_direction([])
    assert empty["status"] == "no_data"


def test_direction_requires_all_three_inputs() -> None:
    records = [
        vis.ShotRecord(
            shot_number=1,
            club="driver",
            timestamp=None,
            data={"iwr6843_horizontal_deg": 1.0},  # no path, no camera dir
        ),
        vis.ShotRecord(
            shot_number=2,
            club="driver",
            timestamp=None,
            data={
                "iwr6843_horizontal_deg": 1.0,
                "experimental_club_path_deg": -1.0,
                "experimental_camera_spin_axis_direction": "up",  # not a convention value
            },
        ),
    ]
    assert vis.build_direction_pairs(records) == []


# ---------------------------------------------------------------------------
# Logged-delta integrity audit
# ---------------------------------------------------------------------------


def test_logged_delta_audit_counts_mismatches() -> None:
    records = [
        vis.ShotRecord(
            shot_number=1,
            club="driver",
            timestamp=None,
            data={
                "experimental_camera_iwr_delta_deg": 1.5,
                "iwr6843_horizontal_deg": -1.0,
                "experimental_camera_horizontal_deg": 0.5,  # recomputed 1.5 -> match
            },
        ),
        vis.ShotRecord(
            shot_number=2,
            club="driver",
            timestamp=None,
            data={
                "experimental_camera_iwr_delta_deg": 9.9,
                "iwr6843_horizontal_deg": -1.0,
                "experimental_camera_horizontal_deg": 0.5,  # recomputed 1.5 -> mismatch
            },
        ),
        vis.ShotRecord(
            shot_number=3,
            club="driver",
            timestamp=None,
            data={"experimental_camera_iwr_delta_deg": None},  # skipped
        ),
    ]
    audit = vis.audit_logged_delta(records)
    assert audit["n_checked"] == 2
    assert audit["n_mismatched"] == 1
    assert audit["max_abs_diff_deg"] == pytest.approx(8.4)


# ---------------------------------------------------------------------------
# Frozen criteria guard
# ---------------------------------------------------------------------------


def test_criteria_are_frozen_at_pre_registered_values() -> None:
    """The bar cannot move silently. Changing this test requires the
    documented-reason process from the plan, not a quiet edit."""
    assert vis.MIN_PAIRS_PER_CLUB == 30
    assert vis.MAX_MEDIAN_BIAS_DEG == 0.5
    assert vis.MAX_RMSE_DEG == 1.5
    assert vis.MIN_DIRECTION_AGREEMENT == 0.95
    assert vis.MIN_TIER_SAMPLES == 5
    assert vis.DIRECTION_DEADBAND_DEG == 0.5


# ---------------------------------------------------------------------------
# End to end
# ---------------------------------------------------------------------------


def test_main_end_to_end_pass_and_fail(tmp_path: Path, capsys) -> None:
    good = _write_session(
        tmp_path / "good.jsonl",
        [
            _angle_record(i, iwr=-2.0 + 0.1 * (i % 3), camera=-1.8 + 0.1 * (i % 3))
            for i in range(vis.MIN_PAIRS_PER_CLUB)
        ]
        + [_direction_entry(i + 1) for i in range(vis.MIN_PAIRS_PER_CLUB)],
    )
    report = tmp_path / "report.json"
    pairs_out = tmp_path / "pairs.json"
    code = vis.main(
        ["--session", str(good), "--json", str(report), "--export-pairs", str(pairs_out)]
    )
    assert code == 0
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["direction"]["status"] == "pass"
    exported = json.loads(pairs_out.read_text(encoding="utf-8"))
    assert len(exported["angle_pairs"]) == vis.MIN_PAIRS_PER_CLUB
    assert len(exported["direction_pairs"]) == vis.MIN_PAIRS_PER_CLUB
    assert "Internal sensor cross-validation" in capsys.readouterr().out

    bad = _write_session(
        tmp_path / "bad.jsonl",
        [_angle_record(i, iwr=0.0, camera=3.0) for i in range(vis.MIN_PAIRS_PER_CLUB)],
    )
    code = vis.main(["--session", str(bad)])
    assert code == 1
    assert "VIOLATION" in capsys.readouterr().out


def test_main_missing_session_returns_2(tmp_path: Path) -> None:
    code = vis.main(["--session", str(tmp_path / "nope.jsonl")])
    assert code == 2


def test_report_mentions_honesty_and_caveats(tmp_path: Path, capsys) -> None:
    path = _write_session(
        tmp_path / "s.jsonl",
        [_angle_record(i, iwr=-2.0, camera=-1.9) for i in range(3)],
    )
    assert vis.main(["--session", str(path)]) == 0
    out = capsys.readouterr().out
    # The chained-dependency caveat must be printed with the affected metric.
    assert "not fully independent" in out
    # The report must never present itself as an accuracy reference.
    assert "estimate on one leg or" in out
