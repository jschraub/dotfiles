import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    TestCase { id: imageProbe; when: false }
    TextMetrics { id: metrics }
    QtObject {
        id: fakeShell
        property var output: Quickshell.screens[0]
        property bool preview: true
        property string panel: ""
        property string openedOn: ""
        property var requests: []
        property var notificationService: null
        property var state: ({
            monitors: [{ name: output.name, activeWorkspace: { id: 1 } }],
            workspaces: [{ id: 11, monitor: output.name, windows: 2 },
                         { id: 101, monitor: output.name, windows: 0 },
                         { id: 3, monitor: "another-output", windows: 4 }],
            window: { title: "Workspace geometry test" },
            audio: { percent: 50, muted: false }, battery: [],
            awake: { class: "deactivated", tooltip: "Allow idle sleep" }
        })
        function send(action, extra) { requests = requests.concat([action]); }
        function open(name, output) { fakeShell.panel = name; openedOn = output ? output.name : ""; }
    }
    Atelier.Bar { id: bar; screen: fakeShell.output; shell: fakeShell }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const found = find(child, name);
            if (found) return found;
        }
        return null;
    }
    IpcHandler {
        target: "test"
        function sample(current: int, windows: int): void {
            const next = JSON.parse(JSON.stringify(fakeShell.state));
            next.monitors[0].activeWorkspace.id = current;
            next.workspaces[0].windows = windows;
            fakeShell.state = next;
        }
        function preview(enabled: bool): void { fakeShell.preview = enabled; }
        function activateAI(): void { find(bar.contentItem, "ai-control").clicked(); }
        function aiPixels(): string {
            const button = find(bar.contentItem, "ai-control");
            const image = imageProbe.grabImage(button);
            let strokePixels = 0;
            for (let y = 0; y < image.height; y++) {
                for (let x = 0; x < image.width; x++) {
                    if (image.alpha(x, y) > 38
                            && image.red(x, y) + image.green(x, y) + image.blue(x, y) > 400) strokePixels++;
                }
            }
            return JSON.stringify({ width: image.width, height: image.height, strokePixels: strokePixels });
        }
        function status(): string {
            const applications = find(bar.contentItem, "applications-control");
            const ai = find(bar.contentItem, "ai-control");
            const aiIcon = find(ai.contentItem, "button-label");
            const aiCaption = find(ai.contentItem, "ai-caption");
            metrics.font = aiIcon.font; metrics.text = aiIcon.text;
            const aiInk = metrics.tightBoundingRect;
            const aiPosition = aiIcon.mapToItem(ai, 0, 0);
            const aiGeometry = { name: ai.Accessible.name, text: ai.text, selected: ai.selected,
                captionPresent: !!aiCaption, customIcon: !!find(ai.contentItem, "ai-icon"),
                iconVisible: aiIcon.visible, height: ai.height, iconWidth: aiInk.width, iconHeight: aiInk.height,
                iconCenter: aiPosition.y + aiIcon.baselineOffset + aiInk.y + aiInk.height / 2,
                iconCenterX: aiPosition.x + aiInk.x + aiInk.width / 2,
                x: ai.mapToItem(bar.contentItem, 0, 0).x, width: ai.width,
                applicationsRight: applications.mapToItem(bar.contentItem, applications.width, 0).x,
                workspaceLeft: find(bar.contentItem, "workspace-1").mapToItem(bar.contentItem, 0, 0).x };
            const combined = find(applications.contentItem, "button-label");
            const icon = find(applications.contentItem, "applications-icon") || combined;
            const caption = find(applications.contentItem, "applications-caption") || combined;
            function inkCenter(label, text) {
                metrics.font = label.font; metrics.text = text;
                const ink = metrics.tightBoundingRect;
                return label.mapToItem(applications, 0, 0).y + label.baselineOffset + ink.y + ink.height / 2;
            }
            const applicationGeometry = { height: applications.height, iconCenter: inkCenter(icon, "▦"),
                captionCenter: inkCenter(caption, fakeShell.preview ? "Atelier\u2003Preview" : "Applications"),
                leftPadding: applications.leftPadding, rightPadding: applications.rightPadding };
            metrics.font = icon.font; metrics.text = "▦";
            const iconBounds = { x: metrics.tightBoundingRect.x, width: metrics.tightBoundingRect.width };
            const iconPosition = icon.mapToItem(applications, 0, 0);
            applicationGeometry.inkLeft = iconPosition.x + iconBounds.x;
            metrics.font = caption.font; metrics.text = caption.text;
            const captionBounds = metrics.tightBoundingRect;
            const captionPosition = caption.mapToItem(applications, 0, 0);
            applicationGeometry.inkRight = applications.width - captionPosition.x - captionBounds.x - captionBounds.width;
            applicationGeometry.gap = captionPosition.x + captionBounds.x - iconPosition.x - iconBounds.x - iconBounds.width;
            const entries = [1, 2, 3, 4, 5, 11, 101].map(number => {
                const button = find(bar.contentItem, "workspace-" + number);
                const label = find(button.contentItem, "button-label");
                metrics.font = label.font;
                metrics.text = button.text;
                const position = label.mapToItem(button, 0, 0);
                const left = position.x + metrics.tightBoundingRect.x;
                return { number: number, width: button.width, contentWidth: button.contentItem.width,
                    selected: button.selected, textColor: label.color.toString(),
                    background: button.background.color.toString(), outline: button.background.border.width,
                    hovered: button.hovered, visualFocus: button.visualFocus,
                    requiredContentWidth: button.contentItem.implicitWidth, labelWidth: label.width,
                    advance: metrics.advanceWidth, inkLeft: left,
                    inkRight: button.width - left - metrics.tightBoundingRect.width };
            });
            return JSON.stringify({ width: bar.width, entries: entries, applications: applicationGeometry,
                ai: aiGeometry, panel: fakeShell.panel, openedOn: fakeShell.openedOn, output: bar.screen.name,
                requests: fakeShell.requests,
                accent: Atelier.Theme.accent.toString(), muted: Atelier.Theme.muted.toString(), raised: Atelier.Theme.raised.toString() });
        }
    }
}
