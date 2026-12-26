#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

REMIXER_ROOT=${REMIXER_ROOT:-$HOME/Code/project-remix}
UV_BIN=${UV_BIN:-$(type -P uv || true)}
REMIXER_HOME=${REMIXER_HOME:-$HOME/.remixer}
ENV_DIR="$HOME/.config/remixer"
ENV_FILE="$ENV_DIR/orchestrator.env"
ENV_EXAMPLE="$ROOT_DIR/config/orchestrator.env.example"

[[ -d $REMIXER_ROOT ]] || die "Remixer root does not exist: $REMIXER_ROOT"
REMIXER_ROOT=$(cd -- "$REMIXER_ROOT" && pwd)
[[ -d $REMIXER_ROOT/remix-orchestrator ]] || die "orchestrator checkout is missing: $REMIXER_ROOT/remix-orchestrator"
[[ -n $UV_BIN ]] || die 'uv was not found; run scripts/uv-bootstrap.sh first'
[[ -x $UV_BIN ]] || die "uv is not executable: $UV_BIN"
UV_BIN=$(readlink -f -- "$UV_BIN")

if [[ ! -e $REMIXER_HOME ]]; then
  install -d -m 700 -- "$REMIXER_HOME"
  chmod 700 -- "$REMIXER_HOME"
fi

install -d -- "$ENV_DIR"
if [[ ! -e $ENV_FILE ]]; then
  [[ -r $ENV_EXAMPLE ]] || die "runtime environment example is missing: $ENV_EXAMPLE"
  install -m 600 -- "$ENV_EXAMPLE" "$ENV_FILE"
fi

json_string() {
  local value=$1
  value=${value//\\/\\\\}
  value=${value//\"/\\\"}
  printf '"%s"' "$value"
}

project="$REMIXER_ROOT/remix-orchestrator"
log "initializing orchestrator path settings"
"$UV_BIN" run --quiet --project "$project" remix-orchestrator --json config set scripts.dir "$(json_string "$REMIXER_ROOT")"
"$UV_BIN" run --quiet --project "$project" remix-orchestrator --json config set scripts.uv "$(json_string "$UV_BIN")"
