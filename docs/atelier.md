# Atelier: a cohesive Quickshell desktop

Atelier replaces the collection of separately styled desktop menus with one
QML shell. The direction is intentionally not a copy of the previous Catppuccin
configuration: neutral graphite surfaces, light-gray text, vivid amber accents,
Inter typography, compact controls, and consistent 12px panel offsets. Styles
are semantic tokens generated into `quickshell/.config/quickshell/atelier/Theme.qml`
from `theme/palette.json`. See [desktop-wide theme setup](theme.md) for the shared
application palette, installer, backups and other-machine deployment.

See the [accessibility pass](accessibility.md) for panel keyboard shortcuts,
focus/scroll behavior, contrast checks, enlarged rendering, reduced motion and
the remaining manual assistive-technology checks.

The right side runs left-to-right as **Media → Tray → Keep awake → Battery →
Connectivity → Sound → Date/time → Notifications → separator → Power**, with
conditional media/tray/battery entries, compact 4px gaps between groups and tighter spacing within
them. Buttons size to their content with 10px padding on each side. Content reserves
space for both the font advance and visible glyph bounds, so fallback icons are
visually centered without overflowing the content area. Volume and clock retain
tabular digits but have no reserved widths. Connectivity is a single icon for
wired, wireless, VPN protection or disconnection; full connection/IP/VPN details
remain in its hint and panel. Inactive
icons are subdued, with accents reserved for active connections, protection,
keep-awake, DND/notifications, charging and low battery. Cast lives in the
Connectivity panel rather than taking permanent bar space. Bluetooth also lives
there, with on/off/connected status and access to its full device manager.

The Applications button centers its grid icon and caption independently by
visible glyph bounds, avoiding fallback-font baseline drift while retaining equal
side padding. Hyprland window borders use the same 1px width as menu control
outlines; active/inactive window colors are unchanged.
The left side is **Applications → AI icon → separator → workspaces**. The icon-only AI button opens the
Ask/Work panel on that bar's output. It never submits a prompt on open.
The AI icon is the Nerd Font brain glyph (`nf-md-brain`), rendered and sized as
text just like Keep awake. It has no visible AI label or SVG image dependency.
Command-center AI entries use the same brain glyph.
Shared dropdowns, focus and empty-state conventions are documented in
[UI consistency](ui-consistency.md).

## Install and start

Regression commands and their limits are documented in [testing.md](testing.md).

Run from this checkout, as your normal user:

```sh
./setup.sh quickshell
desktop-shell start
```

Installation asks for package-manager authorization and stows the shared helpers
and Quickshell configuration. It does not restart the live desktop or uninstall
anything. Atelier is now the only desktop UI and starts at the next Hyprland login.
It also installs Inter and a desktop-entry terminal helper;
the stowed `~/.config/xdg-terminals.list` selects Ghostty for terminal apps.
Existing conflicting real files are backed up by the normal setup machinery.

`desktop-shell start` (also `activate`) is idempotent: it preserves a healthy live
shell, starts a missing one, and checks notification ownership without D-Bus
activation. Failure reports an error; there is no alternate desktop. Menu shortcuts
attempt native recovery if the shell has crashed. `desktop-shell preview` is only
available when no Atelier instance is running and does not claim notifications;
its controls still perform real actions. Quit preview with Ctrl+C before starting.
The real bar is at the **top**; utility panels open consistently underneath its
right edge on the clicked output. Launchers/reference/power panels open centered
on the focused or clicked output. Menus dismiss with Escape or an outside click.

## Retire the previous desktop

After validating the native desktop on each machine, run from a terminal:

```sh
./scripts/cleanup-atelier.sh
```

The three-stage wizard checks shell/wallpaper/authentication/notification health,
previews and confirms removal of **Waybar, SwayNC, Wofi, wlogout, Fuzzel, Hyprpaper
and polkit-gnome**, then removes only this checkout's retired symlinks and owned
runtime mask. Pacman uses `-R`, never recursive dependency/orphan removal or
dependency bypass. Sudo reads the password directly in your terminal. Foreign
links, real configs, persistent service policy and core backends are preserved.
On another machine, update/stow the new setup and start a fresh session first so
the native-only polkit supervisor has replaced the old fallback supervisor.
The old setup entries, UI assets, rollback mode and fallback watchers are retired.

**Retained, not fallbacks:** Blueman supplies pairing/PIN dialogs; pavucontrol
supplies per-app routing, profiles and ports; gnome-network-displays supplies
casting. Removing them would remove features that Atelier still delegates.

## Controls and parity

| Entry point | Behavior |
| --- | --- |
| Super+Space / Applications button | Unified command center for installed apps, desktop-entry app actions and Atelier controls. Enter acts; Alt+P opens the panel or reveals a file. Explicit `? query` web search, `= expression` calculator, `! question` / `!work` AI, and `@ filename` / `@. filename` home-file search. AI uses OpenCode for both Ask and Work. Arrow keys select, Alt+Right opens app/file actions, Esc returns/closes. No implicit web/AI requests or shell evaluation. See [command center](command-center.md) and [AI](ai.md). |
| AI button, immediately after Applications | Opens AI Ask and Work on the clicked output. No prompt submission or inference on open. |
| Command center → Desktop health | Current read-only setup, service, compositor and free-space checks. Timestamped snapshots, explicit unknown/stale states, and navigation without repairs. See [health](health.md). |
| Super+F1 / command center → Keyboard shortcuts | Desktop plus current-workspace application tabs, opening on the previously focused app. Ghostty configuration and detected workspace-local terminal-tool references. All installed searches available profiles for open or closed apps/tools; uninstalled tools are hidden. Source-labelled shortcuts, category/search filtering, Ctrl+Tab tab cycling, and Arrow/PageUp/PageDown scrolling. Reference only, never executes shortcuts. See [shortcut profiles and detection limits](hyprland-keybindings.md). |
| Super+V | Searchable RAM-only clipboard picker for text and PNGs, larger selected-image previews, explicit text-truncation details, keyboard selection, copy/delete, pause, clear and optional expiry. Copy never automatically pastes. Source-marked sensitive offers are skipped; unmarked secrets can still be remembered. See [clipboard privacy and limits](clipboard.md). |
| Super+Ctrl+S / Connectivity → Screen sharing | Native AirPlay controls via optional Doubletake, with discovery, private pairing, encoder choices, status and Stop. Miracast/Chromecast delegate to owned Network Displays without forcing an AMD driver. See [casting setup and NVIDIA validation](casting.md). |
| Workspace buttons | Selected: amber number, amber outline and raised background. Occupied but unselected: amber number only; empty: muted number. Occupancy uses the compositor's actual window count on that output, not merely a workspace record. Hover/keyboard-focus cues remain; hints show window counts. Compact padding keeps numbers centered and multi-digit labels expand instead of clipping. Bars follow output creation/removal. |
| Volume in the bar | Always-visible volume/mute state; hovering and scrolling adjusts five percentage points per notch; click opens the 0–100% slider and mute. Scrolling the slider uses the same steps; right-click or Advanced opens pavucontrol. Unavailable state is explicit. |
| Network | Wi-Fi/Ethernet connection/IP, cached SSID list, signal/security/saved state, rescan, Wi-Fi on/off, masked password entry, captive-portal sign-in, advanced nmtui. Height follows content rather than filling a large empty panel. |
| VPN | Protected indicator when active; launching Proton dismisses Connectivity and the app remains responsible for Proton connections. Ordinary persistent NM VPNs can be connected/disconnected in place when Proton is absent. |
| Audio devices & microphone | Native PipeWire discovery and default output/input selection, microphone volume/mute; advanced routing remains in pavucontrol. |
| Bluetooth (inside Connectivity) | Adapter on/off, discovery with owned-scan cleanup, paired-device connections and battery/status. Advanced / Pair opens Blueman for pairing/PIN workflows; never auto-pairs/trusts devices. |
| Media & tray | Native MPRIS playback/player controls and StatusNotifier activation/nested DBusMenu menus. Bar controls appear only when players/items exist. |
| Hardware keys / OSD | Volume/microphone/brightness helpers work without the shell; OSDs appear only after explicit controls, never polling or automatic idle dimming. |
| Cast (inside Connectivity) | Launches gnome-network-displays with the existing AMD VA-API override. |
| Keep-awake cup | Reuses the session-scoped logind inhibitor; survives shell reload/restart and permits manual suspend. |
| Battery | Capacity, charging state and critical color when a battery exists; hidden on desktops without batteries. |
| Clock | Date/time and month calendar with navigation, selection and Today. Compact clock/network labels on narrower outputs. |
| Notifications | Top-right toasts, notification center/history, actions, images, replacement IDs, expiration, transient notifications, clear/dismiss and DND. Bell is outlined with empty history, filled when history has notifications, and crossed out in DND. Right-click toggles DND; critical notifications bypass it. |
| Super+Delete / power button | Lock receives initial keyboard focus. Arrow keys navigate the 2×2 grid; Tab cycles and Enter/Space activates. Green L/E/R/S shortcuts immediately run lock/logout/restart/shutdown and close the menu, with no confirmation step. A opens Advanced options for one-shot firmware setup or bootloader-menu reboots. Escape closes without acting. Lock still calls the shared Hyprlock wrapper; logout restores displays before ending the session. |

Notification history is bounded to 100 entries and is in memory for the running
shell. Active notifications survive QML reload through Quickshell's tracking;
expired history and DND do not persist across a full shell restart. Inline reply,
notification body HTML/hyperlinks and action icons are intentionally not
advertised. Notification text is rendered as plain text.
Notification app icons use the sender's installed theme icon or local image when
available. Missing names, unreadable files and unsupported images fall back to a
Nerd Font bell, never Quickshell's magenta missing-icon placeholder. An icon-only
notification replacement refreshes the snapshot without changing its actions.
Content images are checked separately, including theme-icon URLs supplied by
senders such as Thunar. Missing or unreadable content images are omitted without
an empty image slot; notification text, actions and valid images remain intact.

### Advanced boot options

Press **Super+Delete**, then **A** for Advanced options:

- **B: Reboot to UEFI / BIOS settings.** Uses `systemctl reboot --firmware-setup`.
  For a USB installer or rescue drive, choose the firmware's Boot Override
  option where available. This is firmware setup, not a universal direct
  boot-device picker.
- **M: Show bootloader menu once.** Uses
  `systemctl reboot --boot-loader-menu=0`. Limine shows its configured boot
  entries for one boot and waits for you to select one.
  It does not automatically discover arbitrary USB boot media.
- **Esc:** return to the main power actions. Press **Esc** again to close the panel.

The submenu focuses its first available boot card after capability checks.
While checks are pending, or when neither action is available, Back receives
focus instead. Escape navigates back one level and does not auto-repeat.
Unsupported or
unauthorized options stay disabled with an explanation. Opening it performs
read-only logind capability queries and does not set any boot flags. Selecting
an available action submits it immediately, without another confirmation.
System policy can still require authentication through the native polkit agent.
Capability is checked again before execution; requests are serialized and a
pending request disables other power actions.

The panel waits for the command result so authorization cancellation and
inhibitor failures remain visible. It never adds sudo/polkit permissions,
forces past inhibitors, falls back to a plain restart, or automatically retries
a reboot after losing its connection. If a command fails after setting a
one-shot flag, the next manual reboot can still honor that flag; failure does
not prove the one-shot request was cleared.

For instant normal boots, `update-limine.sh` sets `timeout: 0` in
`/boot/limine.conf`. To apply just the timeout on an existing installation,
open `sudoedit /boot/limine.conf` and set `timeout: 0` above the first menu
entry. The **M** action overrides that setting for the next boot only.

Tests never run real reboot requests:

```sh
python -B -m unittest discover -s tests -p test_advanced_power.py -v
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_power.py -v
```

Real firmware setup, one-shot menu display and the following normal boot must
be verified manually on each machine when a reboot is convenient.

## What remains unchanged

Native login/locking replacements are available through the explicit staged
[Atelier access-screen migration](atelier-access.md). They are not activated by
desktop-shell cleanup or ordinary Quickshell setup.

Hyprland and its machine-specific GPU/monitor rules, Hypridle, Hyprlock/PAM and
optional fingerprint handling, the polkit service, gnome-keyring,
NetworkManager/Proton, BlueZ, PipeWire/WirePlumber, screenshots, portals, Miracast,
greetd/ReGreet, terminals and file manager remain in place. No root-owned
authentication, greeter, idle/suspend or networking policies are replaced.

An explicit [oo7/TPM migration](keyring.md) replaces GNOME Keyring's Secret
Service role and retires its unused PKCS#11 integration after checking for known
consumers. Ordinary desktop setup does not select or provision a new keyring provider.

Quickshell renders each machine's configured wallpaper only after decoding the
image; Hyprpaper and its watcher are removed. See [wallpapers](wallpapers.md).
Native authentication runs in a separate `auth.qml` process. `desktop-polkit`
restarts crashed/unregistered native agents, with no GNOME-agent fallback.
Responses go directly to polkit, never backend, argv, IPC or logs. Authentication
fails closed while the agent is unavailable. There is no password-response IPC.

`lid-display.sh` keeps its real lid/DRM reconciliation, startup safety guard and
greeter handoff. The obsolete Waybar reload section is removed; Atelier follows
`Quickshell.screens` without restarting the shell.

The inhibitor now lives at `~/.local/bin/dotfiles-keep-awake.sh`, provided by
`hyprland-common`, independent of the shell process.

## Structure and maintenance

- `shell.qml`: state/IPC coordination and shell-owned backend lifetime.
- `Bar.qml`, `MenuWindow.qml`: output-aware surfaces and placement.
- `BarControls.qml`: compact, content-sized right-side controls and state styling.
- Feature panels: independently styled QML components; no fake Wofi rows/markup.
- `VolumeWheel.qml`: shared wheel input for the audio button and slider. Small
  angle/pixel deltas accumulate; relative volume commands avoid stale UI readings.
  Audio operations are queued in input order in the adapter, and slider dragging
  and ordinary button clicks remain available through the wheel-only overlay.
- `Theme.qml`, `Label.qml`, `ActionButton.qml`, `SearchField.qml`: shared visuals.
- `NotificationService.qml`: native freedesktop notification service and policy.
- `backend.py`: allowlisted JSON-lines adapter for Gio, Lua Hyprland IPC, nmcli,
  wpctl and the existing inhibitor. Hyprland socket events update focus/workspaces
  promptly; slower system status is refreshed separately on a two-second cadence
  and after control actions. Passwords pass over stdin, never argv or logs.
- `shortcut_context.py`, `shortcut_profiles.json`: read-only workspace shortcut
  snapshots, configuration-derived Ghostty/OpenCode references, bounded
  terminal-process discovery, and data-only user profiles. Raw window titles,
  terminal contents, arguments and environments are not included in snapshots.
- `DesktopServices.qml`: native PipeWire, BlueZ, MPRIS and tray discovery.
- `hyprland-common/.local/bin/desktop-shell`: idempotent native lifecycle and
  menu-triggered recovery; startup failures are explicit.
- `desktop-polkit`: session-locked native agent supervision and registration checks.
- `desktop-control`: serialized hardware-key actions and manual-only OSD events.

Dependencies are declared under `quickshell` in `setup.sh`; a versioned package
check requires Quickshell >=0.3.2. NetworkManager/BlueZ must already be configured
as the machine's service backends; this installer does not silently enable new
system services or change network management on an existing installation.

Inspect state/logs:

```sh
desktop-shell mode
qs ipc -c atelier call shell status
qs log -c atelier
./check-setup.sh quickshell hyprland
```

The audit checks files/packages, not live feature or hardware behavior.
After changing QML, Quickshell reloads it automatically. Backend restarts are
shell-owned; the keep-awake inhibitor is deliberately not shell-owned.

## Verification

```sh
python -B -m unittest discover -s tests
ATELIER_GUI_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_gui.py -v
ATELIER_NOTIFICATION_TESTS=1 python -B -m unittest discover -s tests -p test_atelier_notifications.py -v
```

GUI smoke tests temporarily open a bottom preview bar and each panel but never
activate the desktop or change system settings. The hover regression briefly
moves the pointer over a temporary test button, verifies its hint stays below the
button rather than following the pointer, and restores the pointer afterward.
Hints use native Quickshell popup surfaces with an 8px gap below the button, a
600ms delay, wrapped text, and screen-edge adjustment. Notification integration uses a
**private D-Bus session** and never takes the real notification name from SwayNC.
Both support `ATELIER_QS_BINARY` for an isolated Quickshell binary.

The audio wheel regression uses real Qt mouse-wheel events over the production
button/slider with a fake backend. It checks individual and rapid steps, bounds,
precision deltas, touchpad-delta accumulation, slider input geometry, click-through
and dragging without touching real audio. Backend tests separately cover relative
`wpctl` commands, ordered audio execution and draining work before adapter shutdown.

Automated coverage includes fake-device audio/Bluetooth/auth controls, native
MPRIS/tray/nested-menu integration on a private bus, wallpaper readiness, native
agent retry and retirement ownership checks. Native polkit cancellation has also
been exercised live without credentials or privileged execution. The user approved
the manual spot-check list before retirement; automation does not change real
volume/pairing/power state. Validate a fresh login after cleanup on each machine.

One tested API edge: v0.3.2's `Notification.expireTimeout` returns protocol
**milliseconds**, despite its online documentation saying seconds. The private
D-Bus replacement/expiration test protects against that mismatch on upgrades.

See [migration audit](../research/quickshell-setup-audit.md) and
[upstream capability notes](../research/quickshell-capabilities.md) for the original
scope and source evidence.
