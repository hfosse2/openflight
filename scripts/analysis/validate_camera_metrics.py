"""Validate experimental camera metrics against a TrackMan reference set.

C2 of the camera intelligence workstream. The camera-assisted metrics
(horizontal launch, attack angle, club path) are quality-gated and
experimental; this tool answers two questions about a real session:

1. *How close is the camera to truth?* Pairs the OpenFlight session log with
   a TrackMan CSV export (reusing ``compare_trackman``'s loaders and pairing)
   and, for every ball-speed-confirmed pair, compares the camera value to the
   TrackMan value within a tolerance.
2. *How often does the camera decline, and why?* Tallies the quality-gate
   status codes the backend records on each shot, so withheld metrics become
   an auditable distribution instead of a mystery.

Exit code: 0 when every comparable metric is within tolerance (or there is no
camera data to judge), 1 on any violation — CI-friendly.

Usage::

    uv run python scripts/analysis/validate_camera_metrics.py \
        --session session_logs/session_X.jsonl \
        --trackman session_logs/OpenFlight-Test.Normalized.csv \
        [--horizontal-tol 2.0] [--attack-tol 2.0] [--path-tol 3.0] \
        [--json report.json]

Only pairs whose ball speeds agree (``match_quality == "good"``) contribute to
the deltas: a mispair would compare unrelated shots and poison the statistics.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_ANALYSIS_DIR = Path(__file__).resolve().parent
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

from compare_trackman import (  # noqa: E402
    Shot,
    _to_float,
    load_openflight,
    load_trackman,
    pair_shots,
)


@dataclass(frozen=True)
class MetricSpec:
    """One camera metric, its source fields, and its default tolerance."""

    key: str
    label: str
    of_field: str
    tm_headers: Tuple[str, ...]
    default_tolerance: float


METRICS: Tuple[MetricSpec, ...] = (
    MetricSpec(
        key="horizontal",
        label="Camera horizontal launch",
        of_field="experimental_camera_horizontal_deg",
        # TrackMan's parsed horizontal field ("Launch Direction" column).
        tm_headers=("__parsed_launch_horizontal__",),
        default_tolerance=2.0,
    ),
    MetricSpec(
        key="attack",
        label="Camera attack angle",
        of_field="experimental_fused_attack_angle_deg",
        tm_headers=("attack angle",),
        default_tolerance=2.0,
    ),
    MetricSpec(
        key="path",
        label="Camera club path",
        of_field="experimental_fused_club_path_deg",
        tm_headers=("club path",),
        default_tolerance=3.0,
    ),
)


def _tm_metric_value(spec: MetricSpec, shot: Shot) -> Optional[float]:
    """The TrackMan reference value for one metric, or None when absent."""
    if spec.tm_headers == ("__parsed_launch_horizontal__",):
        return shot.launch_angle_horizontal
    for header, value in shot.raw.items():
        canon = str(header).strip().lower()
        if any(alias in canon for alias in spec.tm_headers):
            return _to_float(value)
    return None


def _of_metric_value(spec: MetricSpec, shot: Shot) -> Optional[float]:
    return _to_float(shot.raw.get(spec.of_field))


def _summarize(deltas: List[float], tolerance: float) -> Dict[str, object]:
    if not deltas:
        return {
            "n": 0,
            "rmse_deg": None,
            "bias_deg": None,
            "within_tolerance": 0,
            "violations": [],
            "status": "no-data",
        }
    rmse = math.sqrt(sum(d * d for d in deltas) / len(deltas))
    bias = sum(deltas) / len(deltas)
    violations = [round(d, 3) for d in deltas if abs(d) > tolerance]
    return {
        "n": len(deltas),
        "rmse_deg": round(rmse, 3),
        "bias_deg": round(bias, 3),
        "within_tolerance": len(deltas) - len(violations),
        "violations": violations,
        "status": "fail" if violations else "pass",
    }


def _status_audit(of_shots: List[Shot]) -> Dict[str, Dict[str, int]]:
    """Tally the quality-gate codes the backend recorded, per subsystem."""
    audit: Dict[str, Dict[str, int]] = {}
    for field, name in (
        ("experimental_camera_horizontal_status", "horizontal"),
        ("experimental_fused_status", "delivery"),
    ):
        counter: Counter = Counter(
            str(shot.raw.get(field) or "absent") for shot in of_shots
        )
        audit[name] = dict(counter.most_common())
    return audit


def validate(
    of_shots: List[Shot],
    tm_shots: List[Shot],
    tolerances: Dict[str, float],
) -> Dict[str, object]:
    """Pair the sources and summarize every camera metric. Pure, no I/O."""
    pairs = pair_shots(of_shots, tm_shots)
    good = [p for p in pairs if p.match_quality == "good" and p.of and p.tm]

    metrics: Dict[str, Dict[str, object]] = {}
    for spec in METRICS:
        deltas: List[float] = []
        camera_absent = 0
        reference_absent = 0
        for pair in good:
            of_value = _of_metric_value(spec, pair.of)
            tm_value = _tm_metric_value(spec, pair.tm)
            if of_value is None:
                # The camera withheld (or never ran on this shot): an audit
                # fact, not a measurement error.
                camera_absent += 1
                continue
            if tm_value is None:
                # The reference export lacks the column (e.g. no Attack Angle):
                # there is nothing to compare against, also not an error.
                reference_absent += 1
                continue
            deltas.append(of_value - tm_value)
        summary = _summarize(deltas, tolerances[spec.key])
        summary["label"] = spec.label
        summary["tolerance_deg"] = tolerances[spec.key]
        summary["camera_absent"] = camera_absent
        summary["reference_absent"] = reference_absent
        metrics[spec.key] = summary

    return {
        "shots_of": len(of_shots),
        "shots_tm": len(tm_shots),
        "pairs_good": len(good),
        "pairs_total": len(pairs),
        "metrics": metrics,
        "status_audit": _status_audit(of_shots),
    }


def format_report(result: Dict[str, object]) -> str:
    lines = [
        "Camera metrics validation",
        f"  shots: OpenFlight={result['shots_of']}  TrackMan={result['shots_tm']}"
        f"  paired (ball-speed confirmed)={result['pairs_good']}/{result['pairs_total']}",
    ]
    metrics = result["metrics"]
    assert isinstance(metrics, dict)
    for key, summary in metrics.items():
        assert isinstance(summary, dict)
        lines.append("")
        lines.append(
            f"{summary['label']} (tolerance ±{summary['tolerance_deg']}°)"
        )
        if summary["status"] == "no-data":
            lines.append(
                f"  no comparable pairs (camera without value: {summary['camera_absent']};"
                f" reference without value: {summary['reference_absent']})"
            )
            continue
        lines.append(
            f"  comparable: {summary['n']}   camera without value: {summary['camera_absent']}"
            f"   reference without value: {summary['reference_absent']}"
        )
        lines.append(
            f"  RMSE {summary['rmse_deg']}°   bias {summary['bias_deg']}°   "
            f"within tolerance: {summary['within_tolerance']}/{summary['n']}   "
            f"{str(summary['status']).upper()}"
        )
        if summary["violations"]:
            lines.append(f"  violations (deg): {summary['violations']}")

    audit = result["status_audit"]
    assert isinstance(audit, dict)
    lines.append("")
    lines.append("Quality-gate audit (all OpenFlight shots)")
    for name, statuses in audit.items():
        rendered = ", ".join(f"{status} ×{count}" for status, count in statuses.items())
        lines.append(f"  {name}: {rendered or 'no shots'}")
    return "\n".join(lines)


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", required=True, type=Path,
                        help="OpenFlight session JSONL log")
    parser.add_argument("--trackman", required=True, type=Path,
                        help="TrackMan CSV export (reference truth)")
    parser.add_argument("--horizontal-tol", dest="horizontal_tol", default=2.0, type=float,
                        help="tolerance for camera horizontal launch, degrees")
    parser.add_argument("--attack-tol", dest="attack_tol", default=2.0, type=float,
                        help="tolerance for camera attack angle, degrees")
    parser.add_argument("--path-tol", dest="path_tol", default=3.0, type=float,
                        help="tolerance for camera club path, degrees")
    parser.add_argument("--json", dest="json_out", default=None, type=Path,
                        help="write the machine-readable report here")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    of_shots = load_openflight(args.session)
    tm_shots = load_trackman(args.trackman)
    tolerances = {
        "horizontal": args.horizontal_tol,
        "attack": args.attack_tol,
        "path": args.path_tol,
    }
    result = validate(of_shots, tm_shots, tolerances)
    print(format_report(result))

    metrics = result["metrics"]
    assert isinstance(metrics, dict)
    failed = any(
        isinstance(summary, dict) and summary["status"] == "fail"
        for summary in metrics.values()
    )

    if args.json_out is not None:
        args.json_out.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())