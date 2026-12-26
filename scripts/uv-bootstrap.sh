#!/usr/bin/env bash
set -euo pipefail

UV_BIN=''

ensure_uv() {
  local found
  export PATH="$HOME/.local/bin:$PATH"
  found=$(type -P uv || true)
  if [[ -n $found ]]; then
    UV_BIN=$(readlink -f -- "$found")
    return 0
  fi

  command -v curl >/dev/null 2>&1 || {
    printf '[remixer] error: curl is required to install uv\n' >&2
    return 1
  }
  printf '[remixer] installing uv with the official installer\n' >&2
  if ! curl -LsSf https://astral.sh/uv/install.sh | sh; then
    printf '[remixer] error: uv installer failed\n' >&2
    return 1
  fi

  export PATH="$HOME/.local/bin:$PATH"
  found=$(type -P uv || true)
  [[ -n $found ]] || {
    printf '[remixer] error: uv installer completed but uv was not found in PATH or ~/.local/bin\n' >&2
    return 1
  }
  UV_BIN=$(readlink -f -- "$found")
}

ensure_python() {
  ensure_uv
  "$UV_BIN" python install 3.12
  printf '%s\n' "$UV_BIN"
}
