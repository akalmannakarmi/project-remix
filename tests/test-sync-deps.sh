#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fail() { printf 'not ok: %s\n' "$*" >&2; exit 1; }
assert() { "$@" || fail "assertion failed: $*"; }

mkdir -p "$TMP/bin" "$TMP/root"
for repo in remix-orchestrator remix-video-picker remix-video-parser remix-video-generator remix-video-renderer remix-upload; do
  mkdir -p "$TMP/root/$repo"
done
cat > "$TMP/bin/uv" <<'SH'
#!/usr/bin/env bash
printf '%s|%s\n' "$PWD" "$*" >> "$UV_CALL_LOG"
SH
chmod +x "$TMP/bin/uv"
export REMIXER_ROOT="$TMP/root" UV_BIN="$TMP/bin/uv" UV_CALL_LOG="$TMP/calls"
export REMIXER_REPO_MANIFEST="$ROOT/config/repos.txt"
bash "$ROOT/scripts/sync-deps.sh"
assert test "$(wc -l < "$UV_CALL_LOG")" -eq 6
for repo in remix-orchestrator remix-video-picker remix-video-parser remix-video-generator remix-video-renderer remix-upload; do
  case "$repo" in
    remix-video-parser|remix-video-generator) ;;
    *) assert grep -Fx "$TMP/root/$repo|sync --frozen" "$UV_CALL_LOG" ;;
  esac
done
assert grep -Fx "$TMP/root/remix-video-parser|sync --frozen --extra extras" "$UV_CALL_LOG"
assert grep -Fx "$TMP/root/remix-video-generator|sync --frozen --extra embed" "$UV_CALL_LOG"

: > "$UV_CALL_LOG"
export REMIXER_INSTALL_DEV=0
bash "$ROOT/scripts/sync-deps.sh"
assert test "$(wc -l < "$UV_CALL_LOG")" -eq 6
assert grep -Fx "$TMP/root/remix-orchestrator|sync --frozen --no-dev" "$UV_CALL_LOG"
assert grep -Fx "$TMP/root/remix-video-parser|sync --frozen --extra extras --no-dev" "$UV_CALL_LOG"
printf 'ok: dependency sync\n'
