#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

REMIXER_ROOT=${REMIXER_ROOT:-$HOME/Code/project-remix}
UV_BIN=${UV_BIN:-$(type -P uv || true)}
JEV_BIN=${JEV_BIN:-$(type -P jev-style || true)}
TEMPLATE_DIR=${REMIXER_SYSTEMD_TEMPLATE_DIR:-$ROOT_DIR/systemd}
UNIT_DIR="$HOME/.config/systemd/user"

systemctl_user() {
  systemctl --user "$@"
}

systemd_available() {
  command -v systemctl >/dev/null 2>&1 && systemctl_user show-environment >/dev/null 2>&1
}

unit_path() {
  local value=$1
  value=${value//%/%%}
  printf '%s' "$value"
}

exec_path() {
  local value=$1
  value=${value//\\/\\\\}
  value=${value//\"/\\\"}
  value=${value//%/%%}
  printf '%s' "$value"
}

render_template() {
  local template=$1 output=$2 content
  content=$(<"$template")
  content=${content//"@REMIXER_ROOT@"/"$(unit_path "$REMIXER_ROOT")"}
  content=${content//"@REMIXER_ROOT_EXEC@"/"$(exec_path "$REMIXER_ROOT/remix-orchestrator")"}
  content=${content//"@UV_BIN@"/"$(exec_path "$UV_BIN")"}
  content=${content//"@JEV_BIN@"/"$(exec_path "$JEV_BIN")"}
  if [[ $content =~ @[A-Z_]+@ ]]; then
    die "unresolved systemd template placeholder in $template"
  fi
  printf '%s\n' "$content" > "$output"
}

install_units() {
  local no_timer=0 arg temp
  for arg in "$@"; do
    case "$arg" in
      --no-timer) no_timer=1 ;;
      --no-systemd) return 0 ;;
      *) die "unknown systemd install option: $arg" ;;
    esac
  done

  if ! systemd_available; then
    die 'systemd user session is unavailable; start a user session or rerun setup with --no-systemd'
  fi
  [[ -d $REMIXER_ROOT ]] || die "Remixer root does not exist: $REMIXER_ROOT"
  REMIXER_ROOT=$(cd -- "$REMIXER_ROOT" && pwd)
  [[ -x $UV_BIN ]] || die "uv is not executable: ${UV_BIN:-not found}"
  [[ -x $JEV_BIN ]] || die "jev-style is not executable: ${JEV_BIN:-not found}"

  temp=$(mktemp -d)
  trap 'rm -rf -- "$temp"' RETURN
  render_template "$TEMPLATE_DIR/remix-orchestrator-tick.service.in" "$temp/remix-orchestrator-tick.service"
  render_template "$TEMPLATE_DIR/jev-style.service.in" "$temp/jev-style.service"
  cp -- "$TEMPLATE_DIR/remix-orchestrator-tick.timer" "$temp/remix-orchestrator-tick.timer"
  install -d -- "$UNIT_DIR"
  install -m 644 -- "$temp/remix-orchestrator-tick.service" "$UNIT_DIR/remix-orchestrator-tick.service"
  install -m 644 -- "$temp/jev-style.service" "$UNIT_DIR/jev-style.service"
  install -m 644 -- "$temp/remix-orchestrator-tick.timer" "$UNIT_DIR/remix-orchestrator-tick.timer"
  systemctl_user daemon-reload
  systemctl_user enable --now jev-style.service
  if (( ! no_timer )); then
    systemctl_user enable --now remix-orchestrator-tick.timer
  fi
}

disable_units() {
  if systemd_available; then
    systemctl_user disable --now jev-style.service remix-orchestrator-tick.timer
  else
    warn 'systemd user session is unavailable; unit files will be left disabled'
  fi
}

uninstall_units() {
  local file
  if systemd_available; then
    systemctl_user disable --now jev-style.service remix-orchestrator-tick.timer >/dev/null 2>&1 || true
  fi
  for file in \
    "$UNIT_DIR/jev-style.service" \
    "$UNIT_DIR/remix-orchestrator-tick.service" \
    "$UNIT_DIR/remix-orchestrator-tick.timer"; do
    rm -f -- "$file"
  done
  if systemd_available; then
    systemctl_user daemon-reload
  fi
}

case "${1:-}" in
  install)
    shift
    install_units "$@"
    ;;
  disable)
    disable_units
    ;;
  status)
    systemd_available || die 'systemd user session is unavailable'
    systemctl_user status --no-pager jev-style.service remix-orchestrator-tick.timer
    ;;
  uninstall)
    uninstall_units
    ;;
  *)
    die "usage: $0 {install [--no-timer] [--no-systemd]|disable|status|uninstall}"
    ;;
esac
