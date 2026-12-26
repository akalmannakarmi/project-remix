#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
BIN="$TMP/bin"
mkdir -p "$BIN"
export UV_LOG="$TMP/uv.log"
export CURL_LOG="$TMP/curl.log"
export SH_LOG="$TMP/sh.log"
: > "$UV_LOG"
: > "$CURL_LOG"
: > "$SH_LOG"

cat > "$BIN/curl" <<'SH'
#!/usr/bin/env bash
printf 'curl' >> "$CURL_LOG"
printf ' <%s>' "$@" >> "$CURL_LOG"
printf '\n' >> "$CURL_LOG"
cat <<'INSTALLER'
#!/bin/sh
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/uv" <<'UV'
#!/bin/sh
printf 'uv' >> "$UV_LOG"
printf ' <%s>' "$@" >> "$UV_LOG"
printf '\n' >> "$UV_LOG"
UV
chmod +x "$HOME/.local/bin/uv"
INSTALLER
SH
cat > "$BIN/sh" <<'SH'
#!/usr/bin/env bash
printf 'sh' >> "$SH_LOG"
printf ' <%s>' "$@" >> "$SH_LOG"
printf '\n' >> "$SH_LOG"
/bin/sh "$@"
SH
chmod +x "$BIN/curl" "$BIN/sh"

export PATH="$BIN:/usr/bin:/bin"
export HOME="$TMP/new-home"
mkdir -p "$HOME"
source "$ROOT/scripts/uv-bootstrap.sh"
ensure_python > "$TMP/new-uv-path"
[[ "$UV_BIN" == "$HOME/.local/bin/uv" ]]
grep -Fxq "$HOME/.local/bin/uv" "$TMP/new-uv-path"
[[ ":$PATH:" == *":$HOME/.local/bin:"* ]]
grep -q 'astral.sh/uv/install.sh' "$CURL_LOG"
grep -q '^sh <>' "$SH_LOG"
[[ $(grep -c '^uv <python> <install> <3.12>$' "$UV_LOG") -eq 1 ]]

: > "$UV_LOG"
: > "$CURL_LOG"
mkdir -p "$TMP/existing-home" "$TMP/existing-bin"
cat > "$TMP/existing-bin/uv" <<'SH'
#!/usr/bin/env bash
printf 'uv' >> "$UV_LOG"
printf ' <%s>' "$@" >> "$UV_LOG"
printf '\n' >> "$UV_LOG"
SH
chmod +x "$TMP/existing-bin/uv"
export HOME="$TMP/existing-home"
export PATH="$TMP/existing-bin:$BIN:/usr/bin:/bin"
ensure_python > "$TMP/existing-uv-path"
[[ "$UV_BIN" == "$TMP/existing-bin/uv" ]]
grep -Fxq "$TMP/existing-bin/uv" "$TMP/existing-uv-path"
[[ ! -s "$CURL_LOG" ]]
[[ $(grep -c '^uv <python> <install> <3.12>$' "$UV_LOG") -eq 1 ]]

echo "ok: uv bootstrap"
