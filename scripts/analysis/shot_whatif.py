"""What-if ballistics sandbox — perturb a shot and watch the flight respond.

No hardware required: this runs the same drag + Magnus RK4 model the server
uses (:mod:`openflight.ballistics`), so the baseline matches what the kiosk
shows for that shot. Feed it a shot from a session or hand-typed launch
conditions, then sweep one parameter at a time.

Sweep values are *offsets* from the base shot. ``--sweep spin -500 500 250``
re-simulates the shot at base spin −500, −250, 0, +250 and +500 rpm; each
sweep varies a single parameter while the rest stay at the base, so the
result reads as a clean "what if only this changed" answer.

Examples::

    # What if this shot had more or less spin?
    uv run python scripts/analysis/shot_whatif.py \
        --session session_logs/session_X.jsonl --shot 3 \
        --sweep spin -500 500 250

    # Hand-typed driver, sweep launch angle
    uv run python scripts/analysis/shot_whatif.py \
        --ball-speed 150 --launch 12 --spin 2500 \
        --sweep launch -3 3 1
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from openflight.ballistics import AIR_DENSITY_STD, LaunchConditions, Trajectory, simulate

# Sweepable parameter: name -> (LaunchConditions field, unit, human label)
SWEEP_PARAMS: Dict[str, Tuple[str, str, str]] = {
    "spin": ("spin_rpm", "rpm", "Spin"),
    "launch": ("launch_angle_v", "deg", "Vert launch"),
    "hlaunch": ("launch_angle_h", "deg", "Horiz launch"),
    "speed": ("ball_speed_mph", "mph", "Ball speed"),
    "axis": ("spin_axis_deg", "deg", "Spin axis"),
}


def _load_session_shot(session: Path, shot_number: Optional[int]) -> dict:
    """The data dict of a ``shot_detected`` entry, by shot number or newest."""
    entries: List[dict] = []
    with open(session, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") == "shot_detected":
                entries.append(entry.get("data", entry))
    if not entries:
        raise SystemExit(f"No shot_detected entries in {session}")
    if shot_number is None:
        return entries[-1]
    for data in entries:
        if data.get("shot_number") == shot_number:
            return data
    has_numbers = any(d.get("shot_number") is not None for d in entries)
    if not has_numbers and 1 <= shot_number <= len(entries):
        return entries[shot_number - 1]
    available = [d.get("shot_number") for d in entries]
    raise SystemExit(f"Shot {shot_number} not found. Available: {available}")


def _base_conditions(args: argparse.Namespace, data: Optional[dict]) -> LaunchConditions:
    """Merge manual overrides over session values and validate."""

    def pick(field: str, manual: Optional[float], required: bool, default: float = 0.0) -> float:
        value = manual
        if value is None and data is not None:
            value = data.get(field)
        if value is None:
            if required:
                raise SystemExit(
                    f"Missing required value for '{field}'. Pass it on the "
                    "command line (e.g. --spin) or use a shot that has it."
                )
            return default
        return float(value)

    ball_speed = pick("ball_speed_mph", args.ball_speed, required=True)
    if ball_speed <= 0:
        raise SystemExit("Ball speed must be positive.")
    launch_v = pick("launch_angle_vertical", args.launch, required=True)
    spin = pick("spin_rpm", args.spin, required=True)
    launch_h = pick("launch_angle_horizontal", args.hlaunch, required=False)
    axis = pick("spin_axis_deg", args.axis, required=False)

    return LaunchConditions(
        ball_speed_mph=ball_speed,
        launch_angle_v=launch_v,
        launch_angle_h=launch_h,
        spin_rpm=spin,
        spin_axis_deg=axis,
        spin_source="manual"
        if (args.ball_speed is not None or args.spin is not None)
        else "measured",
    )


def _simulate(conditions: LaunchConditions, air_density: float) -> Dict[str, float]:
    traj: Trajectory = simulate(conditions, air_density=air_density)
    return {
        "carry_yd": round(traj.carry_yards, 1),
        "apex_yd": round(traj.apex_yards, 1),
        "lateral_yd": round(traj.lateral_yards, 1),
        "total_yd": round(traj.total_yards, 1),
        "flight_s": round(traj.flight_time_s, 2),
        "landing_speed_mph": round(traj.landing_speed_mph, 1),
        "landing_angle_deg": round(traj.landing_angle_deg, 1),
    }


def _sweep_offsets(low: float, high: float, step: float) -> List[float]:
    if step <= 0:
        raise SystemExit("Sweep step must be positive.")
    if low > high:
        low, high = high, low
    offsets: List[float] = []
    value = low
    while value <= high + 1e-9:
        offsets.append(round(value, 6))
        value += step
    return offsets


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = parser.add_argument_group("base shot (session or hand-typed)")
    src.add_argument(
        "--session",
        default=None,
        type=Path,
        help="OpenFlight session JSONL to pull the base shot from",
    )
    src.add_argument(
        "--shot", default=None, type=int, help="shot number (default: newest in the session)"
    )
    src.add_argument(
        "--ball-speed", dest="ball_speed", default=None, type=float, help="override ball speed, mph"
    )
    src.add_argument(
        "--launch", default=None, type=float, help="override vertical launch angle, deg"
    )
    src.add_argument(
        "--hlaunch", default=None, type=float, help="override horizontal launch angle, deg"
    )
    src.add_argument("--spin", default=None, type=float, help="override spin, rpm")
    src.add_argument("--axis", default=None, type=float, help="override spin axis, deg")
    parser.add_argument(
        "--air-density",
        dest="air_density",
        default=AIR_DENSITY_STD,
        type=float,
        help="air density, kg/m^3 (altitude/temp what-if)",
    )
    parser.add_argument(
        "--sweep",
        action="append",
        nargs=4,
        metavar=("PARAM", "FROM", "TO", "STEP"),
        help="sweep one parameter by an offset range; PARAM is one of "
        + ", ".join(SWEEP_PARAMS)
        + ". Repeatable.",
    )
    parser.add_argument(
        "--json", dest="json_out", default=None, type=Path, help="write the results here as JSON"
    )
    return parser.parse_args(argv)


def _describe(conditions: LaunchConditions) -> str:
    return (
        f"ball {conditions.ball_speed_mph:.1f} mph, "
        f"launch {conditions.launch_angle_v:.1f} deg, "
        f"spin {conditions.spin_rpm:.0f} rpm, "
        f"axis {conditions.spin_axis_deg:.1f} deg"
    )


def _format_row(label: str, result: Dict[str, float], base_carry: float) -> str:
    delta = result["carry_yd"] - base_carry
    return (
        f"  {label:<16} carry {result['carry_yd']:>6.1f} yd (delta {delta:>+6.1f})  "
        f"apex {result['apex_yd']:>5.1f}  lateral {result['lateral_yd']:>+6.1f}  "
        f"total {result['total_yd']:>6.1f}  flight {result['flight_s']:.2f}s"
    )


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)

    data = None
    if args.session is not None:
        data = _load_session_shot(args.session, args.shot)

    try:
        base = _base_conditions(args, data)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 2

    base_result = _simulate(base, args.air_density)
    print(f"Base shot: {_describe(base)}")
    print()
    print(_format_row("baseline", base_result, base_result["carry_yd"]))

    report: Dict[str, object] = {
        "base": dataclasses.asdict(base),
        "air_density": args.air_density,
        "baseline": base_result,
        "sweeps": {},
    }

    if args.sweep:
        for spec in args.sweep:
            param = spec[0]
            if param not in SWEEP_PARAMS:
                print(
                    f"Unknown sweep parameter '{param}'. Choose one of: {', '.join(SWEEP_PARAMS)}",
                    file=sys.stderr,
                )
                return 2
            field, unit, label = SWEEP_PARAMS[param]
            try:
                offsets = _sweep_offsets(float(spec[1]), float(spec[2]), float(spec[3]))
            except ValueError:
                print(f"Bad sweep range for {param}: expected numbers.", file=sys.stderr)
                return 2

            print()
            print(f"Sweep: {label} ({unit} offset)")
            sweep_results = []
            for offset in offsets:
                perturbed = dataclasses.replace(base, **{field: getattr(base, field) + offset})
                result = _simulate(perturbed, args.air_density)
                print(_format_row(f"{offset:+g} {unit}", result, base_result["carry_yd"]))
                sweep_results.append({"offset": offset, **result})
            report["sweeps"][param] = {"unit": unit, "label": label, "results": sweep_results}

    if args.json_out is not None:
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"\njson: {args.json_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
