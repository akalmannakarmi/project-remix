#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fail() { printf 'not ok: %s\n' "$*" >&2; exit 1; }
assert() { "$@" || fail "assertion failed: $*"; }

mkdir -p "$TMP/home" "$TMP/root/remix-orchestrator" "$TMP/bin"
cat > "$TMP/bin/uv" <<'SH'
#!/usr/bin/env bash
printf '<%s>\n' "$@" >> "$UV_CALL_LOG"
SH
chmod +x "$TMP/bin/uv"

export HOME="$TMP/home"
export REMIXER_ROOT="$TMP/root"
export UV_BIN="$TMP/bin/uv"
export UV_CALL_LOG="$TMP/uv-calls"
bash "$ROOT/scripts/runtime-config.sh"

assert test -d "$HOME/.remixer"
assert test "$(stat -c '%a' "$HOME/.remixer")" = 700
assert cmp -s "$ROOT/config/orchestrator.env.example" "$HOME/.config/remixer/orchestrator.env"
assert grep -Fxq '<run>' "$UV_CALL_LOG"
assert grep -Fxq "<\"$TMP/root\">" "$UV_CALL_LOG"
assert grep -Fxq "<\"$TMP/bin/uv\">" "$UV_CALL_LOG"

printf 'keep-this-value\n' > "$HOME/.config/remixer/orchestrator.env"
: > "$UV_CALL_LOG"
bash "$ROOT/scripts/runtime-config.sh"
assert grep -Fxq 'keep-this-value' "$HOME/.config/remixer/orchestrator.env"
assert test "$(grep -c '^<run>$' "$UV_CALL_LOG")" -eq 2

printf 'ok: runtime config\n'
