"""Zero-argument verification runner: discovery precedence + end-to-end.

The fixtures are a minimal OpenFlight session and a minimal OpenSkyPlus CSV,
placed in a temporary directory so discovery, report output and exit codes can
be exercised without touching the real ~/openflight_sessions or the network.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ANALYSIS = _REPO_ROOT / "scripts" / "analysis"
if str(_ANALYSIS) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS))

import run_verification as rv  # noqa: E402

SESSION_NAME = "session_20260518_120000_range.jsonl"
CSV_NAME = "osp_shots.csv"
CSV_HEADER = (
    "time,shot,club,head_mph,ball_mph,vla,hla,back_spin,side_spin,"
    "total_spin,spin_axis,loft,lie,face_to_target,path,vert_impact"
)


def _session_line(ts: str, club: str, ball: float = 130.0) -> str:
    return json.dumps(
        {
            "ts": ts,
            "type": "shot_detected",
            "shot_number": 1,
            "data": {
                "club": club,
                "ball_speed_mph": ball,
                "club_speed_mph": 90.0,
                "launch_angle_vertical": 15.0,
                "launch_angle_horizontal": 1.0,
                "spin_rpm": 2500.0,
            },
        }
    )


def _csv_row(ts: str, club: str, ball: float = 130.0) -> str:
    return f"{ts},1,dr,90.0,{ball},15.0,1.0,2400,100,2500,5,35.0,57.0,-1.0,2.0,-0.5"


def _make_session_dir(tmp: Path, *, ball: float = 130.0, with_csv: bool = True) -> Path:
    d = tmp / "sessions"
    d.mkdir()
    (d / SESSION_NAME).write_text(
        _session_line("2026-05-18T12:00:00", "driver", ball) + "\n",
        encoding="utf-8",
    )
    if with_csv:
        (d / CSV_NAME).write_text(
            CSV_HEADER + "\n" + _csv_row("2026-05-18T12:00:00", "dr", ball) + "\n",
            encoding="utf-8",
        )
    return d


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    """Point every discovery location at a clean temp dir."""
    sessions = _make_session_dir(tmp_path)
    monkeypatch.setenv("OPENFLIGHT_SESSIONS", str(sessions))
    monkeypatch.delenv("OPENFLIGHT_SESSION", raising=False)
    monkeypatch.delenv("OSP_SHOT_LOG", raising=False)
    monkeypatch.setattr(rv, "DEFAULT_SESSION_DIR", sessions)
    monkeypatch.chdir(tmp_path)
    return sessions


# -----------------------------------------------------------------
# Discovery precedence
# -----------------------------------------------------------------


def test_discover_session_explicit_wins(tmp_path: Path) -> None:
    explicit = tmp_path / "chosen.jsonl"
    explicit.write_text("", encoding="utf-8")
    assert rv.discover_session(explicit) == explicit


def test_discover_session_env(monkeypatch, tmp_path: Path) -> None:
    env_file = tmp_path / "env.jsonl"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("OPENFLIGHT_SESSION", str(env_file))
    assert rv.discover_session(None) == env_file


def test_discover_session_newest_by_mtime(sandbox: Path) -> None:
    older = sandbox / "session_20260101_000000_range.jsonl"
    older.write_text("{}", encoding="utf-8")
    os.utime(older, (1_000_000_000, 1_000_000_000))
    # SESSION_NAME has the newest mtime (just written).
    assert rv.discover_session(None) == sandbox / SESSION_NAME


def test_discover_osp_env(monkeypatch, tmp_path: Path) -> None:
    csv_file = tmp_path / "osp.csv"
    csv_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("OSP_SHOT_LOG", str(csv_file))
    assert rv.discover_osp_csv(None) == csv_file


def test_discover_osp_next_to_session(sandbox: Path) -> None:
    session = sandbox / SESSION_NAME
    assert rv.discover_osp_csv(session) == sandbox / CSV_NAME


def test_discover_osp_missing_returns_none(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("OSP_SHOT_LOG", raising=False)
    monkeypatch.setattr(rv, "DEFAULT_SESSION_DIR", tmp_path / "nowhere")
    monkeypatch.chdir(tmp_path)
    assert rv.discover_osp_csv(None) is None


# -----------------------------------------------------------------
# End-to-end
# -----------------------------------------------------------------


def test_main_zero_arg_pass(sandbox: Path) -> None:
    rc = rv.main([])
    assert rc == 0
    report = sandbox / f"{Path(SESSION_NAME).stem}_skytrak_report.json"
    pairs = sandbox / f"{Path(SESSION_NAME).stem}_skytrak_pairs.json"
    assert report.exists() and pairs.exists()
    payload = json.loads(report.read_text())
    assert payload["verdict"] == "pass"
    assert len(json.loads(pairs.read_text())) == 1


def test_main_zero_arg_fail(sandbox: Path) -> None:
    # Rewrite the CSV with a ball speed far outside tolerance.
    (sandbox / CSV_NAME).write_text(
        CSV_HEADER + "\n" + _csv_row("2026-05-18T12:00:00", "dr", 150.0) + "\n",
        encoding="utf-8",
    )
    assert rv.main([]) == 1


def test_main_missing_csv_exit_2(tmp_path: Path, monkeypatch) -> None:
    sessions = _make_session_dir(tmp_path, with_csv=False)
    monkeypatch.setenv("OPENFLIGHT_SESSIONS", str(sessions))
    monkeypatch.delenv("OSP_SHOT_LOG", raising=False)
    monkeypatch.setattr(rv, "DEFAULT_SESSION_DIR", sessions)
    monkeypatch.chdir(tmp_path)
    assert rv.main([]) == 2


def test_main_missing_session_exit_2(tmp_path: Path, monkeypatch) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("OPENFLIGHT_SESSIONS", str(empty))
    monkeypatch.delenv("OPENFLIGHT_SESSION", raising=False)
    monkeypatch.setattr(rv, "DEFAULT_SESSION_DIR", empty)
    monkeypatch.chdir(tmp_path)
    assert rv.main([]) == 2
