#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
grep -Fq "DEFAULT_REPO_URL='https://github.com/akalmannakarmi/project-remix.git'" "$ROOT/install.sh"
SEED="$TMP/seed"
BARE="$TMP/public.git"
INSTALL_ROOT="$TMP/installed"
LOG="$TMP/setup.log"
mkdir -p "$SEED/scripts"
cat > "$SEED/scripts/setup.sh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
printf 'call' >> "$INVOCATION_LOG"
printf ' <%s>' "$@" >> "$INVOCATION_LOG"
if read -r _; then
  printf ' <stdin-data>' >> "$INVOCATION_LOG"
fi
printf '\n' >> "$INVOCATION_LOG"
SH
printf 'initial\n' > "$SEED/revision.txt"
git -C "$SEED" init -b main >/dev/null
git -C "$SEED" config user.name Test
git -C "$SEED" config user.email test@example.invalid
git -C "$SEED" add .
git -C "$SEED" commit -m initial >/dev/null
git clone --bare "$SEED" "$BARE" >/dev/null 2>&1
git --git-dir="$BARE" symbolic-ref HEAD refs/heads/main

run_piped() {
  env REMIXER_ROOT="$INSTALL_ROOT" REMIXER_REPO_URL="file://$BARE" \
    INVOCATION_LOG="$LOG" bash -s -- --sample-flag < "$ROOT/install.sh"
}

run_piped
[[ -f "$INSTALL_ROOT/revision.txt" ]]
[[ $(cat "$LOG") == 'call <--sample-flag>' ]]

printf 'updated\n' > "$SEED/revision.txt"
git -C "$SEED" add revision.txt
git -C "$SEED" commit -m update >/dev/null
git -C "$SEED" push "file://$BARE" main >/dev/null 2>&1
: > "$LOG"
run_piped
grep -qx updated "$INSTALL_ROOT/revision.txt"
[[ $(cat "$LOG") == 'call <--sample-flag>' ]]

printf 'local dirty\n' >> "$INSTALL_ROOT/revision.txt"
printf 'new upstream\n' > "$SEED/upstream.txt"
git -C "$SEED" add upstream.txt
git -C "$SEED" commit -m upstream >/dev/null
git -C "$SEED" push "file://$BARE" main >/dev/null 2>&1
: > "$LOG"
env REMIXER_ROOT="$INSTALL_ROOT" REMIXER_REPO_URL="file://$BARE" \
  INVOCATION_LOG="$LOG" bash -s < "$ROOT/install.sh" >"$TMP/out" 2>&1
grep -q 'dirty' "$TMP/out"
[[ ! -e "$INSTALL_ROOT/upstream.txt" ]]
grep -q 'local dirty' "$INSTALL_ROOT/revision.txt"
[[ $(cat "$LOG") == 'call <>' ]]

LOCAL="$TMP/local-checkout"
mkdir -p "$LOCAL/scripts"
cp "$ROOT/install.sh" "$LOCAL/install.sh"
cat > "$LOCAL/scripts/setup.sh" <<'SH'
#!/usr/bin/env bash
printf 'local <%s>\n' "$*" >> "$INVOCATION_LOG"
SH
: > "$LOG"
env REMIXER_ROOT="$TMP/should-not-clone" INVOCATION_LOG="$LOG" \
  bash "$LOCAL/install.sh" --local-arg
[[ $(cat "$LOG") == 'local <--local-arg>' ]]
[[ ! -e "$TMP/should-not-clone" ]]

echo "ok: install entrypoint"
