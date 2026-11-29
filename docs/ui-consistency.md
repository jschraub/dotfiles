# Atelier control and empty-state conventions

Shared controls retain graphite surfaces, amber selection/focus, semantic
green/red statuses and green keyboard hints. No authentication window or
machine-specific policy is changed by this desktop consistency pass.

- Buttons and list rows use a one-pixel amber keyboard focus ring. Search,
  dropdown and multiline input fields keep their neutral one-pixel border and
  turn it amber only for keyboard focus. Mouse focus alone does not add amber.
  Selection remains distinct from focus.
- Dropdowns use the shared graphite popup and option rows, with accessible
  option names and explicit selection state. **Alt+Down** opens a focused
  dropdown. Arrows highlight; Enter selects. Escape closes the dropdown without
  closing its panel. Tab or Shift+Tab closes it and returns focus to the selector;
  the next Tab traverses the panel. Panel shortcuts do not steal those keys
  while a dropdown is open.
- Multiline editors use Tab/Shift+Tab to traverse the active panel. Enter still
  inserts a newline. AI submission remains Ctrl+Enter, never focus or selection.
- Empty lists use a shared named title and explanatory detail, with wrapping
  plain text. Missing services, disabled radios, searches with no matches and
  genuinely empty histories are separate states. Discovery remains an explicit
  Scan/Rescan/Find action.
- Setup and health statuses share **OK**, **Needs attention**, **Unverified**,
  **Stale** and **Not applicable** labels. Unknown checks do not become green
  because no exception was shown.

The shared states cover the launcher, network/Bluetooth, audio devices, media,
tray menus, notifications, clipboard and sharing panels. Clipboard payloads
remain in their private service; changing the preview's editor styling does not
copy, publish or persist contents.

Rendered control tests exercise focus reasons, dropdown selection/cancellation,
Tab/Shift+Tab and accessible empty-state text at 1×, 1.5× and 2×. Native
Wayland checks remain separate for placement, focus scrolling and screen-reader
qualification.
