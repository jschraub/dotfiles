# Atelier regression checks

Run from this checkout. Nothing here updates packages, stows configuration,
restarts the shared OpenCode service or enables hardware features.

```sh
python -B scripts/test_atelier.py --list
python -B scripts/test_atelier.py core
python -B scripts/test_atelier.py api
python -B scripts/test_atelier.py ui
python -B scripts/test_atelier.py all --report /tmp/opencode/atelier-results.json
```

## What each tier proves

| Tier | Boundary | Requirements |
| --- | --- | --- |
| `core` | Existing unit and integration tests, including disposable Git repositories/homes for setup and updater safety | Python; individual tests report optional missing tools as skipped |
| `api` | Atelier controller → pinned official client → real OpenCode request validation | Node, OpenCode 2.4.x, installed pinned Atelier client |
| `ui` | Rendered command center and AI panel, keyboard navigation, missing icons, shortcut tabs, contrast checks | Node, Quickshell and its Qt/QML dependencies |

API and UI checks fail if prerequisites are missing or a selected test skips.
Core reports skipped checks individually. A green run means the selected
automated checks passed, not that physical hardware has been tested.
The JSON report records passed counts, failed test IDs, skips and manual gaps.

### API isolation

The API tier starts `opencode serve` on an ephemeral loopback port with a
temporary HOME, XDG directories, database and random password. Its subprocess
environment is allowlisted. It never discovers the user's shared service or
loads their provider credentials, MCP servers or plugins.

The only provider is a dummy queue-only fixture. At the client's prompt boundary,
the harness adds the documented `resume: false` flag. Ask and Work requests still
pass through the real client and server, with their IDs and other generated
fields unchanged. The suite checks that each message is queued exactly once,
that no assistant messages exist, and that output-token counts stay zero.
It explicitly verifies that the old `msgFixture` ID is rejected.

The pinned client normally comes from `./setup.sh ai`. CI installs the lockfile
into a temporary directory and sets `ATELIER_AI_CLIENT` to that `client.mjs`.
The server is terminated after the suite, including on failure.
Only fixture sessions and configuration are created.

### UI isolation

The UI tier uses Qt's offscreen platform and software renderer, with no
Wayland session or real desktop actions. Fake services record actions instead
of changing audio, Bluetooth, power or sessions.

Coverage includes:

- AI and launcher keyboard workflows at 1×, 1.5× and 2×.
- Launcher relevance: exact app names beat incidental control matches, typo and
  acronym matches stay local, power actions receive no typo correction, and
  typing/highlighting never executes anything. JavaScript ranking tests also
  verify stable ties, multiword matching, normalization and oversized queries.
- Built-in and missing native icons without a desktop icon theme. The native AI
  bar test checks the Nerd Font brain glyph's bounds, alignment and actual
  painted pixels, rejecting a zero-width glyph or a window-sized image grab.
- Rejected Ask submissions: visible error, restored draft, cleared busy state,
  no replay on refresh/close.
- A stopped AI bridge and an unavailable OpenCode service.
- AI recovery after offline initialization, malformed replies and bridge exits,
  including restoring a known conversation without replaying a prompt. Missing
  models, live-event disconnects and failed Work submissions remain visible.
- Themed AI dropdowns support keyboard selection without sending. Multiline
  editors use Enter for newlines, Ctrl+Enter to send and keyboard-only outlines.
  A failed Work creation leaves its form available to correct.
- Ask history at 1×, 1.5× and 2×: explicit browsing, archive, retention
  preferences, deletion review/cancellation, expired reviews and disconnects
  without replay. Core tests reject Work/custom-policy/active/child-bearing
  sessions and cover pagination, changed reviews and partial deletion failure.
- The isolated real OpenCode API test exercises archive, restore and reviewed
  leaf deletion, preserving child sessions. It uses only disposable sessions,
  never the user's history, and submits no inference for history operations.
- Desktop update panel at 1×, 1.5× and 2×: opening without a fetch, explicit
  checks, reviewed terminal handoff, keyboard navigation, blocked local edits,
  visible fetch failure, the combined setup action, machine settings, and
  reconnects without replay.
- Fresh audit findings clear only after the fixture's actual state changes.
  The core setup-manager tests cover missing required components, profile
  differences, local overrides, unknown checks, separate package-removal
  approval, protected authentication policies, failed installers, changed
  preferences during review and Matrix package checksum failure.
- Matrix release tests cover package revisions, AUR/GitHub source selection,
  downgrade prevention, explicit signing-key trust, changed AUR metadata and
  failed checks. An isolated generated GPG key verifies a real fixture signature
  and rejects tampering. No package installation or host keyring changes occur.
- Workspace shortcut tabs and text contrast.
- Battery/charging panel at 1×, 1.5× and 2×: reported capabilities, no changes on
  open/focus, explicit profile selection, reviewed charge-limit handoff,
  unavailable desktop batteries, duplicate guards and disconnects without replay.
- Core AirPlay protocol fixtures cover stable Doubletake upgrades, required CLI
  flags, socket ownership, startup response validation, PIN/password transport
  and audio-only receiver filtering. Real AirPlay capture is not run.
- Command pins use isolated account-local persistence. Rendered keyboard tests
  cover pin/unpin, ordering and reconnect without replay at 1×, 1.5× and 2×.
- Display controls use fake compositor responses, the actual Lua rule adapter
  with a fake `hl` API, and a recording rendered helper. Review/cancel/apply,
  last-display protection, hotplug and disconnect safety are covered. No real
  modeset, docking or lid/power-policy change is run.
- Desktop health uses fake setup/service/compositor/disk queries and a rendered
  recording helper. Required-package drift, unknown checks, stale snapshots,
  failed refresh, invalid replies and reconnect never become claimed health or
  automatic repairs.
- Shared controls at 1×, 1.5× and 2× cover keyboard versus mouse focus,
  dropdown selection without execution, Escape without closing the panel,
  popup-aware Tab traversal and accessible empty-state descriptions.
- Fake notification cards at 1×, 1.5× and 2× check missing/broken image fallback,
  local PNG/file-URI icons and pixels in the actual header. They do not own the
  notification service. Private-bus protocol checks cover icon-only replacement.
  Thunar-style missing content icons also check whole-card pixels, collapsed
  image space, compact/full cards and valid-to-missing image replacements.
  Private-bus checks confirm named `image-path` hints reach that content path.
- Update-panel checks cover the compact summary and keyboard information toggle
  at 1×, 1.5× and 2×. The native menu regression loads 60 fake audit components
  after opening, scrolls to the end and back, and checks that actions stay visible:
  `ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_updates_menu.py -v`.
  This test requires Wayland and never runs the real update helper.
- Updater/setup fixtures allow generated Python bytecode only when the matching
  Stow ignore policy also excludes it from deployment. Real GNU Stow tests use
  disposable homes. Bytecode is never deleted and ignored secrets still block.

Native PanelWindow tests need a Wayland compositor. They are not silently
substituted with an offscreen window. Run existing opt-in checks locally:

```sh
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_power.py -v
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_services.py -v
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_sharing.py -k SharingUiTest -v
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_accessibility.py -v
```

These use temporary fixture panels, not real power actions.

The existing native all-panels smoke test also opens update, display and health
panels without fetching, deploying or changing outputs. Health runs its read-only
checks. The native workspace/bar fixture also verifies the AI button sits after
Applications and opens the AI panel on that bar's output without submitting:

```sh
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_gui.py -k test_all_panels_load -v
```

## CI and machine-local checks

`.github/workflows/atelier-regression.yml` runs all three tiers in an Arch
container against OpenCode 2.4.1 and 2.4.2. It installs the official pinned client,
uses no provider credentials and uploads the JSON coverage report. The workflow
needs its first GitHub run before CI success can be claimed.

Tests exercise both `mini-mecha` and `oki-mecha` configuration fixtures. They
do not turn CI into either physical machine. On each machine, also run:

```sh
# Use that machine's existing profile, never the other machine's profile.
./check-setup.sh --machine mini-mecha hyprland quickshell ai ghostty fish thunar zed opencode theme
```

Use `--machine oki-mecha` on the desktop. Keep visual inspection, native panel
placement, suspend/resume, charging, docking, real audio/Bluetooth, casting,
authentication, TPM recovery and screen-reader checks separate.
Real model inference and web research remain explicit manual tests.
