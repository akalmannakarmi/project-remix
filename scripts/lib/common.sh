#!/usr/bin/env bash

if [[ -n ${REMIXER_COMMON_LOADED:-} ]]; then
  return 0
fi
REMIXER_COMMON_LOADED=1

log() {
  printf '[remixer] %s\n' "$*" >&2
}

warn() {
  printf '[remixer] warning: %s\n' "$*" >&2
}

die() {
  printf '[remixer] error: %s\n' "$*" >&2
  exit 1
}

run_root() {
  if [[ ${EUID:-$(id -u)} -eq 0 ]]; then
    "$@"
  else
    local sudo_cmd=${REMIXER_SUDO:-sudo}
    "$sudo_cmd" "$@"
  fi
}

shell_quote() {
  printf '%q' "$1"
}

replace_literal() {
  local input=$1 search=$2 replacement=$3
  [[ -n $search ]] || return 2
  printf '%s' "${input//"$search"/"$replacement"}"
}
