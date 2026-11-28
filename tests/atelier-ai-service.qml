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
        Atelier.AIPanel { anchors { fill: parent; margins: 20 } shell: fake }
    }
    IpcHandler {
        target: "test"
        function prepare(question: string, submit: bool): void {
            fake.panel = "ai";
            service.prepare("ask", question, "", submit, null);
        }
        function close(): void { fake.close(); }
        function status(): string {
            return JSON.stringify({ started: service.started, initialized: service.initialized,
                connected: service.connected, busy: service.askBusy, chat: service.chat,
                draft: service.draft, pending: service.pendingSubmit, message: service.message });
        }
    }
}
