#!/usr/bin/env bash
set -euo pipefail

DEFAULT_REPO_URL='https://github.com/akalmannakarmi/project-remix.git'
REPO_URL=${REMIXER_REPO_URL:-$DEFAULT_REPO_URL}
ROOT=${REMIXER_ROOT:-"$HOME/Code/project-remix"}

SELF=${BASH_SOURCE[0]:-}
if [[ -n $SELF && $SELF != /dev/stdin && -f $SELF ]]; then
  LOCAL_ROOT=$(cd -- "$(dirname -- "$SELF")" && pwd)
  if [[ -f "$LOCAL_ROOT/scripts/setup.sh" ]]; then
    exec bash "$LOCAL_ROOT/scripts/setup.sh" "$@" </dev/null
  fi
fi

if [[ ! -e $ROOT ]]; then
  mkdir -p "$(dirname -- "$ROOT")"
  err_file=$(mktemp)
  clone_urls=("$REPO_URL")
  case "$REPO_URL" in
    https://github.com/*)
      repo_path=${REPO_URL#https://github.com/}
      clone_urls=("git@github.com:$repo_path" "$REPO_URL")
      ;;
  esac
  cloned=0
  for clone_url in "${clone_urls[@]}"; do
    if GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=5' \
      git clone "$clone_url" "$ROOT" </dev/null >/dev/null 2>"$err_file"; then
      cloned=1
      break
    fi
    rm -rf -- "$ROOT"
  done
  rm -f "$err_file"
  if (( ! cloned )); then
    printf 'install: unable to clone the public Remixer repository; check network access and SSH/HTTPS repository authentication\n' >&2
    exit 1
  fi
elif [[ ! -d "$ROOT/.git" ]]; then
  printf 'install: target exists but is not a Git checkout: %s\n' "$ROOT" >&2
  exit 1
else
  if [[ -n $(git -C "$ROOT" status --porcelain --untracked-files=normal) ]]; then
    printf 'install: warning: checkout is dirty; preserving local changes and skipping update\n' >&2
  else
    err_file=$(mktemp)
    if ! GIT_TERMINAL_PROMPT=0 git -C "$ROOT" fetch --prune </dev/null >/dev/null 2>"$err_file" ||
       ! GIT_TERMINAL_PROMPT=0 git -C "$ROOT" pull --ff-only </dev/null >/dev/null 2>"$err_file"; then
      rm -f "$err_file"
      printf 'install: unable to update the public Remixer checkout; check network access and repository authentication\n' >&2
      exit 1
    fi
    rm -f "$err_file"
  fi
fi

if [[ ! -f "$ROOT/scripts/setup.sh" ]]; then
  printf 'install: setup script is missing from checkout: %s\n' "$ROOT/scripts/setup.sh" >&2
  exit 1
fi

exec bash "$ROOT/scripts/setup.sh" "$@" </dev/null
