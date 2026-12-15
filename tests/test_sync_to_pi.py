"""Contracts for scripts/setup/sync-to-pi.sh.

The script rsyncs the repo to a Pi with --delete; a wrong PI_HOST therefore
deletes data on that machine. These tests pin the safety rails: a valid
shebang on line one (the file was once indented wholesale, invalidating it),
strict mode, a confirmation that refuses non-interactive runs, and --yes as
the only bypass.
"""

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts/setup/sync-to-pi.sh"


def _stub_rsync(directory: Path) -> Path:
    """An rsync stand-in that records its arguments to $RSYNC_STUB_LOG."""
    stub = directory / "rsync"
    stub.write_text(
        "#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" > \"$RSYNC_STUB_LOG\"\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    return directory / "rsync-args.log"


def _run(*args: str, extra_path: Path | None = None, env: dict | None = None):
    run_env = dict(os.environ)
    run_env.pop("PI_HOST", None)
    if extra_path is not None:
        run_env["PATH"] = f"{extra_path}{os.pathsep}{run_env['PATH']}"
    if env:
        run_env.update(env)
    return subprocess.run(
        [str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=run_env,
        input="",  # a pipe: never a TTY
        timeout=30,
        check=False,
    )


class TestScriptHygiene:
    def test_shebang_is_on_the_first_line(self):
        """Regression: the file was once indented, so the kernel never saw the shebang."""
        first_line = SCRIPT.read_text(encoding="utf-8").splitlines()[0]
        assert first_line.startswith("#!")

    def test_runs_strict(self):
        text = SCRIPT.read_text(encoding="utf-8")
        assert "set -euo pipefail" in text

    def test_is_executable(self):
        assert os.access(SCRIPT, os.X_OK)


class TestConfirmation:
    def test_non_interactive_without_yes_refuses_to_sync(self, tmp_path):
        log = _stub_rsync(tmp_path)
        result = _run(extra_path=tmp_path, env={"RSYNC_STUB_LOG": str(log)})

        assert result.returncode == 1
        assert "Refusing" in result.stderr
        assert not log.exists(), "rsync must not run without confirmation"

    def test_yes_bypasses_the_prompt_and_syncs(self, tmp_path):
        log = _stub_rsync(tmp_path)
        result = _run(
            "--yes",
            extra_path=tmp_path,
            env={"PI_HOST": "pi@test", "RSYNC_STUB_LOG": str(log)},
        )

        assert result.returncode == 0
        call = log.read_text(encoding="utf-8")
        assert "--delete" in call
        assert "pi@test:~/openflight/" in call
        # The dev-tree exclusions must survive: syncing .venv/node_modules
        # to the Pi would poison its environment.
        for excluded in (".venv", "node_modules", ".git", "session_logs", "ui/dist"):
            assert f"--exclude={excluded}" in call

    def test_source_is_the_repo_regardless_of_cwd(self, tmp_path):
        """Running from any cwd must sync the repo, not the caller's directory."""
        log = _stub_rsync(tmp_path)
        _run("--yes", extra_path=tmp_path, env={"RSYNC_STUB_LOG": str(log)})

        args = log.read_text(encoding="utf-8").splitlines()
        # Last two rsync args: source dir, then target.
        assert args[-2] == f"{REPO_ROOT}/"
        assert args[-1] == "pi@raspberrypi.local:~/openflight/"


class TestArguments:
    def test_unknown_argument_fails(self, tmp_path):
        log = _stub_rsync(tmp_path)
        result = _run("--bogus", extra_path=tmp_path, env={"RSYNC_STUB_LOG": str(log)})
        assert result.returncode == 2
        assert not log.exists()

    def test_help_succeeds_without_touching_rsync(self, tmp_path):
        log = _stub_rsync(tmp_path)
        result = _run("--help", extra_path=tmp_path, env={"RSYNC_STUB_LOG": str(log)})
        assert result.returncode == 0
        assert "Usage" in result.stdout
        assert not log.exists()

    def test_missing_rsync_guard_mentions_the_install_command(self):
        # Deterministic without manipulating PATH: the guard text itself.
        text = SCRIPT.read_text(encoding="utf-8")
        assert "command -v rsync" in text
        assert "apt-get install -y rsync" in text
