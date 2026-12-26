#!/usr/bin/env bash
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"

ignored=(
  "plan/plan.md"
  "mission/session.md"
  "missions/README.md"
  "AGENTS.md"
  "new-plan.md"
  "docs/README.md"
  "docs/architecture.md"
  "docs/contracts/remixer-contract.md"
  "remix-orchestrator/pyproject.toml"
  "remix-upload/README.md"
  "remix-video-picker/pyproject.toml"
  "remix-video-parser/pyproject.toml"
  "remix-video-generator/pyproject.toml"
  "remix-video-renderer/pyproject.toml"
  ".superpowers/x"
  ".venv/x"
  "__pycache__/x.pyc"
  "state.db"
  ".env"
)

for path in "${ignored[@]}"; do
  if ! git check-ignore -q --no-index -- "$path"; then
    echo "FAIL: expected ignored: $path" >&2
    exit 1
  fi
done

forbidden='^(plan|mission|missions|remix-[^/]+|\.superpowers|\.venv)(/|$)|^(AGENTS\.md|new-plan\.md)$|^docs/(README\.md|architecture\.md|contracts/)'
if git ls-files | grep -Eq "$forbidden"; then
  echo "FAIL: forbidden internal path tracked in public repo:" >&2
  git ls-files | grep -E "$forbidden" >&2
  exit 1
fi

echo "ok: repository hygiene"
