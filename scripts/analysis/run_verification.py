"""Zero-argument SkyTrak/OpenSkyPlus verification runner.

Wraps ``validate_skytrak_osp.py`` with automatic file discovery so the whole
field comparison is a single command. With no arguments it finds the most
recent OpenFlight session and the OpenSkyPlus shot CSV, pairs them, and writes
a report + paired-shots export next to the session.

Discovery order (first hit wins)::

    session JSONL :  --session  >  $OPENFLIGHT_SESSION  >  newest session_*.jsonl
                     in $OPENFLIGHT_SESSIONS (default ~/openflight_sessions)
    OpenSkyPlus CSV:  --osp  >  $OSP_SHOT_LOG  >  <session dir>/osp_shots.csv
                     >  ~/openflight_sessions/osp_shots.csv  >  ./osp_shots.csv

The CSV is expected to have been copied from the GSPro machine to one of those
locations (or passed with --osp); this runner never reaches over the network.

Exit code mirrors the harness: 0 when every comparable metric is within
tolerance (or there is no comparable data), 1 on any violation, 2 when the
inputs cannot be discovered or loaded.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional

_ANALYSIS_DIR = Path(__file__).resolve().parent
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

import validate_skytrak_osp as vso  # noqa: E402

DEFAULT_SESSION_DIR = Path.home() / "openflight_sessions"
DEFAULT_CSV_NAME = "osp_shots.csv"


def _newest_session(session_dir: Path) -> Optional[Path]:
    """Newest ``session_*.jsonl`` by modification time."""
    candidates = sorted(
        session_dir.glob("session_*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return candidates[0] if candidates else None


def discover_session(explicit: Optional[Path]) -> Optional[Path]:
    if explicit is not None:
        return explicit
    env = os.environ.get("OPENFLIGHT_SESSION")
    if env:
        return Path(env)
    session_dir = Path(os.environ.get("OPENFLIGHT_SESSIONS", DEFAULT_SESSION_DIR))
    return _newest_session(session_dir)


def discover_osp_csv(session: Optional[Path]) -> Optional[Path]:
    env = os.environ.get("OSP_SHOT_LOG")
    if env:
        return Path(env)
    candidates: List[Path] = []
    if session is not None:
        candidates.append(session.parent / DEFAULT_CSV_NAME)
    candidates.append(DEFAULT_SESSION_DIR / DEFAULT_CSV_NAME)
    candidates.append(Path.cwd() / DEFAULT_CSV_NAME)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--session",
        default=None,
        type=Path,
        help="OpenFlight session JSONL (default: newest found)",
    )
    parser.add_argument(
        "--osp",
        default=None,
        type=Path,
        help="OpenSkyPlus ShotLogFile CSV (default: auto-discovered)",
    )
    parser.add_argument("--window-s", dest="window_s", default=5.0, type=float)
    parser.add_argument("--ball-tol", dest="ball_tol", default=2.5, type=float)
    parser.add_argument("--club-tol", dest="club_tol", default=2.0, type=float)
    parser.add_argument("--vla-tol", dest="vla_tol", default=2.0, type=float)
    parser.add_argument("--hla-tol", dest="hla_tol", default=3.0, type=float)
    parser.add_argument("--spin-tol", dest="spin_tol", default=500.0, type=float)
    parser.add_argument("--spin-axis-sign", dest="spin_axis_sign", default=1.0, type=float)
    parser.add_argument(
        "--club-map",
        dest="club_map",
        default=None,
        type=Path,
        help="optional JSON file mapping GSPro club codes",
    )
    parser.add_argument(
        "--json",
        dest="json_out",
        default=None,
        type=Path,
        help="report path (default: <session>_skytrak_report.json)",
    )
    parser.add_argument(
        "--export-pairs",
        dest="export_pairs",
        default=None,
        type=Path,
        help="pairs path (default: <session>_skytrak_pairs.json)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)

    session = discover_session(args.session)
    if session is None or not session.exists():
        print(
            "No OpenFlight session found. Pass --session or set "
            "$OPENFLIGHT_SESSION / $OPENFLIGHT_SESSIONS.",
            file=sys.stderr,
        )
        return 2

    osp = discover_osp_csv(session) if args.osp is None else args.osp
    if osp is None or not osp.exists():
        print(
            f"No OpenSkyPlus shot CSV found (looked for {DEFAULT_CSV_NAME} "
            "next to the session, in ~/openflight_sessions, and in the current "
            "directory). Copy it from the GSPro machine or pass --osp.",
            file=sys.stderr,
        )
        return 2

    club_map = None
    if args.club_map is not None:
        club_map = json.loads(args.club_map.read_text(encoding="utf-8"))

    try:
        of_shots = vso.load_openflight(session)
        osp_shots = vso.load_skytrak_osp(osp, club_map)
    except ValueError as exc:
        print(f"Could not load inputs: {exc}", file=sys.stderr)
        return 2

    tolerances = {
        "ball_speed_mph": args.ball_tol,
        "club_speed_mph": args.club_tol,
        "launch_angle_vertical": args.vla_tol,
        "launch_angle_horizontal": args.hla_tol,
        "spin_rpm": args.spin_tol,
    }
    result = vso.validate(of_shots, osp_shots, args.window_s, tolerances, args.spin_axis_sign)
    print(vso.format_report(result))
    print()
    print(f"session: {session}")
    print(f"osp csv: {osp}")

    json_out = args.json_out or session.with_name(f"{session.stem}_skytrak_report.json")
    pairs_out = args.export_pairs or session.with_name(f"{session.stem}_skytrak_pairs.json")
    json_out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    vso.export_pairs(vso.pair_shots(of_shots, osp_shots, args.window_s), pairs_out)
    print(f"report: {json_out}")
    print(f"pairs:  {pairs_out}")

    return 1 if result["verdict"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
