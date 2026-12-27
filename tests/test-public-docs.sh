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
  "tests/run-all.sh"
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
if [[ ! -r scripts/remixer_status.py ]]; then
  echo "FAIL: operator status script is missing or unreadable" >&2
  exit 1
fi
grep -q 'Operator status snapshot' docs/operations.md || {
  echo "FAIL: operations docs do not describe the operator status snapshot" >&2
  exit 1
}
grep -q 'remixer_status.py' docs/operations.md || {
  echo "FAIL: operations docs do not show remixer_status.py" >&2
  exit 1
}
grep -q 'REMIXER_HOME' config/orchestrator.env.example || { echo "FAIL: env example does not mention REMIXER_HOME" >&2; exit 1; }
grep -q 'curl -fsSL https://raw.githubusercontent.com/akalmannakarmi/project-remix/main/install.sh | bash' README.md || {
  echo "FAIL: README does not contain the public install command" >&2
  exit 1
}
for flag in --no-system-deps --no-systemd --no-timer --no-jev --prefetch --skip-sync; do
  grep -q -- "$flag" docs/installation.md || {
    echo "FAIL: installation docs do not describe $flag" >&2
    exit 1
  }
done
grep -q 'SSH.*first' docs/installation.md || {
  echo "FAIL: installation docs do not describe SSH-first repository access" >&2
  exit 1
}
grep -q 'recipe add' docs/operations.md || {
  echo "FAIL: operations docs do not show a recipe example" >&2
  exit 1
}
grep -q 'uninstall' docs/installation.md || {
  echo "FAIL: installation docs do not explain uninstall" >&2
  exit 1
}
grep -q 'Manual smoke checklist' docs/operations.md || {
  echo "FAIL: operations docs do not include the manual smoke checklist" >&2
  exit 1
}
grep -q 'Logs and tracing' docs/operations.md || {
  echo "FAIL: operations docs do not describe logs and tracing" >&2
  exit 1
}
grep -q 'logs --job' docs/operations.md || {
  echo "FAIL: operations docs do not show job log inspection" >&2
  exit 1
}
grep -q 'logging.level' docs/operations.md || {
  echo "FAIL: operations docs do not describe logging settings" >&2
  exit 1
}
grep -q 'REMIXER_LOG_LEVEL' config/orchestrator.env.example || {
  echo "FAIL: environment example does not mention log level override" >&2
  exit 1
}
grep -q 'worker stderr' docs/troubleshooting.md || {
  echo "FAIL: troubleshooting does not mention captured worker stderr" >&2
  exit 1
}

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
