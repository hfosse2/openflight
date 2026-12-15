"""What-if sweep engine — the physics sandbox behind the CLI and the kiosk API.

Perturbs one launch parameter at a time and re-simulates through
:mod:`openflight.ballistics`, so every answer is deterministic and the
baseline matches the carry the kiosk shows for the base shot. Shared by
``scripts/analysis/shot_whatif.py`` (terminal) and the ``/api/whatif``
REST endpoint (kiosk UI) so the two can never drift apart.

Sweep values are *offsets* from the base shot: ``("spin", -500, 500, 250)``
re-simulates at base spin −500, −250, 0, +250 and +500 rpm while everything
else stays at the base, so the result reads as a clean "what if only this
changed" answer.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Dict, List, Literal, Sequence, Tuple

from .ballistics import AIR_DENSITY_STD, LaunchConditions, Trajectory, simulate

# Sweepable parameter name -> (LaunchConditions field, unit, human label).
SWEEP_PARAMS: Dict[str, Tuple[str, str, str]] = {
    "spin": ("spin_rpm", "rpm", "Spin"),
    "launch": ("launch_angle_v", "deg", "Vert launch"),
    "hlaunch": ("launch_angle_h", "deg", "Horiz launch"),
    "speed": ("ball_speed_mph", "mph", "Ball speed"),
    "axis": ("spin_axis_deg", "deg", "Spin axis"),
}

# Bounds so a hostile or typo'd request cannot melt the CPU: each simulate()
# is an RK4 integration (~5000 steps, milliseconds), but unbounded sweeps
# would still be a denial-of-service vector on the kiosk network.
MAX_SWEEPS = 8
MAX_OFFSETS_PER_SWEEP = 100


class WhatIfError(ValueError):
    """Bad what-if input. The message is safe to show to a user."""


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def sweep_offsets(low: float, high: float, step: float) -> List[float]:
    """Inclusive offset range; bounds may be given in either order."""
    if not _finite(step) or step <= 0:
        raise WhatIfError("Sweep step must be a positive number.")
    if not _finite(low) or not _finite(high):
        raise WhatIfError("Sweep range must be numbers.")
    if low > high:
        low, high = high, low
    offsets: List[float] = []
    value = low
    while value <= high + 1e-9:
        offsets.append(round(value, 6))
        value += step
    if len(offsets) > MAX_OFFSETS_PER_SWEEP:
        raise WhatIfError(
            f"A sweep may not exceed {MAX_OFFSETS_PER_SWEEP} points; "
            "narrow the range or widen the step."
        )
    return offsets


def make_conditions(
    ball_speed_mph: float,
    launch_angle_v: float,
    spin_rpm: float,
    launch_angle_h: float = 0.0,
    spin_axis_deg: float = 0.0,
    spin_source: Literal["measured", "club_typical"] = "measured",
) -> LaunchConditions:
    """Validate a base shot's launch conditions and build the dataclass."""
    if not _finite(ball_speed_mph) or ball_speed_mph <= 0:
        raise WhatIfError("Ball speed must be a positive number.")
    if not _finite(launch_angle_v):
        raise WhatIfError("Vertical launch angle must be a number.")
    if not _finite(spin_rpm) or spin_rpm < 0:
        raise WhatIfError("Spin must be a non-negative number.")
    if not _finite(launch_angle_h):
        raise WhatIfError("Horizontal launch angle must be a number.")
    if not _finite(spin_axis_deg):
        raise WhatIfError("Spin axis must be a number.")
    return LaunchConditions(
        ball_speed_mph=float(ball_speed_mph),
        launch_angle_v=float(launch_angle_v),
        launch_angle_h=float(launch_angle_h),
        spin_rpm=float(spin_rpm),
        spin_axis_deg=float(spin_axis_deg),
        spin_source=spin_source,
    )


def _require_number(data: Dict[str, object], key: str) -> float:
    value = data.get(key)
    if not _finite(value):
        raise WhatIfError(f"Missing or invalid base value '{key}'.")
    return float(value)


def _optional_number(data: Dict[str, object], key: str, default: float) -> float:
    value = data.get(key)
    return float(value) if _finite(value) else default


def conditions_from_payload(data: object) -> LaunchConditions:
    """Base conditions from a request dict, with the optional fields defaulted."""
    if not isinstance(data, dict):
        raise WhatIfError("Base conditions must be a JSON object.")
    return make_conditions(
        _require_number(data, "ball_speed_mph"),
        _require_number(data, "launch_angle_v"),
        _require_number(data, "spin_rpm"),
        launch_angle_h=_optional_number(data, "launch_angle_h", 0.0),
        spin_axis_deg=_optional_number(data, "spin_axis_deg", 0.0),
    )


def simulate_conditions(
    conditions: LaunchConditions,
    air_density: float = AIR_DENSITY_STD,
) -> Dict[str, float]:
    """One flight through the shared model, rounded for display."""
    trajectory: Trajectory = simulate(conditions, air_density=air_density)
    return {
        "carry_yd": round(trajectory.carry_yards, 1),
        "apex_yd": round(trajectory.apex_yards, 1),
        "lateral_yd": round(trajectory.lateral_yards, 1),
        "total_yd": round(trajectory.total_yards, 1),
        "flight_s": round(trajectory.flight_time_s, 2),
        "landing_speed_mph": round(trajectory.landing_speed_mph, 1),
        "landing_angle_deg": round(trajectory.landing_angle_deg, 1),
    }


def run_sweeps(
    base: LaunchConditions,
    sweeps: Sequence[Sequence[object]],
    air_density: float = AIR_DENSITY_STD,
) -> Dict[str, object]:
    """Baseline plus one-sweep-at-a-time results, ready to serialise."""
    if len(sweeps) > MAX_SWEEPS:
        raise WhatIfError(f"At most {MAX_SWEEPS} sweeps per request.")
    if not _finite(air_density) or air_density <= 0:
        raise WhatIfError("Air density must be a positive number.")

    base_result = simulate_conditions(base, air_density)
    report: Dict[str, object] = {
        "base": dataclasses.asdict(base),
        "air_density": air_density,
        "baseline": base_result,
        "sweeps": {},
    }

    for spec in sweeps:
        if len(spec) != 4:
            raise WhatIfError("Each sweep needs four values: param, from, to, step.")
        param = str(spec[0])
        if param not in SWEEP_PARAMS:
            raise WhatIfError(
                f"Unknown sweep parameter '{param}'. Choose one of: {', '.join(SWEEP_PARAMS)}"
            )
        field, unit, label = SWEEP_PARAMS[param]
        try:
            offsets = sweep_offsets(float(spec[1]), float(spec[2]), float(spec[3]))
        except (TypeError, ValueError, WhatIfError) as exc:
            raise WhatIfError(f"Bad sweep range for {param}: expected numbers.") from exc
        results = []
        for offset in offsets:
            perturbed = dataclasses.replace(base, **{field: getattr(base, field) + offset})
            results.append({"offset": offset, **simulate_conditions(perturbed, air_density)})
        report["sweeps"][param] = {"unit": unit, "label": label, "results": results}

    return report


def report_from_payload(payload: object) -> Dict[str, object]:
    """Validate a full ``/api/whatif`` request and produce the report."""
    if not isinstance(payload, dict):
        raise WhatIfError("Expected a JSON object.")
    base = conditions_from_payload(payload.get("base"))
    sweeps = payload.get("sweeps") or []
    if not isinstance(sweeps, (list, tuple)):
        raise WhatIfError("Sweeps must be a list of [param, from, to, step].")
    air_density = payload.get("air_density", AIR_DENSITY_STD)
    if not _finite(air_density):
        raise WhatIfError("Air density must be a number.")
    return run_sweeps(base, sweeps, float(air_density))
