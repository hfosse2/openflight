"""Tests for transport-independent phone control commands."""

import pytest

from openflight import server as server_module
from openflight.launch_monitor import ClubType


class _Monitor:
    def __init__(self):
        self.clubs = []

    def set_club(self, club):
        self.clubs.append(club)


class _ClubPublisher:
    def __init__(self):
        self.clubs = []

    def publish_club(self, club):
        self.clubs.append(club)
        return True


@pytest.fixture(autouse=True)
def _isolate_club_state(monkeypatch):
    """Keep club changes and their broadcasts from leaking into other tests.

    ``apply_club_selection`` writes the module-global ``active_club`` and fans
    out over Socket.IO, the SSE broker and BLE, so every test gets its own.
    """
    monkeypatch.setattr(server_module, "active_club", ClubType.DRIVER)
    monkeypatch.setattr(server_module, "shot_stream", _ClubPublisher())
    monkeypatch.setattr(server_module, "ble_publisher", None)
    monkeypatch.setattr(server_module.socketio, "emit", lambda *_args, **_kwargs: None)


def test_apply_club_selection_updates_monitor_and_broadcasts(monkeypatch):
    monitor = _Monitor()
    stream = _ClubPublisher()
    ble = _ClubPublisher()
    emitted = []
    monkeypatch.setattr(server_module, "monitor", monitor)
    monkeypatch.setattr(server_module, "shot_stream", stream)
    monkeypatch.setattr(server_module, "ble_publisher", ble)
    monkeypatch.setattr(server_module, "active_club", ClubType.DRIVER)
    monkeypatch.setattr(
        server_module.socketio, "emit", lambda event, data: emitted.append((event, data))
    )

    response, status = server_module.apply_club_selection({"club": "7-iron"})

    assert status == 200
    assert response == {"status": "applied", "club": "7-iron"}
    assert monitor.clubs == [ClubType.IRON_7]
    assert emitted == [("club_changed", {"club": "7-iron"})]
    assert server_module.active_club is ClubType.IRON_7
    assert stream.clubs == ["7-iron"]
    assert ble.clubs == ["7-iron"]


def test_apply_club_selection_rejects_unknown_club(monkeypatch):
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    response, status = server_module.apply_club_selection({"club": "putter"})

    assert status == 400
    assert "Unknown club" in response["error"]
    assert monitor.clubs == []


def test_apply_club_selection_accepts_gspro_openconnect_codes(monkeypatch):
    """A simulator club relay forwards raw GSPro OpenConnect codes; they must resolve.

    GSPro sends letter-first codes (DR, W3, I7, PW ...); the relay posts them verbatim
    to /api/club, so the selection logic has to understand them, not just ClubType values.
    """
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    for code, expected in [
        ("DR", "driver"),
        ("W3", "3-wood"),
        ("I7", "7-iron"),
        ("H5", "5-hybrid"),
        ("PW", "pw"),
        ("LW", "lw"),
    ]:
        monitor.clubs.clear()
        response, status = server_module.apply_club_selection({"club": code})
        assert status == 200, code
        assert response == {"status": "applied", "club": expected}, code
        assert monitor.clubs == [ClubType(expected)], code
        assert server_module.active_club is ClubType(expected), code


def test_apply_club_selection_rejects_gspro_putter_code(monkeypatch):
    """The putter code PT maps to UNKNOWN and is not a selectable club."""
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    response, status = server_module.apply_club_selection({"club": "PT"})

    assert status == 400
    assert "Unknown club" in response["error"]
    assert monitor.clubs == []


def test_network_club_endpoint_accepts_gspro_codes(monkeypatch):
    """The HTTP path a club relay uses: POST /api/club with a raw GSPro code."""
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    response = server_module.app.test_client().post("/api/club", json={"club": "I7"})

    assert response.status_code == 200
    assert response.get_json() == {"status": "applied", "club": "7-iron"}
    assert monitor.clubs == [ClubType.IRON_7]


def test_network_club_endpoint_uses_shared_selection_logic(monkeypatch):
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    response = server_module.app.test_client().post(
        "/api/club",
        json={"club": "pw"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"status": "applied", "club": "pw"}
    assert monitor.clubs == [ClubType.PW]


def test_network_club_endpoint_returns_authoritative_selection(monkeypatch):
    monkeypatch.setattr(server_module, "active_club", ClubType.WOOD_3)

    response = server_module.app.test_client().get("/api/club")

    assert response.status_code == 200
    assert response.get_json() == {"status": "current", "club": "3-wood"}


def test_control_dispatch_routes_club_command(monkeypatch):
    monitor = _Monitor()
    monkeypatch.setattr(server_module, "monitor", monitor)

    response, status = server_module.dispatch_phone_control_command("set_club", {"club": "3-wood"})

    assert status == 200
    assert response["club"] == "3-wood"
    assert monitor.clubs == [ClubType.WOOD_3]


def test_control_dispatch_returns_authoritative_club(monkeypatch):
    monkeypatch.setattr(server_module, "active_club", ClubType.WOOD_5)

    response, status = server_module.dispatch_phone_control_command("get_club", {})

    assert status == 200
    assert response == {"status": "current", "club": "5-wood"}
