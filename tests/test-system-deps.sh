#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
BIN="$TMP/bin"
mkdir -p "$BIN"
export LOG="$TMP/commands.log"
: > "$LOG"

cat > "$BIN/runner" <<'SH'
#!/usr/bin/env bash
printf 'runner' >> "$LOG"
printf ' <%s>' "$@" >> "$LOG"
printf '\n' >> "$LOG"
"$@"
SH
cat > "$BIN/apt-get" <<'SH'
#!/usr/bin/env bash
printf 'apt-get' >> "$LOG"
printf ' <%s>' "$@" >> "$LOG"
printf '\n' >> "$LOG"
SH
cat > "$BIN/pacman" <<'SH'
#!/usr/bin/env bash
printf 'pacman' >> "$LOG"
printf ' <%s>' "$@" >> "$LOG"
printf '\n' >> "$LOG"
SH
cat > "$BIN/dpkg-query" <<'SH'
#!/usr/bin/env bash
[[ "$*" == *"ffmpeg"* ]] && exit 1
printf 'installed\n'
SH
chmod +x "$BIN"/*
export PATH="$BIN:/usr/bin:/bin"
export REMIXER_SUDO="$BIN/runner"

cat > "$TMP/ubuntu-release" <<'EOF'
ID=ubuntu
ID_LIKE=debian
EOF
OS_RELEASE_FILE="$TMP/ubuntu-release" bash "$ROOT/tests/../scripts/system-deps.sh" || {
  echo "Ubuntu dependency installation failed" >&2
  exit 1
}
grep -Fq 'apt-get <update>' "$LOG"
grep -Fq 'apt-get <install> <-y> <--no-install-recommends> <ffmpeg>' "$LOG"
if grep -Fq 'ca-certificates' "$LOG"; then
  echo "already installed packages should be skipped" >&2
  exit 1
fi

: > "$LOG"
cat > "$TMP/arch-release" <<'EOF'
ID=arch
EOF
OS_RELEASE_FILE="$TMP/arch-release" bash "$ROOT/scripts/system-deps.sh"
grep -Fq 'pacman <-S> <--needed> <--noconfirm> <git> <curl> <ca-certificates> <ffmpeg> <tzdata>' "$LOG"

cat > "$TMP/fedora-release" <<'EOF'
ID=fedora
EOF
if OS_RELEASE_FILE="$TMP/fedora-release" bash "$ROOT/scripts/system-deps.sh" >"$TMP/out" 2>&1; then
  echo "unsupported distro unexpectedly succeeded" >&2
  exit 1
fi
grep -Eqi 'Debian|Ubuntu|Arch' "$TMP/out"

echo "ok: system deps"
