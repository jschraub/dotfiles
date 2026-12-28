# Checking setup drift

For routine updates on an already-installed desktop, use [`./update.sh`](docs/updates.md)
or `upall`. Its `--check` and `--dry-run` modes remain read-only; `setup.sh` stays
the initial-installation interface.

Run as your normal user, not with sudo:

```sh
./check-setup.sh                       # default expectations; optional Matrix excluded
./check-setup.sh hyprland quickshell fish tty greetd pam upall
./check-setup.sh --verbose tty greetd  # include successful checks
./check-setup.sh --machine mini-mecha hyprland
./check-setup.sh --list
./check-setup.sh theme                 # shared palette + installed appearance
./check-setup.sh zed                   # editor package, launcher, theme and text/plain default
./check-setup.sh plugins               # managed plugin files and local preferences
./check-setup.sh plugins --check-codex # explicit, redacted Codex CLI login check
```

The default audit is read-only: no installations, repairs, network requests, authentication
prompts, credential lookups, service restarts, or sleep/lock actions. It does not
print file contents or secrets. It requires Python 3 and Bash; package checks use
Arch's `pacman`. Missing query tools or inaccessible files are reported explicitly.

The optional `plugins` item joins the default audit after `./setup.sh plugins`.
It checks the expected checkout, cached upstream, installed host links, manifests,
executable permissions, Python syntax and QML syntax when Qt 6 `qmlformat` is
available. The validator prefers `/usr/lib/qt6/bin/qmlformat` over tools on
`PATH` because Qt 5 cannot parse all of Atelier's QML.
It never launches a plugin. Missing weather coordinates or a missing Codex CLI
for an enabled quota widget are reported as `UNKNOWN` and do not block the
desktop deployment record. `--check-codex` explicitly permits the CLI to inspect
login state. Its raw output is suppressed. See [plugin setup](docs/updates.md#optional-atelier-plugins).

## What is intended?

The baseline is **this checkout's current files**, not a snapshot of the machine's
first install. Uncommitted edits are part of that baseline. Stowed files point into
the checkout, so editing one already changes the installed file: that is not drift
between disk and the checkout. Use `git diff` to see changes from the last commit.

Package names, optional-item flags, and Stow packages come from the `setup.sh` registry. The machine's
Hyprland profile is inferred from its hostname or selected with `--machine` /
`HYPR_MACHINE`. The setup menu does not record past selections: the default audit
checks default items, so absent gaming/apps may be reported as drift. Matrix hardware
is explicitly optional and excluded from both `setup.sh all` and default audits;
request `matrix` by name only on machines that use it. Pass
the same item names you selected during setup to restrict it. `pam` and `upall`
add checks for the separate system installers.

## Coverage

- Declared packages must be installed; exact package versions are not pinned.
  Atelier's `quickshell` item requires Quickshell >=0.3.2 and checks its QML,
  desktop-entry terminal preference, and declared backend/UI dependencies. Setup
  installation does not restart a live session. Atelier is the sole UI; old
  Waybar/Wofi/wlogout setup and fallback paths are retired. Hyprland setup also
  installs/stows Atelier for native authentication and wallpaper support.
  See [Atelier setup and retirement](docs/atelier.md). Matrix remains opt-in.
- Each file in selected Stow packages must resolve to this checkout with matching
  contents. An identical independent copy is still drift (it will not track edits).
  Extra local files and generated state are deliberately ignored.
- Greetd/ReGreet configs, greeter PAM and assets are compared with installer sources;
  the greeter Lua launch command is covered by the full config comparison. Greetd's
  persistent service enablement and key config permissions are checked. Static
  configs and `/etc/greetd` must be root:root; only ReGreet state/log directories
  are greeter-owned. A root-owned file inside a greeter-writable directory is
  not sufficient protection, so the directory itself is checked too.
- TTY font and Fish source hook, Hyprlock PAM, installed upall gate and generated
  sudoers policy are checked. The root-only sudoers policy will normally be UNKNOWN
  without elevated access; the audit never attempts sudo itself.
- Nautilus settings are queried with `gsettings get`, never `set`.
- `theme` is included by default. Its audit checks generated palette drift,
  GTK3/4/VS Code theme assets, GTK dark/amber preferences, existing OpenCode/VS Code
  theme selections and browser stylesheet links. Exact runtime rendering remains
  UNKNOWN. See [portable theme setup](docs/theme.md).
- Fisher/Tide presence and external Matrix/skills checkout layout are checked.
  Moving upstream versions, delegated Matrix installation, plugin runtime behavior,
  credentials, and firmware are **not** fully verifiable from this repo and are
  explicitly UNKNOWN. The script does not fetch upstream repositories.

This is an installation/configuration audit, not a hardware or security scan, and
does not prove that live processes have reloaded files or that suspend/resume works.
When changing an installer's system-file mappings or generated settings, update the
corresponding checks in `scripts/check_setup.py` and its tests too.

## Results

- `OK`: checked expectation matches.
- `DRIFT`: missing or different configuration, package, link, or checked metadata.
- `UNKNOWN`: not verifiable with current access/tools or not pinned by the installer.

Exit code **0** means all selected checks match, **1** means drift exists, and **2**
means no drift was found but some checks are incomplete (also used for CLI errors).
Review each difference before choosing an installer; intentional customizations are
not necessarily mistakes. In particular, never automatically overwrite PAM or
sudoers settings based only on an audit result.
