"""Pair an OpenFlight session with an OpenSkyPlus (SkyTrak) ShotLogFile.

OpenFlight's radar measures ball speed, club speed and spin; the SkyTrak
photometric system in the GSPro feed (forwarded by the OpenSkyPlus fork's
``ShotLogFile``) independently measures the same quantities. Running both
devices on the same swings and pairing the two logs gives a real field
comparison — the verification step the TrackMan fixture cannot cover.

Usage::

    uv run python scripts/analysis/validate_skytrak_osp.py \
        --session session_logs/session_X.jsonl \
        --osp /path/to/osp_shot_log.csv \
        [--window-s 5.0] [--ball-tol 2.5] [--club-tol 2.0]
        [--vla-tol 2.0] [--hla-tol 3.0] [--spin-tol 500]
        [--spin-axis-sign 1.0] [--json report.json] [--export-pairs pairs.json]

Only the SkyTrak *measured* columns are used as reference (see
``skytrak_osp_source``); the GSPro4OSP estimated club metrics are dropped
by the loader and can never become reference values here.

Pairing is nearest-in-time within ``--window-s`` seconds, restricted to the
same normalized club, each shot used at most once. Shots with no timestamp
are skipped. The median pairing delta doubles as a clock-skew estimate
between the two machines.

The spin-axis directional check (OpenFlight's curvature proxy vs the
SkyTrak spin-axis sign) is experimental: it is reported but never gates the
verdict, and the sign convention is confirmed with ``--spin-axis-sign``
from the first recorded session.

Exit code: 0 when every comparable metric is within tolerance (or there is
no comparable data at all); 1 when any metric has a violation.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

_ANALYSIS_DIR = Path(__file__).resolve().parent
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

from compare_trackman import Shot, _to_float, load_openflight  # noqa: E402
from skytrak_osp_source import load_skytrak_osp, osp_reference_value  # noqa: E402


@dataclass(frozen=True)
class MetricSpec:
    """One comparable metric and where its values come from."""

    key: str
    label: str
    unit: str
    of_field: str  # canonical Shot field on the OpenFlight side
    osp_field: Optional[str]  # canonical Shot field on the OSP side
    osp_raw_key: Optional[str]  # ... or a raw ShotLogFile column
    default_tolerance: float


METRICS = (
    MetricSpec(
        "ball_speed_mph", "Ball speed", "mph", "ball_speed_mph", "ball_speed_mph", None, 2.5
    ),
    MetricSpec(
        "club_speed_mph", "Club head speed", "mph", "club_speed_mph", "club_speed_mph", None, 2.0
    ),
    MetricSpec(
        "launch_angle_vertical",
        "Vertical launch",
        "deg",
        "launch_angle_vertical",
        "launch_angle_vertical",
        None,
        2.0,
    ),
    MetricSpec(
        "launch_angle_horizontal",
        "Horizontal launch",
        "deg",
        "launch_angle_horizontal",
        "launch_angle_horizontal",
        None,
        3.0,
    ),
    MetricSpec("spin_rpm", "Total spin", "rpm", "spin_rpm", "spin_rpm", None, 500.0),
)

# Below this |spin axis| (deg) the SkyTrak axis counts as straight and is
# excluded from the directional agreement counts.
SPIN_AXIS_NEUTRAL_DEG = 3.0


@dataclass(frozen=True)
class Pair:
    of_shot: Shot
    osp_shot: Shot
    time_delta_s: float


def pair_shots(of_shots: List[Shot], osp_shots: List[Shot], window_s: float) -> List[Pair]:
    """Greedy nearest-in-time pairing: same club, each shot used once.

    A shot with no timestamp cannot be paired and is skipped. A pair is
    only formed when the normalized clubs match and are non-empty — an
    unattributed shot must not be paired, or the deltas would be
    meaningless.
    """
    of = sorted((s for s in of_shots if s.timestamp), key=lambda s: s.timestamp)
    osp = sorted((s for s in osp_shots if s.timestamp), key=lambda s: s.timestamp)

    used: set = set()
    pairs: List[Pair] = []
    for shot in of:
        if not shot.club:
            continue
        best: Optional[Pair] = None
        for i, candidate in enumerate(osp):
            if id(candidate) in used or candidate.club != shot.club:
                continue
            delta = (candidate.timestamp - shot.timestamp).total_seconds()
            if abs(delta) > window_s:
                continue
            if best is None or abs(delta) < abs(best.time_delta_s):
                best = Pair(shot, candidate, delta)
        if best is not None:
            used.add(id(best.osp_shot))
            pairs.append(best)
    return pairs


def _summarize_deltas(deltas: List[float], tolerance: float, unit: str) -> Dict[str, object]:
    if not deltas:
        return {
            "n": 0,
            "rmse": None,
            "mae": None,
            "bias": None,
            "within_tolerance": 0,
            "violations": [],
            "status": "no-data",
        }
    rmse = math.sqrt(sum(d * d for d in deltas) / len(deltas))
    mae = sum(abs(d) for d in deltas) / len(deltas)
    bias = sum(deltas) / len(deltas)
    violations = [round(d, 3) for d in deltas if abs(d) > tolerance]
    return {
        "n": len(deltas),
        "rmse": round(rmse, 3),
        "mae": round(mae, 3),
        "bias": round(bias, 3),
        "within_tolerance": len(deltas) - len(violations),
        "violations": violations,
        "status": "fail" if violations else "pass",
        "unit": unit,
        "tolerance": tolerance,
    }


def _spin_axis_directional(pairs: List[Pair], sign: float) -> Dict[str, object]:
    """Experimental: OpenFlight curvature proxy vs SkyTrak axis sign."""
    agree = disagree = neutral = of_without = 0
    examples: List[Dict[str, object]] = []
    for pair in pairs:
        axis = _to_float(pair.osp_shot.raw.get("spin_axis_deg"))
        direction = pair.of_shot.raw.get("experimental_camera_spin_axis_direction")
        if axis is None:
            continue
        if abs(axis) < SPIN_AXIS_NEUTRAL_DEG:
            neutral += 1
            continue
        if not direction:
            of_without += 1
            continue
        osp_side = "right" if sign * axis > 0 else "left"
        if direction == osp_side:
            agree += 1
        else:
            disagree += 1
            if len(examples) < 5:
                examples.append(
                    {
                        "club": pair.of_shot.club,
                        "osp_spin_axis_deg": axis,
                        "of_direction": direction,
                    }
                )
    comparable = agree + disagree
    return {
        "status": "experimental",
        "comparable": comparable,
        "agree": agree,
        "disagree": disagree,
        "osp_straight": neutral,
        "of_without_direction": of_without,
        "agreement_rate": (round(agree / comparable, 3) if comparable else None),
        "disagreement_examples": examples,
        "note": "Never gates the verdict. Confirm the sign convention with "
        "--spin-axis-sign from the first session; a near-zero "
        "agreement rate with many comparisons means the sign is "
        "flipped.",
    }


def validate(
    of_shots: List[Shot],
    osp_shots: List[Shot],
    window_s: float,
    tolerances: Dict[str, float],
    spin_axis_sign: float = 1.0,
) -> Dict[str, object]:
    """Pair the sources, summarize per metric, and produce a verdict."""
    pairs = pair_shots(of_shots, osp_shots, window_s)

    metrics: Dict[str, Dict[str, object]] = {}
    for spec in METRICS:
        deltas: List[float] = []
        of_absent = osp_absent = 0
        for pair in pairs:
            of_val = _to_float(getattr(pair.of_shot, spec.of_field, None))
            osp_val = osp_reference_value(pair.osp_shot, spec.osp_field, spec.osp_raw_key)
            if of_val is None and osp_val is None:
                of_absent += 1
                osp_absent += 1
                continue
            if of_val is None:
                of_absent += 1
                continue
            if osp_val is None:
                osp_absent += 1
                continue
            deltas.append(of_val - osp_val)
        summary = _summarize_deltas(deltas, tolerances[spec.key], spec.unit)
        summary["label"] = spec.label
        summary["of_without_value"] = of_absent
        summary["osp_without_value"] = osp_absent
        metrics[spec.key] = summary

    deltas_s = [p.time_delta_s for p in pairs]
    pairing: Dict[str, object] = {
        "of_shots": len(of_shots),
        "osp_shots": len(osp_shots),
        "paired": len(pairs),
        "window_s": window_s,
        "median_delta_s": (round(statistics.median(deltas_s), 3) if deltas_s else None),
        "note": "median_delta_s is also the clock-skew estimate between "
        "the two machines; a large nonzero median means their "
        "clocks disagree, not that the shots are mispaired.",
    }

    axis = _spin_axis_directional(pairs, spin_axis_sign)

    statuses = [m["status"] for m in metrics.values() if m["n"] > 0]
    if not statuses:
        verdict = "no-data"
    elif "fail" in statuses:
        verdict = "fail"
    else:
        verdict = "pass"

    return {
        "pairing": pairing,
        "metrics": metrics,
        "spin_axis_directional": axis,
        "verdict": verdict,
    }


def format_report(result: Dict[str, object]) -> str:
    pairing = result["pairing"]
    assert isinstance(pairing, dict)
    lines = [
        "OpenFlight vs OpenSkyPlus (SkyTrak) verification",
        f"  paired: {pairing['paired']} of {pairing['of_shots']} OpenFlight /"
        f" {pairing['osp_shots']} OSP shots (window ±{pairing['window_s']}s)",
    ]
    if pairing.get("median_delta_s") is not None:
        lines.append(f"  median time delta: {pairing['median_delta_s']}s (clock-skew estimate)")

    metrics = result["metrics"]
    assert isinstance(metrics, dict)
    lines.append("")
    for spec in METRICS:
        summary = metrics[spec.key]
        assert isinstance(summary, dict)
        label = summary["label"]
        unit = spec.unit
        if summary["status"] == "no-data":
            lines.append(
                f"{label}: no comparable pairs (OpenFlight without value:"
                f" {summary['of_without_value']}; SkyTrak without value:"
                f" {summary['osp_without_value']})"
            )
            continue
        lines.append(
            f"{label} ({unit}, tolerance ±{summary['tolerance']}): "
            f"n={summary['n']}  RMSE {summary['rmse']}  MAE {summary['mae']}  "
            f"bias {summary['bias']}  within tolerance: "
            f"{summary['within_tolerance']}/{summary['n']}  "
            f"{str(summary['status']).upper()}"
        )
        if summary["violations"]:
            lines.append(f"  violations ({unit}): {summary['violations']}")

    axis = result["spin_axis_directional"]
    assert isinstance(axis, dict)
    lines.append("")
    lines.append("Spin-axis direction (EXPERIMENTAL, never gates)")
    if axis["comparable"]:
        lines.append(
            f"  agreement: {axis['agree']}/{axis['comparable']}"
            f" ({axis['agreement_rate']:.0%})   OSP straight:"
            f" {axis['osp_straight']}   OpenFlight without direction:"
            f" {axis['of_without_direction']}"
        )
    else:
        lines.append(
            "  no comparable pairs (needs both an OSP spin axis and an OpenFlight proxy direction)"
        )

    lines.append("")
    lines.append(f"VERDICT: {str(result['verdict']).upper()}")
    return "\n".join(lines)


def _export_pairs(pairs: List[Pair], path: Path) -> None:
    """Dump the paired shots as JSON — the input for later calibration."""
    payload = []
    for pair in pairs:
        of = pair.of_shot
        osp = pair.osp_shot
        payload.append(
            {
                "club": of.club,
                "time_delta_s": round(pair.time_delta_s, 3),
                "of": {
                    "ball_speed_mph": of.ball_speed_mph,
                    "club_speed_mph": of.club_speed_mph,
                    "launch_angle_vertical": of.launch_angle_vertical,
                    "launch_angle_horizontal": of.launch_angle_horizontal,
                    "spin_rpm": of.spin_rpm,
                    "spin_axis_status": of.raw.get("experimental_camera_spin_axis_status"),
                    "spin_axis_direction": of.raw.get("experimental_camera_spin_axis_direction"),
                    "spin_axis_curvature": of.raw.get("experimental_camera_spin_axis_curvature"),
                },
                "osp": {
                    "ball_speed_mph": osp.ball_speed_mph,
                    "club_speed_mph": osp.club_speed_mph,
                    "vla_deg": osp.launch_angle_vertical,
                    "hla_deg": osp.launch_angle_horizontal,
                    "spin_rpm": osp.spin_rpm,
                    "spin_axis_deg": osp.raw.get("spin_axis_deg"),
                    "back_spin_rpm": osp.raw.get("back_spin"),
                    "side_spin_rpm": osp.raw.get("side_spin"),
                },
            }
        )
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", required=True, type=Path, help="OpenFlight session JSONL log")
    parser.add_argument(
        "--osp",
        required=True,
        type=Path,
        help="OpenSkyPlus ShotLogFile CSV (measured columns only)",
    )
    parser.add_argument(
        "--window-s",
        dest="window_s",
        default=5.0,
        type=float,
        help="max |time difference| for a pair, seconds",
    )
    parser.add_argument(
        "--ball-tol", dest="ball_tol", default=2.5, type=float, help="ball speed tolerance, mph"
    )
    parser.add_argument(
        "--club-tol",
        dest="club_tol",
        default=2.0,
        type=float,
        help="club head speed tolerance, mph",
    )
    parser.add_argument(
        "--vla-tol",
        dest="vla_tol",
        default=2.0,
        type=float,
        help="vertical launch tolerance, degrees",
    )
    parser.add_argument(
        "--hla-tol",
        dest="hla_tol",
        default=3.0,
        type=float,
        help="horizontal launch tolerance, degrees",
    )
    parser.add_argument(
        "--spin-tol", dest="spin_tol", default=500.0, type=float, help="total spin tolerance, rpm"
    )
    parser.add_argument(
        "--spin-axis-sign",
        dest="spin_axis_sign",
        default=1.0,
        type=float,
        help="+1 (default): positive OSP spin axis means a right-curving ball; use -1 to flip",
    )
    parser.add_argument(
        "--club-map",
        dest="club_map",
        default=None,
        help='optional JSON file mapping GSPro club codes to club names (e.g. {"dr": "driver"})',
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        default=None,
        type=Path,
        help="write the machine-readable report here",
    )
    parser.add_argument(
        "--export-pairs",
        dest="export_pairs",
        default=None,
        type=Path,
        help="write the paired shots here (calibration input)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    club_map = None
    if args.club_map is not None:
        club_map = json.loads(args.club_map.read_text(encoding="utf-8"))

    of_shots = load_openflight(args.session)
    osp_shots = load_skytrak_osp(args.osp, club_map)
    tolerances = {
        "ball_speed_mph": args.ball_tol,
        "club_speed_mph": args.club_tol,
        "launch_angle_vertical": args.vla_tol,
        "launch_angle_horizontal": args.hla_tol,
        "spin_rpm": args.spin_tol,
    }
    result = validate(of_shots, osp_shots, args.window_s, tolerances, args.spin_axis_sign)
    print(format_report(result))

    if args.json_out is not None:
        args.json_out.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if args.export_pairs is not None:
        _export_pairs(pair_shots(of_shots, osp_shots, args.window_s), args.export_pairs)

    return 1 if result["verdict"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
