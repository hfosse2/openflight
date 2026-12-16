"""Collect OpenFlight session logs and the SkyTrak reference into the store.

The permanent-install calibration loop: the Pi (the rig) logs sessions to
``~/openflight_sessions``; the sim computer's OpenSkyPlus fork logs the
SkyTrak ``ShotLogFile`` CSV. This script pulls session logs from the Pi
over the LAN and takes the OSP CSV, filing everything into one *epoch*
folder in the calibration store so the review runner can pair them::

    ~/openflight_calibration/
      sessions/<epoch>/
        session_*.jsonl   (from the Pi — the OpenFlight source of truth)
        osp_shots.csv     (from the sim computer — the SkyTrak reference)
        manifest.json     (what was collected, from where, sha256 per file)

The epoch is the unit of evidence: any physical change to the rig
(remount, recalibration, firmware) starts a new epoch, and sessions are
never pooled across epochs. The default epoch name is the collection date;
pass ``--epoch`` for anything more descriptive (e.g. ``2027-01-remount``).

Usage::

    uv run python scripts/analysis/collect_calibration_logs.py \
        [--pi-host pi@golfmonitor.local] [--pi-dir '~/openflight_sessions'] \
        [--local-dir /mnt/usb/openflight_sessions] \
        [--osp /path/to/osp_shots.csv] \
        [--epoch NAME] [--dest ~/openflight_calibration] [--list]

``--local-dir`` collects from a local directory instead of over ssh (the
USB-stick route, and the mode the tests use). ssh runs in BatchMode with a
short connect timeout, so an unreachable Pi fails fast with a clear message
instead of hanging. Transfers are atomic: each file lands under a temp
name and is renamed into place, so an interrupted run can never leave a
half-written file that a later run would skip.

Exit codes: 0 success (including "already up to date"); 1 transport or
copy failure; 2 bad usage or nothing to collect.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_STORE = Path.home() / "openflight_calibration"
DEFAULT_PI_HOST = os.environ.get("OPENFLIGHT_PI_HOST", "pi@raspberrypi.local")
DEFAULT_PI_DIR = "~/openflight_sessions"
SSH_OPTS = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=5")

MANIFEST_NAME = "manifest.json"
OSP_CSV_NAME = "osp_shots.csv"


# ---------------------------------------------------------------------------
# Listing and fetching
# ---------------------------------------------------------------------------


def list_sessions_local(session_dir: Path) -> List[str]:
    """Session JSONL names in a local directory (sorted)."""
    if not session_dir.is_dir():
        return []
    return sorted(p.name for p in session_dir.glob("session_*.jsonl"))


def list_sessions_remote(pi_host: str, pi_dir: str) -> List[str]:
    """Session JSONL names on the Pi, via one ssh ``ls`` call."""
    proc = subprocess.run(  # noqa: S603
        ["ssh", *SSH_OPTS, pi_host, f"ls {pi_dir}/session_*.jsonl 2>/dev/null"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"cannot list sessions on {pi_host} (ssh exit {proc.returncode}). "
            f"Is the rig powered and on the network? stderr: {proc.stderr.strip()}"
        )
    return sorted(
        line.rsplit("/", 1)[-1].strip()
        for line in proc.stdout.splitlines()
        if line.strip().endswith(".jsonl")
    )


def fetch_file_atomic(src: Path, dest: Path) -> None:
    """Copy a local file into place atomically (temp name + rename)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), suffix=".part")
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def fetch_remote_file_atomic(pi_host: str, pi_dir: str, name: str, dest: Path) -> None:
    """scp one file from the Pi into place atomically (temp name + rename)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), suffix=".part")
    os.close(fd)
    tmp_path = Path(tmp)
    try:
        proc = subprocess.run(  # noqa: S603
            ["scp", *SSH_OPTS, f"{pi_host}:{pi_dir}/{name}", tmp],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"scp failed for {name} from {pi_host} (exit {proc.returncode}): "
                f"{proc.stderr.strip()}"
            )
        os.replace(tmp, dest)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_manifest(path: Path) -> Dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"files": []}


def _write_manifest(path: Path, manifest: Dict) -> None:
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------


def collect(
    *,
    epoch: str,
    dest_root: Path,
    pi_host: Optional[str],
    pi_dir: str,
    local_dir: Optional[Path],
    osp_csv: Optional[Path],
    listing_only: bool,
) -> int:
    epoch_dir = dest_root / "sessions" / epoch
    manifest_path = epoch_dir / MANIFEST_NAME

    # Validate every input before touching the store: a half-collected epoch
    # is worse than an error message.
    if osp_csv is not None and not osp_csv.exists():
        print(f"error: OSP CSV not found: {osp_csv}", file=sys.stderr)
        return 2

    if local_dir is not None:
        source_desc = f"local:{local_dir}"
        available = list_sessions_local(local_dir)
        fetch = None
    else:
        host = pi_host or DEFAULT_PI_HOST
        source_desc = f"{host}:{pi_dir}"
        try:
            available = list_sessions_remote(host, pi_dir)
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        fetch = fetch_remote_file_atomic

    # What is already in the store (any epoch) — for --list and idempotency.
    stored: Dict[str, List[str]] = {}
    sessions_root = dest_root / "sessions"
    if sessions_root.is_dir():
        for epoch_sub in sorted(sessions_root.iterdir()):
            if epoch_sub.is_dir():
                stored[epoch_sub.name] = list_sessions_local(epoch_sub)

    if listing_only:
        print(f"Available on {source_desc}:")
        for name in available:
            where = [ep for ep, names in stored.items() if name in names]
            state = f"already collected ({', '.join(where)})" if where else "not collected"
            print(f"  {name}  [{state}]")
        if not available:
            print("  (none)")
        return 0

    manifest = _load_manifest(manifest_path)
    manifest.update(
        {
            "epoch": epoch,
            "collected_at": datetime.now().isoformat(timespec="seconds"),
            "sources": {
                "sessions": source_desc,
                "osp": str(osp_csv) if osp_csv else None,
            },
        }
    )
    known_names = {entry["name"] for entry in manifest.get("files", [])}

    copied = 0
    for name in available:
        if name in known_names:
            continue
        dest = epoch_dir / name
        try:
            if fetch is not None:
                fetch(pi_host or DEFAULT_PI_HOST, pi_dir, name, dest)
            else:
                fetch_file_atomic(local_dir / name, dest)
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            print(f"error: could not collect {name}: {exc}", file=sys.stderr)
            return 1
        manifest.setdefault("files", []).append(
            {
                "name": name,
                "bytes": dest.stat().st_size,
                "sha256": _sha256(dest),
                "origin": "local" if fetch is None else "pi",
            }
        )
        copied += 1

    if osp_csv is not None:
        dest_csv = epoch_dir / OSP_CSV_NAME
        try:
            fetch_file_atomic(osp_csv, dest_csv)
        except OSError as exc:
            print(f"error: could not collect OSP CSV: {exc}", file=sys.stderr)
            return 1
        manifest.setdefault("files", [])
        # The CSV can grow between collections (the session may have been
        # re-collected after more shots); replace its manifest entry rather
        # than stacking duplicates.
        manifest["files"] = [e for e in manifest["files"] if e.get("name") != OSP_CSV_NAME]
        manifest["files"].append(
            {
                "name": OSP_CSV_NAME,
                "bytes": dest_csv.stat().st_size,
                "sha256": _sha256(dest_csv),
                "origin": "osp",
            }
        )
        print(f"OSP CSV collected -> {dest_csv}")

    if copied == 0 and osp_csv is None:
        print("Nothing new to collect — the store is already up to date.")
        return 0

    _write_manifest(manifest_path, manifest)
    print(
        f"Collected {copied} session log(s) into {epoch_dir}"
        + ("" if copied else " (OSP CSV only)")
    )
    return 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pull rig session logs + the SkyTrak CSV into the calibration store.",
    )
    parser.add_argument(
        "--pi-host",
        default=None,
        help=f"ssh target for the rig (default: $OPENFLIGHT_PI_HOST or {DEFAULT_PI_HOST}). "
        "Set a static IP/hostname for the permanent install.",
    )
    parser.add_argument(
        "--pi-dir",
        default=DEFAULT_PI_DIR,
        help=f"session log directory on the rig (default: {DEFAULT_PI_DIR})",
    )
    parser.add_argument(
        "--local-dir",
        default=None,
        type=Path,
        help="collect from this local directory instead of over ssh (USB route, tests)",
    )
    parser.add_argument(
        "--osp",
        default=None,
        type=Path,
        help=f"path to the OpenSkyPlus ShotLogFile CSV (filed as {OSP_CSV_NAME})",
    )
    parser.add_argument(
        "--epoch",
        default=None,
        help="epoch folder name (default: today's date). One epoch per rig "
        "configuration; never pool sessions across epochs.",
    )
    parser.add_argument(
        "--dest",
        default=None,
        type=Path,
        help=f"calibration store root (default: {DEFAULT_STORE})",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        dest="listing_only",
        help="list what is available and what is already collected; change nothing",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    if args.local_dir is not None and not args.local_dir.is_dir():
        print(f"error: --local-dir is not a directory: {args.local_dir}", file=sys.stderr)
        return 2
    if args.local_dir is None and args.pi_host is None and "OPENFLIGHT_PI_HOST" not in os.environ:
        # A missing hostname is the most common first-run failure; make the
        # static-address requirement impossible to miss.
        print(
            "note: no --pi-host given; using the default. For the permanent "
            "install, set the rig's static address:\n"
            "  export OPENFLIGHT_PI_HOST=pi@<static-ip>   (or pass --pi-host)",
            file=sys.stderr,
        )
    epoch = args.epoch or datetime.now().strftime("%Y-%m-%d")
    dest_root = args.dest or DEFAULT_STORE

    return collect(
        epoch=epoch,
        dest_root=dest_root,
        pi_host=args.pi_host,
        pi_dir=args.pi_dir,
        local_dir=args.local_dir,
        osp_csv=args.osp,
        listing_only=args.listing_only,
    )


if __name__ == "__main__":
    sys.exit(main())
