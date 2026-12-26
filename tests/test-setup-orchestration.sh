#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fail() { printf 'not ok: %s\n' "$*" >&2; exit 1; }
assert() { "$@" || fail "assertion failed: $*"; }

mkdir -p "$TMP/stubs"
export SETUP_CALL_LOG="$TMP/calls"
export FAKE_UV_BIN="$TMP/uv"
cat > "$FAKE_UV_BIN" <<'SH'
#!/usr/bin/env bash
if [[ ${1:-} == python && ${2:-} == install && ${3:-} == 3.12 ]]; then
  printf 'python-install\n' >> "$SETUP_CALL_LOG"
fi
exit 0
SH
chmod +x "$FAKE_UV_BIN"
export REMIXER_SCRIPT_DIR="$TMP/stubs"
for script in system-deps.sh workspace.sh sync-deps.sh runtime-config.sh; do
  stage=${script%.sh}
  cat > "$TMP/stubs/$script" <<SH
#!/usr/bin/env bash
printf '%s\\n' '$stage' >> "\$SETUP_CALL_LOG"
[[ \${FAIL_STAGE:-} != '$stage' ]]
SH
  chmod +x "$TMP/stubs/$script"
done
cat > "$TMP/stubs/uv-bootstrap.sh" <<'SH'
ensure_uv() {
  UV_BIN=$FAKE_UV_BIN
}
SH
cat > "$TMP/stubs/jev.sh" <<'SH'
ensure_jev() {
  printf 'jev\n' >> "$SETUP_CALL_LOG"
  [[ ${REMIXER_PREFETCH_MODELS:-0} != 1 ]] || printf 'prefetch\n' >> "$SETUP_CALL_LOG"
}
SH
cat > "$TMP/stubs/systemd.sh" <<'SH'
#!/usr/bin/env bash
printf 'systemd' >> "$SETUP_CALL_LOG"
printf ':%s' "$@" >> "$SETUP_CALL_LOG"
printf '\n' >> "$SETUP_CALL_LOG"
SH
chmod +x "$TMP/stubs/systemd.sh"

bash "$ROOT/scripts/setup.sh"
expected=$'system-deps\npython-install\nworkspace\nsync-deps\nruntime-config\njev\nsystemd:install'
assert test "$(cat "$SETUP_CALL_LOG")" = "$expected"

: > "$SETUP_CALL_LOG"
bash "$ROOT/scripts/setup.sh" --no-system-deps --no-systemd --no-timer --no-jev --prefetch --skip-sync
expected=$'python-install\nworkspace\nruntime-config'
assert test "$(cat "$SETUP_CALL_LOG")" = "$expected"

: > "$SETUP_CALL_LOG"
bash "$ROOT/scripts/setup.sh" --no-systemd --prefetch
expected=$'system-deps\npython-install\nworkspace\nsync-deps\nruntime-config\njev\nprefetch'
assert test "$(cat "$SETUP_CALL_LOG")" = "$expected"

: > "$SETUP_CALL_LOG"
bash "$ROOT/scripts/setup.sh" --no-timer
assert grep -Fxq 'systemd:install:--no-timer' "$SETUP_CALL_LOG"

: > "$SETUP_CALL_LOG"
if FAIL_STAGE=workspace bash "$ROOT/scripts/setup.sh" >"$TMP/fail.out" 2>"$TMP/fail.err"; then
  fail 'setup succeeded after a required stage failed'
fi
expected=$'system-deps\npython-install\nworkspace'
assert test "$(cat "$SETUP_CALL_LOG")" = "$expected"

printf 'ok: setup orchestration\n'
