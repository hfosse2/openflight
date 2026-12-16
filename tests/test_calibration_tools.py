"""Tests for the calibration collection and review tooling.

Session/CSV data here is SYNTHETIC — unit-test fixtures only, never field
evidence. The review tests spawn the real harness scripts as subprocesses
(stdlib-only), so they also prove the scripts run under a plain
interpreter without ``uv run``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import List

_ANALYSIS_DIR = Path(__file__).resolve().parents[1] / "scripts" / "analysis"
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))

import collect_calibration_logs as ccl  # noqa: E402
import run_calibration_review as rcr  # noqa: E402

# ---------------------------------------------------------------------------
# Synthetic fixtures
# ---------------------------------------------------------------------------


def _session_entry(shot_number: int, club: str, ts: str, **data) -> dict:
    return {
        "ts": ts,
        "type": "shot_detected",
        "data": {"shot_number": shot_number, "club": club, **data},
    }


def _write_session(path: Path, entries: List[dict]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
    return path


def _passing_internal_session(path: Path, n: int = 30) -> Path:
    """30+ club-path pairs with a tiny, symmetric delta — passes criteria."""
    entries = []
    for i in range(n):
        iwr = -2.0
        camera = -1.9 if i % 2 else -2.1  # delta +/-0.1, median ~0
        entries.append(
            _session_entry(
                i + 1,
                "Driver",
                f"2026-12-16T12:{i // 60:02d}:{i % 60:02d}",
                experimental_club_path_deg=iwr,
                experimental_fused_club_path_deg=camera,
                experimental_club_path_status="accepted_quality",
                ball_speed_mph=150.0,
                club_speed_mph=100.0,
            )
        )
    return _write_session(path, entries)


def _failing_internal_session(path: Path, n: int = 30) -> Path:
    entries = []
    for i in range(n):
        entries.append(
            _session_entry(
                i + 1,
                "Driver",
                f"2026-12-16T12:{i // 60:02d}:{i % 60:02d}",
                experimental_club_path_deg=0.0,
                experimental_fused_club_path_deg=3.0,  # bias 3 deg -> violation
                ball_speed_mph=150.0,
                club_speed_mph=100.0,
            )
        )
    return _write_session(path, entries)


CSV_HEADER = (
    "time,shot,club,head_mph,ball_mph,vla,hla,back_spin,side_spin,"
    "total_spin,spin_axis,loft,lie,face_to_target,path,vert_impact"
)


def _osp_csv(path: Path, rows: List[str]) -> Path:
    path.write_text(CSV_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# collect_calibration_logs
# ---------------------------------------------------------------------------


def test_collect_local_mode_files_sessions_and_manifest(tmp_path: Path) -> None:
    pi_dir = tmp_path / "pi_sessions"
    pi_dir.mkdir()
    _write_session(pi_dir / "session_a.jsonl", [_session_entry(1, "Driver", "2026-12-16T12:00:00")])
    _write_session(pi_dir / "session_b.jsonl", [_session_entry(1, "Driver", "2026-12-16T12:05:00")])

    dest = tmp_path / "store"
    code = ccl.main(["--local-dir", str(pi_dir), "--epoch", "bay1", "--dest", str(dest)])
    assert code == 0

    epoch_dir = dest / "sessions" / "bay1"
    assert (epoch_dir / "session_a.jsonl").exists()
    assert (epoch_dir / "session_b.jsonl").exists()
    manifest = json.loads((epoch_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["epoch"] == "bay1"
    assert manifest["sources"]["sessions"] == f"local:{pi_dir}"
    names = {entry["name"] for entry in manifest["files"]}
    assert names == {"session_a.jsonl", "session_b.jsonl"}
    for entry in manifest["files"]:
        assert entry["origin"] == "local"
        assert entry["bytes"] == (epoch_dir / entry["name"]).stat().st_size
        assert len(entry["sha256"]) == 64


def test_collect_is_idempotent(tmp_path: Path, capsys) -> None:
    pi_dir = tmp_path / "pi"
    pi_dir.mkdir()
    _write_session(pi_dir / "session_a.jsonl", [_session_entry(1, "Driver", "t")])
    dest = tmp_path / "store"

    assert ccl.main(["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest)]) == 0
    out = capsys.readouterr().out
    assert "Collected 1" in out

    code = ccl.main(["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest)])
    assert code == 0
    assert "up to date" in capsys.readouterr().out
    # No duplicates in the epoch folder.
    assert len(list((dest / "sessions" / "e1").glob("session_*.jsonl"))) == 1


def test_collect_osp_csv_filed_under_standard_name(tmp_path: Path) -> None:
    pi_dir = tmp_path / "pi"
    pi_dir.mkdir()
    _write_session(pi_dir / "session_a.jsonl", [_session_entry(1, "Driver", "t")])
    osp = tmp_path / "osp_shots_raw.csv"
    _osp_csv(osp, ["2026-12-16T12:00:00,1,dr,100.0,150.2,12.0,1.0,2400,50,2500,8"])

    dest = tmp_path / "store"
    code = ccl.main(
        ["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest), "--osp", str(osp)]
    )
    assert code == 0
    epoch_dir = dest / "sessions" / "e1"
    assert (epoch_dir / "osp_shots.csv").exists()
    manifest = json.loads((epoch_dir / "manifest.json").read_text(encoding="utf-8"))
    osp_entries = [e for e in manifest["files"] if e["name"] == "osp_shots.csv"]
    assert len(osp_entries) == 1
    assert osp_entries[0]["origin"] == "osp"

    # Re-collecting replaces the entry instead of stacking duplicates.
    code = ccl.main(
        ["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest), "--osp", str(osp)]
    )
    assert code == 0
    manifest = json.loads((epoch_dir / "manifest.json").read_text(encoding="utf-8"))
    osp_entries = [e for e in manifest["files"] if e["name"] == "osp_shots.csv"]
    assert len(osp_entries) == 1


def test_collect_list_mode_changes_nothing(tmp_path: Path, capsys) -> None:
    pi_dir = tmp_path / "pi"
    pi_dir.mkdir()
    _write_session(pi_dir / "session_a.jsonl", [_session_entry(1, "Driver", "t")])
    dest = tmp_path / "store"

    code = ccl.main(["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest), "--list"])
    assert code == 0
    out = capsys.readouterr().out
    assert "session_a.jsonl" in out
    assert "not collected" in out
    assert not (dest / "sessions" / "e1" / "session_a.jsonl").exists()

    # Collect it, then --list reports it as already collected.
    assert ccl.main(["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest)]) == 0
    code = ccl.main(["--local-dir", str(pi_dir), "--epoch", "e1", "--dest", str(dest), "--list"])
    assert code == 0
    assert "already collected" in capsys.readouterr().out


def test_collect_missing_local_dir_returns_2(tmp_path: Path) -> None:
    code = ccl.main(["--local-dir", str(tmp_path / "nope"), "--dest", str(tmp_path / "store")])
    assert code == 2


def test_collect_unreachable_pi_fails_fast(tmp_path: Path) -> None:
    # .invalid is reserved and never resolves, so ssh fails immediately
    # instead of hanging on a real network.
    code = ccl.main(
        ["--pi-host", "nosuchuser@nosuchhost.invalid", "--dest", str(tmp_path / "store")]
    )
    assert code == 1


def test_collect_missing_osp_csv_returns_2(tmp_path: Path) -> None:
    pi_dir = tmp_path / "pi"
    pi_dir.mkdir()
    _write_session(pi_dir / "session_a.jsonl", [_session_entry(1, "Driver", "t")])
    code = ccl.main(
        [
            "--local-dir",
            str(pi_dir),
            "--dest",
            str(tmp_path / "store"),
            "--osp",
            str(tmp_path / "missing.csv"),
        ]
    )
    assert code == 2


# ---------------------------------------------------------------------------
# run_calibration_review
# ---------------------------------------------------------------------------


def test_review_internal_only_degraded_mode(tmp_path: Path, capsys) -> None:
    store = tmp_path / "store"
    epoch = store / "sessions" / "bay1"
    epoch.mkdir(parents=True)
    _passing_internal_session(epoch / "session_a.jsonl")

    code = rcr.main(["--dest", str(store)])
    assert code == 0
    out = capsys.readouterr().out
    assert "absent (internal-only review)" in out
    assert "skipped" in out
    assert "no violations" in out
    assert "promotion-eligible clubs: driver" in out

    reports = store / "reports" / "bay1"
    assert (reports / "internal_report.json").exists()
    assert (reports / "summary.txt").exists()
    internal = json.loads((reports / "internal_report.json").read_text(encoding="utf-8"))
    assert internal["metrics"][0]["status"] == "pass"


def test_review_fails_on_violation(tmp_path: Path, capsys) -> None:
    store = tmp_path / "store"
    epoch = store / "sessions" / "bay1"
    epoch.mkdir(parents=True)
    _failing_internal_session(epoch / "session_a.jsonl")

    code = rcr.main(["--dest", str(store)])
    assert code == 1
    out = capsys.readouterr().out
    assert "OVERALL: violations in internal/club_path" in out


def test_review_no_epoch_returns_2(tmp_path: Path) -> None:
    code = rcr.main(["--dest", str(tmp_path / "empty-store")])
    assert code == 2


def test_review_picks_newest_epoch(tmp_path: Path, capsys) -> None:
    store = tmp_path / "store"
    old = store / "sessions" / "old-epoch"
    new = store / "sessions" / "new-epoch"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    _failing_internal_session(old / "session_a.jsonl")
    _passing_internal_session(new / "session_b.jsonl")
    # Make the ordering deterministic instead of trusting creation timing.
    now = 1_800_000_000
    os.utime(old, (now - 1000, now - 1000))
    os.utime(new, (now, now))

    code = rcr.main(["--dest", str(store)])
    assert code == 0
    assert "epoch new-epoch" in capsys.readouterr().out


def test_review_with_osp_csv_runs_external(tmp_path: Path, capsys) -> None:
    store = tmp_path / "store"
    epoch = store / "sessions" / "bay1"
    epoch.mkdir(parents=True)
    session = _write_session(
        epoch / "session_a.jsonl",
        [
            _session_entry(
                1,
                "Driver",
                "2026-12-16T12:00:00",
                ball_speed_mph=150.0,
                club_speed_mph=100.0,
                launch_angle_vertical=12.0,
                launch_angle_horizontal=1.0,
                spin_rpm=2500.0,
            )
        ],
    )
    _osp_csv(
        epoch / "osp_shots.csv",
        ["2026-12-16T12:00:01,1,dr,100.2,150.1,12.1,0.9,2400,40,2500,8"],
    )

    code = rcr.main(["--dest", str(store)])
    out = capsys.readouterr().out
    # The external harness ran and its verdict made it into the summary.
    assert "External SkyTrak verification" in out
    assert "verdict:" in out
    assert (store / "reports" / "bay1" / "skytrak_report.json").exists()
    assert session.exists()
    # Ball speeds agree within tolerance; the other metrics pair too, so no
    # violation is expected.
    assert code == 0, out


def test_review_explicit_session_dir(tmp_path: Path, capsys) -> None:
    store = tmp_path / "store"
    epoch = tmp_path / "loose-epoch"  # outside the store
    epoch.mkdir()
    _passing_internal_session(epoch / "session_a.jsonl")

    code = rcr.main(["--session-dir", str(epoch), "--dest", str(store)])
    assert code == 0
    # Reports still land in the store, named after the folder.
    assert (store / "reports" / "loose-epoch" / "summary.txt").exists()


# ---------------------------------------------------------------------------
# Discovery helpers (unit level)
# ---------------------------------------------------------------------------


def test_discover_epoch_skips_folders_without_sessions(tmp_path: Path) -> None:
    store = tmp_path / "store"
    empty = store / "sessions" / "empty"
    with_session = store / "sessions" / "with"
    empty.mkdir(parents=True)
    with_session.mkdir(parents=True)
    _passing_internal_session(with_session / "session_a.jsonl")
    assert rcr.discover_epoch(store, None) == with_session
    assert rcr.discover_epoch(store, None) is not None
    assert rcr.discover_epoch(tmp_path / "nothing", None) is None


def test_find_osp_csv_prefers_standard_name(tmp_path: Path) -> None:
    epoch = tmp_path / "epoch"
    epoch.mkdir()
    standard = epoch / "osp_shots.csv"
    other = epoch / "whatever.csv"
    standard.write_text("x", encoding="utf-8")
    other.write_text("y", encoding="utf-8")
    assert rcr.find_osp_csv(epoch) == standard
    standard.unlink()
    assert rcr.find_osp_csv(epoch) == other
    # Two non-standard CSVs are ambiguous — refused, not guessed.
    second = epoch / "another.csv"
    second.write_text("z", encoding="utf-8")
    assert rcr.find_osp_csv(epoch) is None
