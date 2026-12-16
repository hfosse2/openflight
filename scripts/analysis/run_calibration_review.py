"""Combined post-session calibration review — one command, both harnesses.

Finds an epoch folder in the calibration store (default: the newest one),
runs the internal sensor cross-validation (``validate_internal_sensors.py``)
against its session log, and — when the epoch also holds the OpenSkyPlus
CSV — the SkyTrak external verification (``run_verification.py``). Both
harness reports plus a combined plain-language summary are written to::

    ~/openflight_calibration/reports/<epoch>/

The review never modifies collected raw data; reports are derived and
regenerable. Degraded mode: without an OSP CSV only the internal harness
runs, and the summary says so explicitly.

Discovery:

    epoch folder :  --session-dir  >  newest dir in $CALIBRATION_STORE/sessions
                    that holds a session_*.jsonl
    session log  :  newest session_*.jsonl inside the epoch folder
    OSP CSV      :  osp_shots.csv, or the single *.csv in the folder

Exit codes: 0 when neither harness reports a violation; 1 when any does
(or a harness errored); 2 when no session can be found.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

_ANALYSIS_DIR = Path(__file__).resolve().parent
INTERNAL_HARNESS = _ANALYSIS_DIR / "validate_internal_sensors.py"
EXTERNAL_HARNESS = _ANALYSIS_DIR / "run_verification.py"

DEFAULT_STORE = Path(
    os.environ.get("OPENFLIGHT_CALIBRATION_STORE", str(Path.home() / "openflight_calibration"))
)
SESSION_GLOB = "session_*.jsonl"
OSP_CSV_NAME = "osp_shots.csv"


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def _newest_session(epoch_dir: Path) -> Optional[Path]:
    candidates = sorted(
        epoch_dir.glob(SESSION_GLOB),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def discover_epoch(store: Path, explicit: Optional[Path]) -> Optional[Path]:
    """The explicit folder, or the newest epoch folder holding a session."""
    if explicit is not None:
        return explicit
    sessions_root = store / "sessions"
    if not sessions_root.is_dir():
        return None
    epochs = [p for p in sorted(sessions_root.iterdir()) if p.is_dir()]
    for epoch_dir in sorted(epochs, key=lambda p: p.stat().st_mtime, reverse=True):
        if _newest_session(epoch_dir) is not None:
            return epoch_dir
    return None


def find_osp_csv(epoch_dir: Path) -> Optional[Path]:
    named = epoch_dir / OSP_CSV_NAME
    if named.exists():
        return named
    csvs = sorted(epoch_dir.glob("*.csv"))
    return csvs[0] if len(csvs) == 1 else None


# ---------------------------------------------------------------------------
# Harness execution
# ---------------------------------------------------------------------------


def run_harness(script: Path, harness_args: List[str]) -> int:
    """Run one harness with this interpreter; stream its output live."""
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(script), *harness_args],
        check=False,
    )
    return proc.returncode


def _read_json(path: Path) -> Optional[Dict]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Combined summary
# ---------------------------------------------------------------------------


def _internal_lines(report: Optional[Dict]) -> List[str]:
    if report is None:
        return ["  (no internal report — harness errored?)"]
    lines: List[str] = []
    for metric in report.get("metrics", []):
        summary = metric.get("summary", {})
        n = summary.get("n", 0)
        if n:
            lines.append(
                f"  {metric.get('label', metric.get('key'))}: {metric.get('status')} "
                f"n={n} bias={summary.get('median_bias_deg')} deg "
                f"RMSE={summary.get('rmse_deg')} deg"
            )
            eligible = [
                club for club, info in metric.get("per_club", {}).items() if info.get("eligible_n")
            ]
            if eligible:
                lines.append(f"    promotion-eligible clubs: {', '.join(eligible)}")
        else:
            lines.append(f"  {metric.get('label', metric.get('key'))}: {metric.get('status')}")
    direction = report.get("direction") or {}
    if direction.get("status") not in (None, "no_data"):
        lines.append(
            f"  Spin-axis direction: {direction.get('status')} "
            f"n={direction.get('n')} agreement={direction.get('agreement')}"
        )
    return lines


def _external_lines(report: Optional[Dict]) -> List[str]:
    if report is None:
        return ["  (no external report)"]
    lines: List[str] = [f"  verdict: {report.get('verdict')}"]
    pairing = report.get("pairing") or {}
    if pairing.get("median_delta_s") is not None:
        lines.append(f"  clock-skew estimate (median pairing delta): {pairing['median_delta_s']} s")
    for key, metric in (report.get("metrics") or {}).items():
        if metric.get("n"):
            violations = len(metric.get("violations") or [])
            lines.append(
                f"  {key}: n={metric['n']} bias={metric.get('bias')} "
                f"RMSE={metric.get('rmse')} violations={violations}"
            )
    return lines


def build_summary(
    epoch_dir: Path,
    session: Path,
    osp_csv: Optional[Path],
    internal: Optional[Dict],
    external: Optional[Dict],
) -> str:
    lines = [
        f"Calibration review — epoch {epoch_dir.name}",
        f"  session: {session.name}",
        f"  OSP CSV: {osp_csv.name if osp_csv else 'absent (internal-only review)'}",
        "",
        "Internal cross-validation (IWR6843 vs camera):",
    ]
    lines.extend(_internal_lines(internal))
    lines.append("")
    lines.append("External verification (SkyTrak via OpenSkyPlus):")
    if osp_csv is None:
        lines.append("  skipped — no OSP CSV in the epoch folder. Copy one from the")
        lines.append("  sim computer and re-run, or collect with --osp.")
    else:
        lines.extend(_external_lines(external))
    lines.append("")

    failures: List[str] = []
    for metric in (internal or {}).get("metrics", []):
        if metric.get("status") == "fail":
            failures.append(f"internal/{metric.get('key')}")
    if (internal or {}).get("direction", {}).get("status") == "fail":
        failures.append("internal/spin_axis_direction")
    if (external or {}).get("verdict") == "fail":
        failures.append("external/skytrak")

    if failures:
        lines.append(f"OVERALL: violations in {', '.join(failures)} — see reports above.")
    else:
        lines.append("OVERALL: no violations. Evidence keeps accumulating;")
        lines.append("promotion stays gated on the frozen per-club criteria (n >= 30).")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run both calibration harnesses over an epoch folder and summarize.",
    )
    parser.add_argument(
        "--session-dir",
        default=None,
        type=Path,
        help="epoch folder to review (default: newest in the store's sessions/)",
    )
    parser.add_argument(
        "--dest",
        default=None,
        type=Path,
        help=f"calibration store root for reports (default: {DEFAULT_STORE})",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    store = args.dest or DEFAULT_STORE

    epoch_dir = discover_epoch(store, args.session_dir)
    if epoch_dir is None or not epoch_dir.is_dir():
        print(
            "No epoch folder with a session log found. Collect one first:\n"
            "  uv run python scripts/analysis/collect_calibration_logs.py --osp <csv>",
            file=sys.stderr,
        )
        return 2

    session = _newest_session(epoch_dir)
    if session is None:
        print(f"No session_*.jsonl in {epoch_dir}", file=sys.stderr)
        return 2

    osp_csv = find_osp_csv(epoch_dir)
    reports_dir = store / "reports" / epoch_dir.name
    reports_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== Internal cross-validation: {session.name} ===")
    internal_json = reports_dir / "internal_report.json"
    internal_rc = run_harness(
        INTERNAL_HARNESS,
        ["--session", str(session), "--json", str(internal_json)],
    )

    external_json = reports_dir / "skytrak_report.json"
    external_rc: Optional[int] = None
    if osp_csv is not None:
        print("")
        print(f"=== External SkyTrak verification: {osp_csv.name} ===")
        external_rc = run_harness(
            EXTERNAL_HARNESS,
            [
                "--session",
                str(session),
                "--osp",
                str(osp_csv),
                "--json",
                str(external_json),
                "--export-pairs",
                str(reports_dir / "skytrak_pairs.json"),
            ],
        )

    internal = _read_json(internal_json)
    external = _read_json(external_json) if osp_csv is not None else None

    summary = build_summary(epoch_dir, session, osp_csv, internal, external)
    summary_path = reports_dir / "summary.txt"
    summary_path.write_text(
        summary + f"\n\ngenerated: {datetime.now().isoformat(timespec='seconds')}\n",
        encoding="utf-8",
    )
    print("")
    print(summary)
    print(f"\nreports: {reports_dir}")

    errored = internal_rc not in (0, 1) or (external_rc is not None and external_rc not in (0, 1))
    violated = errored or internal_rc == 1 or external_rc == 1
    return 1 if violated else 0


if __name__ == "__main__":
    sys.exit(main())
