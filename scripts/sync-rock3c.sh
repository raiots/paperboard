#!/usr/bin/env bash
set -euo pipefail

REMOTE="${PAPERBOARD_REMOTE:-radxa@100.101.21.24}"
REMOTE_DIR="${PAPERBOARD_REMOTE_DIR:-~/paperboard}"
MODE="sync"
MODE_EXPLICIT=0
HARDWARE=0

usage() {
  cat <<'USAGE'
Usage: ./scripts/sync-rock3c.sh [--sync-only|--test|--run] [--hardware]

Synchronize this repository to the ROCK 3C with rsync.

Modes:
  --sync-only  Only synchronize files (default)
  --test       Synchronize, run uv sync, then run pytest remotely
  --run        Synchronize, run uv sync, then start paperboard remotely
  --hardware   Install the Linux-only hardware extra during uv sync

Environment:
  PAPERBOARD_REMOTE       SSH target (default: radxa@100.101.21.24)
  PAPERBOARD_REMOTE_DIR   Remote directory (default: ~/paperboard)
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --sync-only|--test|--run)
      if [[ "$MODE_EXPLICIT" -eq 1 ]]; then
        echo "error: choose only one mode" >&2
        exit 2
      fi
      MODE_EXPLICIT=1
      case "$1" in
        --sync-only) MODE="sync" ;;
        --test) MODE="test" ;;
        --run) MODE="run" ;;
      esac
      ;;
    --hardware)
      HARDWARE=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

resolve_remote_dir() {
  if [[ "$REMOTE_DIR" == '~/'* ]]; then
    local remote_home
    remote_home="$(ssh "$REMOTE" 'printf %s "$HOME"')"
    printf '%s/%s\n' "$remote_home" "${REMOTE_DIR:2}"
  else
    printf '%s\n' "$REMOTE_DIR"
  fi
}

RESOLVED_REMOTE_DIR="$(resolve_remote_dir)"
RSYNC_EXCLUDES=(
  --exclude=.git/
  --exclude=.venv/
  --exclude=__pycache__/
  --exclude=.pytest_cache/
  --exclude=.ruff_cache/
  --exclude=.mypy_cache/
  --exclude=.ty_cache/
  --exclude=data/
  --exclude=output/
  --exclude=.env
  --exclude=config.yaml
  --exclude=.DS_Store
)

echo "Syncing to ${REMOTE}:${RESOLVED_REMOTE_DIR}"
rsync -avz --delete "${RSYNC_EXCLUDES[@]}" ./ "${REMOTE}:${RESOLVED_REMOTE_DIR}/"

if [[ "$MODE" == "sync" ]]; then
  echo "Sync complete."
  exit 0
fi

UV_SYNC_COMMAND="uv sync"
if [[ "$HARDWARE" -eq 1 ]]; then
  UV_SYNC_COMMAND="uv sync --extra hardware"
fi

if [[ "$MODE" == "test" ]]; then
  REMOTE_COMMAND="$UV_SYNC_COMMAND && uv run pytest"
else
  REMOTE_COMMAND="$UV_SYNC_COMMAND && uv run paperboard"
fi

REMOTE_DIR_QUOTED=""
printf -v REMOTE_DIR_QUOTED '%q' "$RESOLVED_REMOTE_DIR"

echo "Running remote command in ${RESOLVED_REMOTE_DIR}: $REMOTE_COMMAND"
ssh "$REMOTE" "export PATH=\"\$HOME/.local/bin:\$PATH\"; cd $REMOTE_DIR_QUOTED && $REMOTE_COMMAND"
