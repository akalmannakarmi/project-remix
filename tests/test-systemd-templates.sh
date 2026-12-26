#!/usr/bin/env bash
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"

service_template="systemd/remix-orchestrator-tick.service.in"
timer_template="systemd/remix-orchestrator-tick.timer"
jev_template="systemd/jev-style.service.in"

for file in "$service_template" "$timer_template" "$jev_template"; do
  if [[ ! -s "$file" ]]; then
    echo "FAIL: missing systemd template: $file" >&2
    exit 1
  fi
done

grep -q '@REMIXER_ROOT@' "$service_template" || { echo "FAIL: tick service missing @REMIXER_ROOT@" >&2; exit 1; }
grep -q '@UV_BIN@' "$service_template" || { echo "FAIL: tick service missing @UV_BIN@" >&2; exit 1; }
grep -q '@JEV_BIN@' "$jev_template" || { echo "FAIL: jev service missing @JEV_BIN@" >&2; exit 1; }

if grep -Rq 'Code/project-remix' systemd/; then
  echo "FAIL: systemd templates must not hardcode the project root" >&2
  exit 1
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fixture_root="/opt/remixer test%root"
uv_bin="/home/example/.local/bin/uv"
jev_bin="/home/example/.local/bin/jev-style"

sed -e "s|@REMIXER_ROOT@|$fixture_root|g" -e "s|@REMIXER_ROOT_EXEC@|$fixture_root/remix-orchestrator|g" -e "s|@UV_BIN@|$uv_bin|g" "$service_template" > "$tmp/remix-orchestrator-tick.service"
sed -e "s|@JEV_BIN@|$jev_bin|g" "$jev_template" > "$tmp/jev-style.service"
cp "$timer_template" "$tmp/remix-orchestrator-tick.timer"

if grep -Rq '@[A-Z_][A-Z_]*@' "$tmp"; then
  echo "FAIL: rendered systemd units still contain placeholders" >&2
  grep -Rn '@[A-Z_][A-Z_]*@' "$tmp" >&2
  exit 1
fi

grep -qx 'WorkingDirectory=/opt/remixer test%root/remix-orchestrator' "$tmp/remix-orchestrator-tick.service" || { echo "FAIL: tick service working directory not rendered" >&2; exit 1; }
grep -qx 'ExecStart=:"/home/example/.local/bin/uv" run --quiet --project "/opt/remixer test%root/remix-orchestrator" remix-orchestrator tick' "$tmp/remix-orchestrator-tick.service" || { echo "FAIL: tick service ExecStart not rendered" >&2; exit 1; }
grep -qx 'ExecStart=:"/home/example/.local/bin/jev-style" serve --release 0.8b-v3 --backend torch --device cpu --host 127.0.0.1 --port 8765' "$tmp/jev-style.service" || { echo "FAIL: jev service ExecStart not rendered" >&2; exit 1; }

for expected in \
  'OnCalendar=hourly' \
  'Persistent=true' \
  'Unit=remix-orchestrator-tick.service' \
  'WantedBy=timers.target'; do
  grep -qx "$expected" "$tmp/remix-orchestrator-tick.timer" || { echo "FAIL: timer missing: $expected" >&2; exit 1; }
done

echo "ok: systemd templates"
