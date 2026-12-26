#!/usr/bin/env bash
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"

required=(
  "README.md"
  "docs/installation.md"
  "docs/operations.md"
  "docs/troubleshooting.md"
  "config/orchestrator.env.example"
)

for file in "${required[@]}"; do
  if [[ ! -s "$file" ]]; then
    echo "FAIL: missing or empty public file: $file" >&2
    exit 1
  fi
done

grep -q 'Remixer' README.md || { echo "FAIL: README does not describe Remixer" >&2; exit 1; }
grep -q 'install.sh' README.md || { echo "FAIL: README does not mention install.sh" >&2; exit 1; }
grep -q 'youtube-login' docs/operations.md || { echo "FAIL: operations doc does not mention youtube-login" >&2; exit 1; }
grep -q 'REMIXER_HOME' config/orchestrator.env.example || { echo "FAIL: env example does not mention REMIXER_HOME" >&2; exit 1; }

if grep -vE '^[[:space:]]*(#|$)' config/orchestrator.env.example >/dev/null; then
  echo "FAIL: env example must contain comments/placeholders only" >&2
  exit 1
fi

if grep -RniE '(^|[^[:alnum:]_])(plan/|AGENTS\.md|mission/|missions/|shared-contract|new-plan\.md)' \
  README.md docs/installation.md docs/operations.md docs/troubleshooting.md >/dev/null; then
  echo "FAIL: public docs reference internal planning/agent material" >&2
  exit 1
fi

if grep -RniE '(BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY|ya29\.|GOCSPX-|ghp_[A-Za-z0-9]{20,})' \
  README.md docs/installation.md docs/operations.md docs/troubleshooting.md config/orchestrator.env.example >/dev/null; then
  echo "FAIL: public docs/example contain secret-like material" >&2
  exit 1
fi

echo "ok: public docs"
