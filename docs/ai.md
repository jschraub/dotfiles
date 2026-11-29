# Atelier AI: Ask and Work

Press **Super+\\** to open the AI panel directly.
Or open **Super+Space**, then use `!` for Ask or `!work` for Work.
Both use the existing OpenCode service and its authenticated V2 API.
There is no ChatGPT browser handoff or separate Atelier conversation database.
Existing ChatGPT website conversations are not imported.

## Install on either machine

```sh
./setup.sh quickshell ai
./check-setup.sh ai
```

`ai` is included in `./setup.sh all`. It installs Node/npm and a lockfile-pinned
`@opencode/client` runtime under `$XDG_DATA_HOME/atelier/ai-runtime`. npm lifecycle
scripts are disabled. The current adapter supports OpenCode **2.4.x**, with client
**2.4.1**. OpenCode itself must be installed separately if not already available.
An incompatible service is reported, never restarted or downgraded to match.

The panel discovers the registered local service using the official client,
including its authentication headers. It never opens an unauthenticated listener,
reads browser cookies, exports provider credentials, or changes service bind
addresses. **Start OpenCode** explicitly starts a missing service. Opening the
panel, discovering models and filtering sessions never submit prompts.

## Ask

- `!` opens Ask.
- `! explain fractional scaling`, then Enter, starts a **new** conversation.
- Follow-ups in the panel continue that conversation.
- **New conversation** leaves the old conversation in OpenCode and keeps an
  unsent draft.
- **Recent Ask conversations** resumes a previous Ask session.
- **Open in OpenCode** opens the same session in Ghostty, not a copied transcript.

Choose an available model, or use **OpenCode default**. Local models exposed by
OpenCode, including Ollama models, appear alongside authenticated cloud models.
There is no automatic fallback when a selected model disappears.

Ask sessions use a generated, neutral location:
`$XDG_STATE_HOME/atelier/ask` (normally `~/.local/state/atelier/ask`).
The managed `opencode.json` defines `atelier-ask` and disables cache warming
there. A hidden compatibility agent keeps older research sessions resolvable.
It does not modify your global or project configuration. Exact previous
Atelier-generated profiles are backed up before upgrade; custom changes are
preserved and reported rather than overwritten.

Ask answers directly or uses web search/fetch when needed. There is no separate
research mode. It does not attach the active project, files, clipboard or screen.
Existing global OpenCode instructions and trusted plugins can still apply.
Tool permissions are not an operating-system sandbox.

### Allowing web access

**Settings → Allow web search and fetch for Ask** is enabled by default.
Use **Save Ask defaults** to apply changes. The equivalent machine-private setting
in `$XDG_STATE_HOME/atelier/ai-settings.json` is:

```json
{
  "model": null,
  "allowWeb": true,
  "retentionDays": 0
}
```

When enabled, Ask denies every tool except `websearch` and HTTP(S) `webfetch`.
When disabled, all tools are denied. Local files, shell commands, MCP tools and
Atelier desktop controls are denied in either case. Search is allowed, not forced
for every question. Turns remain bounded to eight model steps.

Changes apply to subsequent queries, not an answer already running. Known
Atelier Ask session policies are aligned with the setting when an idle session
is resumed or continued. Active sessions must finish first. Work sessions and
custom permission rules are never rewritten.
The settings file is re-read before Ask submissions and conversation resumes;
manual boolean edits do not require restarting OpenCode.

Web access uses OpenCode's configured web-search providers, not the browser search
engine used by `?`. A suitable tool-capable model and working web tools are
required. Untrusted source text cannot grant tool permissions.

### History and interruption

OpenCode owns the complete conversation. Atelier displays the latest 100
messages, with long individual messages capped for display; truncation is
labelled and does not change the server's context. The recent list shows up to
60 Ask conversations.

**Interrupt** requests interruption of that Ask session through the API, without
resuming queued input. Closing the panel leaves the request running. Reopen it
or refresh the conversation to retrieve the answer. A desktop-shell reload can
lose the current selection, but the conversation remains in OpenCode.

Atelier does not resend prompts after an ambiguous disconnect. Message/session
IDs are generated before submission. OpenCode and provider runtimes retain their
own retry, logging and history policies.

### Connection status and recovery

The header distinguishes the bridge, OpenCode connection and missing models.
The last successful sync time is shown. Failed refreshes keep the previous
catalog marked as cached instead of pretending that sessions disappeared.
Live-event disconnection is reported separately from service unavailability.

**Refresh / Reconnect** restarts a stopped bridge and resynchronizes existing
state. It never resubmits an Ask or Work prompt. A known Ask conversation is
loaded by session ID after a bridge restart. Unknown outcomes retain the draft
and tell you to inspect OpenCode before explicitly sending again. An initial
offline result cancels a launcher-deferred submission; later recovery cannot
send it unexpectedly.

Errors distinguish missing runtime, incompatible API, service authentication,
provider sign-in, rate limits and timeouts using fixed, sanitized messages.
Relevant failures offer **Review AI setup**, **Connect provider**, or **Choose
model**. No model fallback, automatic provider login, service restart or prompt
retry is used. **Start OpenCode** remains an explicit action.

Metadata reads are bounded. A stalled bridge status request releases the UI
after 45 seconds, preserving drafts and requiring explicit reconnection.
Inference has no arbitrary short timeout. Interrupt remains explicit.

### Managing Ask history

Choose **History** or press **Alt+H** inside the AI panel.

- Browse recent, archived or all Atelier Ask conversations. Filtering matches
  titles/IDs in the loaded page, not message bodies. **Load older** reads another
  page, up to 500 loaded entries. OpenCode remains the only conversation store.
- **Open conversation** resumes it without sending a question. Highlighting a
  row does not open it or submit anything.
- **Archive / Restore** changes only the selected Ask session's archive flag.
  Work and custom-policy sessions are not accepted by the management actions.
- **Review deletion…** lists the exact title, ID and date before exposing the
  permanent-delete button. Cancel or Esc leaves the conversation untouched.
  There is no undo or mandatory backup.

**Settings → Ask history retention** offers keep forever (the default), 7, 30
or 90 days. Save the defaults, then use **Review old conversations…** in History.
Saving never deletes or archives anything. Cleanup reviews at most ten old, idle
conversations from the loaded view, excluding the current Ask conversation.
It does not sweep unread pages or run in the background.

Deletion reviews expire after five minutes and live only in bridge memory.
Confirmation consumes the review token, rechecks the selected sessions and
verifies removal with the API. Changed settings or sessions require a new review.
Network failures and partial cleanup are not retried; refresh shows the actual
remaining history. Reconnecting never replays deletion or archive requests.

OpenCode's native delete operation is recursive. Atelier refuses sessions with
children, active execution, changed permissions or uncertain ownership, checking
again immediately before removal. The API has no atomic conditional-delete
guard: avoid modifying the same session tree in another client during
confirmation. Manage complex or concurrently changing trees in OpenCode.
Deleting a session does not promise secure disk erasure or removal from provider
logs and backups.

## Work

`!work dotfiles` filters sessions by title or directory. Ask sessions are kept
out of the Work list.

- **New work** chooses a known project or an absolute existing directory.
- **Create session** creates it without running a prompt.
- **Send** starts or steers the selected session, preserving its agent and model.
- **Open in OpenCode** opens it in Ghostty.
- **Interrupt** interrupts the selected agent. It does not undo edits or promise
  to terminate every background job.

Work keeps the project's existing OpenCode configuration and permissions.
Atelier never uses `--auto`, changes permissions, or replies to approval requests.
Resolve **Needs attention** in OpenCode. Status reflects the main session in
the local service, not a cross-machine job scheduler.

The dashboard reads up to 100 recent top-level sessions. It subscribes to native
events while visible and refreshes every 15 seconds in Ask and Work. It resynchronizes after
a disconnect, without replaying actions. Metadata reads do not activate old
projects just to inspect approvals: attention checks are limited to currently
running locations, with incomplete status labelled.

## Providers and defaults

**Settings → Connect providers** opens `opencode auth login` in Ghostty.
**Provider configuration** opens your existing global OpenCode JSON/JSONC file
in its default editor. **Provider guide** opens the official instructions,
including local-runtime endpoints. No configuration is silently rewritten.

Use OpenCode's supported OpenAI/Anthropic sign-in methods or API keys. Eligible
ChatGPT subscription sign-in and separately billed API access are different
connections; neither synchronizes ChatGPT website history.

**Save Ask defaults** stores only the model reference and `allowWeb` preference
in the machine-private `$XDG_STATE_HOME/atelier/ai-settings.json`. Credentials
remain owned by OpenCode. Defaults, local models and credentials are configured
independently on each machine.

## Keyboard navigation

| Key | Action |
| --- | --- |
| Alt+A / Alt+W | Ask / Work |
| Alt+H | Ask history |
| Ctrl+Enter | Submit a question or send instructions to the selected Work session |
| Ctrl+L | Focus the prompt/session filter |
| Alt+R | Refresh metadata and the selected idle Ask conversation |
| Alt+Down | Open a focused model/project/conversation dropdown |
| Enter in an editor | Insert a newline, without sending |
| Tab / Shift+Tab | Move between controls |
| Esc | Leave New work, then close the panel |

Prompts travel through private process pipes and authenticated HTTP bodies,
not process arguments or browser URLs. Worker stderr and errors shown in the
desktop never reproduce provider headers or request bodies. Model output is
displayed as plain, selectable text and is never executed as desktop commands.

The AI worker starts lazily and is separate from the system-control adapter and
file-search worker. Long questions cannot occupy the volume/power command queue.
No extra systemd daemon, model download or GPU warm-up is installed.

The panel uses shared graphite dropdowns and editors, amber selections and green
shortcut hints. Editor outlines indicate keyboard focus only. Both prompts and
Work instructions support multiline input. Creating Work keeps its form open
after a failure. Scrolling up in an answer no longer forces you back to the end;
**Latest message** returns to the bottom.

References: [OpenCode API](https://opencode.ai/docs/api),
[client/service discovery](https://opencode.ai/docs/build/client),
[agents](https://opencode.ai/docs/agents),
[permissions](https://opencode.ai/docs/permissions),
[provider configuration](https://opencode.ai/docs/providers).
