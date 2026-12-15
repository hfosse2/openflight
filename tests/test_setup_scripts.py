"""Contracts for the deployment scripts and their templates.

The systemd units and the Alloy config ship as templates carrying neutral
``__OPENFLIGHT_*__`` tokens (they used to hardcode a personal home
directory and rely on the installer's sed to fix it up — a consumer that
missed one rewrite shipped a stale path). These tests pin: no personal
home dirs in templates, every token rewritten by the installer that
consumes it, strict mode in the setup scripts, and a pinned uv installer.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SETUP_DIR = REPO_ROOT / "scripts/setup"

# template -> the installer script that rewrites its tokens
TEMPLATES = {
    SETUP_DIR / "openflight.service": SETUP_DIR / "setup.sh",
    SETUP_DIR / "openflight-cloud.service": SETUP_DIR / "setup.sh",
    REPO_ROOT / "config" / "alloy.alloy": SETUP_DIR / "setup_alloy.sh",
}

TOKEN_RE = re.compile(r"__OPENFLIGHT_[A-Z_]+__")
TEMPLATE_IDS = sorted(TEMPLATES, key=str)


@pytest.mark.parametrize("template", TEMPLATE_IDS, ids=lambda p: p.name)
def test_template_carries_no_personal_paths(template):
    text = template.read_text(encoding="utf-8")
    assert "coleman" not in text


@pytest.mark.parametrize("template", TEMPLATE_IDS, ids=lambda p: p.name)
def test_every_token_in_a_template_is_rewritten_by_its_installer(template):
    installer = TEMPLATES[template]
    tokens = set(TOKEN_RE.findall(template.read_text(encoding="utf-8")))
    assert tokens, f"{template.name} lost its tokens"
    setup_text = installer.read_text(encoding="utf-8")
    for token in sorted(tokens):
        assert f"s|{token}|" in setup_text, f"{installer.name} does not rewrite {token}"


def test_setup_scripts_run_strict():
    for name in ("setup.sh", "setup_alloy.sh"):
        text = (SETUP_DIR / name).read_text(encoding="utf-8")
        assert "set -euo pipefail" in text, name


def test_setup_resolves_the_installing_user_defensively():
    """$USER is unset under some sudo/cron/su environments; setup.sh runs with set -u."""
    setup = (SETUP_DIR / "setup.sh").read_text(encoding="utf-8")
    assert 'RUN_USER="${USER:-$(id -un)}"' in setup


def test_setup_pins_the_uv_installer():
    setup = (SETUP_DIR / "setup.sh").read_text(encoding="utf-8")
    assert 'UV_PINNED_VERSION="${UV_PINNED_VERSION:-' in setup
    assert "APP_VERSION=" in setup  # version check against the downloaded installer
    # The unpinned one-liner must not come back.
    assert "install.sh | sh" not in setup


def test_setup_scripts_have_valid_shell_syntax():
    for name in ("setup.sh", "setup_alloy.sh", "sync-to-pi.sh"):
        result = subprocess.run(
            ["bash", "-n", str(SETUP_DIR / name)],
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"{name}: {result.stderr}"
