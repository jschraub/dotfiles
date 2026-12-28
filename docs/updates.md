# Routine desktop updates

## Atelier panel

Open **Super+Space**, search **Desktop updates**, and press Enter. Or run:

```sh
desktop-shell toggle updates
```

- Opening the panel or **Refresh** (`Alt+R`) audits installed state and
  reads cached repository metadata. It never fetches or applies changes.
- **Check for updates** (`Alt+C`) explicitly fetches `origin` for dotfiles,
  standalone Atelier and any managed plugins, then checks
  Matrix Studio's package sources on machines where Matrix is selected. It never pulls,
  installs, deploys or writes a successful-deployment record. Git authentication
  is non-interactive and the fetch is bounded; failures are not retried.
- **Review update…** (`Alt+U`) opens a dedicated Ghostty window running
  the existing interactive updater. Review its plan and approve any package or
  root-owned authentication-file refresh there. Initial login/keyring migrations
   and app removal are never part of this action. After the desktop updater
   succeeds, it offers any cached Matrix Studio update for approval.
- The default view shows update availability, setup drift and the unverified-check
  count. The information button (`Alt+I`) reveals revisions, component checks,
  diagnostic findings and machine settings. Details scroll independently while
  action buttons remain visible. Review buttons appear only when work is detected.
- **Review setup…** (`Alt+S`) opens the complete detected repair plan
  in Ghostty. Existing setup handlers run only after approval. Refreshing the
  existing native login/lock bundle and removing explicitly retired packages
  each require separate approval. Removal uses `pacman -R`, never recursive
  dependency cleanup. Unrelated packages and foreign configuration are kept.
- **Machine settings…** (`Alt+M`, with information expanded) opens the account-local profile in the editor.
  Save changes and reaudit. It does not install anything.
- Local edits, conflicting profiles, unrelated history and concurrent updates
  are not overridden. The backend revalidates before launching the terminal.

The worker starts lazily and stays separate from the desktop-control backend.
Only an open update terminal or active deployment triggers periodic cached
status reads while the panel is visible. Disconnects never replay actions.
Closing the panel does not terminate an update terminal.

`atelier-profiles.json` defines shared defaults and machine overrides.
`$XDG_CONFIG_HOME/atelier/machine.json` (normally `~/.config/atelier/machine.json`)
overrides component choices and the explicit retired-package list for this account:

```json
{
  "version": 1,
  "machine": "mini-mecha",
  "components": { "matrix": true, "gaming": false }
}
```

Every setup registry item has a choice. `true` requires and audits the component,
including when it has never been installed. `false` leaves it unselected, without
removing it. `"preserve"` audits an existing selection without opting into new
authentication policies or optional integrations. Conflicting hostname, profile
and installed machine links block setup instead of switching machines.

Findings are `DRIFT` or `UNKNOWN`. Unknown checks remain unverified and do not
trigger blind reinstallation. Successful commands and source-content receipts
do not establish setup health. A fresh audit must confirm a repair. Hardware,
TPM recovery and other machine-local checks remain explicit verification work.

## Matrix Studio updates

Matrix Studio is required on `mini-mecha`, not `oki-mecha`. **Check for updates**
queries `jschraub/fw16-ledmatrix`'s latest stable GitHub release and the
`fw16-ledmatrix` AUR package. A newer version or package revision flags `DRIFT`
even if the currently installed files match. **Review and update…** or
**Review and apply setup…** installs the reviewed update. A fresh package query
must confirm it before the finding clears.

`"matrix_source": "auto"` selects the newest stable package, preferring AUR on
equal versions. A lagging AUR recipe does not hold back a newer signed GitHub
release. Set `"matrix_source": "aur"` or `"github"` in machine settings to pin a
source. Changed source preferences require another explicit check. Opening or
reauditing the panel never contacts either source.

GitHub packages require SHA256 and a valid detached signature from pinned primary
key `E690112A479B5E66E2871D0B0BC74A502CD91654`. Verification uses an isolated GPG
keyring. First-time pacman key import/trust requires separate approval. Key
rotation, invalid signatures and mismatched package identities block installation.
GitHub access uses the existing authenticated `gh` CLI.

AUR updates use interactive `yay -S --needed -- fw16-ledmatrix`, with separate
approval to review/build community-maintained code. No `--noconfirm`, blanket
upgrade or forced fallback is used. Version/maintainer/upstream changes since the
check require another review. Pacman's signature policy is never disabled.
Neither path starts/restarts daemons, migrates prototype ownership or downgrades
a newer installed package. Running processes keep their current binaries until
explicitly restarted. Stop/close Matrix processes before upgrading when required
by the upstream package guide.

A reviewed local artifact remains an override:
`"matrix_package": {"path": "/absolute/package.pkg.tar.zst",
"sha256": "<64 lowercase hex characters>"}`. This disables remote Matrix checks.
The obsolete upstream `install.sh` is never used by the setup plan.

## Update policy

Favor the newest stable releases and fix forward. Snapshots, backup creation and
rollback plans are not prerequisites for updates. Existing installer preservation
of foreign files, credentials and machine-specific configuration remains intact.
Privileged changes, removals and security-policy changes still require approval.

The terminal keeps the updater's
output visible until Enter is pressed. If updated updater code asks for a rerun,
close that terminal and select **Review and update…** again.
No failed deployment or cancelled approval advances the success record.

## Terminal commands

After initial setup, run as your normal desktop user:

```sh
cd ~/dotfiles
./update.sh --status   # revisions, cached incoming changes, explicit setup follow-ups
./update.sh --status --json  # same inspection for tooling
./update.sh --dry-run  # local plan, generated-theme/config checks, Stow simulation
./update.sh --check    # also audit the installed configuration
./update.sh            # review, fetch/fast-forward, review the plan, apply and audit
./update.sh --non-interactive  # routine updates without confirmation/authentication prompts
```

`--status` distinguishes the checkout revision from the last **verified**
deployment. Linked files can auto-reload after a pull, before setup and audits
have completed. The status command never calls that a verified deployment.
The report tracks each repository separately. `atelier_revision`,
`atelier_last_verified_revision` and `atelier_remote` describe the standalone
checkout. Its local and incoming file lists are separate from the dotfiles lists.
An incoming Atelier commit alone makes **Review update…** available.
Managed plugin checkouts also report `plugins_revision`,
`plugins_last_verified_revision` and `plugins_remote`. Plugin-only changes
offer the same review.
It reads cached `origin/main` metadata only, does not fetch, and reports local
edits or profile conflicts as blockers without changing them.
AI runtime and Thunar setup changes include explicit manual setup commands.
Those commands are suggestions for review, never executed by status inspection.
If preflight prevents reading the deployment record, the result says it is
unknown rather than claiming no record exists. JSON inspection exits successfully
when it can produce a report; inspect `blockers` before offering update actions.

After deployment, the existing updater validates configuration, checks the live
shell where available, and audits the installed scope before recording success.
New success records include a timestamp and individual results for configuration,
the installed-scope audit, Hyprland runtime and Quickshell health. Checks unavailable
outside a graphical session are recorded as `not-tested`, not passed.
Hardware/authentication checks remain manual. See [testing.md](testing.md) for
the regression suite and its coverage limits.

`upall` runs **dotfiles + Atelier** (plus managed plugins) as one stage after repository/AUR/Flatpak
updates, before refreshing Cachy-Update. `update.sh` checks both origins even
when dotfiles has no incoming commits. Fish passes `ATELIER_DIR` (default
`~/code/atelier`) and keeps the combined log in `dotfiles.log`.
It passes `--non-interactive`, skipping routine confirmations
and disabling subprocess stdin and Git/SSH authentication prompts. If new
dependencies or a root-owned authentication refresh are required, it stops with
instructions to run `./update.sh` interactively; it never grants unattended
approval for privileged changes. A package-update failure skips desktop deployment; a desktop-update
failure is included in `upall`'s final failure summary. Deferred individual AUR
builds retain their existing behavior. The checkout is discovered from the linked
Fish function, or overridden with `DOTFILES_DIR`. The checkout-owned updater is
**never** run through the passwordless package gate; that policy is unchanged.

`upall` keeps successful command output off the terminal. It prints the stage
currently running, then a final table with `OK`, `FAIL`, `WARN` and `SKIP` rows.
`OK` means the command succeeded, including when nothing needed updating.
Failures include a bounded diagnostic excerpt, the stage exit status and a log
path. Skipped stages include the reason. Deferred AUR packages are named as
`WARN` and the run is labelled incomplete, never fully successful. They still
return zero unless another stage fails, preserving the existing fix-forward
policy. Other failures return nonzero.

Every run gets a private directory under
`${XDG_STATE_HOME:-$HOME/.local/state}/upall/run-*`, with separate stage logs
including successful output. Failed package transcripts are also retained under
the same `upall` state directory. The printed path belongs to that invocation,
not a mutable “latest” log. Logs are not automatically deleted. Treat custom
updater output as sensitive and redact it before sharing logs.

## Machine-local custom updaters

After the desktop-update step, `upall` looks for:

```text
${XDG_CONFIG_HOME:-$HOME/.config}/upall/custom.fish
```

If absent, the step is skipped. If present, it runs as the current user in a
separate `fish --no-config` process. It is not sourced into your interactive
shell, needs no executable bit, and does not run during Fish startup. A broken
symlink, unreadable script or nonzero exit is reported as `custom` in the final
failure summary. Custom updates still run after earlier updater failures, and
Cachy-Update's final refresh still runs if the custom script fails.

This file lives **outside the Stow packages**. Do not add it under
`fish/.config`: its commands belong to one machine, not every machine that uses
these dotfiles. Machines without custom software do not need the file. Hooks can
use a custom `XDG_CONFIG_HOME` even though the desktop updater itself requires
the standard layout.

Write ordinary Fish commands, check whether their software is installed, and
track failures so later commands still run:

```fish
set -l failed 0
if test -x "$HOME/.local/bin/some-app-updater"
    "$HOME/.local/bin/some-app-updater"
    or set failed 1
end
# More independent updater commands can follow.
exit $failed
```

The hook inherits exported environment variables but does not load Fish config
or interactive aliases/functions. Use explicit command paths when needed. It
runs with normal user privileges; do not place untrusted scripts here.

`examples/upall-custom.fish` provides an AC:Unreal example. Copy it into
the machine-local path only on machines where you want it. It:

- Skips machines without the managed `~/Games/AsheronsCall` installation.
- Skips a running `ACUnreal` process without killing anything.
- Runs the existing checksum-verified updater once for both Player and Buffbot.
- Uses no sudo and leaves client profiles, HD DATs and Steam entries in place.

The example is a direct update command with installation/process guards, not a
second installer. The AC installer handles root refusal, validation and locks.
A missing updater checkout, busy installer, race or download/hash/installation
error is a real failure, not a silent skip. The current `ac-jars` updater also
updates existing official Plugin Manager packages after v166+ binary updates.
That logic belongs to the application updater, not this Fish hook. Missing/manual
plugins and permission changes still need Plugin Manager review. The local script
does not enable optional features or start clients.

Run the custom step alone with:

```sh
fish --no-config ~/.config/upall/custom.fish
```

## Safety and scope

- Requires an existing Atelier desktop with its Hyprland and theme configuration
  linked to this checkout. This is not a replacement for `setup.sh` or the native
  login/lock activation wizard.
- Detects `mini-mecha` / `oki-mecha` using the installed profile and hostname.
  `--machine` / `HYPR_MACHINE` can identify a renamed host, but cannot silently
  replace a different installed/recognized machine profile.
- Requires clean tracked files on `main` tracking `origin/main`. Never resets,
  stashes, switches branches, force-pulls, or discards local changes. Untracked
  files are retained; untracked/ignored files inside managed Stow source packages
   block an update because they could accidentally be installed. The exception
   is the explicit Stow ignore policy: `__pycache__/`, `*.pyc` and `*.pyo` are
   excluded from both preflight and Stow simulation/deployment, matching setup.
   These generated files are left untouched. Other Git-ignored files, including
   credentials and backups, still block if Stow could install them.
- Fetches only after approval, then allows only a fast-forward to `origin/main`.
  Ahead/diverged local branches stop for manual resolution. Pulling linked files
  can itself trigger application auto-reloads; the confirmation says so.
- Standalone Atelier must already be checked out at `~/code/atelier` or
  `$ATELIER_DIR`, on clean `main` tracking `origin/main`. For an older desktop
  without this checkout, run `./install-atelier.sh --ensure-checkout` first.
  Independent changes to either repository trigger a new plan. The installer
  receives the reviewed Atelier commit via `--revision` and skips its own pull.
  The repository fast-forwards are separate operations. If one succeeds and a later
  step stops, resolve the blocker and rerun.
- `--check` and `--dry-run` do not fetch, install, reload, acquire an update lock,
  or write a success record. They describe **the current checkout**, not unseen
  remote changes; the displayed origin status is cached. They run read-only
  configuration validators and Stow simulation. `--check` exits unsuccessfully
  on drift or unexpected unknown checks.
- Custom `XDG_CONFIG_HOME` layouts are deliberately refused because the existing
  Stow packages target `~/.config`.

The installed scope is detected from owned links: Hyprland, Quickshell, Ghostty,
Fish, backgrounds, avatars, Zed, OpenCode, and the shared theme. Only items already
installed are refreshed. The first successful run reconciles these once.
A legacy record without an Atelier revision triggers one shell reconciliation.
Changes under Atelier's `ai/` or to `install.sh` also invalidate the AI setup
receipt. The installed runtime is audited separately. Later
runs select changes since this checkout/machine's last successful revision.
Package requirements are read from the existing `setup.sh` registry on every run;
`pacman -T` respects providers and version constraints. Missing requirements use
`paru`/`yay`, or `sudo pacman`, with normal package-manager confirmation. No full
system upgrade or orphan/removal operation is performed by `update.sh` itself.
Non-interactive mode defers missing dependencies instead of invoking a package manager.

Optional [casting](casting.md) is also tracked after `./setup.sh casting` installs
its marker. Routine updates do not add it to machines where it was never selected.

Before restowing, GNU Stow simulates the operation. Conflicting real/foreign
configuration stops the update; the updater does not adopt or replace it. The
existing application-theme/editor installers preserve unrelated settings and
back up managed settings they change. Theme updates can refresh managed appearance
preferences; they do not rerun Nautilus customization. Fish changes are restowed
without bootstrapping/updating Fisher or Tide. Changed plugin lists are reported
for manual review. External skills, Matrix, console/system installers and old
login/lock activation are not executed; changed bootstrap/policy scripts are
reported as manual follow-ups.

## Optional Atelier plugins

Once the current Atelier host is installed, run:

```sh
./setup.sh plugins
./check-setup.sh --verbose plugins
./update.sh
```

Use `./setup.sh quickshell plugins` on a fresh machine. The plugin item is
excluded from `all`. Selecting it opts this account into updating executable
code from [atelier-plugins](https://github.com/jschraub/atelier-plugins) through
`upall`. The installed checkout is `$XDG_DATA_HOME/atelier/plugins` (default
`~/.local/share/atelier/plugins`), separate from any development clone. Setup
can adopt a clean clone of the expected repository at this location. It refuses
foreign files, other remotes and local changes. The account marker lives in
`~/.config/dotfiles/atelier-plugins.json`.

With no existing `plugins` key, setup selects **Keep Awake and Weather**.
The interactive prompt accepts a nearby town's `latitude,longitude` in decimal
degrees. Enter skips the location. Weather stays offline until configured.
Only the weather provider sends the coordinates to Open-Meteo. Setup and audit
never request forecasts. To configure later, set the `weather` entry's
`settings.latitude` and `settings.longitude` to numbers in
`~/.config/atelier/config.json`. `settings.unit` accepts `C` or `F`.
Existing plugin arrays (including `[]`), order, location and other preferences
are preserved. Open **Plugins** in the command center and press **Alt+R**
after installation. **Weather → Settings** lets you change coordinates and
units. The manager applies saved changes immediately and retains disabled
plugin preferences in `disabledPlugins`.

Codex usage stays disabled by default. If enabled separately, the normal audit
checks CLI availability. `./check-setup.sh plugins --check-codex` explicitly
runs `codex login status` and reports only whether it recognizes a ChatGPT
login. It never starts login, runs inference or fetches quota.

The next successful `./update.sh` records the installed plugin commit alongside
dotfiles and Atelier. Routine updates validate incoming plugin entry points
before fast-forwarding. A failed audit leaves the last verified record intact.
The managed checkout must stay clean. `upall` does not clone missing plugins
or rewrite preferences. Restore a missing checkout with `./setup.sh plugins`.

## Native authentication updates

The updater compares the staged root-owned login/lock UI, PAM and public assets
with the current sources even when the checkout was pulled manually. If they
differ, it lists destinations and asks **separately** before using sudo to stage
the bundle with `install_access.py --account ...`. Differing existing files are
backed up by that installer. Unknown/local PAM modifications are refused rather
than silently overwritten; a repository PAM change can be staged only when the
installed policy matches the last verified **Atelier** commit for the same
checkout and machine, with Access included in the passing audit. A legacy record
or an audit without Access cannot authorize replacement of a differing policy.
The updater checks the sources and destinations again after approval. Changes
to the greetd PAM route require manual review outside routine deployment.

This never selects a locker/greeter, reruns authentication enrollment, restarts
greetd, unlocks, logs out, or reboots. The existing installer refuses installation
while any native lock owns the shared bundle. If staging is declined/fails, no
success revision is recorded. Non-interactive mode defers a required refresh
without invoking sudo. Finish the update later; do not bypass the check.
After a bundle update, test password/fingerprint unlock, output coverage, resume
and a fresh login yourself. Unmigrated machines keep their existing selection.

## Validation, performance, and recovery

Generated themes and Hyprland configuration must validate. Necessary Hyprland
reloads are followed by a config-error check, and a graphical session's Quickshell
health is checked without killing/restarting it. The complete installed-scope
audit must have no drift. Only documented manual unknowns (visual appearance,
real authentication, upstream Fish plugin versions) are accepted as follow-ups;
unexpected unavailable/read-error checks stop success.

A no-source-change run skips restowing, theme/editor installation and privileged
bundle refresh when copies match. The full read-only installed-scope audit took
about **2.1 seconds on oki-mecha** during development; network fetches, missing
dependencies and actual changed-theme installation add time. No benchmark claims
are made for mini-mecha yet.

Success is recorded atomically under
`${XDG_STATE_HOME:-~/.local/state}/atelier/updates/`, keyed by machine and checkout.
An exclusive lock prevents concurrent updater runs for that checkout/machine.
Failures do not advance the revision. There is no automatic rollback: a fetch may
have advanced the checkout and earlier approved actions may have completed.
Resolve the reported issue and rerun; the old baseline keeps those changes in the
plan. Corrupt/unrelated state records stop instead of being silently replaced.

If the pull updates the updater or its imported implementation, it stops before
installation and asks you to rerun `./update.sh` in a fresh process. This avoids
applying a new checkout with an old in-memory planner.

Tests use disposable repositories/homes and fake OS commands; they do not update
the real desktop or packages:

```sh
python3 -B -m unittest discover -s tests -p test_desktop_update.py
fish --no-config fish/tests/upall.fish
python3 -B -m unittest discover -s tests -p test_custom_updater.py
```
