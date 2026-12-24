#!/usr/bin/env python3
"""Acceptance report for one IWR6843 session against its oracle export (plan §14.4).

    uv run python scripts/analysis/acceptance_report.py SESSION.jsonl \\
        --trackman swingsync-2026-12-10.csv [--json OUT.json]

Reports the §14.4 stage funnel (reference shots, OPS shots, triggers, matched
captures, valid full dumps), the §5.3 end-to-end coverage per metric, and the
estimator coverage over valid full dumps, with missing-oracle values accounted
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
derives once. Per-club breakdowns, error statistics, and bootstrap intervals
are later §14.4 slices, not yet in this report.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from openflight.iwr6843 import reference_build as rb
from openflight.iwr6843.session_facts import index_by_shot, load_entries, trigger_counts
from openflight.iwr6843.shot_accounting import (
    OpsShot,
    ReferenceShot,
    build_funnel,
    end_to_end_coverage,
    valid_capture_coverage,
)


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


def build_report(session_path: Path, oracle_path: Path, *, match_window_s: float) -> dict:
    """Pair the session with the oracle export and account every shot."""
    entries, malformed = load_entries(session_path)
    captures, _duplicates = index_by_shot(entries, "iwr6843_capture")
    session_shots, _start = rb.load_session(session_path)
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
