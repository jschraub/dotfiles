# Thunar on Atelier

Thunar is the default graphical file manager. Super+E opens it, and Super+F1
provides a reference for its default shortcuts.

```sh
./setup.sh thunar
./check-setup.sh thunar
```

For an existing Nautilus/Dolphin machine, use `./setup-thunar.sh --remove-others`.
This installs and configures Thunar before offering a normal `pacman -R`
transaction for those two file managers. It never recursively removes libraries,
deletes their settings, or terminates running file operations. Close old windows
yourself after transfers finish. The normal setup does not remove other apps.

The installer uses the existing Atelier GTK3 theme, Inter font and Breeze icons.
Defaults are a compact detailed list, folders first, hidden files visible,
double-click activation, persistent tabs, a hidden menubar (Ctrl+M), and local-only
thumbnails. F3 toggles split view. Existing unrelated preferences are retained.
The managed defaults live in `thunar/preferences.json`.

Ghostty and Zed context-menu actions are merged into
`$XDG_CONFIG_HOME/Thunar/uca.xml`. Existing actions are preserved and the old file
is backed up before writing. Zed uses `zeditor`, falling back to `zed`. The actions
use Thunar's path substitution, without building shell commands from filenames.
They apply to local paths; remote folders are browsed through GVFS.

GVFS, its SMB/MTP backends and polkit stay installed for network shares, phones,
trash and interactive drive mounting. Automatic volume management is disabled,
so insertion does not execute media actions or change automount policy.
No Xfce desktop session, embedded terminal, indexing service or new credential
provider is installed. Network-share credential persistence still needs a manual
test with the existing oo7 Secret Service.

Before removing old file managers, verify a local folder opens on Wayland,
Super+E and folder links work, a filename with spaces opens in Zed, Ghostty starts
in the selected directory, and your USB/network-share workflows work. Application
Open/Save dialogs remain controlled by their toolkit and portal.

Setup is explicit, not an unattended update task. `upall` reports changed Thunar
setup files for manual review instead of reapplying preferences.
