#!/usr/bin/env python3
"""Read-only per-shot summary of IWR6843 session logs.

    uv run python scripts/analysis/summarize_iwr_session.py SESSION.jsonl [...] [--json OUT.json]

Reads kiosk ``session_*.jsonl`` logs (``shot_detected`` + ``iwr6843_capture``
+ ``iwr_ops_comparison`` joined by shot number) and ``calibrate.py``
``calibration_session.jsonl`` files. Reports status counts -- every capture
error, host estimator status, onboard verdict, displayed angle source, HLA
status and trigger-aim state, not only accepted shots -- plus one row per
shot with the fields the failure-classification table needs. Ball type,
oracle values and the git commit live in operator notes and manifests, not
in the JSONL. No hardware or UART access: safe on the offline analysis
machine.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

CALIBRATION_TYPES = frozenset(
    {"iwr6843_calibration_start", "iwr6843_calibration_shot", "iwr6843_calibration_summary"}
)
KIOSK_START_KEYS = (
    "session_id",
    "start_time",
    "mode",
    "trigger_type",
    "app_version",
    "firmware_version",
    "radar_port",
)
CALIBRATION_SETUP_KEYS = (
    "club",
    "cfg",
    "cal",
    "tee_m",
    "net_m",
    "tee_range_m",
    "shots_requested",
)


def load_entries(path: Path) -> tuple[list[dict], int]:
    """Return (entries, malformed_line_count); unparseable lines are skipped."""
    entries: list[dict] = []
    malformed = 0
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if isinstance(entry, dict):
                entries.append(entry)
            else:
                malformed += 1
    return entries, malformed


def _metric_view(metric: dict | None) -> dict | None:
    if not isinstance(metric, dict):
        return None
    return {
        key: metric.get(key)
        for key in (
            "value",
            "label",
            "confidence",
            "measured",
            "radial_only",
            "implausible",
            "fallback",
            "usable",
        )
    }


def _onboard_view(onboard: dict | None) -> dict | None:
    if not isinstance(onboard, dict):
        return None
    metrics = onboard.get("metrics") or {}
    impact_fit = onboard.get("impact_fit") or {}
    return {
        "verdict": onboard.get("verdict"),
        "impact_source": onboard.get("impact_source"),
        "ball_points": onboard.get("ball_points"),
        "club_points": onboard.get("club_points"),
        "domain_angle_confidence": (onboard.get("domains") or {}).get("angle"),
        "vertical_launch": _metric_view(metrics.get("vertical_launch")),
        "horizontal_launch": _metric_view(metrics.get("horizontal_launch")),
        "impact_fit_verdict": impact_fit.get("verdict"),
        "impact_fit_no_lock": impact_fit.get("no_lock"),
    }


def _host_view(measurement: dict | None) -> dict | None:
    if not isinstance(measurement, dict):
        return None
    return {
        "status": measurement.get("status"),
        "launch_angle_deg": measurement.get("launch_angle_deg"),
        "single_channel": measurement.get("single_channel"),
        "channels_used": measurement.get("channels_used"),
        "component_std_deg": measurement.get("component_std_deg"),
        "n_snapshots": measurement.get("n_snapshots"),
        "n_frames": measurement.get("n_frames"),
        "tracker_quality": measurement.get("tracker_quality"),
        "track_speed_mph": measurement.get("track_speed_mph"),
        "track_rms_bins": measurement.get("track_rms_bins"),
        "track_inliers": measurement.get("track_inliers"),
        "track_span_s": measurement.get("track_span_s"),
        "tdm_sign_used": measurement.get("tdm_sign_used"),
        "horizontal_status": measurement.get("horizontal_status"),
        "horizontal_deg": measurement.get("horizontal_deg"),
        "horizontal_confidence": measurement.get("horizontal_confidence"),
    }


def _trigger_aim_view(aim: dict | None) -> dict | None:
    if not isinstance(aim, dict):
        return None
    return {
        "aim": aim.get("aim"),
        "dest_source": aim.get("dest_source"),
        "trigger_bin": aim.get("trigger_bin"),
        "tape_bin": aim.get("tape_bin"),
        "dest_bin": aim.get("dest_bin"),
        "locked_bin": aim.get("locked_bin"),
        "mismatch_bins": aim.get("mismatch_bins"),
        "range_correction_m": aim.get("range_correction_m"),
    }


def _index_by_shot(entries: list[dict], entry_type: str) -> tuple[dict, int]:
    """Index entries of one type by shot_number; the last one wins, dups counted."""
    index: dict = {}
    duplicates = 0
    for entry in entries:
        if entry.get("type") != entry_type:
            continue
        number = entry.get("shot_number")
        if number in index:
            duplicates += 1
        index[number] = entry
    return index, duplicates


def _kiosk_shot_row(shot: dict, capture: dict | None, ops_check: dict | None) -> dict:
    capture = capture or {}
    no_ball = capture.get("no_ball")
    return {
        "shot_number": shot.get("shot_number"),
        "club": shot.get("club"),
        "mode": shot.get("mode"),
        "practice_swing": bool(shot.get("practice_swing"))
        or bool(isinstance(no_ball, dict) and no_ball.get("practice_swing")),
        "ball_speed_mph": shot.get("ball_speed_mph"),
        "club_speed_mph": shot.get("club_speed_mph"),
        "club_speed_source": shot.get("club_speed_source"),
        "vla": {
            "displayed_deg": shot.get("launch_angle_vertical"),
            "source": shot.get("launch_angle_vertical_source"),
            "confidence": shot.get("launch_angle_vertical_confidence"),
        },
        "hla": {
            "displayed_deg": shot.get("launch_angle_horizontal"),
            "source": shot.get("launch_angle_horizontal_source"),
            "confidence": shot.get("launch_angle_horizontal_confidence"),
        },
        "capture": {
            "present": bool(capture),
            "path": capture.get("capture_path"),
            "bytes": capture.get("capture_bytes"),
            "error": capture.get("capture_error"),
            "dump_duration_s": capture.get("dump_duration_s"),
            "trigger_delta_ms": capture.get("trigger_delta_ms"),
            "fire_record": isinstance(capture.get("fire_record"), dict),
            "trigger_aim": _trigger_aim_view(capture.get("trigger_aim")),
        },
        "onboard": _onboard_view(shot.get("iwr6843_onboard")),
        "host": _host_view(capture.get("measurement")),
        "ops_check": None
        if not isinstance(ops_check, dict)
        else {
            "ball_agreement": ops_check.get("ball_agreement"),
            "club_agreement": ops_check.get("club_agreement"),
        },
    }


def _kiosk_counts(rows: list[dict], capture_duplicates: int, orphan_captures: int) -> dict:
    capture_errors: Counter = Counter()
    host_status: Counter = Counter()
    host_hla_status: Counter = Counter()
    onboard_verdict: Counter = Counter()
    onboard_vla_label: Counter = Counter()
    vla_source: Counter = Counter()
    hla_source: Counter = Counter()
    aim_source: Counter = Counter()
    ball_agreement: Counter = Counter()
    club_agreement: Counter = Counter()
    single_channel_accepted = 0
    bin_mismatch = 0
    fire_records = 0
    for row in rows:
        capture = row["capture"]
        if capture["present"]:
            capture_errors[capture["error"] or "none"] += 1
        if capture["fire_record"]:
            fire_records += 1
        aim = capture["trigger_aim"]
        if isinstance(aim, dict):
            aim_source[aim.get("aim") or "none"] += 1
            if aim.get("mismatch_bins"):
                bin_mismatch += 1
        host = row["host"]
        host_status[(host or {}).get("status") or "no_measurement"] += 1
        host_hla_status[(host or {}).get("horizontal_status") or "none"] += 1
        if ((host or {}).get("status") or "").startswith("accepted") and (host or {}).get(
            "single_channel"
        ):
            single_channel_accepted += 1
        onboard = row["onboard"]
        onboard_verdict[(onboard or {}).get("verdict") or "no_onboard"] += 1
        vertical = (onboard or {}).get("vertical_launch")
        onboard_vla_label[(vertical or {}).get("label") or "none"] += 1
        vla_source[row["vla"]["source"] or "none"] += 1
        hla_source[row["hla"]["source"] or "none"] += 1
        ops = row["ops_check"] or {}
        ball_agreement[ops.get("ball_agreement") or "none"] += 1
        club_agreement[ops.get("club_agreement") or "none"] += 1
    zero_byte = sum(1 for row in rows if row["capture"]["present"] and not row["capture"]["bytes"])
    return {
        "shots": sum(1 for row in rows if not row.get("orphan_capture")),
        "orphan_captures": orphan_captures,
        "practice_swings": sum(1 for row in rows if row["practice_swing"]),
        "capture_entries": sum(1 for row in rows if row["capture"]["present"]),
        "duplicate_capture_entries": capture_duplicates,
        "zero_byte_captures": zero_byte,
        "capture_error": dict(capture_errors),
        "host_vla_status": dict(host_status),
        "host_hla_status": dict(host_hla_status),
        "single_channel_accepted": single_channel_accepted,
        "onboard_verdict": dict(onboard_verdict),
        "onboard_vla_label": dict(onboard_vla_label),
        "displayed_vla_source": dict(vla_source),
        "displayed_hla_source": dict(hla_source),
        "trigger_aim_source": dict(aim_source),
        "trigger_bin_mismatch_shots": bin_mismatch,
        "ops_ball_agreement": dict(ball_agreement),
        "ops_club_agreement": dict(club_agreement),
        "fire_records": fire_records,
    }


def summarize_kiosk_session(path: Path, entries: list[dict], malformed: int) -> dict:
    """Join shot_detected + iwr6843_capture + ops comparison entries into per-shot rows."""
    start = next((entry for entry in entries if entry.get("type") == "session_start"), {})
    shot_rows = [entry for entry in entries if entry.get("type") == "shot_detected"]
    captures, capture_duplicates = _index_by_shot(entries, "iwr6843_capture")
    ops_checks, _ = _index_by_shot(entries, "iwr_ops_comparison")

    rows = []
    seen_shots = set()
    for shot in shot_rows:
        number = shot.get("shot_number")
        seen_shots.add(number)
        ops_check = ops_checks.get(number) or shot.get("iwr6843_ops_check")
        rows.append(_kiosk_shot_row(shot, captures.get(number), ops_check))
    orphans = 0
    for number, capture in captures.items():
        if number not in seen_shots:
            orphans += 1
            row = _kiosk_shot_row({}, capture, None)
            row["shot_number"] = number
            row["orphan_capture"] = True
            rows.append(row)

    return {
        "format": "kiosk_session",
        "path": str(path),
        "session": {key: start.get(key) for key in KIOSK_START_KEYS},
        "malformed_lines": malformed,
        "counts": _kiosk_counts(rows, capture_duplicates, orphans),
        "shots": rows,
    }


def summarize_calibration_session(path: Path, entries: list[dict], malformed: int) -> dict:
    """Summarize a calibrate.py calibration_session.jsonl file."""
    start = next(
        (entry for entry in entries if entry.get("type") == "iwr6843_calibration_start"), {}
    )
    shot_records = [entry for entry in entries if entry.get("type") == "iwr6843_calibration_shot"]
    summaries = [entry for entry in entries if entry.get("type") == "iwr6843_calibration_summary"]
    rows = [
        {
            "shot_number": record.get("shot_number"),
            "club": record.get("club"),
            "ball_speed_mph": record.get("ball_speed_mph"),
            "club_speed_mph": record.get("club_speed_mph"),
            "capture_path": record.get("iwr_capture_path"),
            "capture_error": record.get("iwr_capture_error"),
            "lcmf_status": record.get("lcmf_status"),
            "launch_angle_deg": record.get("launch_angle_deg"),
            "component_std_deg": record.get("component_std_deg"),
            "track_speed_mph": record.get("track_speed_mph"),
            "accepted": record.get("launch_angle_deg") is not None,
        }
        for record in shot_records
    ]
    status_counts: Counter = Counter(
        (record.get("lcmf_status") or "none") for record in shot_records
    )
    error_counts: Counter = Counter(
        (record.get("iwr_capture_error") or "none") for record in shot_records
    )
    return {
        "format": "calibration_session",
        "path": str(path),
        "setup": {key: start.get(key) for key in CALIBRATION_SETUP_KEYS if key in start},
        "malformed_lines": malformed,
        "counts": {
            "shots": len(rows),
            "accepted": sum(1 for row in rows if row["accepted"]),
            "lcmf_status": dict(status_counts),
            "capture_error": dict(error_counts),
        },
        "summary": summaries[-1] if summaries else None,
        "shots": rows,
    }


def summarize_session(path: Path, entries: list[dict], malformed: int) -> dict:
    """Dispatch on entry types: a calibration file or a kiosk session."""
    types = {entry.get("type") for entry in entries}
    if types & CALIBRATION_TYPES:
        return summarize_calibration_session(path, entries, malformed)
    return summarize_kiosk_session(path, entries, malformed)


def _cell(value, spec="{}") -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return spec.format(value)
    return str(value)


def _counter_lines(title: str, counter: dict) -> list[str]:
    if not counter:
        return []
    items = ", ".join(f"{name}={count}" for name, count in sorted(counter.items()))
    return [f"{title}: {items}"]


def format_kiosk_report(report: dict) -> str:
    """Human-readable report for a kiosk session."""
    session = report["session"]
    counts = report["counts"]
    lines = [
        f"== {report['path']} (kiosk_session) ==",
        f"session {_cell(session.get('session_id'))}  mode={_cell(session.get('mode'))}  "
        f"trigger={_cell(session.get('trigger_type'))}  "
        f"app={_cell(session.get('app_version'))}  "
        f"firmware={_cell(session.get('firmware_version'))}",
        f"shots {counts['shots']}  practice {counts['practice_swings']}  "
        f"captures {counts['capture_entries']}  "
        f"zero-byte {counts['zero_byte_captures']}  "
        f"orphans {counts['orphan_captures']}  "
        f"duplicates {counts['duplicate_capture_entries']}  "
        f"fire records {counts['fire_records']}",
    ]
    lines += _counter_lines("capture errors", counts["capture_error"])
    lines += _counter_lines("host VLA status", counts["host_vla_status"])
    lines += _counter_lines("host HLA status", counts["host_hla_status"])
    lines.append(f"single-channel accepted: {counts['single_channel_accepted']}")
    lines += _counter_lines("onboard verdict", counts["onboard_verdict"])
    lines += _counter_lines("onboard VLA label", counts["onboard_vla_label"])
    lines += _counter_lines("displayed VLA source", counts["displayed_vla_source"])
    lines += _counter_lines("displayed HLA source", counts["displayed_hla_source"])
    lines += _counter_lines("trigger aim", counts["trigger_aim_source"])
    lines.append(f"trigger bin mismatch shots: {counts['trigger_bin_mismatch_shots']}")
    lines += _counter_lines("OPS ball agreement", counts["ops_ball_agreement"])
    lines += _counter_lines("OPS club agreement", counts["ops_club_agreement"])
    if report["malformed_lines"]:
        lines.append(f"malformed lines skipped: {report['malformed_lines']}")

    lines.append("")
    header = f"{'#':>4}  {'club':<5} {'ball':>7}  {'VLA':>12}  {'HLA':>12}  {'capB':>8}  "
    header += f"{'host VLA':<31}  {'host HLA':<31}  {'onboard':<9}  notes"
    lines.append(header)
    for row in report["shots"]:
        capture = row["capture"]
        host = row["host"] or {}
        onboard = row["onboard"] or {}
        vla = f"{_cell(row['vla']['displayed_deg'], '{:.1f}')} {_cell(row['vla']['source'])}"
        hla = f"{_cell(row['hla']['displayed_deg'], '{:.1f}')} {_cell(row['hla']['source'])}"
        notes = []
        if row.get("orphan_capture"):
            notes.append("orphan")
        if row["practice_swing"]:
            notes.append("practice")
        if host.get("single_channel"):
            notes.append("1ch")
        aim = capture["trigger_aim"]
        if isinstance(aim, dict) and aim.get("mismatch_bins"):
            notes.append("bin-mismatch")
        if row["club_speed_source"] == "iwr6843":
            notes.append("club:iwr")
        if capture["present"] and not capture["fire_record"]:
            notes.append("no-fire")
        lines.append(
            f"{_cell(row['shot_number']):>4}  {_cell(row['club']):<5} "
            f"{_cell(row['ball_speed_mph'], '{:.1f}'):>7}  {vla:>12}  {hla:>12}  "
            f"{_cell(capture['bytes']):>8}  "
            f"{_cell(host.get('status')):<31}  "
            f"{_cell(host.get('horizontal_status')):<31}  "
            f"{_cell(onboard.get('verdict')):<9}  {' '.join(notes)}"
        )
    return "\n".join(lines)


def format_calibration_report(report: dict) -> str:
    """Human-readable report for a calibration session."""
    counts = report["counts"]
    lines = [
        f"== {report['path']} (calibration_session) ==",
        "setup: " + ", ".join(f"{key}={_cell(value)}" for key, value in report["setup"].items()),
        f"shots {counts['shots']}  accepted {counts['accepted']}",
    ]
    lines += _counter_lines("LCMF status", counts["lcmf_status"])
    lines += _counter_lines("capture errors", counts["capture_error"])
    if report["summary"]:
        summary = report["summary"]
        lines.append(
            f"final summary: coverage={_cell(summary.get('coverage'), '{:.2f}')}  "
            f"median_launch_angle_deg={_cell(summary.get('median_launch_angle_deg'), '{:.2f}')}"
        )
    if report["malformed_lines"]:
        lines.append(f"malformed lines skipped: {report['malformed_lines']}")
    lines.append("")
    lines.append(
        f"{'#':>4}  {'club':<5} {'ball':>7}  {'VLA':>8}  {'LCMF status':<31}  capture error"
    )
    for row in report["shots"]:
        lines.append(
            f"{_cell(row['shot_number']):>4}  {_cell(row['club']):<5} "
            f"{_cell(row['ball_speed_mph'], '{:.1f}'):>7}  "
            f"{_cell(row['launch_angle_deg'], '{:.1f}'):>8}  "
            f"{_cell(row['lcmf_status'], '{:<31}')}  {_cell(row['capture_error'])}"
        )
    return "\n".join(lines)


def format_report(report: dict) -> str:
    """Render a kiosk or calibration session report as text."""
    if report["format"] == "calibration_session":
        return format_calibration_report(report)
    return format_kiosk_report(report)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: summarize one or more session JSONL logs."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="session JSONL logs (kiosk session_*.jsonl or calibrate.py calibration_session.jsonl)",
    )
    parser.add_argument("--json", type=Path, default=None, help="write the structured report here")
    args = parser.parse_args(argv)

    reports = []
    failed = False
    for path in args.paths:
        try:
            entries, malformed = load_entries(path)
        except OSError as error:
            print(f"error: {path}: {error}", file=sys.stderr)
            failed = True
            continue
        reports.append(summarize_session(path, entries, malformed))

    for report in reports:
        print(format_report(report))
        print()
    if args.json:
        args.json.write_text(json.dumps({"sessions": reports}, indent=2) + "\n", encoding="utf-8")
        print(f"[SUMMARY] JSON report written: {args.json}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
