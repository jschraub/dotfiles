# Battery and charging

Click the bar's battery percentage or search **Battery and charging** in the
command center. `desktop-shell toggle battery` opens the same panel.

The panel reads all system batteries, external-power status, capacity relative to
design capacity, cycle counts and charge/discharge rates when the kernel exposes
them. Peripheral and absent batteries are excluded. Missing metrics say
unavailable. Time estimates use matching energy/power or charge/current units,
account for the current charge target, and remain estimates.

## Explicit controls

- Power profiles come from `powerprofilesctl`. Only currently supported profiles
  are offered. Choosing one invokes the existing service and rereads its active
  profile. Existing policy and authorization remain in place. No competing
  power-management daemon is installed, enabled or disabled.
- Charge-limit presets appear only when the battery exposes a readable
  `charge_control_end_threshold`. Presets are 60%, 80% and 100%, constrained by
  any existing start threshold. The current setting is never changed on open.
- Activating a preset opens Ghostty with the old and proposed limit. Approval
  and interactive sudo are required. Only a validated battery threshold path and
  the selected numeric preset reach `tee`. A fresh readback must confirm the
  change. Driver refusal and cancelled authorization do not trigger retries.
- Only one charge-limit review can run at a time. Disconnects do not replay
  profile changes or reopen terminals. Refresh after an error to inspect actual
  settings before acting again.

No firmware defaults, startup scripts, TLP settings, AC/battery automation,
suspend settings or machine-specific configuration are replaced. Threshold
persistence across reboot depends on firmware and driver behavior. A driver
without this interface remains read-only; no vendor-specific EC commands are
guessed.

Capability polling runs every 15 seconds only while the panel is open. The bar
continues using its existing lightweight sysfs status probe.

## Verification

`tests/test_battery.py` uses disposable sysfs fixtures and recording commands.
`tests/test_battery_gui.py` renders the real service/panel with a recording worker
at 1×, 1.5× and 2×. They cover unsupported hardware, estimates, profile readback,
charge approval/cancellation, changed settings during review, duplicate action
guards and failed/disconnected services.

Physical charging, firmware persistence, real power-profile switching, docking,
suspend/resume and laptop thermal behavior remain machine-local checks. The
automated suites do not write host power settings.
