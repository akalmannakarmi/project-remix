#!/usr/bin/env bash
set -euo pipefail

SCRIPT_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
SCRIPT_DIR=${REMIXER_SCRIPT_DIR:-$SCRIPT_ROOT}
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_ROOT/lib/common.sh"

no_system_deps=0
no_systemd=0
no_timer=0
no_jev=0
prefetch=0
skip_sync=0
while (($#)); do
  case "$1" in
    --no-system-deps) no_system_deps=1 ;;
    --no-systemd) no_systemd=1 ;;
    --no-timer) no_timer=1 ;;
    --no-jev) no_jev=1 ;;
    --prefetch) prefetch=1 ;;
    --skip-sync) skip_sync=1 ;;
    -h|--help)
      cat <<'USAGE'
Usage: setup.sh [--no-system-deps] [--no-systemd] [--no-timer] [--no-jev] [--prefetch] [--skip-sync]
USAGE
      exit 0
      ;;
    *) die "unknown setup option: $1" ;;
  esac
  shift
done

REMIXER_ROOT=${REMIXER_ROOT:-$HOME/Code/project-remix}
REMIXER_HOME=${REMIXER_HOME:-$HOME/.remixer}
export REMIXER_ROOT
export REMIXER_HOME

if (( ! no_system_deps )); then
  log 'installing system dependencies'
  bash "$SCRIPT_DIR/system-deps.sh"
fi

log 'ensuring uv and Python 3.12'
# shellcheck source=scripts/uv-bootstrap.sh
source "$SCRIPT_DIR/uv-bootstrap.sh"
ensure_uv
"$UV_BIN" python install 3.12
export UV_BIN

log 'checking out service repositories'
bash "$SCRIPT_DIR/workspace.sh"

if (( ! skip_sync )); then
  log 'synchronizing Python dependencies'
  bash "$SCRIPT_DIR/sync-deps.sh"
fi

log 'initializing runtime configuration'
bash "$SCRIPT_DIR/runtime-config.sh"

if (( ! no_jev )); then
  if (( prefetch )); then
    REMIXER_PREFETCH_MODELS=1
    export REMIXER_PREFETCH_MODELS
  fi
  # shellcheck source=scripts/jev.sh
  source "$SCRIPT_DIR/jev.sh"
  ensure_jev
fi

if (( ! no_systemd )); then
  systemd_args=(install)
  if (( no_timer )); then
    systemd_args+=(--no-timer)
  fi
  bash "$SCRIPT_DIR/systemd.sh" "${systemd_args[@]}"
fi

printf '\nRemixer setup completed.\n\nNext steps:\n'
printf '  1. Add your YouTube OAuth client file at "%s/youtube_client_secret.json".\n' "$REMIXER_HOME"
printf '  2. Run: uv run --project "%s/remix-orchestrator" remix-orchestrator youtube-login\n' "$REMIXER_ROOT"
printf '  3. Configure allowed sources, labels, and recipes with the orchestrator CLI.\n'
printf '  4. Review docs/operations.md before enabling uploads; uploads remain private and require approval.\n'
