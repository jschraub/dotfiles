# Atelier command center

Press **Super+Space**. Plain text searches installed applications, their advertised
actions and Atelier's own panels. Words can match different parts of a result,
so `Zen private` finds **Zen Browser: New Private Window**. Matching direct
controls rank above their panels. Within each result type, exact names/aliases
and name prefixes rank first. No-match queries stay local and do nothing on Enter.

Panel results include Wi-Fi/network, Bluetooth, sound, audio devices, sharing,
keyboard shortcuts, clipboard, notifications, media, calendar, power, tray, AI and
desktop updates. Opening **Desktop updates** only reads cached status. Network
checking and reviewed deployment require separate explicit actions.
See [updates.md](updates.md).
Rows labelled **Panel** open the existing panels without taking an action.
Rows labelled **Control** apply settings directly. Session actions are labelled
**Immediate** and run on activation, without a confirmation step.

## Keyboard navigation

| Key | Action |
| --- | --- |
| Up / Down | Select previous / next result. Typing can stay in the search field. |
| Enter | Run the selected control/action, open the selected app/panel, search the web in web mode, or copy the calculated result. |
| Alt+P | Open the selected control's panel, or reveal a selected file in Thunar. |
| Alt+Right | Open the selected app/file's action submenu. The `›` button does the same. |
| Esc / Alt+Left | Return from an app/file submenu. Esc at the top level closes the launcher. |
| Ctrl+L | Focus and select the search field. |
| Alt+W | Enter explicit web-search mode (`? `). |
| Alt+C | Enter explicit calculator mode (`= `). |
| Alt+I | Enter explicit AI mode (`! `). |
| Alt+F | Enter explicit file-search mode (`@ `). |
| Alt+H | Include/exclude hidden entries in file mode, updating `@` / `@.`. |
| Alt+R | Rebuild the file index in the current scope. |
| Tab / Shift+Tab | Move keyboard focus between visible controls. |

App actions come from installed desktop entries. Gio handles their native
activation, including Exec/DBus behavior. They are not executable labels or
commands assembled from search text. Zen advertises a private **window**, not a
separate private-tab action. Apps without advertised actions have no submenu.

## Controls first, panels second

Typing an action does not run it. Highlighting an action does not run it.
Press Enter or click the main result to activate it. Empty queries never offer
direct controls, so opening the launcher does not preselect shutdown or reboot.

| Query examples | Default action |
| --- | --- |
| `volume`, `volume up`, `volume down` | Raise/lower output volume by 5%. Bare `volume` selects volume up. |
| `volume 40%`, `set volume to 40` | Set output volume to 40%, without changing mute. |
| `mic volume 25%` | Set microphone level to 25%, without changing mute. |
| `mute`, `unmute`, `mic mute`, `mic unmute` | Apply an explicit output/microphone mute state. |
| `sound`, `microphone` | Offer mute or unmute according to the current state. |
| `wifi`, `wifi on`, `wifi off` | Offer the opposite radio state, or explicitly enable/disable it. |
| `bluetooth`, `bluetooth on`, `bluetooth off` | Change Bluetooth power. Multiple adapters are named separately. |
| A saved network or paired Bluetooth device name | Connect/disconnect that saved profile or paired device. |
| An audio-device name | Set the default output/input for new streams. |
| `media`, `play`, `pause`, `next`, `previous` | Control the playing MPRIS player, or the first available player. Unsupported actions are marked unavailable. |
| `quiet`, `quiet on`, `quiet off`, `dnd` | Change notification quiet mode. Critical notifications remain visible. |
| `keep awake` | Toggle idle-sleep inhibition. Manual suspend remains available. |
| `lock`, `logout`, `sleep`, `reboot`, `shutdown` | Immediately lock, log out, suspend, reboot or shut down on activation. |

To inspect rather than act, use Alt+P, click **Panel**, or search `volume panel`,
`bluetooth panel`, `shutdown panel`, etc. Disabled controls keep their panel path
available. Advanced one-shot boot actions and pairing/PIN entry stay in their
existing panels. Direct volume commands accept whole percentages from 0 to 100;
invalid values are marked unavailable rather than silently clamped.

Known-network discovery reads saved NetworkManager profiles when the launcher
opens. It does not scan, connect or ask for passwords while typing. Missing
credentials require the existing network panel or settings tool. If Proton VPN
is installed, the VPN command opens Proton's own manager instead of bypassing
its credential/connection management. Bluetooth discovery and pairing are never
automatic; only paired, unblocked devices are directly connectable.

Controls reuse Atelier's existing system adapter, PipeWire, Bluetooth, MPRIS and
notification objects. There is no command-text execution, new daemon or new
authentication policy. Audio writes share the existing ordered audio queue.
Backend requests have acknowledgement IDs, duplicate activation is blocked
while pending, and native Bluetooth changes are observed with a bounded timeout.
Failures stay visible. Power requests have no forced/fallback command or automatic
retry. An unavailable backend never queues a power action for later.

## Explicit web search

Type `? fish shell documentation`, then press Enter. Alternatively, choose
**Web search** or press Alt+W. Typing alone never makes an online request.
There are no online suggestions or launcher query-history files.

The backend resolves the current default HTTPS browser at activation time.
For Zen, Firefox, LibreWolf and Waterfox, it passes the entire query as one
argument to the browser's `--search` interface. The browser chooses its own
profile and configured search provider. With Zen configured for DuckDuckGo,
that means DuckDuckGo, without embedding its URL in Atelier.

Other browsers remain usable as apps, but web-search mode reports that their
default-provider interface is unsupported. It never silently substitutes a search
engine or browser. Change the browser's own settings to change the provider.
Queries are passed as process arguments, so local process inspection can see them.
The browser and search provider retain their own history/privacy policies.

## Local calculator

Type `= (24 + 6) / 3`, `= sqrt(144)` or `= 2^10`. Results appear after a short
debounce. Enter copies the result to the Wayland clipboard and closes the panel.
Errors stay in the result row. Editing invalidates pending replies immediately,
so an older expression cannot overwrite the current result.

Supported syntax:

- Arithmetic: `+`, `-`, `*`, `/`, `//`, `%`, `**` and `^` (exponentiation).
- Parentheses, decimal/scientific numbers, and constants `pi`, `e`, `tau`.
- Functions: `sqrt`, `sin`, `cos`, `tan`, `log`, `log10`, `floor`, `ceil`,
  `abs`, `round`, `min`, `max`. Angles are in radians.

This is a bounded arithmetic parser, not Python evaluation, a shell, a symbolic
equation solver or a unit converter. Input is limited to 256 characters, bounded
AST size/depth, exponents from -100 to 100, and finite real results up to
`1e100` in magnitude. Floating-point results display up to 12 significant digits.
No services or packages beyond the existing Quickshell/Python/Gio/wl-copy setup
are added for calculations.

## AI Ask and Work

`!` opens Ask. `! question`, then Enter, starts a new OpenCode-backed question.
`!work` opens long-lived work sessions, and `!work dotfiles` filters by title or
project. The provider/model and configured web-access policy are visible before sending.
Typing never starts inference. ChatGPT website handoffs are not used.

Ask owns no second history store: conversations persist in OpenCode, with a
neutral location and explicit tool permissions. Ask can search/fetch when needed,
with web access enabled by default and configurable in Settings. Work keeps existing
project permissions. See [AI setup, web-access settings and keyboard controls](ai.md).

## Fuzzy home-file search

Use `@ invoice` to search filenames and paths anywhere below your home directory.
Normal searches skip every dot-prefixed file and directory, including their
descendants. Use `@. ssh config` or **Alt+H** to include them. Hidden visibility
resets on close, and the hidden index is discarded.

The search never reads file contents, follows directory symlinks or searches
outside home. A symlink's own name can appear, but activation rejects targets
outside home or in a hidden location unless hidden mode was explicitly enabled.
There are no content previews, persisted filename databases or background
system-wide indexing services.

- **Enter:** open with the default application.
- **Alt+P / Reveal:** select the item using Thunar's FileManager1 DBus interface.
- **Alt+Right:** open, reveal, open in Zed, or copy the absolute path.
- **Alt+R:** refresh the current index.

Executable/desktop files are never run from this search. Reveal them in Thunar
or choose Open in Zed. Unknown file types with no default association report an
error rather than guessing an application.

The RAM index starts only after a non-empty file query. It is reused while
searching, normal completed indexes expire after 60 seconds, and closing cancels
unfinished scans. Breadth-first traversal keeps shallow files reachable early.
Indexes stop at 250,000 entries or 45 seconds and clearly report partial results.
Up to 60 ranked matches are shown. Inaccessible folders are skipped.

File/model requests run in separate, on-demand workers, so indexing and inference
cannot occupy desktop-control threads. Stale replies are ignored immediately when
the query changes. None of these prefixes execute arbitrary shell text.
