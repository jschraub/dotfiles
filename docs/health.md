# Desktop health

Open **Desktop health** from the command center, or run
`desktop-shell toggle health`. Opening runs read-only checks. **Refresh health**
or **Alt+R** runs them again. There is no unattended polling of the setup audit.

The panel combines:

- The existing desired-state audit of actual packages, linked/copied files and
  selected machine components. Missing required components remain findings even
  when a setup receipt says an installer ran successfully. Matrix requirements
  still differ between mini-mecha and oki-mecha.
- Configuration errors reported by the running Hyprland compositor.
- Current PipeWire, PipeWire-Pulse, WirePlumber and portal user-service states.
- The count of failed user units.
- Free space on the filesystem containing the home directory. Below 2 GiB or
  5% is reported as needing attention.

**Needs attention** means a detected failure or drift. **Unverified** means a
query failed, an on-demand portal is inactive, or a check needs a human. **OK**
applies only to that specific package/file/service check. Service activity is
not proof of working audio, casting, charging, docking, authentication or AI
inference. Those checks remain explicitly unverified.

The default view shows failures and unverified checks. **All checks** includes
matching checks. Each result has a label and an explanation. Relevant panel
buttons navigate only; setup repairs, display changes and AI requests still need
their own explicit activation and approval.

## Freshness and privacy

Results have a completion timestamp and become **Stale** after sixty seconds.
A helper disconnect, failed refresh or invalid response marks the previous
snapshot stale without hiding its findings. Reconnect performs only a new
read-only check. Counts are recomputed from the returned findings, not a
claimed health flag.

The helper exposes only a `status` operation. It does not install, remove,
repair, restart/reset services, fetch release metadata or ask for sudo. The
Matrix release comparison uses the existing cache. It does not read credentials,
provider sessions, clipboard history or journal contents. Compositor error text
and arbitrary failed-service descriptions are not collected. Inspect those
locally with `hyprctl configerrors` and `systemctl --user --failed`.

The setup audit needs a linked checkout and can take up to two minutes. Missing
tools, unreadable files and incomplete audits are unverified, never silently
healthy. There is no saved health receipt or automatic cleanup.

Core tests use fake setup/systemd/compositor/disk responses. Rendered tests use
a recording helper at 1×, 1.5× and 2×, including stale data, invalid replies,
failed refresh, disconnects, filtering and navigation without repairs.
