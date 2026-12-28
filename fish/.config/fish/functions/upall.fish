function upall --description 'Update packages, dotfiles, Atelier, and optional machine-local software'
    set -l failed
    set -g __upall_deferred
    set -e __upall_aur_empty
    set -e __upall_last_log
    set -g __upall_results
    set -l state_home "$XDG_STATE_HOME"
    test -n "$state_home"; or set state_home "$HOME/.local/state"
    # Each invocation owns its logs. Never truncate another run's diagnostics.
    set -l old_umask (umask)
    umask 077
    mkdir -p "$state_home/upall"
    and set -g __upall_run_dir (mktemp -d "$state_home/upall/run-XXXXXXXX")
    set -l log_status $status
    umask $old_umask
    if test $log_status -ne 0
        echo "upall: FAILED to create private run logs; no updates started." >&2
        return 1
    end

    if not test -x /usr/local/libexec/upall-pacman
        echo "upall: FAILED preflight; no updates started. Passwordless package updates are not installed; run 'bash ~/dotfiles/install-upall-nopasswd.sh' first." >&2
        return 1
    end

    echo "upall: updating (detailed output saved to $__upall_run_dir)"
    __upall_stage repository __upall_repo_upgrade
    or set -a failed repository

    if test (count $failed) -eq 0
        __upall_stage AUR __upall_aur_upgrade
        or set -a failed AUR
    else
        set -a __upall_results "SKIP  AUR: repository update failed"
    end

    __upall_stage flatpak flatpak update -y
    or set -a failed flatpak

    set -l desktop 'dotfiles + Atelier'
    set -l config_home "$XDG_CONFIG_HOME"
    test -n "$config_home"; or set config_home "$HOME/.config"
    if test -f "$config_home/dotfiles/atelier-plugins.json"
        set desktop 'dotfiles + Atelier + plugins'
    end
    if test (count $failed) -eq 0
        # One normal-user updater owns both checkouts and the deployment record.
        __upall_stage "$desktop" __upall_desktop_update
        or set -a failed "$desktop"
    else
        set -a __upall_results "SKIP  $desktop: package updates failed"
    end

    set -l config_home "$XDG_CONFIG_HOME"
    test -n "$config_home"; or set config_home "$HOME/.config"
    if test -e "$config_home/upall/custom.fish"; or test -L "$config_home/upall/custom.fish"
        __upall_stage custom __upall_custom_update
        or set -a failed custom
    else
        set -a __upall_results "SKIP  custom: No machine-local custom updater"
    end

    # paru and Flatpak do not update Cachy-Update's cached state, so refresh it
    # now rather than leaving its notification stale until the daily check.
    if type -q arch-update
        __upall_stage Cachy-Update arch-update --check
        or set -a failed Cachy-Update
    else
        set -a __upall_results "SKIP  Cachy-Update: not installed; skipping status refresh"
    end

    set -l deferred $__upall_deferred
    set -e __upall_deferred
    set -e __upall_last_log

    echo
    echo "upall results:"
    printf '  %s\n' $__upall_results
    echo "Logs: $__upall_run_dir"
    if test (count $deferred) -gt 0
        echo "Deferred AUR packages (retried next run): $deferred" >&2
    end
    if test (count $failed) -gt 0
        echo "Updates finished with failures: $failed" >&2
        return 1
    end
    if test (count $deferred) -gt 0
        echo "Updates incomplete: AUR packages deferred; other stages succeeded or were skipped." >&2
        return 0
    end
    echo "All attempted stages succeeded."
end

function __upall_stage --description 'Capture one stage and include its outcome in the final summary'
    set -l label $argv[1]
    set -e argv[1]
    set -l log "$__upall_run_dir/$label.log"
    string match -q 'dotfiles + Atelier*' -- "$label"; and set log "$__upall_run_dir/dotfiles.log"
    printf '  Running %s...\n' "$label"
    # Run in this shell so deferred packages and test instrumentation survive.
    $argv >"$log" 2>&1
    set -l result $status
    if test $result -ne 0
        set -a __upall_results "FAIL  $label (exit $result): $log"
        __upall_report_failure "$label (exit $result)" "$log"
    else if test "$label" = AUR; and set -q __upall_deferred[1]
        set -a __upall_results "WARN  AUR: deferred $__upall_deferred; $log"
        __upall_report_failure "AUR package updates (deferred)" "$log"
    else if test "$label" = AUR; and set -q __upall_aur_empty
        set -a __upall_results "OK    AUR: No AUR updates available"
    else
        set -a __upall_results "OK    $label"
    end
    return $result
end

function __upall_custom_update --description 'Run an optional machine-local Fish updater in its own process'
    set -l config_home "$XDG_CONFIG_HOME"
    if test -z "$config_home"
        set config_home "$HOME/.config"
    end
    set -l updater "$config_home/upall/custom.fish"
    if not test -e "$updater"; and not test -L "$updater"
        echo "No machine-local custom updater; skipping."
        return 0
    end
    if not test -f "$updater"; or not test -r "$updater"
        echo "upall: custom updater is not a readable file: $updater" >&2
        return 1
    end
    echo "Running machine-local custom updates: $updater"
    # Do not source machine-local code into upall's shell or run it through
    # the privileged package gate. A script needs no executable bit.
    command fish --no-config -- "$updater"
end

function __upall_desktop_update --description 'Update dotfiles and standalone Atelier together'
    set -l root "$DOTFILES_DIR"
    if test -z "$root"
        set -l definition (path resolve -- (status filename))
        set root (path resolve -- (path dirname -- "$definition")/../../../..)
    end
    if not test -x "$root/update.sh"
        echo "upall: routine updater not found at $root/update.sh; set DOTFILES_DIR to your checkout." >&2
        return 1
    end
    set -l atelier "$ATELIER_DIR"
    test -n "$atelier"; or set atelier "$HOME/code/atelier"
    set -lx ATELIER_DIR (path resolve -- "$atelier")
    or return 1
    "$root/update.sh" --non-interactive
end

function __upall_repo_upgrade --description 'Upgrade repository packages and retry declared replacements or missing mirror files'
    # Pacman diagnostics are parsed below, including on localized systems.
    set -lx LC_ALL C
    __upall_run repo paru --pacman /usr/local/libexec/upall-pacman --repo -Syu --noconfirm --nouseask
    and return 0

    set -l mirrors
    set -l replacement_option
    while set -q __upall_last_log[1]
        set -l log $__upall_last_log
        if not set -q replacement_option[1]; and __upall_only_replacement_conflicts "$log"
            set replacement_option --ask=4
            echo "Repository replacements blocked the upgrade. Retrying..."
        else if not set -q mirrors[1]
            set mirrors (__upall_missing_package_mirrors "$log")
            set -q mirrors[1]; or break
            echo "Repository files returned HTTP 404 from $mirrors. Retrying with other configured mirrors..."
        else
            break
        end

        echo "Previous repository attempt: $log"
        if set -q mirrors[1]
            __upall_run repo-mirror-retry sudo -n /usr/local/libexec/upall-pacman --upall-retry-mirrors $replacement_option $mirrors
        else
            __upall_run repo-retry paru --pacman /usr/local/libexec/upall-pacman --repo -Syu --noconfirm $replacement_option
        end
        and return 0
    end

    if set -q mirrors[1]; and set -q __upall_last_log[1]
        if grep -qF 'upall-pacman: refused an unsupported pacman invocation' "$__upall_last_log"
            echo "upall: mirror recovery requires an updated helper; rerun 'bash ~/dotfiles/install-upall-nopasswd.sh'." >&2
        end
    end
    __upall_report_failure repository "$__upall_last_log"
    return 1
end

function __upall_missing_package_mirrors --description 'Find hosts returning package or signature 404s in a failed download transaction'
    # Pacman colors the error prefix and redraws progress with carriage returns.
    set -l errors (env LC_ALL=C sed 's/\x1b\[[0-?]*[ -/]*[@-~]//g' "$argv[1]" | tr '\r' '\n' | grep '^error: ')
    set -q errors[1]
    and contains -- 'error: failed to commit transaction (failed to retrieve some files)' $errors
    or return 1

    string match -irg "^error: failed retrieving file '[^']+\.pkg\.tar(?:\.[a-z0-9]+)?(?:\.sig)?' from ([a-z0-9][a-z0-9.-]*)(?::[0-9]+)?\s+:\s+The requested URL returned error: 404\s*\$" -- $errors |
        sort -fu
end

function __upall_aur_upgrade --description 'Upgrade AUR packages individually so one failure does not block the rest'
    set -l query_errors (mktemp)
    or begin
        echo "upall: could not create AUR query diagnostic file." >&2
        return 1
    end
    set -l pending (paru --aur -Qua --quiet 2>"$query_errors")
    set -l query_status $status
    # Like pacman -Qu, Paru returns 1 for an empty result. Diagnostics or
    # another exit status indicate a real failure, not an up-to-date system.
    if test $query_status -eq 1; and test (count $pending) -eq 0; and not test -s "$query_errors"
        rm -f "$query_errors"
        set -g __upall_aur_empty 1
        echo "No AUR updates available."
        return 0
    end
    cat "$query_errors" >&2
    rm -f "$query_errors"
    if test $query_status -ne 0
        echo "upall: could not determine pending AUR updates." >&2
        return 1
    end

    for package in $pending
        if __upall_aur_package "$package"
            echo "OK AUR package $package"
        else
            set -a __upall_deferred "$package"
        end
    end
    return 0
end

function __upall_aur_package --description 'Upgrade one AUR package and defer it if it cannot be updated safely'
    __upall_run "aur-$argv[1]" paru --pacman /usr/local/libexec/upall-pacman --aur -S --needed --noconfirm --nouseask --skipreview "$argv[1]"
    and return 0

    set -l log $__upall_last_log
    if __upall_only_replacement_conflicts "$log"
        echo "AUR package $argv[1] needs a declared replacement. Retrying..."
        rm -f "$log"
        __upall_run "aur-$argv[1]-retry" paru --pacman /usr/local/libexec/upall-pacman --aur -S --needed --noconfirm --useask --skipreview "$argv[1]"
        and return 0
        set log $__upall_last_log
    end

    __upall_report_failure "AUR package $argv[1] (deferred)" "$log"
    return 1
end

function __upall_run --description 'Run a package command on a pty and retain its transcript only when it fails'
    set -e __upall_last_log
    set -l label $argv[1]
    set -e argv[1]
    set -l state_home "$XDG_STATE_HOME"
    test -n "$state_home"
    or set state_home "$HOME/.local/state"
    set -l log_dir "$state_home/upall"

    mkdir -p "$log_dir"
    or begin
        echo "upall: cannot create log directory: $log_dir" >&2
        return 1
    end
    set -l log (mktemp "$log_dir/$label-XXXXXX.log")
    or begin
        echo "upall: cannot create an update log in: $log_dir" >&2
        return 1
    end

    script -qef "$log" -- $argv >/dev/null 2>&1
    set -l result $status
    if test $result -eq 0
        # The stage captures this transcript, keeping successful runs quiet
        # without throwing away their detailed output.
        cat -- "$log"
        rm -f "$log"
        return 0
    end

    set -g __upall_last_log "$log"
    return $result
end

function __upall_report_failure --description 'Point to the retained output for a failed updater command'
    if test -n "$argv[2]"
        echo "upall: $argv[1] failed; full output retained at $argv[2]" >&2
        if test -r "$argv[2]"
            # Strip terminal escapes and bound the excerpt, not the saved log.
            tail -n 18 -- "$argv[2]" | env LC_ALL=C sed 's/\x1b\[[0-?]*[ -/]*[@-~]//g; s/\r//g; s/[^[:print:]\t]//g; s/^\(.\{300\}\).*/\1.../' >&2
        end
    else
        echo "upall: $argv[1] failed." >&2
    end
end

function __upall_only_replacement_conflicts --description 'Test whether every reported conflict is a declared package replacement'
    test -r "$argv[1]"
    or return 1

    set -l in_aur_block
    set -l found
    # Strip pty control sequences before parsing pacman and paru conflict lines.
    for line in (sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g; s/\r//g' "$argv[1]")
        set -l pacman_conflict (string match -rg '^:: (\S+) and (\S+) are in conflict.*[Rr]emove ([^?]+)\?' -- $line)
        if test (count $pacman_conflict) -eq 3
            set -l victim $pacman_conflict[3]
            set -l incoming (string replace -r -- '-[^-]+-[^-]+$' '' $pacman_conflict[1])
            test "$incoming" != "$victim"
            or set incoming (string replace -r -- '-[^-]+-[^-]+$' '' $pacman_conflict[2])
            __upall_replaces "$incoming" "$victim"
            or return 1
            set found 1
            continue
        end

        if string match -qr '^:: (Inner c|C)onflicts found:' -- $line
            set in_aur_block 1
            continue
        end
        set -q in_aur_block[1]
        or continue

        set -l aur_conflict (string match -rg '^\s+(\S+):\s+(.+?)\s*$' -- $line)
        if test (count $aur_conflict) -ne 2
            set -e in_aur_block[1]
            continue
        end

        for victim in (string split -n ', ' -- $aur_conflict[2])
            set victim (string replace -r -- '\s*\(.*\)$' '' $victim)
            __upall_replaces "$aur_conflict[1]" "$victim"
            or return 1
        end
        set found 1
    end

    set -q found[1]
end

function __upall_field --description 'Print the space-separated values of paru -Si fields $argv[2..] for $argv[1]'
    set -l pattern '^(?:'(string join '|' $argv[2..-1])')\s+:\s+(.*)'
    for value in (paru -Si $argv[1] 2>/dev/null | string match -rg $pattern | string split -n ' ')
        test $value = None
        or echo $value
    end
end

function __upall_replaces --description 'Test whether package $argv[1] declares Replaces on $argv[2]'
    contains -- $argv[2] (__upall_field $argv[1] Replaces)
end
