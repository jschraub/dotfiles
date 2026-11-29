.pragma library

const panels = [
    { id: "ai", name: "AI Ask and Work", description: "Quick questions and OpenCode work sessions", keywords: "agents models providers chatgpt claude local opencode", icon: "applications-science" },
    { id: "updates", name: "Desktop updates", description: "Cached status, explicit checks and reviewed updates", keywords: "update upgrade deployment revision version packages", icon: "software-update-available" },
    { id: "health", name: "Desktop health", description: "Read-only setup, service and session diagnostics", keywords: "health diagnostics status failed services portal pipewire disk setup drift", icon: "preferences-system" },
    { id: "battery", name: "Battery and charging", description: "Battery health, charge limits and power profiles", keywords: "laptop battery charging charge limit power saver balanced performance energy", icon: "battery" },
    { id: "displays", name: "Docking and displays", description: "Connected outputs, lid state and reviewed session layout", keywords: "monitor screen resolution refresh scale docking laptop external extend", icon: "video-display" },
    { id: "network", name: "Wi-Fi and network", description: "Connections, Wi-Fi, VPN and connectivity", keywords: "wifi wireless internet vpn", icon: "network-wireless" },
    { id: "bluetooth", name: "Bluetooth", description: "Devices, pairing and Bluetooth power", keywords: "headphones mouse keyboard pair", icon: "bluetooth" },
    { id: "audio", name: "Sound", description: "Volume, microphone and audio controls", keywords: "audio speaker mute microphone", icon: "audio-volume-high" },
    { id: "audioDevices", name: "Audio devices", description: "Choose input and output devices", keywords: "headset speaker microphone sound", icon: "audio-headphones" },
    { id: "sharing", name: "Screen sharing", description: "Casting and display sharing", keywords: "cast airplay miracast chromecast", icon: "video-display" },
    { id: "bindings", name: "Keyboard shortcuts", description: "Desktop and application shortcut reference", keywords: "help keys bindings", icon: "input-keyboard" },
    { id: "clipboard", name: "Clipboard", description: "Browse clipboard history", keywords: "copy paste history", icon: "edit-paste" },
    { id: "notifications", name: "Notifications", description: "Recent notifications and quiet mode", keywords: "alerts do not disturb", icon: "preferences-system-notifications" },
    { id: "media", name: "Media", description: "Playback and media controls", keywords: "music pause player", icon: "multimedia-player" },
    { id: "calendar", name: "Calendar", description: "Date and calendar", keywords: "today month", icon: "office-calendar" },
    { id: "power", name: "Session and power", description: "Open power options, without taking an action", keywords: "lock logout sleep suspend reboot shutdown firmware", icon: "system-shutdown" },
    { id: "tray", name: "System tray", description: "Background application controls", keywords: "status icons", icon: "preferences-system" }
];

function normalize(value) {
    return String(value || "").normalize("NFKD").toLowerCase()
        .replace(/[\u0300-\u036f]/g, "").replace(/\bwi[- ]?fi\b/g, "wifi")
        .replace(/[^a-z0-9\u0080-\uffff]+/g, " ").trim().replace(/\s+/g, " ");
}

function queryTerms(query) {
    const term = normalize(query);
    const words = term ? term.split(" ") : [];
    // Reject, rather than truncate, an oversized query into a different command.
    return { term: term, words: words, valid: query.length <= 256 && words.length <= 16
        && (!query.trim() || !!term) };
}

function editDistance(left, right, limit) {
    if (Math.abs(left.length - right.length) > limit) return limit + 1;
    let previous = Array.from({ length: right.length + 1 }, (_, i) => i), before = null;
    for (let i = 1; i <= left.length; i++) {
        const current = [i];
        let minimum = i;
        for (let j = 1; j <= right.length; j++) {
            let cost = Math.min(current[j - 1] + 1, previous[j] + 1,
                                previous[j - 1] + (left[i - 1] === right[j - 1] ? 0 : 1));
            if (before && j > 1 && left[i - 1] === right[j - 2] && left[i - 2] === right[j - 1])
                cost = Math.min(cost, before[j - 2] + 1);
            current[j] = cost;
            minimum = Math.min(minimum, cost);
        }
        if (minimum > limit) return limit + 1;
        before = previous; previous = current;
    }
    return previous[right.length];
}

function abbreviation(term, word) {
    if (term.length < 4 || term.length > 32 || word.length > 64 || word[0] !== term[0]) return false;
    let offset = 0;
    for (const char of term) {
        const index = word.indexOf(char, offset);
        if (index < 0) return false;
        offset = index + 1;
    }
    return offset <= term.length * 2 && term.length >= word.length * 0.5;
}

function tokenScore(term, titles, keywords, description, weak) {
    let best = -1;
    for (const word of titles) {
        if (word === term) best = Math.max(best, 800);
        else if (word.startsWith(term)) best = Math.max(best, 750);
        else if (word.includes(term)) best = Math.max(best, 650);
    }
    for (const word of keywords) {
        if (word === term) best = Math.max(best, 600);
        else if (word.startsWith(term)) best = Math.max(best, 570);
        else if (word.includes(term)) best = Math.max(best, 530);
    }
    for (const word of description) {
        if (word === term) best = Math.max(best, 300);
        else if (word.startsWith(term)) best = Math.max(best, 270);
        else if (word.includes(term)) best = Math.max(best, 230);
    }
    if (weak && best < 420 && term.length >= 4 && term.length <= 32) {
        const limit = term.length >= 8 ? 2 : 1;
        for (const word of titles) {
            if (word.length <= 32 && editDistance(term, word, limit) <= limit)
                best = Math.max(best, 420);
            else if (abbreviation(term, word)) best = Math.max(best, 380);
        }
    }
    return best;
}

function matchScore(row, query) {
    if (!query.valid) return -1;
    if (!query.term) return 0;
    const names = [normalize(row.name)].concat((row.aliases || []).map(normalize)).filter(n => n);
    if (names.includes(query.term)) return 1000 * 1000;
    if (names.some(name => name.startsWith(query.term))) return 900 * 1000;
    // Acronyms/typos never promote immediate power actions. Literal aliases still work.
    const weak = !row.immediate;
    if (weak && query.words.length === 1 && query.term.length >= 2
            && names.some(name => name.split(" ").length > 1
                && name.split(" ").map(word => word[0]).join("") === query.term))
        return 720 * 1000;
    const titles = names.join(" ").split(" ");
    const keywords = normalize(row.keywords).split(" ");
    const description = normalize(row.description).split(" ");
    const scores = query.words.map(term => tokenScore(term, titles, keywords, description, weak));
    if (scores.some(score => score < 0)) return -1;
    // The weakest word defines the match tier. Other matches only break ties
    // within that tier, never let a description hit jump above a name match.
    return Math.min(...scores) * 1000 + Math.round(scores.reduce((a, b) => a + b, 0) / scores.length);
}

function rank(row, query) {
    return matchScore(row, queryTerms(query));
}

function compareText(left, right) {
    return left < right ? -1 : left > right ? 1 : 0;
}

function identity(row) {
    return [row.kind || "", row.id || "", row.action || "", row.uuid || "",
            row.target ? row.target.address || row.target.name || "" : ""].join("\u0000");
}

function pinDescriptor(row) {
    if (!row || !["app", "action", "panel", "web-mode", "calc-mode", "ai-mode", "file-mode"].includes(row.kind)) return null;
    if (row.pin) return row.pin;
    const pin = { kind: row.kind, id: row.id };
    if (row.kind === "action") pin.action = row.action;
    return pin;
}

function pinIdentity(pin) {
    return pin ? [pin.kind, pin.id, pin.action || ""].join("\u0000") : "";
}

function control(id, name, aliases, panel, description, extra) {
    const source = panels.find(p => p.id === panel);
    return Object.assign({ kind: "control", id: id, name: name, aliases: aliases,
        panel: panel, description: description, icon: source ? source.icon : "preferences-system",
        disabled: false }, extra || {});
}

function controls(shell) {
    const state = shell.state || {}, service = shell.desktopServices;
    const audio = state.audio, mic = state.microphone, net = state.network;
    const rows = [
        control("volume-up", "Volume up 5%", ["volume", "volume up", "louder", "increase volume"], "audio",
            audio ? "Current volume " + audio.percent + "%" : "Audio unavailable", { disabled: !audio }),
        control("volume-down", "Volume down 5%", ["volume down", "quieter", "decrease volume"], "audio",
            audio ? "Current volume " + audio.percent + "%" : "Audio unavailable", { disabled: !audio })
    ];
    for (const muted of [true, false]) {
        rows.push(control(muted ? "mute" : "unmute", (muted ? "Mute" : "Unmute") + " sound",
            [muted ? "mute" : "unmute", "sound " + (muted ? "mute" : "unmute")].concat(
                audio && audio.muted !== muted ? ["sound", "audio"] : []),
            "audio", audio ? (audio.muted ? "Output is muted" : "Output is unmuted") : "Audio unavailable",
            { disabled: !audio }));
        rows.push(control(muted ? "mic-mute" : "mic-unmute", (muted ? "Mute" : "Unmute") + " microphone",
            [muted ? "mic mute" : "mic unmute", muted ? "microphone mute" : "microphone unmute"].concat(
                mic && mic.muted !== muted ? ["mic", "microphone"] : []),
            "audioDevices", mic ? (mic.muted ? "Microphone is muted" : "Microphone is unmuted") : "Microphone unavailable",
            { disabled: !mic }));
    }
    for (const enabled of [true, false]) {
        const word = enabled ? "on" : "off";
        rows.push(control("wifi-" + word, "Turn Wi-Fi " + word,
            ["wifi " + word, "turn wifi " + word, "wi-fi " + word].concat(net && net.wifi !== enabled ? ["wifi", "wireless"] : []),
            "network", net ? (net.wifi ? "Wi-Fi is on" : "Wi-Fi is off") : "NetworkManager unavailable",
            { disabled: !net }));
    }
    rows.push(control("awake", state.awake && state.awake.class === "activated" ? "Disable keep awake" : "Enable keep awake",
        ["keep awake", "awake", "caffeine"], "power", "Toggle idle-sleep inhibition, not manual suspend",
        { disabled: !state.awake || state.awake.class === "error" }));
    for (const p of [
        ["lock", "Lock session", ["lock", "lock screen"]],
        ["logout", "Log out", ["logout", "log out", "sign out"]],
        ["suspend", "Suspend computer", ["suspend", "sleep"]],
        ["reboot", "Reboot computer", ["reboot", "restart"]],
        ["shutdown", "Shut down computer", ["shutdown", "shut down", "power off"]]
    ]) rows.push(control(p[0], p[1], p[2], "power", "Runs immediately when activated", { immediate: true }));

    const notification = shell.notificationService;
    for (const enabled of [true, false]) rows.push(control("quiet-" + (enabled ? "on" : "off"),
        (enabled ? "Enable" : "Disable") + " quiet mode",
        ["quiet " + (enabled ? "on" : "off"), "dnd " + (enabled ? "on" : "off")].concat(
            notification && notification.dnd !== enabled ? ["quiet", "quiet mode", "notifications", "do not disturb", "dnd"] : []),
        "notifications", "Critical notifications still appear",
        { native: "quiet", value: enabled, disabled: !notification }));

    const context = shell.controlContext || {};
    for (const c of context.connections || []) {
        const wifi = c.type === "wifi" || c.type === "802-11-wireless";
        rows.push(control(
            c.active ? "connection-down" : "connection-up", (c.active ? "Disconnect " : "Connect to ") + c.name,
            [c.name, (c.active ? "disconnect " : "connect ") + c.name],
            "network", !net ? "NetworkManager unavailable" : wifi && !net.wifi ? "Turn Wi-Fi on first"
                : wifi ? "Saved Wi-Fi connection" : "Saved VPN connection",
            { uuid: c.uuid, disabled: !net || (wifi && !net.wifi) }));
    }
    if (context.proton) rows.push(control("vpn-manager", "Open Proton VPN", ["vpn", "proton", "proton vpn"],
        "network", "Use Proton's own connection and credential management"));

    const adapters = service ? service.adapters : [];
    for (const adapter of adapters) {
        for (const enabled of [true, false]) {
            const word = enabled ? "on" : "off", suffix = adapters.length > 1 ? "  " + adapter.name : "";
            rows.push(control("bluetooth-" + word, "Turn Bluetooth " + word + suffix,
                ["bluetooth " + word, adapter.name].concat(adapter.enabled !== enabled ? ["bluetooth", "bt"] : []),
                "bluetooth", adapter.name, { native: "bluetooth-power", target: adapter, value: enabled }));
        }
        for (const device of adapter.devices.values) {
            if (!device.paired) continue;
            rows.push(control("bluetooth-device", (device.connected ? "Disconnect " : "Connect ") + (device.name || device.address),
                [device.name || device.address, "bluetooth " + (device.name || device.address)],
                "bluetooth", !adapter.enabled ? "Turn Bluetooth on first" : device.blocked ? "Device is blocked" : "Paired Bluetooth device",
                { native: "bluetooth-device", target: device,
                    adapter: adapter, value: !device.connected, disabled: !adapter.enabled || device.blocked }));
        }
    }
    if (!adapters.length) rows.push(control("bluetooth-unavailable", "Bluetooth unavailable", ["bluetooth", "bt"],
        "bluetooth", "No Bluetooth adapter available", { disabled: true }));

    for (const input of [false, true]) {
        const devices = service ? (input ? service.inputs : service.outputs) : [];
        for (const node of devices) rows.push(control("audio-device", "Use " + (node.description || node.name),
            [node.description || node.name, input ? "microphone input" : "audio output speaker"],
            "audioDevices", input ? "Set default microphone for new streams" : "Set default output for new streams",
            { native: "audio-device", target: node, input: input }));
    }
    const players = service ? service.players : [];
    const player = players.find(p => p.isPlaying) || players[0];
    for (const operation of ["toggle", "previous", "next"]) {
        const label = operation === "toggle" ? (player && player.isPlaying ? "Pause" : "Play") : operation === "previous" ? "Previous" : "Next";
        const capable = player && player.canControl && (operation === "toggle" ? player.canTogglePlaying
            : operation === "next" ? player.canGoNext : player.canGoPrevious);
        rows.push(control("media-" + operation, label + (operation === "toggle" ? " media" : " track"),
            [label.toLowerCase(), label.toLowerCase() + " media"].concat(operation === "toggle" ? ["media", "play pause", "music"] : []),
            "media", player ? player.identity : "No media player available",
            { native: "media-" + operation, target: player, disabled: !capable }));
    }
    return rows;
}

function volumeCommand(query, shell) {
    const match = query.trim().toLowerCase().match(/^(?:set\s+)?(volume|sound|mic(?:rophone)?(?:\s+volume)?)(?:\s+to)?\s+([+-]?\d+(?:\.\d+)?)\s*%?$/);
    if (!match) return null;
    const input = match[1].startsWith("mic"), value = Number(match[2]);
    const valid = Number.isInteger(value) && value >= 0 && value <= 100 && !/^[+-]/.test(match[2]);
    const state = shell.state || {}, available = input ? state.microphone : state.audio;
    return control(input ? "mic-volume-set" : "volume-set",
        valid ? "Set " + (input ? "microphone" : "volume") + " to " + value + "%" : "Invalid volume percentage",
        [], input ? "audioDevices" : "audio", !valid ? "Use a whole percentage from 0 to 100"
            : available ? "Set an absolute level, without changing mute" : "Audio unavailable",
        { value: value, disabled: !valid || !available, exact: true });
}

function results(apps, query, parent, controlRows, shell) {
    let rows;
    if (parent) {
        rows = [{ kind: "app", id: parent.id, name: "Open " + parent.name,
                  description: "Launch application", icon: parent.icon }].concat(
            (parent.actions || []).map(a => ({ kind: "action", id: parent.id,
                action: a.id, name: a.name, description: parent.name,
                icon: parent.icon })));
    } else {
        rows = panels.map(p => Object.assign({ kind: "panel" }, p,
            { keywords: p.keywords + " open panel settings controls" })).concat([
            { kind: "web-mode", id: "web", name: "Web search", description: "? query   Search through your default browser and its provider", icon: "system-search", keywords: "internet browser search" },
            { kind: "calc-mode", id: "calc", name: "Calculator", description: "= expression   Calculate locally and copy the result", icon: "accessories-calculator", keywords: "math equation arithmetic" }
            , { kind: "ai-mode", id: "ask", name: "Ask AI", description: "! question   Ask or open !work for OpenCode sessions", icon: "applications-science", keywords: "question research" }
            , { kind: "file-mode", id: "files", name: "Find a file", description: "@ filename   Home files, or @. to include hidden entries", icon: "folder", keywords: "fuzzy file search" }
        ]).concat(apps.map(a => Object.assign({ kind: "app" }, a)));
        // Actions are discoverable directly by search as well as in the app submenu.
        const pins = shell && shell.pinService ? shell.pinService.pins : [];
        apps.forEach(app => (app.actions || []).forEach(a => {
            if (!query.trim() && !pins.some(p => p.kind === "action" && p.id === app.id && p.action === a.id)) return;
            rows.push({ kind: "action", id: app.id, action: a.id,
                name: app.name + ": " + a.name, description: "Application action",
                icon: app.icon, keywords: a.id });
        }));
        if (query.trim()) rows = (controlRows || []).concat(rows);
        const volume = shell ? volumeCommand(query, shell) : null;
        if (volume) rows.unshift(volume);
        // Resolve identities against the current catalog, never stored commands.
        for (const pin of pins) {
            if (!rows.some(r => pinIdentity(pinDescriptor(r)) === pinIdentity(pin)))
                rows.push({ kind: pin.kind, id: pin.id, action: pin.action, pin: pin,
                    name: "Unavailable pin: " + pin.id + (pin.action ? " / " + pin.action : ""),
                    description: "No longer in the catalog. Unpin to remove.", disabled: true });
        }
    }
    const prepared = queryTerms(query);
    const pins = shell && shell.pinService ? shell.pinService.pins : [];
    return rows.map((r, i) => {
        const order = pins.findIndex(p => pinIdentity(p) === pinIdentity(pinDescriptor(r)));
        return { row: Object.assign({}, r, { pinned: order >= 0 }), pinOrder: order,
            rank: r.exact && prepared.valid ? 1100 * 1000 : matchScore(r, prepared), index: i };
    })
        .filter(r => r.rank >= 0)
        .sort((a, b) => {
            // Relevance comes first. Controls win only equally strong matches,
            // not because an unrelated description happened to contain a word.
            const category = r => r.row.kind === "control" ? 0 : r.row.kind === "panel" ? 2 : 1;
            const pinned = r => r.pinOrder < 0 ? pins.length : r.pinOrder;
            return prepared.term ? b.rank - a.rank || pinned(a) - pinned(b) || category(a) - category(b)
                || compareText(normalize(a.row.name), normalize(b.row.name))
                || compareText(identity(a.row), identity(b.row)) || a.index - b.index
                                 : pinned(a) - pinned(b) || a.index - b.index;
        }).map(r => r.row);
}
