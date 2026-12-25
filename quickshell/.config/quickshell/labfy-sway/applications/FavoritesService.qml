pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import "ApplicationsModel.js" as Model
import "WindowModel.js" as Windows
import "../windows/WindowTitles.js" as WindowTitles

Singleton {
    id: service
    // CONTRACT: both interfaces bind these backend-authoritative properties.
    // No UI writes ids; a failed command never leaves an optimistic favorite.
    property var ids: []
    property var apps: []
    property var windows: []
    property var separators: []
    property bool ready: false
    property bool available: false
    property string error: ""
    property string iconTheme: ""
    readonly property string backend: decodeURIComponent(Qt.resolvedUrl("backend.py").toString().replace(/^file:\/\//, ""))
    readonly property var dockEntries: Windows.entries(apps, ids, windows)
    function mutate(action, values) {
        if (!available) { error = "Service de favoris indisponible"; return; }
        bridge.write(JSON.stringify({action: action, ids: values}) + "\n");
    }
    function toggle(id) { mutate("toggle", [id]); }
    function move(id, before) { mutate("move", [id, before]); }
    function addSeparator(position) { mutate("dock-separator-add", [position]); }
    function removeSeparator(id) { mutate("dock-separator-remove", [id]); }
    function moveSeparator(id, position) { mutate("dock-separator-move", [id, position]); }
    function launch(id) { act("launch", id); }
    function focusWindow(id) { act("focus", id); }
    function act(kind, id) {
        // INVARIANT: callers are user-click handlers only. Neither snapshots,
        // state transitions nor animations may call this action boundary.
        if (action.running) { error = "Action en cours"; return; }
        action.command = ["python3", "-B", backend, kind, id];
        action.running = true;
    }
    Process {
        id: bridge
        command: ["python3", "-B", service.backend, "serve"]
        stdinEnabled: true
        running: true
        stdout: SplitParser {
            onRead: data => {
                try {
                    const state = JSON.parse(data);
                    service.error = state.error || "";
                    if (!state.ids) return;
                    service.ids = state.ids;
                    service.separators = state.separators || [];
                    service.apps = Model.catalog(state.apps);
                    service.iconTheme = state.theme;
                    service.ready = true;
                    service.available = true;
                    // WHY: an existing empty file means intentionally empty.
                    // Seed only an absent file; backend repeats that check under lock.
                    if (!state.exists) service.mutate("seed", Model.initialFavorites(service.apps));
                } catch (_) { service.error = "Réponse des favoris invalide"; }
            }
        }
        onExited: { service.available = false; reconnect.start(); }
    }
    Timer { id: reconnect; interval: 1500; onTriggered: bridge.running = true }
    Process {
        id: action
        stdout: StdioCollector { id: actionReply; waitForEnd: true }
        onExited: (code, status) => {
            if (code !== 0) {
                try { service.error = JSON.parse(actionReply.text).error || "Action refusée"; }
                catch (_) { service.error = "Action refusée"; }
            }
        }
    }
    // CONTRACT: one Sway event subscription for all outputs. Reconcile
    // membership, order and focus after structural changes. Title events
    // carry the full new value and do not require a process or a tree query.
    property bool dirty: false
    property var snapshotTitles: new Map()
    function defaultTitle() { return "Fenêtre"; }
    function refreshWindows() {
        dirty = true;
        if (!snapshot.running && !settle.running) settle.start();
    }
    function handleWindowEvent(data) {
        let update = null;
        try { update = WindowTitles.fromEvent(JSON.parse(data)); }
        catch (error) { console.warn("Événement fenêtre Sway illisible :", error); }
        if (!update) { refreshWindows(); return; }
        if (snapshot.running && !WindowTitles.record(snapshotTitles, update)) dirty = true;
        windows = WindowTitles.apply(windows, new Map([[update.id, update.title]]), defaultTitle);
    }
    Process {
        id: subscription
        command: ["swaymsg", "-r", "-m", "-t", "subscribe", '["window","workspace","output"]']
        running: true
        stdout: SplitParser { onRead: data => service.handleWindowEvent(data) }
        onStarted: service.refreshWindows()
        onExited: { service.windows = []; reconnectEvents.restart(); }
    }
    // WHY: the native I3 listener in 0.3.2 did not resubscribe after a forced
    // socket loss in the private-compositor test. This one owned process has
    // a single restart deadline; there is no steady-state window polling.
    Timer { id: reconnectEvents; interval: 1500; onTriggered: subscription.running = true }
    Timer {
        id: settle
        interval: 60
        onTriggered: {
            service.dirty = false;
            service.snapshotTitles.clear();
            snapshot.running = true;
        }
    }
    Timer { id: retrySnapshot; interval: 1500; onTriggered: service.refreshWindows() }
    Process {
        id: snapshot
        command: ["python3", "-B", service.backend, "windows"]
        stdout: StdioCollector { id: snapshotReply; waitForEnd: true }
        onExited: (code, status) => {
            if (code === 0) {
                try {
                    const rows = JSON.parse(snapshotReply.text).windows;
                    // Preserve titles received while the independent snapshot was in flight.
                    service.windows = WindowTitles.apply(rows, service.snapshotTitles, service.defaultTitle);
                }
                catch (_) { service.windows = []; }
            } else { service.windows = []; retrySnapshot.restart(); }
            service.snapshotTitles.clear();
            if (service.dirty) service.refreshWindows();
        }
    }
    Component.onCompleted: refreshWindows()
}
