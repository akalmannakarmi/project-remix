#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'not ok: %s\n' "$*" >&2; exit 1; }
assert() { "$@" || fail "assertion failed: $*"; }

repos=(remix-orchestrator remix-video-picker remix-video-parser remix-video-generator remix-video-renderer remix-upload)
mkdir -p "$TMP/remotes" "$TMP/seed"
for repo in "${repos[@]}"; do
  git init -q --bare "$TMP/remotes/$repo.git"
  git init -q -b main "$TMP/seed/$repo"
  git -C "$TMP/seed/$repo" config user.name Test
  git -C "$TMP/seed/$repo" config user.email test@example.invalid
  printf '%s\n' initial > "$TMP/seed/$repo/state.txt"
  git -C "$TMP/seed/$repo" add state.txt
  git -C "$TMP/seed/$repo" commit -qm initial
  git -C "$TMP/seed/$repo" remote add origin "$TMP/remotes/$repo.git"
  git -C "$TMP/seed/$repo" push -q -u origin main
  git --git-dir="$TMP/remotes/$repo.git" symbolic-ref HEAD refs/heads/main
done

export REMIXER_ROOT="$TMP/install"
export REMIXER_GIT_BASE="file://$TMP/remotes"
export REMIXER_REPO_MANIFEST="$ROOT/config/repos.txt"
export GIT_TERMINAL_PROMPT=0
bash "$ROOT/scripts/workspace.sh"
for repo in "${repos[@]}"; do
  assert test -d "$REMIXER_ROOT/$repo/.git"
  assert grep -qx initial "$REMIXER_ROOT/$repo/state.txt"
done

# Clean checkout advances only by fast-forward.
printf '%s\n' upstream > "$TMP/seed/remix-orchestrator/state.txt"
git -C "$TMP/seed/remix-orchestrator" commit -qam upstream
git -C "$TMP/seed/remix-orchestrator" push -q
# A dirty checkout is preserved while all other clean repos are updated.
printf '%s\n' local > "$REMIXER_ROOT/remix-video-picker/local.txt"
bash "$ROOT/scripts/workspace.sh" >"$TMP/out" 2>"$TMP/err"
assert grep -qx upstream "$REMIXER_ROOT/remix-orchestrator/state.txt"
assert test -f "$REMIXER_ROOT/remix-video-picker/local.txt"
assert grep -q 'remix-video-picker.*dirty' "$TMP/err"

# Missing upstream is actionable and must not hang for credentials.
export REMIXER_GIT_BASE="file://$TMP/does-not-exist"
export REMIXER_ROOT="$TMP/missing-install"
if bash "$ROOT/scripts/workspace.sh" >"$TMP/missing.out" 2>"$TMP/missing.err"; then
  fail 'missing repository unexpectedly succeeded'
fi
assert grep -q 'remix-orchestrator' "$TMP/missing.err"
assert grep -qi 'auth\|repository\|access' "$TMP/missing.err"

# A public root remote identifies the owner; service repos are sibling repos.
mkdir -p "$TMP/fake-bin"
cat > "$TMP/fake-bin/git" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$GIT_CALL_LOG"
exit 1
SH
chmod +x "$TMP/fake-bin/git"
export PATH="$TMP/fake-bin:$PATH"
export GIT_CALL_LOG="$TMP/git-calls"
unset REMIXER_GIT_BASE
export REMIXER_ROOT="$TMP/github-install"
export REMIXER_ROOT_GIT_ORIGIN="https://github.com/example/project-remix.git"
if bash "$ROOT/scripts/workspace.sh" >"$TMP/github.out" 2>"$TMP/github.err"; then
  fail 'unavailable GitHub fixture unexpectedly succeeded'
fi
assert grep -Fq 'git@github.com:example/remix-orchestrator.git' "$GIT_CALL_LOG"
assert grep -Fq 'https://github.com/example/remix-orchestrator.git' "$GIT_CALL_LOG"
printf 'ok: workspace checkout\n'
