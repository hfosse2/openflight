"""Tests for the /api/whatif endpoint (kiosk what-if sandbox)."""

from __future__ import annotations

import pytest

from openflight import server

BASE = {"ball_speed_mph": 150.0, "launch_angle_v": 12.0, "spin_rpm": 2500.0}


@pytest.fixture(name="client")
def fixture_client():
    return server.app.test_client()


def test_whatif_returns_baseline_and_sweep(client) -> None:
    response = client.post(
        "/api/whatif",
        json={"base": dict(BASE), "sweeps": [["spin", -500, 500, 250]]},
    )

    assert response.status_code == 200
    report = response.get_json()
    assert report["baseline"]["carry_yd"] > 0
    assert len(report["sweeps"]["spin"]["results"]) == 5
    assert report["sweeps"]["spin"]["unit"] == "rpm"
    assert report["air_density"] == 1.225


def test_whatif_zero_offset_matches_baseline(client) -> None:
    response = client.post(
        "/api/whatif",
        json={"base": dict(BASE), "sweeps": [["launch", 0, 0, 1]]},
    )

    report = response.get_json()
    assert report["sweeps"]["launch"]["results"][0]["carry_yd"] == report["baseline"]["carry_yd"]


def test_whatif_honours_air_density(client) -> None:
    response = client.post(
        "/api/whatif",
        json={"base": dict(BASE), "air_density": 1.0},
    )

    assert response.status_code == 200
    assert response.get_json()["air_density"] == 1.0


@pytest.mark.parametrize(
    "payload",
    [
        None,  # malformed/absent JSON body
        "not an object",
        {},  # no base
        {"base": {"ball_speed_mph": 150.0}},  # missing launch + spin
        {"base": {**BASE, "ball_speed_mph": 0}},
        {"base": dict(BASE), "sweeps": [["bogus", 0, 10, 1]]},
        {"base": dict(BASE), "sweeps": [["spin", 0, 10]]},
        {"base": dict(BASE), "sweeps": "spin"},
        {"base": dict(BASE), "air_density": -1},
    ],
)
def test_whatif_rejects_bad_requests(client, payload) -> None:
    response = client.post("/api/whatif", json=payload)

    assert response.status_code == 400
    assert isinstance(response.get_json()["error"], str)
