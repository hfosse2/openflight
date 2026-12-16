"""Cross-validate OpenFlight's internal sensors against each other.

The OPS243-A + IWR6843 + OV9281 rig measures several club quantities twice:
the IWR6843 radar estimates club path and attack angle from Doppler phase,
and the camera estimates the same angles from clubhead motion in the image
plane (chained with IWR range evidence for depth). Two estimates are worth
nothing to each other until a session proves they agree — this harness is
that proof, and the evidence gate for promoting the experimental fields to
GSPro-bound measurements (spin axis, ``ClubData.Path``,
``ClubData.AngleOfAttack``).

Unlike the SkyTrak harness there is no external reference and no
cross-machine pairing: both sensors' estimates for the same physical shot
are merged onto the same Shot and logged in one ``shot_detected`` entry.
The harness reads those entries and compares the legs directly.

Usage::

    uv run python scripts/analysis/validate_internal_sensors.py \
        --session session_logs/session_A.jsonl [session_B.jsonl ...] \
        [--spin-axis-sign {1.0,-1.0}] [--json report.json] \
        [--export-pairs pairs.json]

Pre-registered acceptance criteria — frozen constants, confirmed
2026-12-16 before any real paired data existed (see
``docs/development/gspro-data-quality.md`` and the build plan). They are
NOT CLI flags: the harness must never be tunable into a pass. Changing
them requires a documented reason and a new user decision:

* n >= 30 paired shots per club before that club's field is promotable
* pooled |median bias| <= 0.5 deg and RMSE <= 1.5 deg for angle fields
* direction agreement >= 95% for the spin-axis proxy
* confidence tiers must correlate with error: the "high" tier's mean
  absolute error must be smaller than the "experimental" tier's

Honesty rules (same culture as ``validate_skytrak_osp``):

* Nothing here is a reference measurement. Every field is an estimate on
  one leg or the other, and the report says so for every metric.
* The chained camera estimator uses IWR range evidence for depth, so the
  club-path/attack-angle legs are not fully independent — agreement is
  necessary, not sufficient, evidence. The caveat is printed with the
  metric.
* The logged-delta integrity audit is reported but never gates a verdict.
* Exit code: 0 when no metric violates a criterion (including "no data"
  and "insufficient data"); 1 when any metric violates one.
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

from compare_trackman import _parse_timestamp, _to_float, normalize_club  # noqa: E402

# ---------------------------------------------------------------------------
# Pre-registered acceptance criteria (frozen — see module docstring).
# ---------------------------------------------------------------------------

MIN_PAIRS_PER_CLUB = 30
MAX_MEDIAN_BIAS_DEG = 0.5
MAX_RMSE_DEG = 1.5
MIN_DIRECTION_AGREEMENT = 0.95
MIN_TIER_SAMPLES = 5
# |IWR launch - IWR path| below this is a coin flip for the directional
# proxy; those shots are excluded from the agreement statistic and counted
# as ``excluded_straight`` (mirrors the SkyTrak harness's straight-shot
# exclusion).
DIRECTION_DEADBAND_DEG = 0.5

# The chained camera estimator fuses image-plane clubhead motion with IWR
# range evidence. Documented once, printed with every affected metric.
CHAIN_DEPENDENCY_NOTE = (
    "caveat: the camera leg is chained with IWR range evidence for depth, "
    "so the two legs are not fully independent — agreement is necessary, "
    "not sufficient, evidence"
)


@dataclass(frozen=True)
class AngleSpec:
    """One angle field compared between the IWR leg and the camera leg."""

    key: str
    label: str
    iwr_field: str
    camera_field: str
    iwr_status_field: Optional[str]
    camera_tier_field: Optional[str]
    chained: bool


ANGLE_SPECS = (
    AngleSpec(
        "club_path",
        "Club path",
        "experimental_club_path_deg",
        "experimental_fused_club_path_deg",
        "experimental_club_path_status",
        "experimental_fused_club_path_confidence",
        True,
    ),
    AngleSpec(
        "attack_angle",
        "Attack angle",
        "experimental_attack_angle_deg",
        "experimental_fused_attack_angle_deg",
        "experimental_attack_angle_status",
        "experimental_fused_attack_angle_confidence",
        True,
    ),
    # Horizontal launch: the camera leg is only populated when the camera
    # selection accepted it, and the canonical launch_angle_horizontal can
    # be overwritten by that selection — so both legs are read from the
    # device-level fields, never the canonical ones.
    AngleSpec(
        "horizontal_launch",
        "Horizontal launch",
        "iwr6843_horizontal_deg",
        "experimental_camera_horizontal_deg",
        None,
        None,
        False,
    ),
)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


@dataclass
class ShotRecord:
    """One ``shot_detected`` entry with the fields the harness compares."""

    shot_number: Optional[int]
    club: str
    timestamp: Optional[str]
    data: Dict


def load_records(session_paths: List[Path]) -> List[ShotRecord]:
    """Load ``shot_detected`` entries from one or more JSONL session logs.

    Tolerates malformed lines (skipped, same as the other loaders) and both
    flat and nested entry shapes.
    """
    records: List[ShotRecord] = []
    for path in session_paths:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict) or entry.get("type") != "shot_detected":
                    continue
                data = entry.get("data", entry)
                if not isinstance(data, dict):
                    continue
                stamp = _parse_timestamp(entry.get("ts") or entry.get("timestamp"))
                records.append(
                    ShotRecord(
                        shot_number=_to_int(data.get("shot_number")),
                        club=normalize_club(data.get("club")),
                        timestamp=stamp.isoformat() if stamp else None,
                        data=data,
                    )
                )
    return records


def _to_int(value) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Pairing (same-shot: no time window needed, both legs live in one entry)
# ---------------------------------------------------------------------------


def angle_delta(camera_deg: float, iwr_deg: float) -> float:
    """Camera minus IWR, wrapped to (-180, 180] — the production convention."""
    return (camera_deg - iwr_deg + 180.0) % 360.0 - 180.0


@dataclass
class AnglePair:
    shot_number: Optional[int]
    club: str
    timestamp: Optional[str]
    iwr_deg: float
    camera_deg: float
    delta_deg: float
    iwr_status: Optional[str]
    camera_tier: Optional[str]


def build_angle_pairs(records: List[ShotRecord], spec: AngleSpec) -> List[AnglePair]:
    """Pairs where both legs produced a value for the same shot."""
    pairs: List[AnglePair] = []
    for rec in records:
        iwr = _to_float(rec.data.get(spec.iwr_field))
        camera = _to_float(rec.data.get(spec.camera_field))
        if iwr is None or camera is None:
            continue
        pairs.append(
            AnglePair(
                shot_number=rec.shot_number,
                club=rec.club,
                timestamp=rec.timestamp,
                iwr_deg=iwr,
                camera_deg=camera,
                delta_deg=angle_delta(camera, iwr),
                iwr_status=(
                    _as_str(rec.data.get(spec.iwr_status_field)) if spec.iwr_status_field else None
                ),
                camera_tier=(
                    _as_str(rec.data.get(spec.camera_tier_field))
                    if spec.camera_tier_field
                    else None
                ),
            )
        )
    return pairs


def _as_str(value) -> Optional[str]:
    return value if isinstance(value, str) and value else None


@dataclass
class DirectionPair:
    shot_number: Optional[int]
    club: str
    timestamp: Optional[str]
    iwr_signed_delta_deg: float
    predicted: str
    camera_direction: str
    agree: bool
    camera_tier: Optional[str]
    excluded_straight: bool = False


def build_direction_pairs(records: List[ShotRecord], *, sign: float = 1.0) -> List[DirectionPair]:
    """Camera spin-axis proxy vs the production IWR derivation.

    The production spin axis is ``HLA - club path`` (server.py), and on
    this rig both legs come from the IWR: the prediction here mirrors that
    derivation exactly, using ``iwr6843_horizontal_deg`` and the
    experimental IWR club path. ``sign`` flips the convention when the
    first recorded session shows the camera's image-space sign is
    inverted (reported, never auto-applied).
    """
    pairs: List[DirectionPair] = []
    for rec in records:
        iwr_h = _to_float(rec.data.get("iwr6843_horizontal_deg"))
        iwr_path = _to_float(rec.data.get("experimental_club_path_deg"))
        camera_dir = _as_str(rec.data.get("experimental_camera_spin_axis_direction"))
        if iwr_h is None or iwr_path is None or camera_dir not in ("right", "left"):
            continue
        signed = angle_delta(iwr_h, iwr_path)
        straight = abs(signed) < DIRECTION_DEADBAND_DEG
        predicted = "right" if sign * signed > 0.0 else "left"
        pairs.append(
            DirectionPair(
                shot_number=rec.shot_number,
                club=rec.club,
                timestamp=rec.timestamp,
                iwr_signed_delta_deg=round(signed, 3),
                predicted=predicted,
                camera_direction=camera_dir,
                agree=predicted == camera_dir,
                camera_tier=_as_str(rec.data.get("experimental_camera_spin_axis_confidence")),
                excluded_straight=straight,
            )
        )
    return pairs


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def summarize_deltas(deltas: List[float]) -> Dict[str, object]:
    """n, median bias, RMSE, MAD, min, max — the frozen metric set."""
    if not deltas:
        return {"n": 0}
    median = statistics.median(deltas)
    return {
        "n": len(deltas),
        "median_bias_deg": round(median, 3),
        "rmse_deg": round(math.sqrt(statistics.fmean(d * d for d in deltas)), 3),
        "mad_deg": round(statistics.median([abs(d - median) for d in deltas]), 3),
        "min_deg": round(min(deltas), 3),
        "max_deg": round(max(deltas), 3),
    }


def tier_correlation(pairs: List[AnglePair]) -> Dict[str, object]:
    """Pre-registered tier rule: 'high' mean |error| < 'experimental' mean.

    ``not_evaluable`` when either tier has fewer than ``MIN_TIER_SAMPLES``
    pairs — the rule can't judge a gate nobody uses, and that is reported
    as such rather than waved through. ``fail`` when the ordering is
    reversed or equal: the confidence tiers would be theater.
    """
    by_tier: Dict[str, List[float]] = {"high": [], "experimental": []}
    for pair in pairs:
        if pair.camera_tier in by_tier:
            by_tier[pair.camera_tier].append(abs(pair.delta_deg))
    high = by_tier["high"]
    exp = by_tier["experimental"]
    result: Dict[str, object] = {
        "high_n": len(high),
        "experimental_n": len(exp),
        "high_mean_abs_err_deg": round(statistics.fmean(high), 3) if high else None,
        "experimental_mean_abs_err_deg": round(statistics.fmean(exp), 3) if exp else None,
    }
    if len(high) < MIN_TIER_SAMPLES or len(exp) < MIN_TIER_SAMPLES:
        result["status"] = "not_evaluable"
    elif statistics.fmean(high) < statistics.fmean(exp):
        result["status"] = "pass"
    else:
        result["status"] = "fail"
    return result


def iwr_accepted_fraction(pairs: List[AnglePair]) -> Optional[float]:
    """Fraction of pairs where the IWR leg's internal gate accepted.

    Mirrors ``ClubPathResult.accepted`` (status starts with "accepted").
    Informational only — candidate values are still legitimate comparison
    data, and the export carries per-pair status for offline slicing.
    """
    statuses = [p.iwr_status for p in pairs if p.iwr_status]
    if not statuses:
        return None
    accepted = sum(1 for s in statuses if s.startswith("accepted"))
    return round(accepted / len(statuses), 3)


def evaluate_angle_metric(spec: AngleSpec, pairs: List[AnglePair]) -> Dict[str, object]:
    """Apply the frozen criteria to one angle field.

    Verdicts:
      * ``no_data`` — no shot had both legs.
      * ``insufficient_data`` — pooled n < ``MIN_PAIRS_PER_CLUB``; nothing
        can be concluded, promotion stays blocked.
      * ``fail`` — a criterion is violated; no club may promote; the
        estimator disagreement must be understood first.
      * ``pass`` — pooled criteria met; per-club eligibility is listed
        separately (a club promotes only with n >= 30 of its own).
    """
    summary = summarize_deltas([p.delta_deg for p in pairs])
    metric: Dict[str, object] = {
        "key": spec.key,
        "label": spec.label,
        "chained": spec.chained,
        "summary": summary,
    }
    if summary["n"] == 0:
        metric["status"] = "no_data"
        return metric

    by_club: Dict[str, Dict[str, object]] = {}
    clubs = sorted({p.club for p in pairs if p.club})
    for club in clubs:
        club_pairs = [p for p in pairs if p.club == club]
        club_summary = summarize_deltas([p.delta_deg for p in club_pairs])
        club_summary["eligible_n"] = club_summary["n"] >= MIN_PAIRS_PER_CLUB
        by_club[club] = club_summary
    metric["per_club"] = by_club

    violations: List[str] = []
    if abs(summary["median_bias_deg"]) > MAX_MEDIAN_BIAS_DEG:
        violations.append(
            f"median bias {summary['median_bias_deg']:+} deg exceeds +/-{MAX_MEDIAN_BIAS_DEG} deg"
        )
    if summary["rmse_deg"] > MAX_RMSE_DEG:
        violations.append(f"RMSE {summary['rmse_deg']} deg exceeds {MAX_RMSE_DEG} deg")

    if spec.camera_tier_field:
        tiers = tier_correlation(pairs)
        metric["tier_correlation"] = tiers
        if tiers["status"] == "fail":
            violations.append(
                "confidence tiers do not correlate with error "
                f"(high {tiers['high_mean_abs_err_deg']} deg vs experimental "
                f"{tiers['experimental_mean_abs_err_deg']} deg)"
            )

    metric["iwr_accepted_fraction"] = iwr_accepted_fraction(pairs)
    metric["violations"] = violations
    if violations:
        metric["status"] = "fail"
    elif summary["n"] < MIN_PAIRS_PER_CLUB:
        metric["status"] = "insufficient_data"
    else:
        metric["status"] = "pass"
    return metric


def summarize_direction(pairs: List[DirectionPair]) -> Dict[str, object]:
    """Agreement statistic over non-straight shots; straight ones are counted."""
    usable = [p for p in pairs if not p.excluded_straight]
    result: Dict[str, object] = {
        "n_total": len(pairs),
        "n_excluded_straight": sum(1 for p in pairs if p.excluded_straight),
        "n": len(usable),
    }
    if not usable:
        result["status"] = "no_data"
        return result
    agrees = sum(1 for p in usable if p.agree)
    rate = agrees / len(usable)
    result["agreement"] = round(rate, 4)
    # The inverted-convention diagnostic: flipping the sign flips every
    # prediction, so the agreement under the opposite convention is
    # exactly 1 - rate. Reported so a convention inversion is visible;
    # never applied automatically.
    result["inverted_agreement"] = round(1.0 - rate, 4)
    by_club: Dict[str, Dict[str, object]] = {}
    for club in sorted({p.club for p in usable if p.club}):
        club_pairs = [p for p in usable if p.club == club]
        club_agree = sum(1 for p in club_pairs if p.agree)
        by_club[club] = {
            "n": len(club_pairs),
            "agreement": round(club_agree / len(club_pairs), 4),
            "eligible_n": len(club_pairs) >= MIN_PAIRS_PER_CLUB,
        }
    result["per_club"] = by_club
    if len(usable) < MIN_PAIRS_PER_CLUB:
        result["status"] = "insufficient_data"
    elif rate < MIN_DIRECTION_AGREEMENT:
        result["status"] = "fail"
    else:
        result["status"] = "pass"
    return result


def audit_logged_delta(records: List[ShotRecord]) -> Dict[str, object]:
    """Integrity audit: recomputed camera-IWR delta vs the logged one.

    Reported, never gates. A mismatch means the live fusion decision and
    the session log disagree somewhere — worth knowing, not worth blocking
    a cross-validation run over.
    """
    checked = 0
    mismatched = 0
    max_diff = 0.0
    for rec in records:
        logged = _to_float(rec.data.get("experimental_camera_iwr_delta_deg"))
        iwr = _to_float(rec.data.get("iwr6843_horizontal_deg"))
        camera = _to_float(rec.data.get("experimental_camera_horizontal_deg"))
        if logged is None or iwr is None or camera is None:
            continue
        checked += 1
        diff = abs(angle_delta(camera, iwr) - logged)
        max_diff = max(max_diff, diff)
        if diff > 0.01:
            mismatched += 1
    return {
        "n_checked": checked,
        "n_mismatched": mismatched,
        "max_abs_diff_deg": round(max_diff, 4),
    }


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

_VERDICT_TEXT = {
    "pass": "PASS — criteria met",
    "fail": "FAIL — criteria violated; no promotion, understand first",
    "insufficient_data": f"INSUFFICIENT — fewer than {MIN_PAIRS_PER_CLUB} pairs; "
    "promotion stays blocked",
    "no_data": "NO DATA — no shot had both legs",
}


def format_report(result: Dict[str, object]) -> str:
    lines: List[str] = []
    lines.append("Internal sensor cross-validation (IWR6843 vs camera)")
    sessions = result.get("sessions") or []
    lines.append(f"Session log(s): {', '.join(str(s) for s in sessions) or '(none)'}")
    lines.append(f"Shots loaded: {result.get('shots_loaded', 0)}")
    lines.append("")
    lines.append("Pre-registered criteria (frozen, not tunable):")
    lines.append(f"  * n >= {MIN_PAIRS_PER_CLUB} paired shots per club")
    lines.append(f"  * |median bias| <= {MAX_MEDIAN_BIAS_DEG} deg, RMSE <= {MAX_RMSE_DEG} deg")
    lines.append(f"  * direction agreement >= {int(MIN_DIRECTION_AGREEMENT * 100)}%")
    lines.append("  * 'high' tier mean |error| < 'experimental' tier mean")
    lines.append("")

    for metric in result.get("metrics", []):
        lines.append(f"{metric['label']} ({metric['key']})")
        if metric.get("chained"):
            lines.append(f"  {CHAIN_DEPENDENCY_NOTE}")
        summary = metric["summary"]
        if summary["n"] == 0:
            lines.append("  no comparable shots")
        else:
            lines.append(
                f"  n={summary['n']}  bias={summary['median_bias_deg']:+} deg  "
                f"RMSE={summary['rmse_deg']} deg  MAD={summary['mad_deg']} deg  "
                f"range=[{summary['min_deg']}, {summary['max_deg']}] deg"
            )
            for club, club_summary in metric.get("per_club", {}).items():
                eligible = (
                    "eligible n" if club_summary["eligible_n"] else f"below {MIN_PAIRS_PER_CLUB}"
                )
                lines.append(
                    f"    {club}: n={club_summary['n']}  "
                    f"bias={club_summary['median_bias_deg']:+} deg  "
                    f"RMSE={club_summary['rmse_deg']} deg  ({eligible})"
                )
            tiers = metric.get("tier_correlation")
            if tiers:
                lines.append(
                    f"  tier correlation: {tiers['status']} "
                    f"(high n={tiers['high_n']} mean {tiers['high_mean_abs_err_deg']} deg; "
                    f"experimental n={tiers['experimental_n']} "
                    f"mean {tiers['experimental_mean_abs_err_deg']} deg)"
                )
            fraction = metric.get("iwr_accepted_fraction")
            if fraction is not None:
                lines.append(f"  IWR internal-gate accepted fraction: {fraction:.0%}")
        for violation in metric.get("violations", []):
            lines.append(f"  VIOLATION: {violation}")
        lines.append(f"  VERDICT: {_VERDICT_TEXT[metric['status']]}")
        lines.append("")

    direction = result.get("direction")
    if direction:
        lines.append("Spin-axis direction (camera proxy vs IWR HLA-path derivation)")
        if direction["status"] == "no_data" and direction["n_total"] == 0:
            lines.append("  no comparable shots")
        else:
            lines.append(
                f"  n={direction['n']} of {direction['n_total']} "
                f"({direction['n_excluded_straight']} straight excluded, "
                f"|IWR delta| < {DIRECTION_DEADBAND_DEG} deg)"
            )
            if direction["n"]:
                lines.append(
                    f"  agreement={direction['agreement']:.1%}  "
                    f"inverted convention={direction['inverted_agreement']:.1%} "
                    f"(sign={result.get('spin_axis_sign', 1.0):+})"
                )
                for club, club_summary in direction.get("per_club", {}).items():
                    lines.append(
                        f"    {club}: n={club_summary['n']}  "
                        f"agreement={club_summary['agreement']:.1%}"
                    )
        lines.append(f"  VERDICT: {_VERDICT_TEXT[direction['status']]}")
        lines.append("")

    audit = result.get("delta_audit")
    if audit and audit["n_checked"]:
        lines.append(
            f"Logged-delta integrity audit (report only): {audit['n_checked']} checked, "
            f"{audit['n_mismatched']} mismatched, max diff {audit['max_abs_diff_deg']} deg"
        )
        lines.append("")

    lines.append(
        "Remember: every field compared here is an estimate on one leg or "
        "the other. This harness measures agreement between two internal "
        "sensors; external accuracy still comes from the SkyTrak "
        "verification pipeline."
    )
    return "\n".join(lines)


def export_pairs(result: Dict[str, object], path: Path) -> None:
    """Write every compared pair for offline offset fitting (Phase 2)."""
    payload = {
        "generated_from": result.get("sessions"),
        "spin_axis_sign": result.get("spin_axis_sign"),
        "angle_pairs": result.get("exported_angle_pairs", []),
        "direction_pairs": result.get("exported_direction_pairs", []),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def evaluate(
    records: List[ShotRecord],
    sessions: List[Path],
    *,
    sign: float = 1.0,
) -> Dict[str, object]:
    metrics: List[Dict[str, object]] = []
    exported_angle: List[Dict[str, object]] = []
    for spec in ANGLE_SPECS:
        pairs = build_angle_pairs(records, spec)
        metric = evaluate_angle_metric(spec, pairs)
        metrics.append(metric)
        for pair in pairs:
            exported_angle.append(
                {
                    "metric": spec.key,
                    "shot_number": pair.shot_number,
                    "club": pair.club,
                    "timestamp": pair.timestamp,
                    "iwr_deg": pair.iwr_deg,
                    "camera_deg": pair.camera_deg,
                    "delta_deg": pair.delta_deg,
                    "iwr_status": pair.iwr_status,
                    "camera_tier": pair.camera_tier,
                }
            )

    direction_pairs = build_direction_pairs(records, sign=sign)
    direction = summarize_direction(direction_pairs)
    exported_direction = [
        {
            "shot_number": pair.shot_number,
            "club": pair.club,
            "timestamp": pair.timestamp,
            "iwr_signed_delta_deg": pair.iwr_signed_delta_deg,
            "predicted": pair.predicted,
            "camera_direction": pair.camera_direction,
            "agree": pair.agree,
            "camera_tier": pair.camera_tier,
            "excluded_straight": pair.excluded_straight,
        }
        for pair in direction_pairs
    ]

    return {
        "sessions": [str(p) for p in sessions],
        "shots_loaded": len(records),
        "spin_axis_sign": sign,
        "metrics": metrics,
        "direction": direction,
        "delta_audit": audit_logged_delta(records),
        "exported_angle_pairs": exported_angle,
        "exported_direction_pairs": exported_direction,
    }


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Cross-validate IWR6843 and camera estimates from session logs.",
    )
    parser.add_argument(
        "--session",
        nargs="+",
        required=True,
        type=Path,
        help="OpenFlight session log(s) (JSONL) with shot_detected entries.",
    )
    parser.add_argument(
        "--spin-axis-sign",
        type=float,
        choices=(1.0, -1.0),
        default=1.0,
        help="Flip the camera image-space sign convention when the first "
        "recorded session shows it is inverted (diagnostic, reported both "
        "ways; never applied automatically).",
    )
    parser.add_argument("--json", type=Path, default=None, help="Write the report as JSON.")
    parser.add_argument(
        "--export-pairs",
        type=Path,
        default=None,
        help="Write every compared pair as JSON for offline offset fitting.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    missing = [str(p) for p in args.session if not p.exists()]
    if missing:
        print(f"error: session log(s) not found: {', '.join(missing)}", file=sys.stderr)
        return 2

    records = load_records(list(args.session))
    result = evaluate(records, list(args.session), sign=args.spin_axis_sign)

    print(format_report(result))

    if args.json:
        report_payload = {k: v for k, v in result.items() if not k.startswith("exported_")}
        args.json.write_text(json.dumps(report_payload, indent=2) + "\n", encoding="utf-8")
    if args.export_pairs:
        export_pairs(result, args.export_pairs)

    violated = any(m["status"] == "fail" for m in result["metrics"]) or (
        result["direction"]["status"] == "fail"
    )
    return 1 if violated else 0


if __name__ == "__main__":
    raise SystemExit(main())
