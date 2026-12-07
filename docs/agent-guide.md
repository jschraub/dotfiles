# Task-specific agent guidance

Read only the sections relevant to the task. Repository-wide safety boundaries
remain in [AGENTS.md](../AGENTS.md).

## Code changes: locate the boundary

- `quickshell/.config/quickshell/atelier/`: QML UI and separate service helpers.
  Keep privileged operations and external protocols out of presentation code.
- `hyprland-common/` and `hyprland-{mini,oki}-mecha/`: shared and machine profiles.
- `setup.sh`, `scripts/`, `*-setup/`: installation, audits and update tooling.
  `atelier-profiles.json` defines component defaults; preserve local overrides.
- `theme/palette.json`: shared color source; see the theme workflow below.
- `tests/`: disposable integration fixtures and rendered UI regressions.

For desktop structure and behavior, read [atelier.md](atelier.md). Legacy
Waybar/Wofi/wlogout assets are not the current desktop.

## UI and theme changes

Before changing controls, layout or focus, read
[ui-consistency.md](ui-consistency.md) and [accessibility.md](accessibility.md).
Keep primary views concise, with diagnostics behind an information toggle.
Bound scroll areas and keep actions reachable after asynchronous loading.
For AI icon conventions and notification fallback behavior, read the relevant
sections of [atelier.md](atelier.md).

For notification image bugs, check both header icons and content images.
A provider can paint a missing-icon checkerboard while reporting `Image.Ready`;
verify lookup and painted pixels, not status alone.

Before changing colors or terminal/editor appearance, read [theme.md](theme.md).
Edit `theme/palette.json` and regenerate with `scripts/render_theme.py`, not by
editing generated palettes. Verify with `python -B scripts/render_theme.py --check`.

## Component behavior and privacy

Read the relevant document before changing these boundaries:

| Area | Required reference |
| --- | --- |
| Clipboard capture, history or copying | [clipboard.md](clipboard.md) |
| AI sessions, context, model selection or submission | [ai.md](ai.md) |
| Casting, discovery, pairing or stream lifecycle | [casting.md](casting.md) |
| Login, locking, PAM or fingerprint behavior | [atelier-access.md](atelier-access.md) |

Preserve clipboard RAM-only history, sensitive-source exclusions and pause state.
Notification harvesting is not an implicit feature of an integration.
Discovery requires explicit selection before pairing or connecting.

## Setup, updates and audits

Before changing installation or deployment, read [updates.md](updates.md).
For drift/health checks, also read [SETUP-AUDIT.md](../SETUP-AUDIT.md).

Updates should fix forward. Preserve existing installer safeguards without
requiring a new backup/rollback workflow as a prerequisite.
Audits report installed reality, not receipts. Keep unknown, stale and missing
capabilities distinct from success; source changes alone do not prove setup.

## Verification for code and behavior changes

For bugs, reproduce with a failing test at the real caller boundary before fixing.
Run targeted tests, then `python -B scripts/test_atelier.py core`, `api`, `ui`,
or `all`, according to the affected boundary.

Read [testing.md](testing.md) for prerequisites, fixture isolation and opt-in
native tests. Test UI changes at 1×, 1.5× and 2×, including painted pixels/bounds
for visual failures. Browser/offscreen checks do not prove native Wayland focus,
placement or scrolling. Hardware and real authentication remain explicitly
unverified until manually tested.

## GitHub issue relationships

When organizing issues, record parent/child and blocking relationships through
GitHub's native relationship APIs. Prose links alone are not sufficient.
