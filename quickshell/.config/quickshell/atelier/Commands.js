.pragma library

const panels = [
    { id: "ai", name: "AI Ask and Work", description: "Quick questions and OpenCode work sessions", keywords: "agents models providers chatgpt claude local opencode", icon: "applications-science" },
    { id: "updates", name: "Desktop updates", description: "Cached status, explicit checks and reviewed updates", keywords: "update upgrade deployment revision version packages", icon: "software-update-available" },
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

function rank(row, query) {
    const name = row.name.toLowerCase();
    const normalize = s => s.toLowerCase().replace(/\bwi[- ]?fi\b/g, "wifi").trim();
    const aliases = (row.aliases || []).map(normalize);
    const term = normalize(query);
    const haystack = normalize(row.name + " " + row.description + " " + (row.keywords || "") + " " + aliases.join(" "));
    const words = term.split(/\s+/).filter(w => w.length);
    if (!words.every(w => haystack.includes(w))) return -1;
    return !words.length ? 0 : normalize(name) === term || aliases.includes(term) ? 3
         : normalize(name).startsWith(term) || aliases.some(a => a.startsWith(term)) ? 2 : 1;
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
        if (query.trim()) apps.forEach(app => (app.actions || []).forEach(a => {
            rows.push({ kind: "action", id: app.id, action: a.id,
                name: app.name + ": " + a.name, description: "Application action",
                icon: app.icon, keywords: a.id });
        }));
        if (query.trim()) rows = (controlRows || []).concat(rows);
        const volume = shell ? volumeCommand(query, shell) : null;
        if (volume) rows.unshift(volume);
    }
    return rows.map((r, i) => ({ row: r, rank: r.exact ? 4 : rank(r, query), index: i }))
        .filter(r => r.rank >= 0)
        .sort((a, b) => {
            // A typed setting/action beats its panel, including exact panel names.
            const category = r => r.row.kind === "control" ? 0 : r.row.kind === "panel" ? 2 : 1;
            return query.trim() ? category(a) - category(b) || b.rank - a.rank || a.index - b.index
                                : a.index - b.index;
        }).map(r => r.row);
}
