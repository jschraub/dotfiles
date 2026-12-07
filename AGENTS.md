# Dotfiles

Personal Arch/CachyOS dotfiles and cross-app Atelier Amber theme source for Hyprland.
Shared configuration serves `mini-mecha` and `oki-mecha`; preserve their distinct
hardware, authentication and account-local settings.

The Atelier Quickshell desktop shell lives in its own standalone repository
(`jschraub/atelier`, checked out at `~/code/atelier` via `install-atelier.sh`).
Dotfiles configures Atelier exclusively through `~/.config/atelier/theme.json`
and `~/.config/atelier/config.json`.

## Protect the running machine

- Installed files can be symlinked into this checkout. Edits can trigger live
  reloads. Prefer a separate Git worktree for experiments; a worktree does not
  isolate commands from the host.
- Code/test approval is not deployment approval. Package operations, Stow,
  installers, service/desktop restarts, authentication changes and hardware
  mutations require explicit authorization. Use disposable fixtures for tests.
- Preserve credentials, foreign files, authentication policy and local settings.
  Never reset, stash or discard unrelated work to make an operation succeed.
  Commit and push only when requested, staging only the agreed scope.
- Keep private payloads out of logs. Attach files, clipboard or screen context
  to AI only when explicitly selected by the user. Opening a UI is not consent
  to execute or submit; reconnects must not replay mutations or inference.

## Load guidance by task

Before implementation or debugging, read the matching sections of
[docs/agent-guide.md](docs/agent-guide.md): code map, UI/theme, component privacy,
setup/audits and verification. Before organizing GitHub issues, read its issue
relationships section. Follow the linked component docs only for the area touched.

## Handoff

- Report changes, tests, skips and remaining gaps concisely. Keep task history
  and exploratory research out of this file.
- Commits, PRs and comments carry no AI-authorship attribution.
