#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
MANIFEST="$ROOT/config/repos.txt"
EXPECTED=$'remix-orchestrator\nremix-video-picker\nremix-video-parser\nremix-video-generator\nremix-video-renderer\nremix-upload'

[[ -f "$MANIFEST" ]] || { echo "missing config/repos.txt" >&2; exit 1; }

actual=$(grep -v '^[[:space:]]*$' "$MANIFEST")
[[ "$actual" == "$EXPECTED" ]] || {
  echo "repo manifest must contain the six service repos exactly once and in canonical order" >&2
  exit 1
}
[[ $(printf '%s\n' "$actual" | sort -u | wc -l) -eq 6 ]] || {
  echo "repo manifest contains duplicate names" >&2
  exit 1
}
if grep -Eq '(^/|(^|/)(plan|mission|missions|docs|tests)(/|$)|AGENTS\.md)' "$MANIFEST"; then
  echo "repo manifest contains an internal path" >&2
  exit 1
fi

echo "ok: repo manifest"
