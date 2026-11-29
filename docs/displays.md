# Docking and displays

Open **Docking and displays** from the command center, or run
`desktop-shell toggle displays`. The panel reads current Hyprland outputs,
advertised modes, refresh, scale, position, HDR/color state, lid state and
reported external power. Connected external outputs are evidence of a display
connection, not proof of a particular dock model or working USB/network devices.

## Reviewed session changes

Choose a connected output, then review one change:

- Enable or disable that output. The last usable display cannot be disabled.
- Choose an advertised resolution/refresh mode.
- Choose a scale preset compatible with the pixel dimensions.
- Place it right, left, above or below another active output. Placement uses
  transformed logical dimensions, including fractional scale.

Selection, typing and focus do not change displays. **Review** prepares a
description. **Apply reviewed change** activates it once. Cancel discards it.
The helper checks the full topology and lid/power state again before applying,
then guards output identity and geometry inside the compositor. A hotplug or
stale review requires a new review. Readback must match before success is shown.
Refresh and reconnect never reapply a request.

These are session-only changes. No monitor/GPU config files, authentication
settings, services or power policies are written. There is no automatic
layout-on-dock, restore, or rollback operation. Existing lid, resume and hotplug
rules remain authoritative and can supersede a session change. Open the lid
before enabling or changing an internal panel. Mirrored layouts are read-only;
manage mirroring through the existing Hyprland configuration.

## Lua adapter and activation

This setup uses Hyprland's Lua parser. It rejects `hyprctl keyword monitor`.
The panel uses the narrow `atelier_display_controls.apply` adapter instead.
The adapter registers the existing shared and mini-mecha monitor definitions
without changing their values. When a runtime change first specializes the
shared catch-all, it carries across the complete registered default rule,
including HDR, bit depth and ICC configuration. Later changes patch only the
requested field, preserving the exact rule and lid-script changes.

Keep custom monitor definitions registered with
`atelier_display_controls.configure({...})`, rather than bypassing the adapter
with `hl.monitor({...})`. This is how it knows the complete configured policy,
including fields that Hyprland's monitor JSON does not expose. Runtime lid
enable/disable patches remain direct `hl.monitor` calls.

Deploy/restow `hyprland-common`, the machine profile and `quickshell` through
the normal reviewed setup/update flow. Reload the managed Hyprland config and
Atelier when not presenting, then wait ten seconds. No reload is performed by
opening the panel. Without the adapter the panel stays read-only and explains
the missing capability. The ten-second guard avoids modesets during compositor
startup, matching the existing lid helper's startup safeguard.

### Missing `display_controls` after pulling

Existing stow symlinks follow checkout changes immediately. A newly added file
does not get its own link until the package is restowed. Pulling the new
`common.lua` before that step caused `module 'display_controls' not found`.

The shared config now tolerates a missing adapter and loads the normal machine
monitor rules directly. Runtime display controls stay read-only. Actual errors
inside an installed adapter are still reported, not hidden.

On the affected machine, run from your checkout when not presenting:

```sh
stow --target="$HOME" --restow hyprland-common
hyprctl reload
hyprctl configerrors
```

This links the shared package and explicitly reloads Hyprland. It does not
install packages or switch machine profiles. Do not use `stow --adopt` or
overwrite conflicts. If stow reports a conflict, stop and review the affected
path. Wait ten seconds after reload before applying display changes.

Upstream contract: Hyprland
[`hl.monitor` and exact-rule inheritance, v0.57.2](https://github.com/hyprwm/Hyprland/blob/v0.57.2/src/config/lua/bindings/LuaBindingsConfigRules.cpp),
[`HL.Monitor` properties](https://github.com/hyprwm/Hyprland/blob/v0.57.2/src/config/lua/objects/LuaMonitor.cpp).

## Verification boundaries

Core tests use fake compositor responses and the actual Lua adapter with a fake
`hl` API. Rendered tests use a recording helper at 1×, 1.5× and 2×, covering
review/cancel/apply, read-only capabilities, hotplug, duplicate activation,
failure and disconnect without replay. They do not modeset real displays.

On each machine, manually verify connection/removal, scaled/rotated placement,
mode/scale readback, HDR preservation, bars/panel placement, lid close/open and
suspend/resume. mini-mecha needs both laptop-only and docked checks. Physical
dock behavior and reboot persistence are not qualified by fixture tests.
