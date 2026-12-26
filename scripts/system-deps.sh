#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=scripts/lib/common.sh
source "$SCRIPT_DIR/lib/common.sh"

OS_RELEASE_FILE=${OS_RELEASE_FILE:-/etc/os-release}
REQUIRED_PACKAGES=(git curl ca-certificates ffmpeg tzdata)

detect_package_manager() {
  [[ -r $OS_RELEASE_FILE ]] || die "cannot read OS release file: $OS_RELEASE_FILE"
  local id='' id_like=''
  while IFS='=' read -r key value; do
    value=${value%\"}
    value=${value#\"}
    value=${value%\'}
    value=${value#\'}
    case "$key" in
      ID) id=${value,,} ;;
      ID_LIKE) id_like=${value,,} ;;
    esac
  done < "$OS_RELEASE_FILE"
  case " $id $id_like " in
    *" debian "*|*" ubuntu "*) printf 'apt\n' ;;
    *" arch "*) printf 'pacman\n' ;;
    *) die "unsupported Linux distribution (ID=$id); supported distributions are Debian/Ubuntu and Arch Linux" ;;
  esac
}

install_system_deps() {
  local manager missing=() package
  manager=$(detect_package_manager)
  if [[ $manager == apt ]]; then
    run_root apt-get update
    for package in "${REQUIRED_PACKAGES[@]}"; do
      if ! dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null | grep -qx installed; then
        missing+=("$package")
      fi
    done
    if ((${#missing[@]})); then
      run_root apt-get install -y --no-install-recommends "${missing[@]}"
    else
      log "all required system packages are already installed"
    fi
  else
    run_root pacman -S --needed --noconfirm "${REQUIRED_PACKAGES[@]}"
  fi
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  install_system_deps
fi
