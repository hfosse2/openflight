"""What-if sweep engine (openflight.whatif): offsets, validation, reports.

The physics itself is openflight.ballistics (tested separately); these tests
cover the sweep engine shared by the CLI sandbox and the /api/whatif endpoint.
"""

from __future__ import annotations

import math

import pytest

from openflight.whatif import (
    MAX_OFFSETS_PER_SWEEP,
    SWEEP_PARAMS,
    WhatIfError,
    conditions_from_payload,
    make_conditions,
    report_from_payload,
    run_sweeps,
    simulate_conditions,
    sweep_offsets,
)

BASE = {"ball_speed_mph": 150.0, "launch_angle_v": 12.0, "spin_rpm": 2500.0}


# -----------------------------------------------------------------
# Offset generation
# -----------------------------------------------------------------


def test_sweep_offsets_inclusive() -> None:
    assert sweep_offsets(-500, 500, 250) == [-500.0, -250.0, 0.0, 250.0, 500.0]
    assert sweep_offsets(0, 2, 1) == [0.0, 1.0, 2.0]
    # Reversed bounds are swapped, not dropped.
    assert sweep_offsets(2, -2, 2) == [-2.0, 0.0, 2.0]


@pytest.mark.parametrize("step", [0, -1, math.nan, math.inf])
def test_sweep_offsets_rejects_bad_step(step: float) -> None:
    with pytest.raises(WhatIfError):
        sweep_offsets(0, 10, step)


def test_sweep_offsets_caps_points() -> None:
    with pytest.raises(WhatIfError, match="may not exceed"):
        sweep_offsets(0, 1e6, 1)
    assert len(sweep_offsets(0, MAX_OFFSETS_PER_SWEEP - 1, 1)) == MAX_OFFSETS_PER_SWEEP


# -----------------------------------------------------------------
# Base conditions
# -----------------------------------------------------------------


def test_make_conditions_defaults() -> None:
    lc = make_conditions(150.0, 12.0, 2500.0)
    assert lc.ball_speed_mph == 150.0
    assert lc.launch_angle_v == 12.0
    assert lc.spin_rpm == 2500.0
    assert lc.launch_angle_h == 0.0
    assert lc.spin_axis_deg == 0.0
    assert lc.spin_source == "measured"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ball_speed_mph": 0.0, "launch_angle_v": 12.0, "spin_rpm": 2500.0},
        {"ball_speed_mph": -5.0, "launch_angle_v": 12.0, "spin_rpm": 2500.0},
        {"ball_speed_mph": math.nan, "launch_angle_v": 12.0, "spin_rpm": 2500.0},
        {"ball_speed_mph": 150.0, "launch_angle_v": math.inf, "spin_rpm": 2500.0},
        {"ball_speed_mph": 150.0, "launch_angle_v": 12.0, "spin_rpm": -1.0},
    ],
)
def test_make_conditions_rejects_bad_values(kwargs: dict) -> None:
    with pytest.raises(WhatIfError):
        make_conditions(**kwargs)


def test_conditions_from_payload_defaults_optional_fields() -> None:
    lc = conditions_from_payload(dict(BASE))
    assert lc.launch_angle_h == 0.0
    assert lc.spin_axis_deg == 0.0


def test_conditions_from_payload_reads_optional_fields() -> None:
    lc = conditions_from_payload({**BASE, "launch_angle_h": -1.5, "spin_axis_deg": 3.0})
    assert lc.launch_angle_h == -1.5
    assert lc.spin_axis_deg == 3.0


def test_conditions_from_payload_requires_object_and_fields() -> None:
    with pytest.raises(WhatIfError):
        conditions_from_payload(None)
    with pytest.raises(WhatIfError):
        conditions_from_payload({"ball_speed_mph": 150.0})  # no launch, no spin


# -----------------------------------------------------------------
# Simulation + reports
# -----------------------------------------------------------------


def test_simulate_conditions_shape_and_determinism() -> None:
    lc = make_conditions(150.0, 12.0, 2500.0)
    first = simulate_conditions(lc)
    assert set(first) == {
        "carry_yd",
        "apex_yd",
        "lateral_yd",
        "total_yd",
        "flight_s",
        "landing_speed_mph",
        "landing_angle_deg",
    }
    assert first["carry_yd"] > 0
    assert simulate_conditions(lc) == first  # deterministic, no randomness


def test_run_sweeps_baseline_and_zero_offset() -> None:
    base = make_conditions(150.0, 12.0, 2500.0)
    report = run_sweeps(base, [["spin", 0, 0, 1]])
    row = report["sweeps"]["spin"]["results"][0]
    assert row["offset"] == 0.0
    assert report["baseline"] == {k: v for k, v in row.items() if k != "offset"}
    assert report["sweeps"]["spin"]["unit"] == "rpm"


def test_run_sweeps_physics_responds() -> None:
    base = make_conditions(150.0, 12.0, 2500.0)
    report = run_sweeps(base, [["launch", -3, 3, 3]])
    apexes = [r["apex_yd"] for r in report["sweeps"]["launch"]["results"]]
    assert apexes == sorted(apexes)
    assert apexes[0] < apexes[-1]


def test_run_sweeps_air_density_changes_flight() -> None:
    base = make_conditions(150.0, 12.0, 2500.0)
    dense = run_sweeps(base, [], air_density=1.4)
    thin = run_sweeps(base, [], air_density=1.0)
    assert dense["baseline"]["carry_yd"] < thin["baseline"]["carry_yd"]


def test_run_sweeps_rejects_bad_requests() -> None:
    base = make_conditions(150.0, 12.0, 2500.0)
    with pytest.raises(WhatIfError, match="Unknown sweep parameter"):
        run_sweeps(base, [["bogus", 0, 10, 1]])
    with pytest.raises(WhatIfError, match="four values"):
        run_sweeps(base, [["spin", 0, 10]])
    with pytest.raises(WhatIfError, match="At most"):
        run_sweeps(base, [["spin", 0, 1, 1]] * 9)
    with pytest.raises(WhatIfError, match="Air density"):
        run_sweeps(base, [], air_density=0)


def test_run_sweeps_covers_every_parameter() -> None:
    base = make_conditions(150.0, 12.0, 2500.0, launch_angle_h=1.0, spin_axis_deg=2.0)
    report = run_sweeps(base, [[param, 0, 1, 1] for param in SWEEP_PARAMS])
    assert set(report["sweeps"]) == set(SWEEP_PARAMS)


# -----------------------------------------------------------------
# Payload validation (the /api/whatif contract)
# -----------------------------------------------------------------


def test_report_from_payload_happy_path() -> None:
    report = report_from_payload({"base": dict(BASE), "sweeps": [["spin", -500, 500, 250]]})
    assert report["baseline"]["carry_yd"] > 0
    assert len(report["sweeps"]["spin"]["results"]) == 5


def test_report_from_payload_rejects_garbage() -> None:
    with pytest.raises(WhatIfError):
        report_from_payload(None)
    with pytest.raises(WhatIfError):
        report_from_payload({"base": dict(BASE), "sweeps": "spin"})
    with pytest.raises(WhatIfError):
        report_from_payload({"base": dict(BASE), "air_density": -1})
    with pytest.raises(WhatIfError):
        report_from_payload({"base": dict(BASE), "air_density": math.nan})
