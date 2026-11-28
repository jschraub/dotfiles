#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
remove_others=false
packages=true
for arg in "$@"; do
    case "$arg" in
        --remove-others) remove_others=true ;;
        --no-packages) packages=false ;;
        *) printf 'Unknown option: %s\n' "$arg" >&2; exit 2 ;;
    esac
done
if $packages; then
    missing=()
    for package in thunar thunar-archive-plugin tumbler xarchiver polkit gvfs gvfs-mtp gvfs-smb python inter-font breeze-icons; do
        pacman -Q "$package" &>/dev/null || missing+=("$package")
    done
    if ((${#missing[@]})); then
        sudo pacman -S --needed "${missing[@]}"
    fi
fi
python3 "$ROOT/scripts/apply_theme.py" --no-runtime
python3 "$ROOT/scripts/configure_thunar.py"
if $remove_others; then
    # No recursive dependency removal, settings deletion, or application termination.
    installed=()
    for package in nautilus dolphin; do
        pacman -Q "$package" &>/dev/null && installed+=("$package")
    done
    if ((${#installed[@]})); then
        sudo pacman -R "${installed[@]}"
    fi
fi
