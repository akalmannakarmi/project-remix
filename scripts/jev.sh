#!/usr/bin/env bash
set -euo pipefail

ensure_jev() {
  local found tool_bin
  UV_BIN=${UV_BIN:-$(type -P uv || true)}
  [[ -n $UV_BIN ]] || {
    printf '[remixer] error: uv is required to install jev-style\n' >&2
    return 1
  }
  [[ -x $UV_BIN ]] || {
    printf '[remixer] error: uv is not executable: %s\n' "$UV_BIN" >&2
    return 1
  }

  found=${JEV_BIN:-$(type -P jev-style || true)}
  if [[ -z $found ]]; then
    printf '[remixer] installing jev-style[torch]\n' >&2
    "$UV_BIN" tool install 'jev-style[torch]'
    tool_bin=$("$UV_BIN" tool dir --bin)
    found="$tool_bin/jev-style"
  fi
  [[ -x $found ]] || {
    printf '[remixer] error: jev-style installation completed but executable was not found: %s\n' "$found" >&2
    return 1
  }
  JEV_BIN=$(readlink -f -- "$found")
  export JEV_BIN

  if [[ ${REMIXER_PREFETCH_MODELS:-0} == 1 ]]; then
    "$JEV_BIN" download --release 0.8b-v3 --backend torch
  fi
}
