# Atelier improvement order

Agreed order:

1. Regression coverage (#8): native OpenCode API validation, rendered Quickshell
   behavior, setup/update safety, repeatable runner and CI.
2. Safer desktop updates (#7): installed revision, available changes, explicit
   setup follow-ups and post-update checks.
3. Laptop controls (#6): battery/charging capabilities, power profiles, docking
   and displays without replacing machine-specific settings.
4. AI status and actionable errors (#1).
5. Ask history management (#2).
6. Desktop health panel (#3).
7. Consistent menus, dropdowns, focus and empty states (#4).
8. Command-center ranking, pinning and typo matching (#5).

Preserve authentication policy, machine-local secrets and hardware settings.
No automatic destructive actions or automatic resubmission of AI requests.
Keep hardware checks explicitly untested until verified on the relevant machine.

## Regression coverage

The command and coverage boundaries are documented in [testing.md](testing.md).
The API suite uses a disposable real server without inference. The UI suite is
offscreen and does not replace native Wayland or physical laptop validation.
CI still needs verification on GitHub; mini-mecha needs its own local run.

## Update visibility

`./update.sh --status` and `--status --json` now expose the checkout revision,
last verified deployment, cached incoming paths, blockers and explicit AI/Thunar
setup follow-ups. They do not fetch, deploy or write success records.
The command center now opens a native Desktop updates panel. Cached reads,
explicit fetches and the reviewed Ghostty deployment flow are separate actions.
The panel shows the last recorded checks and polls cached status only while an
update is active and visible. Worker reconnects never replay actions.
Copied AI runtime/default-file deployment remains an explicit setup follow-up.

## Battery controls

The bar battery opens a capability-driven panel for health, estimates, power
profiles and reviewed kernel charge-limit presets. See [battery.md](battery.md).
Unsupported hardware stays read-only. No charge policy or power-management
service is replaced. Fixture and rendered-UI coverage does not qualify physical
charging, reboot persistence, docking or display hotplug.

## Command-center relevance

Search now scores names, aliases, keywords and descriptions separately instead
of putting every control ahead of apps. It supports conservative typo/acronym
matching and stable ties without storing query or launch history. Immediate
power actions retain literal matching only. See [command-ranking.md](command-ranking.md).
Explicit account-local pins now cover apps, desktop actions, panels and mode
shortcuts. Pin order leads empty results and breaks equal-relevance ties without
overriding search relevance. Dynamic controls and user queries stay unpinnable.
Removed entries remain disabled and removable. See [command-ranking.md](command-ranking.md).

## Docking and displays

The command center now opens a capability-aware display panel with current
outputs, modes, scale, positioning, lid and external-power state. Enable/disable,
mode, scale and relative placement changes require Review then Apply and verified
readback. Changes are session-only. The narrow Lua adapter preserves registered
HDR/ICC/monitor defaults and existing lid/hotplug policy. Mirrored layouts are
read-only. See [displays.md](displays.md). Physical docking, lid/suspend behavior
and real modesets remain machine-local checks.

## AI status and recovery

The AI panel now distinguishes bridge/service failures, stale catalogs, live
updates and missing models. Refresh reconnects without replaying requests,
restores known Ask sessions, and preserves unsent Ask/Work drafts. Shared
dropdown/editor styling and multiline instructions follow the desktop palette
and keyboard-focus policy. See [ai.md](ai.md). Provider inference and real
authentication flows remain machine-local checks.

## Ask history management

History browsing, archive/restore and reviewed permanent deletion use OpenCode
sessions directly. Retention is configurable and defaults to keep forever.
Cleanup is explicit, scoped to loaded old Ask conversations, and never runs on
open, refresh or preference save. Core, rendered-UI and isolated real-API tests
cover the safety boundaries. See [ai.md](ai.md#managing-ask-history).

## Desktop health

A read-only health panel combines the current desired-state setup audit with
compositor, audio/portal service, failed-user-unit and disk-space checks.
Failures and unverified checks lead the default view. Snapshots are timestamped
and become stale on age, failure or disconnect. Navigation never runs a repair.
Hardware, authentication and inference remain unverified. See [health.md](health.md).

## UI consistency

Shared empty states now distinguish unavailable services, disabled radios and
empty/search results. Inputs, dropdowns, list rows and editors use the same
keyboard-only one-pixel focus convention. Dropdown Escape/Tab handling stays
inside the popup; editors traverse the panel with Tab/Shift+Tab. Setup and health
share semantic status labels. Rendered tests cover 1×, 1.5× and 2×.
See [ui-consistency.md](ui-consistency.md).
