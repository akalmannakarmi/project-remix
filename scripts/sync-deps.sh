#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

REMIXER_ROOT=${REMIXER_ROOT:-$HOME/Code/project-remix}
REPO_MANIFEST=${REMIXER_REPO_MANIFEST:-$ROOT_DIR/config/repos.txt}
UV_BIN=${UV_BIN:-$(type -P uv || true)}
[[ -n $UV_BIN ]] || die 'uv was not found; run scripts/uv-bootstrap.sh first'
[[ -x $UV_BIN ]] || die "uv is not executable: $UV_BIN"
[[ -r $REPO_MANIFEST ]] || die "repository manifest not found: $REPO_MANIFEST"

while IFS= read -r repo || [[ -n $repo ]]; do
  [[ -z $repo || $repo == \#* ]] && continue
  [[ $repo =~ ^remix-[a-z0-9-]+$ ]] || die "invalid repository name in manifest: $repo"
  project="$REMIXER_ROOT/$repo"
  [[ -d $project ]] || die "$repo checkout is missing at $project; run scripts/workspace.sh first"

  args=(sync --frozen)
  case "$repo" in
    remix-video-parser) args+=(--extra extras) ;;
    remix-video-generator) args+=(--extra embed) ;;
  esac
  if [[ ${REMIXER_INSTALL_DEV:-1} == 0 ]]; then
    args+=(--no-dev)
  fi
  log "syncing dependencies for $repo"
  (cd -- "$project" && "$UV_BIN" "${args[@]}")
done < "$REPO_MANIFEST"
