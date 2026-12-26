#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ROOT_DIR=$(cd -- "$SCRIPT_DIR/.." && pwd)
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

REMIXER_ROOT=${REMIXER_ROOT:-$HOME/Code/project-remix}
REPO_MANIFEST=${REMIXER_REPO_MANIFEST:-$ROOT_DIR/config/repos.txt}
GIT_PROTOCOL=${REMIXER_GIT_PROTOCOL:-auto}

repo_base() {
  if [[ -n ${REMIXER_GIT_BASE:-} ]]; then
    printf '%s\n' "${REMIXER_GIT_BASE%/}"
    return
  fi

  local origin=${REMIXER_ROOT_GIT_ORIGIN:-}
  if [[ -z $origin ]]; then
    origin=$(git -C "$ROOT_DIR" remote get-url origin 2>/dev/null || true)
  fi
  [[ -n $origin ]] || die 'cannot determine root origin; set REMIXER_GIT_BASE or REMIXER_ROOT_GIT_ORIGIN'

  local path owner
  case "$origin" in
    git@github.com:*)
      path=${origin#git@github.com:}
      ;;
    ssh://git@github.com/*)
      path=${origin#ssh://git@github.com/}
      ;;
    https://github.com/*|http://github.com/*)
      path=${origin#*://github.com/}
      ;;
    *) die "root origin must be a GitHub URL (got: $origin); set REMIXER_GIT_BASE explicitly" ;;
  esac
  path=${path%/}
  path=${path%.git}
  owner=${path%%/*}
  [[ -n $owner && $owner != "$path" ]] || die "root origin has no repository owner: $origin"
  if [[ $origin == https://* || $origin == http://* ]]; then
    printf 'https://github.com/%s\n' "$owner"
  else
    printf 'git@github.com:%s\n' "$owner"
  fi
}

repo_url() {
  local base=$1 repo=$2 protocol=$3
  if [[ $base == file://* || $base == /* ]]; then
    printf '%s/%s.git\n' "${base%/}" "$repo"
  elif [[ $protocol == https ]]; then
    local path=${base#git@github.com:}
    path=${path#https://github.com/}
    printf 'https://github.com/%s/%s.git\n' "${path%/}" "$repo"
  else
    local path=${base#https://github.com/}
    path=${path#git@github.com:}
    printf 'git@github.com:%s/%s.git\n' "${path%/}" "$repo"
  fi
}

clone_repo() {
  local repo=$1 base=$2 target="$REMIXER_ROOT/$1" url staging="$REMIXER_ROOT/.${1}.clone.$$"
  local protocols=()
  case "$GIT_PROTOCOL" in
    ssh) protocols=(ssh) ;;
    https) protocols=(https) ;;
    auto)
      if [[ $base == file://* || $base == /* ]]; then protocols=(ssh); else protocols=(ssh https); fi
      ;;
    *) die "REMIXER_GIT_PROTOCOL must be ssh or https (got: $GIT_PROTOCOL)" ;;
  esac

  local protocol
  for protocol in "${protocols[@]}"; do
    url=$(repo_url "$base" "$repo" "$protocol")
    log "cloning $repo ($protocol)"
    if [[ $protocol == ssh ]]; then
      if GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=5' git clone -- "$url" "$staging" </dev/null; then
        mv -- "$staging" "$target"
        return 0
      fi
    else
      if GIT_TERMINAL_PROMPT=0 git clone -- "$url" "$staging" </dev/null; then
        mv -- "$staging" "$target"
        return 0
      fi
    fi
    if [[ -e $staging ]]; then
      rm -rf -- "$staging"
    fi
  done
  die "could not clone $repo; verify private-repository access (SSH agent/key or authenticated GitHub CLI HTTPS) and rerun setup"
}

update_repo() {
  local repo=$1 target="$REMIXER_ROOT/$1"
  if [[ ! -d $target ]]; then
    clone_repo "$repo" "$BASE"
    return
  fi
  if [[ ! -d $target/.git ]]; then
    die "$repo exists at $target but is not a Git checkout; move it aside or inspect it before retrying"
  fi
  if [[ -n $(git -C "$target" status --porcelain --untracked-files=normal) ]]; then
    warn "$repo is dirty; preserving local changes and skipping update"
    return
  fi

  log "updating $repo"
  if ! GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=5' git -C "$target" fetch --prune origin </dev/null; then
    die "could not fetch $repo; verify repository access and rerun setup"
  fi
  if ! GIT_TERMINAL_PROMPT=0 git -C "$target" pull --ff-only </dev/null; then
    die "could not fast-forward $repo; inspect its branch/upstream and resolve it manually"
  fi
}

[[ -r $REPO_MANIFEST ]] || die "repository manifest not found: $REPO_MANIFEST"
BASE=$(repo_base)
mkdir -p -- "$REMIXER_ROOT"
while IFS= read -r repo || [[ -n $repo ]]; do
  [[ -z $repo || $repo == \#* ]] && continue
  [[ $repo =~ ^remix-[a-z0-9-]+$ ]] || die "invalid repository name in manifest: $repo"
  update_repo "$repo"
done < "$REPO_MANIFEST"
