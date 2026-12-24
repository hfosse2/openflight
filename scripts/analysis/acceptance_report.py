#!/usr/bin/env python3
"""Acceptance report for one IWR6843 session against its oracle export (plan §14.4).

    uv run python scripts/analysis/acceptance_report.py SESSION.jsonl \\
        --trackman swingsync-2026-12-10.csv [--json OUT.json]

Reports the §14.4 stage funnel (reference shots, OPS shots, triggers, matched
captures, valid full dumps), the §5.3 end-to-end coverage per metric, the
estimator coverage over valid full dumps, the radar-sourced angle error
statistics (bias, MAE, RMSE, P50/P90/P95, sign correctness, straight-shot
bias), the non-shot false-acceptance control, and the host-vs-onboard
paired common-subset comparison, with missing-oracle values accounted
separately. Read-only: no radar, no UART, no dump files opened.

Coverage definitions (frozen with the reviewer):

- The end-to-end denominator is the eligible clean reference shots: real
  (non-practice) swings whose oracle export carries a value for the metric.
  Unpaired oracle shots are real swings the radar never saw, so they count in
  the denominator and never in the numerator; unpaired session shots have no
  oracle value and are reported as missing oracle, never as radar failures;
  practice swings are excluded and counted.
- The numerator counts only shots whose displayed angle source is "radar" —
  a genuine measurement. Estimated, camera, and null sources do not count.

Valid full dumps are session-level: a capture entry with no capture error, a
nonzero byte count, and a saved path. Re-parsing the dump files is the
estimator tooling's job, not this report's.

OPS shots are the shots the kiosk processed (a ball speed present); the
per-shot acceptance flags come from the logged block that reference_build
derives once. Angle errors score only shots whose displayed source is
"radar", per metric, overall and per club group. The false-acceptance
control counts published and estimator ghosts on practice swings. The
host-vs-onboard comparison scores the shots both estimators accepted, so
differing coverage cannot flatter either one. Bootstrap intervals are a
later §14.4 slice.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from statistics import median

from openflight.iwr6843 import reference_build as rb
from openflight.iwr6843.datasets import (  # pylint: disable=redefined-builtin
    CLUB_GROUPS,
    FieldStats,
    ReferenceError,
    club_group,
    field_stats,
    format_field_stats,
)
from openflight.iwr6843.session_facts import index_by_shot, load_entries, trigger_counts
from openflight.iwr6843.shot_accounting import (
    RADAR_SOURCE,
    OpsShot,
    ReferenceShot,
    ShotFlags,
    build_funnel,
    end_to_end_coverage,
    false_acceptance,
    valid_capture_coverage,
)

# §5.3 gates: sign correctness at |oracle HLA| >= 3 deg, straight bias at SHAPE_STRAIGHT_DEG.
SIGN_THRESHOLD_DEG = 3.0


def _record_from_session(
    shot: rb.SessionShot, *, paired: bool, vla_deg: float | None, hla_deg: float | None
) -> ReferenceShot:
    """A session shot's displayed sources and practice flag, with its oracle
    angle (None when the shot has no oracle value to be measured against)."""
    return ReferenceShot(
        vla_deg=vla_deg,
        hla_deg=hla_deg,
        paired=paired,
        displayed_vla_source=shot.logged.get("displayed_vla_source"),
        displayed_hla_source=shot.logged.get("displayed_hla_source"),
        practice_swing=bool(shot.logged.get("practice_swing")),
    )


def reference_shot_records(pairing: rb.Pairing) -> list[ReferenceShot]:
    """One record per real swing: paired shots carry the oracle's angle,
    unpaired session shots carry none (missing oracle), and unpaired oracle
    shots are real swings the radar never saw."""
    records = [
        _record_from_session(
            shot, paired=True, vla_deg=tm.vertical_launch_deg, hla_deg=tm.horizontal_launch_deg
        )
        for shot, tm in pairing.pairs
    ]
    records += [
        _record_from_session(shot, paired=False, vla_deg=None, hla_deg=None)
        for shot in pairing.unpaired_session
    ]
    records += [
        ReferenceShot(
            vla_deg=tm.vertical_launch_deg,
            hla_deg=tm.horizontal_launch_deg,
            paired=False,
        )
        for tm in pairing.unpaired_trackman
    ]
    return records


def ops_shot_records(
    session_shots: list[rb.SessionShot], captures: dict[int, dict]
) -> list[OpsShot]:
    """One record per processed OPS shot; the acceptance flags are the ones
    reference_build derived into the logged block."""
    records = []
    for shot in session_shots:
        capture = captures.get(shot.number) or {}
        present = bool(capture)
        valid = (
            present
            and capture.get("capture_error") is None
            and bool(capture.get("capture_bytes"))
            and bool(capture.get("capture_path"))
        )
        logged = shot.logged
        records.append(
            OpsShot(
                capture_present=present,
                capture_valid=valid,
                onboard_vla_accepted=bool(logged.get("onboard_vla_accepted")),
                onboard_hla_accepted=bool(logged.get("onboard_hla_accepted")),
                host_vla_accepted=bool(logged.get("host_vla_accepted")),
                host_hla_accepted=bool(logged.get("host_hla_accepted")),
            )
        )
    return records


def shot_flag_records(session_shots: list[rb.SessionShot]) -> list[ShotFlags]:
    """One record per session shot for the false-acceptance control: the
    practice flag, the displayed sources, and the estimator acceptance flags,
    all from the logged block reference_build derived."""
    return [
        ShotFlags(
            practice_swing=bool(shot.logged.get("practice_swing")),
            displayed_vla_source=shot.logged.get("displayed_vla_source"),
            displayed_hla_source=shot.logged.get("displayed_hla_source"),
            onboard_vla_accepted=bool(shot.logged.get("onboard_vla_accepted")),
            onboard_hla_accepted=bool(shot.logged.get("onboard_hla_accepted")),
            host_vla_accepted=bool(shot.logged.get("host_vla_accepted")),
            host_hla_accepted=bool(shot.logged.get("host_hla_accepted")),
        )
        for shot in session_shots
    ]


def _radar_hla_delta(shot: rb.SessionShot, tm: rb.TrackmanShot) -> float | None:
    """Displayed minus oracle HLA when the displayed source is radar and both
    values exist; None otherwise."""
    if shot.logged.get("displayed_hla_source") != RADAR_SOURCE:
        return None
    displayed = shot.logged.get("displayed_hla_deg")
    oracle = tm.horizontal_launch_deg
    if displayed is None or oracle is None:
        return None
    return displayed - oracle


def _paired_deltas(
    pairing: rb.Pairing,
) -> list[tuple[rb.TrackmanShot, dict[str, float]]]:
    """Per paired shot, the radar-sourced displayed-minus-oracle angle
    deltas, with the oracle shot for its club. Practice swings are excluded:
    they belong to the non-shot accounting, not the end-to-end accuracy."""
    out = []
    for shot, tm in pairing.pairs:
        if shot.logged.get("practice_swing"):
            continue
        delta: dict[str, float] = {}
        if shot.logged.get("displayed_vla_source") == RADAR_SOURCE:
            value = shot.logged.get("displayed_vla_deg")
            if value is not None and tm.vertical_launch_deg is not None:
                delta["vertical_launch_deg"] = value - tm.vertical_launch_deg
        hla_delta = _radar_hla_delta(shot, tm)
        if hla_delta is not None:
            delta["horizontal_launch_deg"] = hla_delta
        if delta:
            out.append((tm, delta))
    return out


def error_records(pairing: rb.Pairing) -> list[ReferenceError]:
    """Measured-minus-oracle angle errors for paired shots whose displayed
    angle came from the radar — the end-to-end accuracy §5.3 gates."""
    return [ReferenceError(delta) for _tm, delta in _paired_deltas(pairing)]


def error_records_by_club(pairing: rb.Pairing) -> dict[str, list[ReferenceError]]:
    """The same errors grouped by the oracle shot's club group, in
    CLUB_GROUPS order; anything unclassifiable stays under "unclassified" so
    no shot disappears from the accounting."""
    groups: dict[str, list[ReferenceError]] = {}
    for tm, delta in _paired_deltas(pairing):
        group = club_group(rb.club_name(tm.club)) or "unclassified"
        groups.setdefault(group, []).append(ReferenceError(delta))
    ordered = {g: groups[g] for g in CLUB_GROUPS if g in groups}
    if "unclassified" in groups:
        ordered["unclassified"] = groups["unclassified"]
    return ordered


def sign_and_straight(pairing: rb.Pairing) -> dict:
    """Left/right sign accuracy for |oracle HLA| >= 3 deg and the straight-shot
    bias for |oracle HLA| <= 2 deg, over radar-sourced displayed HLA of
    non-practice shots. A sign counts correct only when displayed and oracle
    share a strictly nonzero sign: a zero displayed HLA has no direction and
    cannot validate one."""
    sign_total = 0
    sign_correct = 0
    straight_abs: list[float] = []
    straight_signed: list[float] = []
    for shot, tm in pairing.pairs:
        if shot.logged.get("practice_swing"):
            continue
        hla_delta = _radar_hla_delta(shot, tm)
        if hla_delta is None:
            continue
        oracle = tm.horizontal_launch_deg
        displayed = oracle + hla_delta
        if abs(oracle) >= SIGN_THRESHOLD_DEG:
            sign_total += 1
            if displayed * oracle > 0:
                sign_correct += 1
        elif abs(oracle) <= rb.SHAPE_STRAIGHT_DEG:
            straight_abs.append(abs(hla_delta))
            straight_signed.append(hla_delta)
    return {
        "sign_total": sign_total,
        "sign_correct": sign_correct,
        "straight_count": len(straight_abs),
        "straight_median_abs_deg": median(straight_abs) if straight_abs else None,
        "straight_median_signed_deg": median(straight_signed) if straight_signed else None,
    }


def paired_comparison(pairing: rb.Pairing) -> dict:
    """Host vs onboard on the paired common subset (§5.3, §14.3): the shots
    both estimators accepted for one metric, so differing coverage cannot
    artificially improve either estimator's error. Per-estimator errors need
    an oracle value and are counted against it; the onboard-minus-host delta
    needs none. Practice swings are excluded, as in every other accuracy
    cohort. Each block's rows use the metric's own field name; the delta is
    the per-shot onboard value minus the host value."""
    real = [(shot, tm) for shot, tm in pairing.pairs if not shot.logged.get("practice_swing")]
    result: dict = {}
    for field, metric_key, host_key, onboard_ok, host_ok, oracle_deg in (
        (
            "vertical_launch_deg",
            "onboard_vla_metric",
            "lcmf_vla_deg",
            "onboard_vla_accepted",
            "host_vla_accepted",
            lambda tm: tm.vertical_launch_deg,
        ),
        (
            "horizontal_launch_deg",
            "onboard_hla_metric",
            "host_hla_deg",
            "onboard_hla_accepted",
            "host_hla_accepted",
            lambda tm: tm.horizontal_launch_deg,
        ),
    ):
        common = 0
        missing_oracle = 0
        errors: dict[str, list[ReferenceError]] = {"onboard": [], "host": [], "delta": []}
        for shot, tm in real:
            logged = shot.logged
            if not (logged.get(onboard_ok) and logged.get(host_ok)):
                continue
            common += 1
            onboard_value = (logged.get(metric_key) or {}).get("value")
            host_value = logged.get(host_key)
            errors["delta"].append(ReferenceError({field: onboard_value - host_value}))
            truth = oracle_deg(tm)
            if truth is None:
                missing_oracle += 1
                continue
            errors["onboard"].append(ReferenceError({field: onboard_value - truth}))
            errors["host"].append(ReferenceError({field: host_value - truth}))
        result[field] = {
            "common": common,
            "scored": common - missing_oracle,
            "missing_oracle": missing_oracle,
            "onboard": [asdict(stats) for stats in field_stats(errors["onboard"])],
            "host": [asdict(stats) for stats in field_stats(errors["host"])],
            "delta": [asdict(stats) for stats in field_stats(errors["delta"])],
        }
    return result


def build_report(session_path: Path, oracle_path: Path, *, match_window_s: float) -> dict:
    """Pair the session with the oracle export and account every shot."""
    entries, malformed = load_entries(session_path)
    captures, _duplicates = index_by_shot(entries, "iwr6843_capture")
    session_shots, _start = rb.session_from_entries(entries, session_id=Path(session_path).stem)
    oracle = rb.load_swingsync(oracle_path)
    pairing = rb.pair_by_clock(session_shots, oracle, match_window_s=match_window_s)
    ops = ops_shot_records(session_shots, captures)
    triggers = trigger_counts(entries)
    return {
        "session": str(session_path),
        "oracle": str(oracle_path),
        "malformed_lines": malformed,
        "triggers": asdict(triggers),
        "pairing": {
            "paired": len(pairing.pairs),
            "offset_s": pairing.offset_s,
            "unpaired_session": len(pairing.unpaired_session),
            "unpaired_oracle": len(pairing.unpaired_trackman),
        },
        "funnel": asdict(
            build_funnel(reference_shots=len(oracle), ops_shots=ops, triggers=triggers)
        ),
        "end_to_end": asdict(end_to_end_coverage(reference_shot_records(pairing))),
        "valid_capture": asdict(valid_capture_coverage(ops)),
        "accuracy": {
            "fields": [asdict(stats) for stats in field_stats(error_records(pairing))],
            "by_club": {
                group: [asdict(stats) for stats in field_stats(errors)]
                for group, errors in error_records_by_club(pairing).items()
            },
            "sign_straight": sign_and_straight(pairing),
        },
        "false_acceptance": asdict(false_acceptance(shot_flag_records(session_shots))),
        "paired_comparison": paired_comparison(pairing),
    }


def _fmt_ratio(count: int, denominator: int, ratio: float | None) -> str:
    if ratio is None:
        return f"{count}/{denominator}"
    return f"{count}/{denominator} ({ratio:.1%})"


def format_report(report: dict) -> str:
    """Human-readable acceptance report."""
    pairing = report["pairing"]
    funnel = report["funnel"]
    lines = [
        f"== acceptance report: {report['session']} ==",
        f"oracle {report['oracle']}: paired {pairing['paired']}, "
        f"clock offset {pairing['offset_s']:+.1f} s, unpaired "
        f"{pairing['unpaired_session']} session / {pairing['unpaired_oracle']} oracle",
        "",
        "funnel:",
        f"  reference shots   {funnel['reference_shots']}",
        f"  OPS shots         {funnel['ops_shots']}",
        f"  triggers          {funnel['triggers_total']} total / "
        f"{funnel['triggers_accepted']} accepted / {funnel['triggers_rejected']} rejected",
        f"  matched captures  {funnel['matched_captures']}",
        f"  valid full dumps  {funnel['valid_full_dumps']}",
    ]
    end = report["end_to_end"]
    lines += [
        "",
        "end-to-end coverage (eligible: real shots with an oracle value; "
        'published: displayed source "radar"):',
        f"  practice excluded {end['practice_excluded']}",
    ]
    for metric in ("vla", "hla"):
        cov = end[metric]
        lines.append(
            f"  {metric.upper()}: {_fmt_ratio(cov['published'], cov['eligible'], cov['ratio'])}"
            f" published, missing oracle {cov['missing_oracle']}"
        )
    valid = report["valid_capture"]
    lines += ["", f"estimator coverage over valid full dumps ({valid['valid_dumps']}):"]
    for name in ("onboard_vla", "onboard_hla", "host_vla", "host_hla"):
        cov = valid[name]
        lines.append(
            f"  {name:<12} {_fmt_ratio(cov['accepted'], cov['denominator'], cov['ratio'])}"
        )
    accuracy = report["accuracy"]
    stats = [FieldStats(**row) for row in accuracy["fields"]]
    lines += [
        "",
        format_field_stats(
            stats, title="radar-sourced angle error (displayed minus oracle), paired shots"
        ),
    ]
    for group, rows in accuracy["by_club"].items():
        lines += [
            "",
            format_field_stats([FieldStats(**row) for row in rows], title=f"club group: {group}"),
        ]
    sign = accuracy["sign_straight"]
    lines.append(
        f"sign correctness (|oracle HLA| >= {SIGN_THRESHOLD_DEG:g} deg): "
        f"{sign['sign_correct']}/{sign['sign_total']}"
    )
    if sign["straight_count"]:
        lines.append(
            f"straight shots (|oracle HLA| <= {rb.SHAPE_STRAIGHT_DEG:g} deg): "
            f"median |error| {sign['straight_median_abs_deg']:.2f} deg "
            f"(signed median {sign['straight_median_signed_deg']:+.2f}) "
            f"over {sign['straight_count']}"
        )
    else:
        lines.append("straight shots (|oracle HLA| <= 2 deg): none in cohort")
    ghosts = report["false_acceptance"]
    lines += [
        "",
        "non-shot false acceptance (practice swings — the only non-shot class",
        "session logs carry; waggles and walking that never became OPS shots",
        "appear only as triggers):",
        f"  practice swings    {ghosts['practice_total']}",
        f"  published ghosts   VLA {ghosts['vla_published']}, HLA {ghosts['hla_published']}",
        f"  estimator ghosts   onboard VLA {ghosts['onboard_vla_accepted']},"
        f" HLA {ghosts['onboard_hla_accepted']};"
        f" host VLA {ghosts['host_vla_accepted']}, HLA {ghosts['host_hla_accepted']}",
    ]
    lines += ["", "host vs onboard, paired common subset (both estimators accepted):"]
    for field, block in report["paired_comparison"].items():
        lines.append(
            f"  {field}: common {block['common']}, scored {block['scored']},"
            f" missing oracle {block['missing_oracle']}"
        )
        if block["common"]:
            for label, title in (
                ("onboard", "onboard error vs oracle"),
                ("host", "host error vs oracle"),
                ("delta", "delta: onboard minus host"),
            ):
                lines.append(
                    format_field_stats(
                        [FieldStats(**row) for row in block[label]],
                        title=f"  {field} {title}",
                    )
                )
    if report["malformed_lines"]:
        lines.append(f"malformed lines skipped: {report['malformed_lines']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: one session log, one oracle export."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("session", type=Path, help="kiosk session JSONL log")
    parser.add_argument("--trackman", required=True, type=Path, help="SwingSync oracle CSV")
    parser.add_argument("--match-window-s", type=float, default=rb.DEFAULT_MATCH_WINDOW_S)
    parser.add_argument("--json", type=Path, default=None, help="write the structured report here")
    args = parser.parse_args(argv)

    try:
        report = build_report(args.session, args.trackman, match_window_s=args.match_window_s)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(format_report(report))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"[REPORT] JSON written: {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
