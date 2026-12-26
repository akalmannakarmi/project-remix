#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

while IFS= read -r -d '' script; do
  bash -n "$script"
done < <(find install.sh scripts tests -type f -name '*.sh' -print0)
printf 'ok: shell syntax\n'

for test_script in "$ROOT"/tests/test-*.sh; do
  [[ -f $test_script ]] || continue
  if [[ $(basename -- "$test_script") == test-repo-hygiene.sh ]]; then
    continue
  fi
  bash "$test_script"
done

bash tests/test-repo-hygiene.sh
printf 'ok: all offline checks\n'
