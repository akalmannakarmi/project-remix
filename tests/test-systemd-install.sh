#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
fail() { printf 'not ok: %s\n' "$*" >&2; exit 1; }
assert() { "$@" || fail "assertion failed: $*"; }

mkdir -p "$TMP/bin" "$TMP/home" "$TMP/root/remix-orchestrator" "$TMP/tools/jev style"
cat > "$TMP/bin/systemctl" <<'SH'
#!/usr/bin/env bash
printf '<%s>\n' "$@" >> "$SYSTEMCTL_CALL_LOG"
[[ ${SYSTEMCTL_FAIL:-0} != 1 ]]
SH
cat > "$TMP/bin/systemd-analyze" <<'SH'
#!/usr/bin/env bash
printf '<%s>\n' "$@" >> "$ANALYZE_CALL_LOG"
SH
cat > "$TMP/bin/uv" <<'SH'
#!/usr/bin/env bash
printf '<%s>\n' "$@" >> "$UV_CALL_LOG"
case "$*" in
  'tool dir --bin') printf '%s\n' "$UV_TOOL_BIN" ;;
esac
SH
cat > "$TMP/tools/jev style/jev-style" <<'SH'
#!/usr/bin/env bash
printf '<%s>\n' "$@" >> "$JEV_CALL_LOG"
exit 0
SH
chmod +x "$TMP/bin/systemctl" "$TMP/bin/systemd-analyze" "$TMP/bin/uv" "$TMP/tools/jev style/jev-style"

export PATH="$TMP/bin:/usr/bin:/bin"
export HOME="$TMP/home"
export REMIXER_ROOT="$TMP/root with %percent 'and\\slash"
mkdir -p "$REMIXER_ROOT/remix-orchestrator"
export UV_BIN="$TMP/tools/uv fake"
cp "$TMP/bin/uv" "$UV_BIN"
chmod +x "$UV_BIN"
export UV_TOOL_BIN="$TMP/tools/jev style"
export JEV_BIN="$TMP/tools/jev style/jev-style"
export SYSTEMCTL_CALL_LOG="$TMP/systemctl-calls"
export ANALYZE_CALL_LOG="$TMP/analyze-calls"
export UV_CALL_LOG="$TMP/uv-calls"
export JEV_CALL_LOG="$TMP/jev-calls"

source "$ROOT/scripts/jev.sh"
unset JEV_BIN
ensure_jev
assert test "$JEV_BIN" = "$TMP/tools/jev style/jev-style"
assert grep -Fxq '<jev-style[torch]>' "$UV_CALL_LOG"
export REMIXER_PREFETCH_MODELS=1
ensure_jev
assert grep -Fxq '<download>' "$JEV_CALL_LOG"
assert grep -Fxq '<--release>' "$JEV_CALL_LOG"
assert test "$(grep -Fc '<install>' "$UV_CALL_LOG")" -eq 1
unset REMIXER_PREFETCH_MODELS

bash "$ROOT/scripts/systemd.sh" install
unit_dir="$HOME/.config/systemd/user"
assert test -s "$unit_dir/jev-style.service"
assert test -s "$unit_dir/remix-orchestrator-tick.service"
assert test -s "$unit_dir/remix-orchestrator-tick.timer"
if grep -R -q '@[A-Z_][A-Z_]*@' "$unit_dir"; then fail 'rendered units contain placeholders'; fi
systemd_root=${REMIXER_ROOT//%/%%}
systemd_project=${REMIXER_ROOT//\\/\\\\}/remix-orchestrator
systemd_project=${systemd_project//%/%%}
assert grep -Fxq "WorkingDirectory=$systemd_root/remix-orchestrator" "$unit_dir/remix-orchestrator-tick.service"
assert grep -Fxq "ExecStart=:\"$UV_BIN\" run --quiet --project \"$systemd_project\" remix-orchestrator tick" "$unit_dir/remix-orchestrator-tick.service"
assert grep -Fxq "ExecStart=:\"$JEV_BIN\" serve --release 0.8b-v3 --backend torch --device cpu --host 127.0.0.1 --port 8765" "$unit_dir/jev-style.service"
assert grep -Fxq '<--now>' "$SYSTEMCTL_CALL_LOG"
assert grep -Fxq '<remix-orchestrator-tick.timer>' "$SYSTEMCTL_CALL_LOG"

: > "$SYSTEMCTL_CALL_LOG"
bash "$ROOT/scripts/systemd.sh" install --no-timer
if grep -Fxq '<remix-orchestrator-tick.timer>' "$SYSTEMCTL_CALL_LOG"; then fail 'timer was enabled despite --no-timer'; fi

: > "$SYSTEMCTL_CALL_LOG"
bash "$ROOT/scripts/systemd.sh" install --no-systemd
assert test ! -s "$SYSTEMCTL_CALL_LOG"

: > "$SYSTEMCTL_CALL_LOG"
if SYSTEMCTL_FAIL=1 bash "$ROOT/scripts/systemd.sh" install >"$TMP/unavailable.out" 2>"$TMP/unavailable.err"; then
  fail 'install succeeded without a user systemd session'
fi
assert grep -Fq 'systemd user session is unavailable' "$TMP/unavailable.err"

printf 'preserve-me\n' > "$unit_dir/unrelated.service"
bash "$ROOT/scripts/systemd.sh" uninstall
assert test ! -e "$unit_dir/jev-style.service"
assert test ! -e "$unit_dir/remix-orchestrator-tick.service"
assert test ! -e "$unit_dir/remix-orchestrator-tick.timer"
assert test -s "$unit_dir/unrelated.service"

bash "$ROOT/scripts/systemd.sh" disable
assert grep -Fxq '<disable>' "$SYSTEMCTL_CALL_LOG"
bash "$ROOT/scripts/systemd.sh" status
assert grep -Fxq '<status>' "$SYSTEMCTL_CALL_LOG"

printf 'ok: systemd install\n'
