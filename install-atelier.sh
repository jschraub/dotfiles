#!/usr/bin/env bash
#
# install-atelier.sh — fetch, install, and configure standalone Atelier.
#
# Atelier lives in its own repository (jschraub/atelier). Dotfiles fetches it
# into $ATELIER_DIR (default ~/code/atelier), delegates installation to its
# install.sh (retiring any legacy live or dangling dotfiles symlinks), links
# ~/.config/atelier/theme.json, and writes ~/.config/atelier/config.json.
#
# Safe to re-run on both fresh machines and existing machines migrating from
# older dotfiles layouts. A dirty or diverged Atelier checkout is left alone
# with a warning rather than clobbered.
#
# Usage:
#   ./install-atelier.sh                     # fetch/update + install shell + wire config/theme
#   ./install-atelier.sh ai                  # ensure checkout + install Atelier AI bridge
#   ./install-atelier.sh access              # ensure checkout + run Atelier Access wizard
#   ./install-atelier.sh --ensure-checkout   # clone/ff-pull checkout only
#   ./install-atelier.sh --revision COMMIT shell  # install reviewed clean HEAD without fetching
#   ./install-atelier.sh --dry-run [target]  # preview actions without modifying $HOME
#
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_URL="${ATELIER_REPO:-https://github.com/jschraub/atelier.git}"
ATELIER_DIR="${ATELIER_DIR:-$HOME/code/atelier}"
DRY_RUN=0
ENSURE_ONLY=0
TARGET="shell"
MACHINE="${HYPR_MACHINE:-}"
REVISION=""

info()  { printf '\033[1;34m::\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m::\033[0m %s\n' "$*"; }
ok()    { printf '\033[1;32m::\033[0m %s\n' "$*"; }
error() { printf '\033[1;31m::\033[0m %s\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --ensure-checkout) ENSURE_ONLY=1; shift ;;
        --revision)
            [[ $# -ge 2 && ${2:-} =~ ^[0-9a-f]{40}$ ]] || error "--revision requires a full Git commit"
            REVISION="$2"; shift 2 ;;
        --machine)
            [[ $# -ge 2 ]] || error "--machine requires a value"
            MACHINE="$2"; shift 2 ;;
        shell|ai|access) TARGET="$1"; shift ;;
        -h|--help)
            sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) error "Unknown argument: $1" ;;
    esac
done

command -v git >/dev/null 2>&1 || error "git is required"

sync_checkout() {
    if [[ -d "$ATELIER_DIR/.git" ]]; then
        info "existing Atelier checkout at $ATELIER_DIR"
        if [[ $DRY_RUN -eq 1 ]]; then
            info "[dry-run] would fast-forward pull $ATELIER_DIR if clean"
            return 0
        fi
        if [[ -n "$(git -C "$ATELIER_DIR" status --porcelain)" ]]; then
            warn "Atelier checkout has uncommitted changes — not pulling"
        elif ! git -C "$ATELIER_DIR" pull --ff-only --quiet 2>/dev/null; then
            warn "could not fast-forward Atelier checkout (offline or diverged?) — leaving as-is"
        else
            ok "updated Atelier to $(git -C "$ATELIER_DIR" rev-parse --short HEAD)"
        fi
    elif [[ -e "$ATELIER_DIR" ]]; then
        error "$ATELIER_DIR exists but is not a git checkout — move it aside first"
    else
        if [[ $DRY_RUN -eq 1 ]]; then
            info "[dry-run] would clone $REPO_URL -> $ATELIER_DIR"
            return 0
        fi
        info "cloning $REPO_URL -> $ATELIER_DIR"
        mkdir -p "$(dirname "$ATELIER_DIR")"
        git clone --quiet "$REPO_URL" "$ATELIER_DIR"
        ok "cloned Atelier $(git -C "$ATELIER_DIR" rev-parse --short HEAD)"
    fi
}

retire_legacy_xdg_terminals() {
    local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
    local target="$config_home/xdg-terminals.list"
    [[ -L "$target" ]] || return 0
    local old_link
    old_link="$(readlink -m "$SCRIPT_DIR/quickshell/.config/xdg-terminals.list")"
    if [[ "$(readlink -m "$target")" == "$old_link" ]]; then
        if [[ $DRY_RUN -eq 1 ]]; then
            info "[dry-run] would retire legacy xdg-terminals.list link from quickshell/"
        else
            rm -- "$target"
            info "retired legacy quickshell xdg-terminals.list link"
        fi
    fi
}

link_theme_json() {
    local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
    local src="$SCRIPT_DIR/atelier-theme/.config/atelier/theme.json"
    local dst="$config_home/atelier/theme.json"
    [[ -f "$src" ]] || return 0
    if [[ $DRY_RUN -eq 1 ]]; then
        info "[dry-run] would link $dst -> $src"
        return 0
    fi
    python3 -B -c '
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "scripts"))
from apply_theme import link
link(Path(sys.argv[2]), Path(sys.argv[3]))
' "$SCRIPT_DIR" "$src" "$dst"
}

if [[ -n "$REVISION" ]]; then
    [[ "$(git -C "$ATELIER_DIR" rev-parse HEAD)" == "$REVISION" ]] || error "Atelier changed after review"
    changes="$(git -C "$ATELIER_DIR" status --porcelain --untracked-files=normal)" || error "Cannot inspect Atelier"
    [[ -z "$changes" ]] || error "Atelier has local changes"
else
    sync_checkout
fi
[[ $ENSURE_ONLY -eq 1 ]] && exit 0

if [[ $DRY_RUN -eq 1 && ! -x "$ATELIER_DIR/install.sh" ]]; then
    info "[dry-run] would run $ATELIER_DIR/install.sh --migrate-from $SCRIPT_DIR $TARGET"
    if [[ "$TARGET" == "shell" ]]; then
        retire_legacy_xdg_terminals
        link_theme_json
        local_args=(--dry-run)
        [[ -n "$MACHINE" ]] && local_args+=(--machine "$MACHINE")
        python3 -B "$SCRIPT_DIR/scripts/write_atelier_config.py" "${local_args[@]}"
    fi
    exit 0
fi

[[ -x "$ATELIER_DIR/install.sh" ]] || error "$ATELIER_DIR/install.sh missing or not executable"

install_args=()
[[ $DRY_RUN -eq 1 ]] && install_args+=(--dry-run)
case "$TARGET" in
    shell)
        retire_legacy_xdg_terminals
        "$ATELIER_DIR/install.sh" "${install_args[@]}" --migrate-from "$SCRIPT_DIR" shell
        link_theme_json
        cfg_args=()
        [[ $DRY_RUN -eq 1 ]] && cfg_args+=(--dry-run)
        [[ -n "$MACHINE" ]] && cfg_args+=(--machine "$MACHINE")
        python3 -B "$SCRIPT_DIR/scripts/write_atelier_config.py" "${cfg_args[@]}"
        ;;
    ai)
        "$ATELIER_DIR/install.sh" "${install_args[@]}" ai
        ;;
    access)
        ATELIER_ACCESS_GREETER_HYPRLAND="$SCRIPT_DIR/greetd-setup/etc/greetd/hyprland.lua" \
        ATELIER_ACCESS_BACKGROUND="$SCRIPT_DIR/backgrounds/.config/backgrounds/tolkien/balrog.jpg" \
        ATELIER_ACCESS_AVATAR="$SCRIPT_DIR/greetd-setup/greeter-avatar.png" \
        ATELIER_ACCESS_THEME="${XDG_CONFIG_HOME:-$HOME/.config}/atelier/theme.json" \
            "$ATELIER_DIR/install.sh" "${install_args[@]}" access
        ;;
esac
