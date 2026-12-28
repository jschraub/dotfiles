#!/usr/bin/env fish

set -g test_state (mktemp -d)
set -gx XDG_STATE_HOME "$test_state/state"
# Never execute a real machine-local updater while testing upall.
set -gx XDG_CONFIG_HOME "$test_state/config with spaces"
source (path resolve (path dirname (status filename))/../.config/fish/functions/upall.fish)
functions --copy __upall_desktop_update __upall_real_desktop_update

function __upall_desktop_update
    set -g test_desktop_called 1
    if test "$test_case" = desktop-failure
        echo '[DRIFT] casting: missing sender capability'
        return 1
    end
end

function assert --argument-names condition message
    if not eval $condition
        echo "assertion failed: $message" >&2
        rm -rf "$test_state"
        exit 1
    end
end

function paru
    if contains -- -Qua $argv
        if test "$test_case" = no-aur-updates
            return 1
        else if test "$test_case" = aur-query-error
            echo 'error: could not contact AUR' >&2
            return 1
        else if test "$test_case" = aur-query-unexpected-status
            return 2
        end
        printf '%s\n' $test_pending
        return 0
    end
    if contains -- -Si $argv
        if test "$argv[-1]" = replacement
            echo 'Replaces        : legacy'
        else if test "$argv[-1]" = new
            echo 'Replaces        : old'
        else
            echo 'Replaces        : None'
        end
        return 0
    end
    return 0
end

function script
    set -l log $argv[2]
    set -l command $argv[4..-1]
    set -ga test_commands (string join ' ' -- $command)

    if contains -- --upall-retry-mirrors $command
        if test "$test_case" = repo-mirror-exhausted
            printf '%s\n' "error: failed retrieving file 'bpf.pkg.tar.zst' from other.example : The requested URL returned error: 404" \
                'error: failed to commit transaction (failed to retrieve some files)' > "$log"
            return 1
        end
        if test "$test_case" = repo-mirror-then-replacement; and not contains -- --ask=4 $command
            echo ':: new-1.0-1 and old are in conflict. Remove old? [y/N]' > "$log"
            return 1
        end
        echo 'repository mirror recovery succeeded' > "$log"
        return 0
    end

    if contains -- --repo $command
        if test "$test_case" = repo-failure
            echo 'error: repository unavailable' > "$log"
            return 9
        end
        if contains -- "$test_case" repo-replacement repo-retry-failure repo-replacement-then-mirror; and not contains -- --ask=4 $command
            begin
                echo ':: new-1.0-1 and old are in conflict. Remove old? [y/N]'
                echo 'error: unresolvable package conflicts detected'
            end > "$log"
            return 1
        end
        if test "$test_case" = repo-retry-failure
            echo 'error: retry download failed' > "$log"
            return 8
        end
        if contains -- "$test_case" repo-mirror repo-mirror-exhausted repo-mirror-then-replacement repo-replacement-then-mirror
            begin
                printf "progress\r\033[2Kerror: failed retrieving file 'bpf-7.3.7-1-x86_64.pkg.tar.zst.sig' from cdnmirror.com : The requested URL returned error: 404\r\n"
                echo "error: failed retrieving file 'other.pkg.tar.zst' from cdnmirror.com : The requested URL returned error: 404"
                printf '\033[1;31merror: \033[0mfailed to commit transaction (failed to retrieve some files)\r\n'
            end > "$log"
            return 1
        end
        echo 'repository transaction success fixture' > "$log"
        echo 'noisy repository progress fixture'
        return 0
    end

    set -l package $command[-1]
    if test "$package" = broken
        echo '==> ERROR: build failed' > "$log"
        set -ga test_failed_logs "$log"
        return 1
    end
    if test "$package" = replacement; and not contains -- --useask $command
        begin
            echo ':: Inner conflicts found:'
            echo '    replacement: legacy'
            echo 'error: can not install conflicting packages with --noconfirm'
        end > "$log"
        return 1
    end
    return 0
end

function flatpak
    set -g test_flatpak_called 1
    echo 'noisy Flatpak success fixture'
    if test "$test_case" = flatpak-failure
        echo 'error: Flatpak remote unavailable' >&2
        return 6
    end
end

function arch-update
    set -g test_arch_update_called 1
end

function type
    # The optional updater should only exist in the fixtures that define it.
    if test (count $argv) -eq 2; and test "$argv[1]" = -q; and test "$argv[2]" = arch-update
        functions -q arch-update
    else
        builtin type $argv
    end
end

set -g test_case deferred-package
set -g test_pending good broken
set -e test_commands
set -e test_failed_logs
set -e test_flatpak_called
set -e test_arch_update_called
upall
assert 'contains -- "paru --pacman /usr/local/libexec/upall-pacman --repo -Syu --noconfirm --nouseask" $test_commands' 'repository upgrades should run first'
assert 'contains -- "paru --pacman /usr/local/libexec/upall-pacman --aur -S --needed --noconfirm --nouseask --skipreview good" $test_commands' 'working AUR package should be upgraded'
assert 'contains -- "paru --pacman /usr/local/libexec/upall-pacman --aur -S --needed --noconfirm --nouseask --skipreview broken" $test_commands' 'broken AUR package should be attempted'
assert 'test -f "$test_failed_logs[1]"' 'failed AUR output should be retained'
assert 'test "$test_flatpak_called" = 1' 'Flatpak updates should continue after an AUR failure'
assert 'test "$test_arch_update_called" = 1' 'Cachy-Update status should be refreshed'
assert 'test "$test_desktop_called" = 1' 'desktop updater should run after package updates'

set -g test_case repo-replacement
set -g test_pending replacement
set -e test_commands
upall
assert 'contains -- "paru --pacman /usr/local/libexec/upall-pacman --repo -Syu --noconfirm --ask=4" $test_commands' 'declared repository replacement should retry automatically'
assert 'contains -- "paru --pacman /usr/local/libexec/upall-pacman --aur -S --needed --noconfirm --useask --skipreview replacement" $test_commands' 'declared AUR replacement should retry automatically'

set -g test_pending good
for scenario in repo-mirror repo-mirror-then-replacement repo-replacement-then-mirror
    set -g test_case $scenario
    set -e test_commands
    upall >"$test_state/$scenario.log" 2>&1
    set -g mirror_status $status
    assert 'test $mirror_status -eq 0' 'mirror recovery should allow the full run to succeed'
    assert 'grep -q "OK    AUR" "$test_state/$test_case.log"' 'AUR should proceed after mirror recovery'
    assert 'grep -q "repository mirror recovery succeeded" "$__upall_run_dir/repository.log"' 'the recovery transcript should be retained'
    if test "$scenario" = repo-mirror
        assert 'contains -- "sudo -n /usr/local/libexec/upall-pacman --upall-retry-mirrors cdnmirror.com" $test_commands' 'the 404 host should be passed once'
    else
        assert 'contains -- "sudo -n /usr/local/libexec/upall-pacman --upall-retry-mirrors --ask=4 cdnmirror.com" $test_commands' 'the mirror retry should preserve a verified replacement decision'
    end
end

set -g test_case repo-mirror-exhausted
set -e test_commands
upall >"$test_state/$test_case.log" 2>&1
set -g mirror_status $status
assert 'test $mirror_status -eq 1' 'a second mirror failure should still fail the run'
assert 'test (count $test_commands) -eq 2' 'consecutive mirror failures should not retry indefinitely'
assert 'grep -q "other.example" "$test_state/$test_case.log"' 'a failed recovery should surface the last mirror error'
assert 'grep -q "SKIP  AUR" "$test_state/$test_case.log"' 'AUR should be skipped when mirror recovery fails'

set -g test_case optional-refresh
set -g test_pending good
functions -e arch-update
upall >"$test_state/missing-refresh.log" 2>&1
set -g missing_status $status
assert 'test $missing_status -eq 0' 'missing optional Cachy-Update should not fail updates'
assert 'not grep -q "Unknown command" "$test_state/missing-refresh.log"' 'missing optional command should not be executed'
assert 'grep -q "skipping status refresh" "$test_state/missing-refresh.log"' 'missing optional updater should be explained'

function arch-update
    return 1
end
upall >"$test_state/failed-refresh.log" 2>&1
set -g refresh_status $status
assert 'test $refresh_status -eq 1' 'installed updater refresh failure should be reported'
assert 'grep -q "Updates finished with failures: Cachy-Update" "$test_state/failed-refresh.log"' 'failed refresh should not report complete success'

functions -e arch-update
set -g test_case no-aur-updates
upall >"$test_state/no-aur-updates.log" 2>&1
set -g no_updates_status $status
assert 'test $no_updates_status -eq 0' 'empty Paru query with status 1 means no updates, not failure'
assert 'grep -q "No AUR updates available" "$test_state/no-aur-updates.log"' 'empty AUR result should be explained'

set -g test_case aur-query-error
set -e test_desktop_called
upall >"$test_state/aur-query-error.log" 2>&1
set -g query_error_status $status
assert 'test $query_error_status -eq 1' 'AUR query errors must still fail'
assert 'grep -q "could not contact AUR" "$test_state/aur-query-error.log"' 'query diagnostics must be preserved'
assert 'not set -q test_desktop_called' 'desktop deployment should be skipped after package failure'

set -g test_case aur-query-unexpected-status
upall >"$test_state/aur-query-status.log" 2>&1
set -g query_status $status
assert 'test $query_status -eq 1' 'unexpected query exit codes must still fail even without diagnostics'

set -g test_case desktop-failure
set -g test_pending good
upall >"$test_state/desktop-failure.log" 2>&1
set -g desktop_status $status
assert 'test $desktop_status -eq 1' 'desktop updater failure must propagate'
assert 'grep -qF "Updates finished with failures: dotfiles + Atelier" "$test_state/desktop-failure.log"' 'desktop failure should name both checkouts'
assert 'grep -q "DRIFT.*missing sender capability" "$test_state/desktop-failure.log"' 'desktop diagnostics should be visible without opening a log'

for failure in repo-failure repo-retry-failure flatpak-failure
    set -g test_case $failure
    set -e test_desktop_called
    upall >"$test_state/$failure.log" 2>&1
    set -g test_result $status
    assert 'test $test_result -eq 1' 'package failures must fail the run'
    assert 'not set -q test_desktop_called' 'package failures must skip desktop deployment'
    assert 'grep -qF "SKIP  dotfiles + Atelier" "$test_state/$test_case.log"' 'package failure skips both checkouts'
end
assert 'grep -q "retry download failed" "$test_state/repo-retry-failure.log"' 'repository retry diagnostics must use the retry log'
assert 'grep -q "Flatpak remote unavailable" "$test_state/flatpak-failure.log"' 'Flatpak errors must be visible'

set -g test_case quiet-success
upall >"$test_state/quiet-success.log" 2>&1
set -g quiet_result $status
assert 'test $quiet_result -eq 0' 'clean run must succeed'
assert 'not grep -q "noisy" "$test_state/quiet-success.log"' 'successful updater chatter must not reach the terminal'
assert 'grep -q "noisy Flatpak success fixture" "$__upall_run_dir/flatpak.log"' 'successful stage output must remain available'
assert 'grep -q "repository transaction success fixture" "$__upall_run_dir/repository.log"' 'successful package transcript must remain available'
assert 'test (stat -c %a "$__upall_run_dir") = 700' 'run logs must be private'
assert 'grep -q "OK    repository" "$test_state/quiet-success.log"' 'successful stages must be named'
assert 'grep -qF "OK    dotfiles + Atelier" "$test_state/quiet-success.log"' 'successful desktop deployment names both checkouts'
assert 'test -f "$__upall_run_dir/dotfiles.log"' 'keep the existing desktop log path'
mkdir -p "$XDG_CONFIG_HOME/dotfiles"
touch "$XDG_CONFIG_HOME/dotfiles/atelier-plugins.json"
upall >"$test_state/with-plugins.log" 2>&1
assert 'grep -qF "OK    dotfiles + Atelier + plugins" "$test_state/with-plugins.log"' 'name installed plugins in the desktop stage'
assert 'test -f "$__upall_run_dir/dotfiles.log"' 'plugin stage preserves the desktop log path'
rm "$XDG_CONFIG_HOME/dotfiles/atelier-plugins.json"
assert 'not grep -q "WARN.*AUR" "$test_state/quiet-success.log"' 'deferred state must not leak between runs'

# Optional machine-local scripts run independently, without sourcing shell state.
set -g test_case custom
upall >"$test_state/custom-absent.log" 2>&1
set -g custom_absent_status $status
assert 'test $custom_absent_status -eq 0' 'missing custom updater must be harmless'
assert 'grep -q "No machine-local custom updater" "$test_state/custom-absent.log"' 'missing custom updater should be explained'
mkdir -p "$XDG_CONFIG_HOME/upall"
printf 'set -g custom_leaked yes\nprintf "custom-fixture\\n"\nexit 7\n' >"$XDG_CONFIG_HOME/upall/custom.fish"
__upall_custom_update >"$test_state/custom-helper.log" 2>&1
set -g custom_helper_status $status
assert 'test $custom_helper_status -eq 7' 'custom helper must preserve child exit status'
assert 'not set -q custom_leaked' 'custom updater must not modify parent Fish state'
assert 'grep -q custom-fixture "$test_state/custom-helper.log"' 'non-executable custom script at a spaced path should run'
function arch-update
    set -g test_custom_refresh_called yes
end
upall >"$test_state/custom-failure.log" 2>&1
set -g custom_failure_status $status
assert 'test $custom_failure_status -eq 1' 'custom updater failure must fail the summary'
assert 'grep -q "Updates finished with failures: custom" "$test_state/custom-failure.log"' 'custom failure must be named'
assert 'test "$test_custom_refresh_called" = yes' 'status refresh must continue after custom failure'
printf 'printf "custom-success\\n"\n' >"$XDG_CONFIG_HOME/upall/custom.fish"
set -g test_case aur-query-error
upall >"$test_state/custom-after-failure.log" 2>&1
assert 'grep -q "OK    custom" "$test_state/custom-after-failure.log"' 'custom updates are independent of earlier package failures'
assert 'grep -q custom-success "$__upall_run_dir/custom.log"' 'successful custom output should be available in its log'
set -g test_case custom
upall >"$test_state/custom-success.log" 2>&1
set -g custom_success_status $status
assert 'test $custom_success_status -eq 0' 'successful custom updater must allow success'
rm "$XDG_CONFIG_HOME/upall/custom.fish"
ln -s "$test_state/no-such-file" "$XDG_CONFIG_HOME/upall/custom.fish"
__upall_custom_update >"$test_state/custom-broken.log" 2>&1
set -g custom_broken_status $status
assert 'test $custom_broken_status -eq 1' 'broken configured updater must fail, not be silently skipped'
rm "$XDG_CONFIG_HOME/upall/custom.fish"
# Check the default path without consulting the real HOME.
set -gx HOME "$test_state/home"
set -e XDG_CONFIG_HOME
mkdir -p "$HOME/.config/upall"
printf 'printf "default-custom\\n"\n' >"$HOME/.config/upall/custom.fish"
__upall_custom_update >"$test_state/custom-default.log" 2>&1
assert 'grep -q default-custom "$test_state/custom-default.log"' 'default custom path should use HOME/.config'
set -gx XDG_CONFIG_HOME "$test_state/config with spaces"

# Exercise the actual helper only against a disposable fake updater.
mkdir -p "$test_state/checkout"
printf '#!/bin/sh\nprintf "%%s\\n" "desktop-fixture $*" "$ATELIER_DIR"\nexit 7\n' >"$test_state/checkout/update.sh"
chmod +x "$test_state/checkout/update.sh"
set -gx DOTFILES_DIR "$test_state/checkout"
set -gu ATELIER_DIR "$test_state/standalone Atelier"
mkdir -p "$ATELIER_DIR"
__upall_real_desktop_update >"$test_state/desktop-helper.log"
set -g helper_status $status
assert 'test $helper_status -eq 7' 'helper should preserve updater exit status'
assert 'grep -q desktop-fixture "$test_state/desktop-helper.log"' 'helper should run chosen checkout as normal user'
assert 'grep -q -- --non-interactive "$test_state/desktop-helper.log"' 'upall must disable updater prompts'
assert 'grep -qxF "$ATELIER_DIR" "$test_state/desktop-helper.log"' 'forward a Fish-local Atelier checkout override'
set -e ATELIER_DIR
set -e DOTFILES_DIR

mkdir -p "$test_state/checkout/fish/.config/fish/functions"
cp (path resolve (path dirname (status filename))/../.config/fish/functions/upall.fish) "$test_state/checkout/fish/.config/fish/functions/upall.fish"
source "$test_state/checkout/fish/.config/fish/functions/upall.fish"
__upall_desktop_update >"$test_state/desktop-discovery.log"
set -g discovery_status $status
assert 'test $discovery_status -eq 7' 'helper should discover checkout from its own definition without an override'
assert 'grep -q desktop-fixture "$test_state/desktop-discovery.log"' 'discovered updater should execute'
assert 'grep -qxF "$HOME/code/atelier" "$test_state/desktop-discovery.log"' 'default to the standalone Atelier checkout'

rm -rf "$test_state"
