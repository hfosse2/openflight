#!/usr/bin/env bash
# Sync the working tree to a Raspberry Pi for on-device testing.
#
# Usage:
#   ./scripts/setup/sync-to-pi.sh                        # prompt, then rsync
#   ./scripts/setup/sync-to-pi.sh --yes                  # skip the prompt (automation)
#   PI_HOST=pi@golfmonitor.local ./scripts/setup/sync-to-pi.sh
#
# The rsync uses --delete: files on the Pi that are not in this repository
# are removed from ~/openflight. The confirmation exists because pointing
# PI_HOST at the wrong machine (or the wrong user) then deletes data there.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

PI_HOST="${PI_HOST:-pi@raspberrypi.local}"
ASSUME_YES=false

usage() {
    cat <<EOF
Usage: $(basename "$0") [--yes]

Syncs $PROJECT_DIR to \$PI_HOST:~/openflight/ (default: $PI_HOST).
Set PI_HOST to override the target.

Options:
  -y, --yes   Skip the confirmation prompt (automation)
  -h, --help  Show this help
EOF
}

while (($#)); do
    case "$1" in
        -y|--yes)
            ASSUME_YES=true
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if ! command -v rsync >/dev/null 2>&1; then
    echo "rsync is not installed. Install it first: sudo apt-get install -y rsync" >&2
    exit 1
fi

echo "Source: $PROJECT_DIR"
echo "Target: $PI_HOST:~/openflight/"

if [[ "$ASSUME_YES" != "true" ]]; then
    if [[ -t 0 ]]; then
        read -r -p "Sync with --delete (files on the Pi not in this repo get removed)? [y/N] " reply
        case "$reply" in
            [yY] | [yY][eE][sS]) ;;
            *)
                echo "Aborted."
                exit 1
                ;;
        esac
    else
        echo "Refusing to sync with --delete on a non-interactive terminal." >&2
        echo "Re-run with --yes if you are sure." >&2
        exit 1
    fi
fi

rsync -avz --delete \
    --exclude='.venv' --exclude='node_modules' --exclude='__pycache__' \
    --exclude='.git' --exclude='*.pyc' --exclude='ui/dist' --exclude='.pytest_cache' \
    --exclude='session_logs' --exclude='*.pkl' \
    "$PROJECT_DIR/" "$PI_HOST:~/openflight/"

echo "Synced to $PI_HOST"
