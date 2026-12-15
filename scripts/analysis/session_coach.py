"""Session coach — find patterns in an OpenFlight session log.

Reads a session JSONL and surfaces data-backed observations: carry trend
(warm-up vs fatigue), dispersion, directional bias, smash and spin
consistency, the best shot, and a per-club breakdown. Every insight prints
the numbers it came from, so you can judge the claim yourself.

These are observations about the logged numbers, not calibrated coaching
advice, and they only use fields the session actually recorded (carry and
lateral exist only when the physics simulator ran for a shot). Insights
without enough data are omitted rather than guessed.

Example::

    uv run python scripts/analysis/session_coach.py \
        --session session_logs/session_X.jsonl
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Optional

# Minimum shots with a value before an insight is reported.
MIN_FOR_TREND = 4
MIN_FOR_SPREAD = 4


def load_shots(session: Path) -> List[dict]:
    """Per-shot coaching records from a session JSONL, in log order."""
    shots: List[dict] = []
    with open(session, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") != "shot_detected":
                continue
            data = entry.get("data", entry)
            carry = (
                data.get("carry_spin_adjusted")
                or data.get("total_yards")
                or data.get("estimated_carry_yards")
            )
            shots.append(
                {
                    "shot_number": data.get("shot_number"),
                    "club": data.get("club"),
                    "ball_speed": data.get("ball_speed_mph"),
                    "club_speed": data.get("club_speed_mph"),
                    "smash": data.get("smash_factor"),
                    "launch_h": data.get("launch_angle_horizontal"),
                    "spin": data.get("spin_rpm"),
                    "carry": carry,
                    "lateral": data.get("lateral_yards"),
                }
            )
    return shots


def _values(shots: List[dict], key: str) -> List[float]:
    return [s[key] for s in shots if isinstance(s.get(key), (int, float))]


def _slope(xs: List[float], ys: List[float]) -> Optional[float]:
    """Least-squares slope, or None when undefined."""
    n = len(xs)
    if n < 2:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return None
    numer = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    return numer / denom


def _fmt(values: List[float], nd: int = 1) -> str:
    if not values:
        return "n/a"
    return f"{statistics.mean(values):.{nd}f} +/- {(statistics.stdev(values) if len(values) > 1 else 0.0):.{nd}f}"


def build_insights(shots: List[dict]) -> List[str]:
    """Data-backed observations; each string is one insight line."""
    insights: List[str] = []
    if not shots:
        return insights

    # --- Summary -------------------------------------------------------
    clubs = sorted({s["club"] for s in shots if s.get("club")})
    summary = [f"Shots: {len(shots)}"]
    if clubs:
        summary.append("Clubs: " + ", ".join(clubs))
    ball = _values(shots, "ball_speed")
    if ball:
        summary.append(f"avg ball speed {_fmt(ball)} mph")
    carry = _values(shots, "carry")
    if carry:
        summary.append(f"avg carry {_fmt(carry)} yd")
    insights.append("Summary — " + "   ".join(summary))

    # --- Carry trend (warm-up vs fatigue) ------------------------------
    carry_shots = [s for s in shots if isinstance(s.get("carry"), (int, float))]
    if len(carry_shots) >= MIN_FOR_TREND:
        xs = [float(i) for i in range(len(carry_shots))]
        ys = [s["carry"] for s in carry_shots]
        slope = _slope(xs, ys)
        if slope is not None:
            half = len(carry_shots) // 2
            first = [s["carry"] for s in carry_shots[:half]]
            second = [s["carry"] for s in carry_shots[half:]]
            trend = (
                "rising through the session (warm-up)"
                if slope > 0.5
                else "falling through the session (fatigue)"
                if slope < -0.5
                else "roughly stable"
            )
            insights.append(
                f"Carry trend — {slope:+.2f} yd/shot, {trend}. "
                f"First half {_fmt(first)} yd, second half {_fmt(second)} yd."
            )

    # --- Dispersion ----------------------------------------------------
    if len(carry) >= MIN_FOR_SPREAD:
        insights.append(
            f"Dispersion — carry spread {statistics.stdev(carry):.1f} yd "
            f"(min {min(carry):.0f}, max {max(carry):.0f})."
        )

    # --- Directional bias ----------------------------------------------
    lateral = _values(shots, "lateral")
    if len(lateral) >= MIN_FOR_SPREAD:
        mean_lat = statistics.mean(lateral)
        side = "right" if mean_lat > 0 else "left"
        strength = "slight" if abs(mean_lat) < 3 else "marked"
        tendency = "straight" if abs(mean_lat) < 1 else f"{strength} {side}-finishing bias"
        launch_h = _values(shots, "launch_h")
        extra = f", avg horizontal launch {statistics.mean(launch_h):+.1f} deg" if launch_h else ""
        insights.append(
            f"Direction — shots finish {mean_lat:+.1f} yd on average ({tendency}){extra}."
        )

    # --- Smash consistency ---------------------------------------------
    smash = _values(shots, "smash")
    if len(smash) >= MIN_FOR_SPREAD:
        insights.append(
            f"Smash consistency — {_fmt(smash, 2)} (range {min(smash):.2f}-{max(smash):.2f})."
        )

    # --- Spin consistency ----------------------------------------------
    spin = _values(shots, "spin")
    if len(spin) >= MIN_FOR_SPREAD:
        insights.append(f"Spin consistency — {_fmt(spin, 0)} rpm.")

    # --- Best shot -----------------------------------------------------
    if carry_shots:
        best = max(carry_shots, key=lambda s: s["carry"])
        insights.append(
            f"Best shot — #{best.get('shot_number')} {best.get('club')}, "
            f"{best['carry']:.0f} yd carry."
        )

    # --- Per-club breakdown --------------------------------------------
    by_club: Dict[str, List[dict]] = {}
    for s in shots:
        if s.get("club"):
            by_club.setdefault(s["club"], []).append(s)
    if len(by_club) > 1:
        lines = ["Per club:"]
        for club, club_shots in sorted(by_club.items()):
            club_carry = _values(club_shots, "carry")
            club_ball = _values(club_shots, "ball_speed")
            carry_txt = f", avg carry {_fmt(club_carry)} yd" if club_carry else ""
            ball_txt = f", avg ball {_fmt(club_ball)} mph" if club_ball else ""
            lines.append(f"  {club}: {len(club_shots)} shots{carry_txt}{ball_txt}")
        insights.append("\n".join(lines))

    return insights


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", required=True, type=Path, help="OpenFlight session JSONL log")
    parser.add_argument(
        "--json", dest="json_out", default=None, type=Path, help="write the insights here as JSON"
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    if not args.session.exists():
        print(f"Session not found: {args.session}", file=sys.stderr)
        return 2

    shots = load_shots(args.session)
    if not shots:
        print(f"No shot_detected entries in {args.session}", file=sys.stderr)
        return 2

    print(f"Session coach: {args.session.name}")
    insights = build_insights(shots)
    print()
    for insight in insights:
        print(f"  * {insight}")

    if args.json_out is not None:
        args.json_out.write_text(
            json.dumps({"session": str(args.session), "insights": insights}, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\njson: {args.json_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
