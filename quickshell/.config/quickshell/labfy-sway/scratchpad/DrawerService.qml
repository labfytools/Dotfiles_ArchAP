import QtQuick
import Quickshell
import Quickshell.I3
import Quickshell.I3._Ipc
import Quickshell.Io
import "../windows/WindowTitles.js" as WindowTitles

Item {
    id: service
    property var entries: []
    property int focusedId: 0
    property string error: ""
    property bool authenticationActive: false
    property bool pending: false
    property var snapshotTitles: new Map()
    property bool busy: actionProcess.running
    readonly property string backend: (Quickshell.env("XDG_CONFIG_HOME") ||
        (Quickshell.env("HOME") + "/.config")) + "/quickshell/labfy-sway/scratchpad/backend.py"

    // CONTRACT: une seule file d'opérations dans le ShellRoot sérialise même
    // deux clics arrivés depuis des barres différentes. Le backend relit Sway.
    function act(action, id, output) {
        if (authenticationActive || actionProcess.running || !Number.isSafeInteger(id) || id <= 0)
            return false;
        error = "";
        actionProcess.command = ["python3", "-B", backend, action, String(id), output || ""];
        actionProcess.running = true;
        return true;
    }
    function defaultTitle(entry) { return entry.app; }
    function handleWindowEvent(event) {
        let update = null;
        if (event.type === "window") {
            try { update = WindowTitles.fromEvent(JSON.parse(event.data)); }
            catch (error) { console.warn("Événement fenêtre Sway illisible :", error); }
        }
        if (!update) { refresh(); return; }
        if (listProcess.running && !WindowTitles.record(snapshotTitles, update)) pending = true;
        entries = WindowTitles.apply(entries, new Map([[update.id, update.title]]), defaultTitle);
    }
    // WHY: regrouper les changements de structure sans prolonger le délai
    // à chaque événement. Un changement de titre se traite directement.
    function refresh() { if (!refreshDelay.running) refreshDelay.start(); }
    Timer {
        id: refreshDelay
        interval: 90
        onTriggered: {
            if (listProcess.running) service.pending = true;
            else {
                service.snapshotTitles.clear();
                listProcess.running = true;
            }
        }
    }
    Process {
        id: listProcess
        command: ["python3", "-B", service.backend, "list"]
        stdout: StdioCollector { id: listOutput; waitForEnd: true }
        onExited: (code, status) => {
            if (code === 0) {
                try {
                    const state = JSON.parse(listOutput.text);
                    // Le résultat du processus ne doit pas écraser un titre arrivé pendant sa lecture.
                    service.entries = WindowTitles.apply(state.entries, service.snapshotTitles, service.defaultTitle);
                    service.focusedId = state.focused;
                }
                catch (error) { console.warn("Tiroir Sway illisible :", error); }
            }
            service.snapshotTitles.clear();
            if (service.pending) {
                service.pending = false;
                service.refresh();
            }
        }
    }
    Process {
        id: actionProcess
        stdout: StdioCollector { id: actionOutput; waitForEnd: true }
        onExited: (code, status) => {
            if (code !== 0) {
                try { service.error = JSON.parse(actionOutput.text).error; }
                catch (_) { service.error = "Action sur le tiroir impossible"; }
            }
            service.refresh();
        }
    }
    I3IpcListener {
        subscriptions: ["window"]
        onIpcEvent: event => service.handleWindowEvent(event)
    }
    Connections {
        target: I3
        function onConnected() { service.refresh(); }
        function onRawEvent(event) {
            if (event.type === "workspace" || event.type === "output") service.refresh();
        }
    }
    Component.onCompleted: refresh()
}
