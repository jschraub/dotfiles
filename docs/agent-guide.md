# Task-specific agent guidance

Read only the sections relevant to the task. Repository-wide safety boundaries
remain in [AGENTS.md](../AGENTS.md).

## Code changes: locate the boundary

- **Atelier desktop UI, lifecycle helpers, Access, AI bridge, and Casting UI**
  live in the standalone repository `jschraub/atelier` (`~/code/atelier`).
  Dotfiles fetches and delegates to it via `install-atelier.sh` and configures it
  via `~/.config/atelier/theme.json` and `~/.config/atelier/config.json`.
- `hyprland-common/` and `hyprland-{mini,oki}-mecha/`: shared and machine profiles.
- `setup.sh`, `install-atelier.sh`, `scripts/`, `*-setup/`: installation, audits,
  Atelier update/health providers, and update tooling.
  `atelier-profiles.json` defines component defaults; preserve local overrides.
- `theme/palette.json`: shared cross-app color source; see the theme workflow below.
- `tests/`: disposable integration fixtures for setup, updates, audits, theming,
  Hyprland Lua loading, keyring, and Atelier integration/migration.

## Theme changes

Before changing colors or terminal/editor appearance, read [theme.md](theme.md).
Edit `theme/palette.json` and regenerate with `scripts/render_theme.py`, not by
editing generated palettes. This emits `atelier-theme/.config/atelier/theme.json`
for Atelier alongside Hyprland, Ghostty, Fish, GTK, Zed, Claude, VS Code, browser,
and ReGreet themes. Verify with `python -B scripts/render_theme.py --check`.

## Component behavior and privacy

Read the relevant document before changing these boundaries:

| Area | Required reference |
| --- | --- |
| Hyprland keybindings | [hyprland-keybindings.md](hyprland-keybindings.md) |
| Hyprlock PAM & fingerprint | [hyprlock-auth.md](hyprlock-auth.md) |
| Keyring / oo7 / TPM | [keyring.md](keyring.md) |
| Thunar file manager | [thunar.md](thunar.md) |
| Zed editor | [zed.md](zed.md) |

## Setup, updates and audits

Before changing installation or deployment, read [updates.md](updates.md).
For drift/health checks, also read [SETUP-AUDIT.md](../SETUP-AUDIT.md).

Updates should fix forward. Preserve existing installer safeguards without
requiring a new backup/rollback workflow as a prerequisite.
Audits report installed reality, not receipts. Keep unknown, stale and missing
capabilities distinct from success; source changes alone do not prove setup.

## Verification for code and behavior changes

For bugs, reproduce with a failing test at the real caller boundary before fixing.
Run:

```sh
python -B scripts/render_theme.py --check
python -B -m unittest discover -s tests -v
```

Hardware and real authentication remain explicitly unverified until manually tested.

## GitHub issue relationships

When organizing issues, record parent/child and blocking relationships through
GitHub's native relationship APIs. Prose links alone are not sufficient.
