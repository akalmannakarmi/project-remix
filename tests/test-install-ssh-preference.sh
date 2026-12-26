#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

SEED="$TMP/seed"
BARE="$TMP/public.git"
BIN="$TMP/bin"
mkdir -p "$SEED/scripts" "$BIN"
cat > "$SEED/scripts/setup.sh" <<'SH'
#!/usr/bin/env bash
touch "$SETUP_MARKER"
SH
git -C "$SEED" init -b main >/dev/null
git -C "$SEED" config user.name Test
git -C "$SEED" config user.email test@example.invalid
git -C "$SEED" add .
git -C "$SEED" commit -m initial >/dev/null
git clone --bare "$SEED" "$BARE" >/dev/null 2>&1
git --git-dir="$BARE" symbolic-ref HEAD refs/heads/main

REAL_GIT=$(command -v git)
export REAL_GIT BARE GIT_CALL_LOG="$TMP/git.log"
cat > "$BIN/git" <<'SH'
#!/usr/bin/env bash
args=("$@")
if [[ ${args[0]:-} == clone ]]; then
  for i in "${!args[@]}"; do
    case "${args[$i]}" in
      git@github.com:akalmannakarmi/project-remix.git)
        printf 'ssh\n' >> "$GIT_CALL_LOG"
        exit 1
        ;;
      https://github.com/akalmannakarmi/project-remix.git)
        printf 'https\n' >> "$GIT_CALL_LOG"
        args[$i]="file://$BARE"
        ;;
    esac
  done
fi
exec "$REAL_GIT" "${args[@]}"
SH
chmod +x "$BIN/git"

env PATH="$BIN:$PATH" REMIXER_ROOT="$TMP/install" \
  SETUP_MARKER="$TMP/setup-ran" bash -s -- --no-system-deps < "$ROOT/install.sh"
[[ -f "$TMP/setup-ran" ]]
[[ $(cat "$GIT_CALL_LOG") == $'ssh\nhttps' ]]

echo "ok: installer prefers SSH and falls back to HTTPS"
