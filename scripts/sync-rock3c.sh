#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

read_dotenv_var() {
  local key="$1"
  local file="${REPO_ROOT}/.env"
  [[ -f "$file" ]] || return 0
  local line
  line="$(grep -E "^(export[[:space:]]+)?${key}=" "$file" | tail -n 1 || true)"
  [[ -n "$line" ]] || return 0
  line="${line#*=}"
  line="${line%\"}"
  line="${line#\"}"
  line="${line%\'}"
  line="${line#\'}"
  printf '%s' "$line"
}

REMOTE="${PAPERBOARD_REMOTE:-$(read_dotenv_var PAPERBOARD_REMOTE)}"
REMOTE="${REMOTE:-radxa@rock-3c.local}"
REMOTE_DIR="${PAPERBOARD_REMOTE_DIR:-$(read_dotenv_var PAPERBOARD_REMOTE_DIR)}"
REMOTE_DIR="${REMOTE_DIR:-~/paperboard}"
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
  PAPERBOARD_REMOTE       SSH target (default: .env or radxa@rock-3c.local)
  PAPERBOARD_REMOTE_DIR   Remote directory (default: .env or ~/paperboard)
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

if [[ ! -f "${REPO_ROOT}/pyproject.toml" ]]; then
  echo "error: repository root ${REPO_ROOT} is missing pyproject.toml" >&2
  exit 1
fi

REMOTE_HOME="$(ssh "$REMOTE" 'printf %s "$HOME"')"
if [[ -z "$REMOTE_HOME" ]]; then
  echo "error: failed to resolve remote HOME on ${REMOTE}" >&2
  exit 1
fi

resolve_remote_dir() {
  local raw="$1"
  if [[ "$raw" == "~" ]]; then
    printf '%s\n' "$REMOTE_HOME"
  elif [[ "$raw" == '~/'* ]]; then
    printf '%s/%s\n' "$REMOTE_HOME" "${raw:2}"
  else
    printf '%s\n' "$raw"
  fi
}

RESOLVED_REMOTE_DIR="$(resolve_remote_dir "$REMOTE_DIR")"
RESOLVED_REMOTE_DIR="${RESOLVED_REMOTE_DIR%/}"

if [[ -z "$RESOLVED_REMOTE_DIR" || "$RESOLVED_REMOTE_DIR" != /* ]]; then
  echo "error: remote directory must resolve to an absolute path: ${REMOTE_DIR}" >&2
  exit 2
fi
if [[ "$RESOLVED_REMOTE_DIR" == "/" || "$RESOLVED_REMOTE_DIR" == "$REMOTE_HOME" ]]; then
  echo "error: refusing to sync with --delete into protected directory: ${RESOLVED_REMOTE_DIR}" >&2
  exit 2
fi
if [[ "$RESOLVED_REMOTE_DIR" =~ (^|/)\.\.(/|$) || "$RESOLVED_REMOTE_DIR" =~ (^|/)\.(/|$) ]]; then
  echo "error: refusing relative traversal segments in remote directory: ${RESOLVED_REMOTE_DIR}" >&2
  exit 2
fi

REMOTE_DIR_QUOTED=""
printf -v REMOTE_DIR_QUOTED '%q' "$RESOLVED_REMOTE_DIR"

# Guard --delete: refuse to wipe a non-empty remote directory lacking the PaperBoard marker.
ssh "$REMOTE" "dir=$REMOTE_DIR_QUOTED; if [ -e \"\$dir\" ] && [ ! -d \"\$dir\" ]; then echo 'error: remote target exists and is not a directory' >&2; exit 3; fi; if [ -d \"\$dir\" ] && [ -n \"\$(ls -A \"\$dir\")\" ] && [ ! -f \"\$dir/pyproject.toml\" ]; then echo 'error: refusing --delete on non-empty directory without pyproject.toml' >&2; exit 3; fi"

RSYNC_EXCLUDES=(
  --exclude=.git/
  --exclude=.venv/
  --exclude=venv/
  --exclude=__pycache__/
  --exclude=.pytest_cache/
  --exclude=.ruff_cache/
  --exclude=.mypy_cache/
  --exclude=.ty_cache/
  --exclude=data/
  --exclude=output/
  --exclude=*.db
  --exclude=*.sqlite3
  --exclude=.env
  --exclude=config.yaml
  --exclude=.DS_Store
)

echo "Syncing ${REPO_ROOT} -> ${REMOTE}:${RESOLVED_REMOTE_DIR}"
rsync -avz --delete "${RSYNC_EXCLUDES[@]}" "${REPO_ROOT}/" "${REMOTE}:${RESOLVED_REMOTE_DIR}/"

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

echo "Running remote command in ${RESOLVED_REMOTE_DIR}: $REMOTE_COMMAND"
ssh "$REMOTE" "export PATH=\"\$HOME/.local/bin:\$PATH\"; cd $REMOTE_DIR_QUOTED && $REMOTE_COMMAND"
