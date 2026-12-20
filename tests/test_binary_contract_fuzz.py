"""Deterministic fuzzing of the binary wire contracts.

Two boundaries consume bytes that arrive from outside the process: the
IWR6843 dump parser (UART from the radar) and the GSPro connector
(network replies). The contract for both: garbage must raise the
documented ``ValueError``, never leak another exception type, and never
hang. These tests use fixed seeds, so any failure they report is
reproducible.
"""

from __future__ import annotations

import json
import random

import numpy as np
import pytest

from openflight.gspro.messages import (
    BallData,
    ShotDataOptions,
    ShotPayload,
    build_heartbeat,
    parse_response,
    serialize_payload,
)
from openflight.iwr6843.dump import (
    HEADER,
    MAGIC,
    SAMPLE_RANGE_FFT_IQ8_VARIABLE_TIMED,
    TEMP_REPORT_KEYS,
    pack_dump,
    parse_dump,
    parse_header,
    project_tx_pair,
    select_tdm_loops,
)

SEED = 20261220


def _rng() -> random.Random:
    """Fixed seed: every fuzz failure is reproducible."""
    return random.Random(SEED)


def _valid_dumps() -> dict[str, bytes]:
    """One parseable dump per transfer shape the firmware can emit."""
    rng = np.random.default_rng(7)

    def noise(shape):
        return rng.standard_normal(shape) + 1j * rng.standard_normal(shape)

    iq16 = pack_dump(noise((2, 6, 4, 7)), n_tx=3, version=3)
    iq8 = pack_dump(
        noise((4, 36, 4, 7)) * 900,
        n_tx=3,
        version=6,
        frame_period_us=2000,
        sample_fmt=SAMPLE_RANGE_FFT_IQ8_VARIABLE_TIMED,
        range_bin_starts=(20, 20, 32, 47),
        range_bin_counts=(4, 4, 7, 7),
        frame_time_offsets_us=(0, 2000, 4000, 6000),
    )
    with_temp = pack_dump(
        noise((2, 4, 4, 8)),
        n_tx=2,
        version=5,
        temperature_report={key: 40 + i for i, key in enumerate(TEMP_REPORT_KEYS)},
    )
    return {"iq16_v3": iq16, "iq8_v6": iq8, "temp_v5": with_temp}


def _mutate(rng: random.Random, raw: bytes) -> bytes:
    buf = bytearray(raw)
    kind = rng.randrange(4)
    if kind == 0:  # bit flip
        pos = rng.randrange(len(buf))
        buf[pos] ^= 1 << rng.randrange(8)
    elif kind == 1:  # byte replacement
        pos = rng.randrange(len(buf))
        buf[pos] = rng.randrange(256)
    elif kind == 2:  # truncation
        del buf[rng.randrange(1, len(buf) + 1) :]
    else:  # trailing noise
        buf.extend(bytes(rng.randrange(256) for _ in range(rng.randrange(1, 40))))
    return bytes(buf)


def _crafted_header(
    *,
    n_frames: int = 2,
    cpf: int = 6,
    n_tx: int = 3,
    n_rx: int = 4,
    n_samples: int = 7,
    version: int = 1,
    fmt: int = 0,
    pad: int = 0,
    trigger: int = 0,
    period: int = 0,
) -> bytes:
    return HEADER.pack(
        MAGIC, version, n_frames, cpf, n_tx, n_rx, n_samples, fmt, pad, trigger, period
    )


# =============================================================================
# IWR6843 dump parser
# =============================================================================


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n_tx": 0},
        {"n_frames": 0},
        {"cpf": 0},
        {"n_rx": 0},
        {"n_samples": 0},
        {"version": 8},
        {"fmt": 99},
    ],
    ids=["n_tx=0", "n_frames=0", "chirps=0", "n_rx=0", "n_samples=0", "ver=8", "fmt=99"],
)
def test_parse_header_rejects_unusable_headers(kwargs):
    """Zero geometry parses today, then divides by zero downstream."""
    with pytest.raises(ValueError):
        parse_header(_crafted_header(**kwargs))


def test_parse_header_random_bytes_only_raise_value_error():
    rng = _rng()
    for _ in range(400):
        raw = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 40)))
        try:
            parse_header(raw)
        except ValueError:
            pass
        # A valid magic with a random tail exercises the field validation
        # paths (version, fmt, geometry) instead of stopping at the magic.
        raw = MAGIC + bytes(rng.randrange(256) for _ in range(16))
        try:
            parse_header(raw)
        except ValueError:
            pass


def test_parse_dump_and_projection_survive_mutations():
    rng = _rng()
    for raw in _valid_dumps().values():
        for _ in range(150):
            mutated = _mutate(rng, raw)
            for call in (
                lambda raw=mutated: parse_dump(raw),
                lambda raw=mutated: project_tx_pair(raw, (0, 2)),
                lambda raw=mutated: select_tdm_loops(raw, start=0, count=1),
            ):
                try:
                    call()
                except ValueError:
                    pass


def test_zero_geometry_dump_is_rejected_at_parse_time():
    """A zero-chirp header used to parse, then divide by zero in processing."""
    raw = _crafted_header(cpf=0) + b"\x00" * 64
    with pytest.raises(ValueError):
        parse_dump(raw)


def test_select_tdm_loops_validates_selection():
    raw = _valid_dumps()["iq16_v3"]  # n_frames=2, chirps=6, n_tx=3 -> 2 loops

    subset = select_tdm_loops(raw, start=0, count=1)
    meta, _ = parse_dump(subset)
    assert meta["n_frames"] == 2
    assert meta["chirps_per_frame"] == 3

    for kwargs in ({"start": -1, "count": 1}, {"start": 0, "count": 0}, {"start": 2, "count": 2}):
        with pytest.raises(ValueError):
            select_tdm_loops(raw, **kwargs)


def test_pack_parse_roundtrip_preserves_geometry():
    for raw in _valid_dumps().values():
        meta, cube = parse_dump(raw)
        assert meta["n_tx"] > 0
        assert meta["n_frames"] > 0
        assert cube.shape[0] == meta["n_frames"]
        assert cube.shape[1] == meta["chirps_per_frame"]
        assert cube.shape[2] == meta["n_rx"]
        assert np.isfinite(cube).all()


# =============================================================================
# GSPro connector
# =============================================================================


def test_parse_response_random_bytes_only_raise_value_error():
    rng = _rng()
    for _ in range(300):
        raw = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 60)))
        try:
            parse_response(raw)
        except ValueError:
            pass


@pytest.mark.parametrize(
    "raw",
    [
        b"[]",
        b"[1, 2]",
        b'"just a string"',
        b"123",
        b"null",
        b"true",
        b'{"Code": [1]}',
        b'{"Code": null}',
        b'{"Code": {"a": 1}}',
        b'{"Code": "abc"}',
        b'{"Code": 201, "Player": 5}',
        b'{"Code": 201, "Player": true}',
        b'{"Code": 201, "Player": "not-a-dict"}',
    ],
    ids=[
        "empty-list",
        "list",
        "str",
        "int",
        "null",
        "true",
        "code-list",
        "code-null",
        "code-dict",
        "code-str",
        "player-int",
        "player-bool",
        "player-str",
    ],
)
def test_parse_response_rejects_wrong_json_shapes(raw):
    """The connector documents ValueError; type leaks would kill its caller."""
    with pytest.raises(ValueError):
        parse_response(raw)


def test_parse_response_accepts_valid_replies():
    ok = parse_response(b'{"Code": 200, "Message": "shot accepted"}')
    assert ok.Code == 200
    assert ok.Message == "shot accepted"

    player = parse_response(b'{"Code": 201, "Player": {"Handed": "Right", "Club": "7i"}}')
    assert player.Player == {"Handed": "Right", "Club": "7i"}

    default = parse_response(b"{}")
    assert default.Code == 0
    assert default.Message == ""
    assert default.Player is None


def test_serialize_payload_survives_extreme_values():
    rng = _rng()
    extremes = [float("nan"), float("inf"), float("-inf"), 1e308, -1e308, 0.0, -120.0]
    for value in extremes:
        payload = ShotPayload(
            DeviceID="OpenFlight",
            Units="Yards",
            ShotNumber=rng.randrange(-(2**63), 2**63),
            APIversion="1",
            BallData=BallData(Speed=value, TotalSpin=value, CarryDistance=value),
            ClubData={"Speed": value, "Path": value},
            ShotDataOptions=ShotDataOptions(),
        )
        first = serialize_payload(payload)
        assert first == serialize_payload(payload)  # deterministic
        assert isinstance(json.loads(first), dict)  # structurally valid JSON


def test_serialize_payload_handles_unicode_identifiers():
    payload = ShotPayload(
        DeviceID="OpenFlight…",
        Units="Yards",
        ShotNumber=1,
        APIversion="1",
        BallData=BallData(Speed=150.0),
    )
    assert json.loads(serialize_payload(payload))["DeviceID"] == "OpenFlight…"


def test_build_heartbeat_is_valid_json_with_heartbeat_flag():
    obj = json.loads(build_heartbeat("OpenFlight", "Yards", 3))
    assert obj["ShotNumber"] == 3
    assert obj["APIversion"] == "1"
    assert obj["ShotDataOptions"]["IsHeartBeat"] is True
    assert obj["ShotDataOptions"]["ContainsBallData"] is False
