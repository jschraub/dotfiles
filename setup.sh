#!/usr/bin/env bash
#
# setup.sh — interactive bootstrap for this dotfiles repo.
#
# Walks an item registry (each item = some packages to install + some GNU stow
# packages to link, or a delegated installer script), asks which you want, then
# installs and stows them. Safe to re-run: package installs use --needed and
# stow uses -R (restow), so existing correct symlinks are left untouched and
# conflicting real files are backed up rather than clobbered.
#
# Usage:
#   ./setup.sh                 # interactive menu
#   ./setup.sh all             # defaults (legacy desktop and optional hardware excluded)
#   ./setup.sh hyprland fish   # named items, no prompt
#   ./scripts/setup-oo7.sh     # optional per-machine keyring/TPM migration
#   ./setup.sh --list          # print items and exit
#   ./setup.sh --dry-run ...   # show the plan without changing anything
#   ./check-setup.sh ...       # read-only comparison with the current checkout
#
# Hyprland is machine-specific: it stows hyprland-common plus exactly one of the
# per-machine profiles. The profile is auto-picked from $HOSTNAME (mini-mecha /
# oki-mecha) or asked for; override with HYPR_MACHINE=mini-mecha ./setup.sh ...

set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

info()  { printf '\033[1;34m::\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m::\033[0m %s\n' "$*"; }
error() { printf '\033[1;31m::\033[0m %s\n' "$*" >&2; exit 1; }
ok()    { printf '\033[1;32m::\033[0m %s\n' "$*"; }

DRY_RUN=0
STOW_NO_FOLDING=0

# ── Item registry ────────────────────────────────────────────────────────────
# ORDER is the canonical list. For each id:
#   LABEL[id]   one-line description shown in the menu
#   PKGS[id]    space-separated packages to install (repo or AUR)
#   STOW[id]    space-separated stow package dirs to link
#   HANDLER[id] optional function name overriding the generic install+stow

ORDER=(hyprland quickshell ai access keyring ghostty fish thunar gaming backgrounds avatars zed opencode theme casting cloudflare-skills mattpocock-skills matrix greetd tty plugins)

declare -A LABEL PKGS STOW HANDLER OPTIONAL

LABEL[hyprland]="Hyprland compositor + full hypr environment (common + machine profile)"
PKGS[hyprland]="hyprland hypridle hyprlock hyprpicker grimblast-git polkit gnome-keyring brightnessctl playerctl wireplumber xdg-desktop-portal-hyprland ttf-cascadia-code-nerd python jq"
HANDLER[hyprland]=handle_hyprland

LABEL[quickshell]="Atelier desktop: bar, launcher, shortcuts, panels, network and notifications"
PKGS[quickshell]="quickshell>=0.3.2 inter-font ttf-cascadia-code-nerd python python-gobject ghostty xdg-terminal-exec xdg-utils networkmanager bluez bluez-utils blueman pavucontrol gnome-network-displays wireplumber jq libnotify brightnessctl playerctl polkit wl-clipboard"
STOW[quickshell]=""
HANDLER[quickshell]=handle_quickshell
LABEL[plugins]="Atelier plugins: Keep Awake and Weather by default, preserve existing selections"
OPTIONAL[plugins]=1
PKGS[plugins]="git python>=3.11"
HANDLER[plugins]=handle_plugins

LABEL[access]="Atelier login and lock screens (stage first; explicit tested activation)"
OPTIONAL[access]=1
PKGS[access]="quickshell>=0.3.2 greetd hyprland python python-gobject gcc pam inter-font ttf-cascadia-code-nerd"
STOW[access]="hyprland-common"
HANDLER[access]=handle_access

LABEL[keyring]="oo7 Secret Service + machine-local TPM unlock (explicit migration)"
OPTIONAL[keyring]=1
PKGS[keyring]="oo7>=0.7.3 systemd>=258 tpm2-tss dbus python libsecret libnotify"
STOW[keyring]="keyring"
HANDLER[keyring]=handle_keyring

LABEL[ghostty]="Ghostty terminal"
PKGS[ghostty]="ghostty"
STOW[ghostty]="ghostty"

LABEL[fish]="Fish shell + Tide prompt (fisher plugins, keyring secrets)"
PKGS[fish]="fish fzf fnm libsecret"
STOW[fish]="editor fish"
HANDLER[fish]=handle_fish

LABEL[thunar]="Thunar file manager + Atelier styling and local editor/terminal actions"
HANDLER[thunar]=handle_thunar

LABEL[gaming]="Steam + Lutris game launchers (hypr binds SUPER+G / SUPER+H)"
PKGS[gaming]="steam lutris"

LABEL[backgrounds]="Wallpapers (~/.config/backgrounds)"
STOW[backgrounds]="backgrounds"

LABEL[avatars]="Avatar images (~/.config/avatars)"
STOW[avatars]="avatars"

LABEL[opencode]="OpenCode config + OpenCode Quota usage plugin"
PKGS[opencode]="nodejs"
STOW[opencode]="opencode"
HANDLER[opencode]=handle_opencode

LABEL[ai]="Atelier AI Ask/Work bridge (pinned OpenCode client, no credentials)"
PKGS[ai]="nodejs npm python"
HANDLER[ai]=handle_ai

LABEL[zed]="Zed code editor + Atelier Amber theme + default editor integration"
PKGS[zed]="zed python inter-font ttf-cascadia-code-nerd"
STOW[zed]="editor zed"
HANDLER[zed]=handle_zed

LABEL[theme]="Atelier Amber desktop-wide appearance (backed-up user settings, no greeter/sudo)"
PKGS[theme]="python inter-font breeze-icons"
STOW[theme]="desktop-theme gtk-4.0 atelier-theme"
HANDLER[theme]=handle_theme

LABEL[casting]="Optional AirPlay, Miracast and Chromecast screen sharing (no TV app)"
OPTIONAL[casting]=1
PKGS[casting]="doubletake-bin>=0.6.0 gnome-network-displays gstreamer gst-plugins-base gst-plugins-good gst-plugins-bad gst-plugins-ugly gst-libav gst-plugin-pipewire gst-plugin-va libfdk-aac pipewire-pulse libpulse xdg-desktop-portal-hyprland>=1.5.0"
STOW[casting]="casting"
HANDLER[casting]=handle_casting

LABEL[cloudflare-skills]="Cloudflare OpenCode skills + remote MCP server"
HANDLER[cloudflare-skills]=handle_cloudflare_skills

LABEL[mattpocock-skills]="Matt Pocock's productivity + engineering skills for OpenCode"
HANDLER[mattpocock-skills]=handle_mattpocock_skills

# Lives in its own repo (jschraub/fw16-ledmatrix) rather than here: it is a
# standalone project, so this only fetches it and runs its own installer.
# Override the checkout location with MATRIX_DIR (default ~/code/matrix).
LABEL[matrix]="Optional LED Matrix hardware (explicit opt-in; excluded from all)"
HANDLER[matrix]=handle_matrix
OPTIONAL[matrix]=1

LABEL[greetd]="greetd + ReGreet login manager — system-level (delegates installer)"
HANDLER[greetd]=handle_greetd

LABEL[tty]="Linux console: Terminus 16px font + Fish ASCII prompt and palette"
HANDLER[tty]=handle_tty

# ── Package + stow primitives ────────────────────────────────────────────────
AUR_HELPER=""
for h in paru yay; do command -v "$h" >/dev/null 2>&1 && { AUR_HELPER="$h"; break; }; done

pkg_install() {
    [[ $# -eq 0 ]] && return 0
    local missing=()
    for p in "$@"; do
        if [[ "$p" == *[\<\>\=]* ]]; then
            pacman -T "$p" &>/dev/null || missing+=("$p")
        else
            pacman -Qi "$p" &>/dev/null || missing+=("$p")
        fi
    done
    if [[ ${#missing[@]} -eq 0 ]]; then
        info "packages already installed: $*"
        return 0
    fi
    if [[ $DRY_RUN -eq 1 ]]; then
        info "[dry-run] would install: ${missing[*]}"
        return 0
    fi
    info "installing: ${missing[*]}"
    if [[ -n "$AUR_HELPER" ]]; then
        "$AUR_HELPER" -S --needed "${missing[@]}"
    else
        warn "no AUR helper (paru/yay) found — using pacman; AUR packages will fail"
        sudo pacman -S --needed "${missing[@]}"
    fi
}

# Stow a package, backing up any genuinely-foreign REAL files that would
# conflict. A file is foreign only if it is not a symlink AND does not already
# resolve back into this repo — the second check is critical: when a package is
# already stowed via stow's directory folding, $HOME/.../file is a real file
# reached THROUGH a parent dir symlink into the repo, and moving it would
# corrupt the repo. Such files resolve under $SCRIPT_DIR and are left alone.
safe_stow() {
    local pkg="$1"
    [[ -d "$SCRIPT_DIR/$pkg" ]] || { warn "no stow package '$pkg' — skipping"; return; }
    if [[ $DRY_RUN -eq 1 ]]; then
        info "[dry-run] would stow: $pkg"
        return 0
    fi
    local f rel target bak
    while IFS= read -r f; do
        rel="${f#"$SCRIPT_DIR/$pkg/"}"
        case "$rel" in */__pycache__/*|*.pyc|*.pyo) continue ;; esac
        target="$HOME/$rel"
        [[ -e "$target" && ! -L "$target" ]] || continue
        # Already owned by this repo (folded symlink in an ancestor)? Leave it.
        case "$(readlink -f "$target")" in "$SCRIPT_DIR"/*) continue ;; esac
        bak="$target.pre-stow.$(date +%Y%m%d%H%M%S)"
        warn "backing up existing $target -> $bak"
        mkdir -p "$(dirname "$bak")"
        mv "$target" "$bak"
    done < <(find "$SCRIPT_DIR/$pkg" -type f)
    local flags=(-R '--ignore=(^|/)__pycache__($|/)|\.py[co]$')
    [[ $STOW_NO_FOLDING -eq 1 ]] && flags+=(--no-folding)
    if stow "${flags[@]}" -t "$HOME" -d "$SCRIPT_DIR" "$pkg"; then
        ok "stowed $pkg"
    else
        warn "stow reported a conflict for '$pkg' — resolve the file(s) above and re-run"
        return 1
    fi
}

delegate() {
    local script="$1"
    [[ -x "$SCRIPT_DIR/$script" ]] || { warn "$script not found/executable — skipping"; return; }
    if [[ $DRY_RUN -eq 1 ]]; then
        info "[dry-run] would run: ./$script"
        return 0
    fi
    info "running ./$script ..."
    "$SCRIPT_DIR/$script"
}

# ── Per-item handlers ────────────────────────────────────────────────────────
handle_generic() {
    local id="$1"
    pkg_install ${PKGS[$id]:-}
    local s
    for s in ${STOW[$id]:-}; do safe_stow "$s"; done
}

hyprland_packages() {
    local selected="" keyring="" package
    local selector="${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/lock-screen"
    if [[ -r "$selector" ]]; then read -r selected < "$selector" || true; fi
    local keyring_selector="${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/keyring"
    if [[ -r "$keyring_selector" ]]; then read -r keyring < "$keyring_selector" || true; fi
    for package in ${PKGS[hyprland]}; do
        if [[ "$package" == hyprlock && "$selected" == atelier ]]; then continue; fi
        if [[ "$package" == gnome-keyring && "$keyring" == oo7 ]]; then continue; fi
        printf '%s\n' "$package"
    done
}

handle_hyprland() {
    local -a packages
    mapfile -t packages < <(hyprland_packages)
    pkg_install "${packages[@]}"
    handle_quickshell || return
    if [[ "$DRY_RUN" == 1 ]]; then
        info "[dry-run] would install pinned Bibata Modern Amber cursor assets"
    else
        python3 "$SCRIPT_DIR/scripts/install_cursor.py" || return
    fi
    safe_stow editor || return
    safe_stow hyprland-common

    local machine="${HYPR_MACHINE:-}"
    if [[ -z "$machine" ]]; then
        case "$(hostnamectl --static 2>/dev/null || hostname 2>/dev/null)" in
            *mini-mecha*) machine="mini-mecha" ;;
            *oki-mecha*)  machine="oki-mecha" ;;
        esac
    fi
    if [[ -z "$machine" ]]; then
        if [[ $DRY_RUN -eq 1 ]]; then
            info "[dry-run] would prompt for machine profile (mini-mecha/oki-mecha)"
            return
        fi
        echo "Which machine profile?"
        select machine in mini-mecha oki-mecha; do [[ -n "$machine" ]] && break; done
    fi
    info "machine profile: $machine"
    safe_stow "hyprland-$machine"
}

handle_fish() {
    handle_generic fish
    command -v fish >/dev/null 2>&1 || { warn "fish missing — skipping plugin bootstrap"; return; }
    if [[ $DRY_RUN -eq 1 ]]; then
        info "[dry-run] would bootstrap fisher + 'fisher update' (Tide)"
        return
    fi
    info "bootstrapping fisher + plugins from fish_plugins (Tide)..."
    fish -c 'functions -q fisher; or curl -sL https://raw.githubusercontent.com/jorgebucaran/fisher/main/functions/fisher.fish | source; and fisher install jorgebucaran/fisher' \
        || warn "fisher bootstrap hiccup"
    fish -c 'fisher update' \
        || warn "fisher update hiccup — run 'fisher update' in fish manually (Tide may ask config questions once)"
}

handle_thunar()            { delegate setup-thunar.sh; }
handle_zed() {
    pkg_install ${PKGS[zed]} || return
    delegate setup-zed.sh
}
handle_theme() {
    pkg_install ${PKGS[theme]} || return
    delegate setup-theme.sh
}
handle_casting() {
    pkg_install ${PKGS[casting]} || return
    safe_stow casting || return
    handle_quickshell || return
    info "Screen sharing: Super+Ctrl+S. No daemon, firewall rule, GPU driver or TV connection was enabled."
    info "NVIDIA requires a working NVENC driver/plugin; use Check encoders, then test the real receiver."
}
retire_legacy_matrix_link() {
    local target="$HOME/.config/opencode/plugin/matrix.ts"
    local legacy="$SCRIPT_DIR/opencode/.config/opencode/plugin/matrix.ts"
    if [[ -L "$target" && "$(readlink -m "$target")" == "$legacy" ]]; then
        if [[ $DRY_RUN -eq 1 ]]; then
            info "[dry-run] would retire the managed OpenCode V1 Matrix link"
        else
            # Only this repo's exact old link is ours to remove. Keep foreign
            # plugins and real files untouched, regardless of their filename.
            rm -- "$target"
            info "Retired managed OpenCode V1 Matrix link (source archived in matrix-setup)"
        fi
    fi
}

handle_opencode() {
    retire_legacy_matrix_link
    pkg_install ${PKGS[opencode]}
    STOW_NO_FOLDING=1
    safe_stow opencode
    STOW_NO_FOLDING=0
}
handle_ai() {
    pkg_install ${PKGS[ai]} || return
    local -a args=()
    [[ $DRY_RUN -eq 1 ]] && args+=(--dry-run)
    "$SCRIPT_DIR/install-atelier.sh" "${args[@]}" ai
}
handle_cloudflare_skills() { delegate setup-cloudflare-skills.sh; }
handle_mattpocock_skills()  { delegate setup-mattpocock-skills.sh; }
handle_matrix()            { delegate install-matrix.sh; }
handle_plugins() {
    pkg_install ${PKGS[plugins]} || return
    local -a args=()
    [[ $DRY_RUN -eq 1 ]] && args+=(--dry-run)
    python3 -B "$SCRIPT_DIR/scripts/atelier_plugins.py" "${args[@]}"
}
handle_quickshell() {
    pkg_install ${PKGS[quickshell]} || return
    if [[ "$DRY_RUN" != 1 ]] && ! command -v qs >/dev/null; then
        warn "Quickshell is not installed; leaving the current desktop unchanged"
        return 1
    fi
    safe_stow hyprland-common || return
    local -a args=()
    [[ $DRY_RUN -eq 1 ]] && args+=(--dry-run)
    [[ -n "${HYPR_MACHINE:-}" ]] && args+=(--machine "$HYPR_MACHINE")
    "$SCRIPT_DIR/install-atelier.sh" "${args[@]}" shell || return
    info "Preview: desktop-shell preview"
    info "Activate when ready: desktop-shell activate"
    info "Atelier is the sole desktop UI; retired applications are not installed."
}
handle_greetd() {
    # Once explicitly migrated, a later setup/all must not restore ReGreet.
    if [[ -f /etc/atelier/access/greeter-selected ]]; then
        pkg_install ${PKGS[access]} || return
        local atelier_dir="${ATELIER_DIR:-$HOME/code/atelier}"
        local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
        if [[ "$DRY_RUN" == 1 ]]; then
            info "[dry-run] would update the selected Atelier greeter from $atelier_dir (no session restart)"
        else
            "$SCRIPT_DIR/install-atelier.sh" --ensure-checkout || return
            local -a stage_args=(
                --account "$(id -un)"
                --greeter-hyprland "$SCRIPT_DIR/greetd-setup/etc/greetd/hyprland.lua"
                --background "$SCRIPT_DIR/backgrounds/.config/backgrounds/tolkien/balrog.jpg"
                --avatar "$SCRIPT_DIR/greetd-setup/greeter-avatar.png"
            )
            [[ -f "$config_home/atelier/theme.json" ]] && stage_args+=(--theme "$config_home/atelier/theme.json")
            sudo python3 -B "$atelier_dir/access/install_access.py" "${stage_args[@]}" || return
            sudo python3 -B "$atelier_dir/access/install_access.py" --activate-greeter
        fi
    else
        delegate install-greetd-regreet.sh
    fi
}
handle_access() {
    pkg_install ${PKGS[access]} || return
    safe_stow hyprland-common || return
    local -a args=()
    [[ $DRY_RUN -eq 1 ]] && args+=(--dry-run)
    "$SCRIPT_DIR/install-atelier.sh" "${args[@]}" shell || return
    info "Preview, install and test before selecting the replacement: ./install-atelier.sh access"
}
handle_keyring() {
    pkg_install ${PKGS[keyring]} || return
    safe_stow keyring || return
    info "Provision and switch this account locally: ./scripts/setup-oo7.sh"
    info "Routine updates never collect passwords or migrate keyrings."
}
handle_tty()               { delegate setup-tty.sh; }

run_item() {
    local id="$1"
    printf '\n\033[1;35m==>\033[0m %s — %s\n' "$id" "${LABEL[$id]}"
    if [[ -n "${HANDLER[$id]:-}" ]]; then
        "${HANDLER[$id]}"
    else
        handle_generic "$id"
    fi
}

# ── Menu / selection ─────────────────────────────────────────────────────────
default_items() {
    local id
    for id in "${ORDER[@]}"; do
        [[ "${OPTIONAL[$id]:-0}" == 1 ]] || printf '%s\n' "$id"
    done
}

print_list() {
    local i=1 id
    for id in "${ORDER[@]}"; do
        printf '  \033[1m%2d\033[0m  %-14s %s\n' "$i" "$id" "${LABEL[$id]}"
        ((i++))
    done
}

# Resolve a token (number or id) to an item id; echoes "" if invalid.
resolve_token() {
    local tok="$1" id
    if [[ "$tok" =~ ^[0-9]+$ ]]; then
        (( tok >= 1 && tok <= ${#ORDER[@]} )) && echo "${ORDER[tok-1]}"
        return
    fi
    for id in "${ORDER[@]}"; do [[ "$id" == "$tok" ]] && { echo "$id"; return; }; done
}

main() {
    command -v pacman >/dev/null 2>&1 || error "this script targets Arch-based distros (pacman not found)"

    # Parse flags.
    local args=()
    for a in "$@"; do
        case "$a" in
            --dry-run) DRY_RUN=1 ;;
            --list)    print_list; exit 0 ;;
            -h|--help) sed -n '2,30p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
            *)         args+=("$a") ;;
        esac
    done

    # Prerequisite: stow itself.
    command -v stow >/dev/null 2>&1 || pkg_install stow

    # Build the selection.
    local selected=() id tok
    if [[ ${#args[@]} -gt 0 ]]; then
        if [[ "${args[0]}" == "all" ]]; then
            mapfile -t selected < <(default_items)
        else
            for tok in "${args[@]}"; do
                id="$(resolve_token "$tok")"
                [[ -n "$id" ]] && selected+=("$id") || warn "unknown item: $tok"
            done
        fi
    else
        echo "This dotfiles repo provides:"
        print_list
        echo
        read -rp "Select items (numbers/names, space-separated, or 'all'): " line
        if [[ "$line" == "all" ]]; then
            mapfile -t selected < <(default_items)
        else
            for tok in $line; do
                id="$(resolve_token "$tok")"
                [[ -n "$id" ]] && selected+=("$id") || warn "unknown item: $tok"
            done
        fi
    fi

    [[ ${#selected[@]} -eq 0 ]] && error "nothing selected"

    # Dedup while preserving order.
    local uniq=() seen=" "
    for id in "${selected[@]}"; do
        [[ "$seen" == *" $id "* ]] || { uniq+=("$id"); seen+="$id "; }
    done
    selected=("${uniq[@]}")

    echo
    [[ $DRY_RUN -eq 1 ]] && warn "DRY RUN — no changes will be made"
    info "will set up: ${selected[*]}"
    if [[ $DRY_RUN -eq 0 ]]; then
        read -rp "Proceed? [Y/n] " ans
        [[ "${ans,,}" == "n" ]] && error "aborted"
    fi

    for id in "${selected[@]}"; do
        if ! run_item "$id"; then
            warn "setup failed for '$id' — stopping before remaining items"
            return 1
        fi
    done

    echo
    ok "done: ${selected[*]}"
    if [[ " ${selected[*]} " == *" hyprland "* ]]; then
        warn "reload Hyprland (hyprctl reload) or re-login to apply compositor changes"
    fi
    return 0
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
