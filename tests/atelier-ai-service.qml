import QtQuick
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    QtObject {
        id: fake
        property var aiService: service
        property string panel: "ai"
        function close() { fake.panel = ""; service.visibility(false); }
    }
    Atelier.AIService { id: service; shell: fake }
    FloatingWindow {
        implicitWidth: 820; implicitHeight: 760
        color: Atelier.Theme.panel
        Atelier.AIPanel { id: panel; anchors { fill: parent; margins: 20 } shell: fake }
    }
    IpcHandler {
        target: "test"
        function prepare(question: string, submit: bool): void {
            fake.panel = "ai";
            service.prepare("ask", question, "", submit, null);
        }
        function close(): void { fake.close(); }
        function refresh(): void { service.refresh(); }
        function ask(): void { service.submitAsk(); }
        function newQuestion(): void { service.newQuestion(); }
        function work(question: string): void {
            service.mode = "work"; service.workDraft = question;
            service.work("prompt", { id: "sesWork", prompt: question });
        }
        function status(): string {
            return JSON.stringify({ started: service.started, initialized: service.initialized,
                connected: service.connected, busy: service.askBusy, chat: service.chat,
                draft: service.draft, pending: service.pendingSubmit, message: service.message,
                workDraft: service.workDraft, workBusy: service.workBusy,
                refreshing: service.refreshing, canAsk: service.canAsk,
                issue: service.actionIssue || service.connectionIssue,
                live: service.liveState, restoring: service.restoreChatID,
                visibleText: collectText(panel) });
        }
    }
    function collectText(item) {
        if (!item.visible) return [];
        let values = typeof item.text === "string" ? [item.text] : [];
        for (const child of item.children || []) values = values.concat(collectText(child));
        return values;
    }
}
