import QtQuick
import Quickshell
import Quickshell.Io

Scope {
    id: service
    property string unitState: "checking"
    property string powerError: ""
    property string recordState: "idle"
    property string recordError: ""
    readonly property string runtimeDirectory: Quickshell.env("XDG_RUNTIME_DIR")
    readonly property string visualizerState: visualizer.loaded ? visualizer.text().trim() : ""
    readonly property string powerState: action === "start" ? "starting"
        : action === "stop" ? "stopping" : powerError ? "error" : unitState
    readonly property bool canTogglePower: !commandBusy
        && (unitState === "on" || unitState === "off" || unitState === "failed")
    readonly property bool canRecord: !commandBusy && unitState === "on"
    readonly property string state: powerState === "starting" || powerState === "stopping"
        ? powerState : unitState !== "on" ? (unitState === "failed" ? "error" : unitState)
        : recordState !== "idle" ? recordState
        : visualizerState === "processing" ? "processing"
        : visualizerState === "error" ? "error" : "idle"
    readonly property real audioLevel: state === "recording" && meter.loaded
        ? Math.min(1, Math.max(0, Number(meter.text().trim()) || 0)) : 0
    property string phase: ""
    property string action: ""
    readonly property bool commandBusy: action !== ""
    property bool refreshPending: false
    property bool actionFailed: false
    readonly property string powerTooltip: {
        switch (powerState) {
        case "on": return "Hyprwhspr actif · Cliquer pour arrêter";
        case "off": return "Hyprwhspr arrêté · Cliquer pour démarrer";
        case "starting": return "Démarrage de Hyprwhspr…";
        case "stopping": return "Arrêt de Hyprwhspr…";
        case "failed": return "Service Hyprwhspr en échec · Cliquer pour réessayer";
        case "error": return powerError + (canTogglePower ? " · Cliquer pour réessayer" : "");
        case "unavailable": return "État du service Hyprwhspr indisponible";
        default: return "Vérification de Hyprwhspr…";
        }
    }
    readonly property string tooltip: unitState !== "on" || state === "starting" || state === "stopping"
        ? powerTooltip : recordError || (state === "error" ? "Erreur de transcription Hyprwhspr" : state === "recording"
        ? "Dictée en cours" : state === "processing" ? "Transcription en cours" : "Dictée inactive")
    // WHY: au repos, recording_status signale aussitôt une dictée lancée au
    // clavier. La relecture lente ne couvre que les changements du service.
    readonly property int pollInterval: state === "recording" || state === "processing"
        || state === "starting" || state === "stopping" ? 400 : 5000

    // INVARIANT: every bar shares this single command queue. A click stays
    // locked through the confirming read; external changes are polled as well.
    function launch(kind: string, argv: list<string>, duration: string): void {
        phase = kind;
        runner.command = ["timeout", "--signal=TERM", "--kill-after=1s", duration].concat(argv);
        runner.running = true;
    }
    function readUnit(kind: string): void {
        launch(kind, ["systemctl", "--user", "show", "--property=LoadState,ActiveState",
            "hyprwhspr.service"], "3s");
    }
    function refresh(): void {
        if (phase !== "") { refreshPending = true; return; }
        poll.stop();
        refreshPending = false;
        readUnit("unit");
    }
    function request(verb: string): void {
        action = verb;
        actionFailed = false;
        poll.stop();
        if (phase === "")
            readUnit("unit");
    }
    function togglePower(): void {
        if (!canTogglePower) return;
        powerError = "";
        request(unitState === "on" ? "stop" : "start");
    }
    function toggle(): void {
        if (!canRecord) return;
        request("record");
    }
    function finish(): void {
        phase = "";
        action = "";
        if (refreshPending) refresh();
        else poll.restart();
    }
    function observedUnit(code: int, output: string): string {
        const lines = output.split("\n");
        if (code !== 0 || !lines.includes("LoadState=loaded"))
            return "unavailable";
        if (lines.includes("ActiveState=active") || lines.includes("ActiveState=reloading"))
            return "on";
        if (lines.includes("ActiveState=inactive")) return "off";
        if (lines.includes("ActiveState=activating")) return "starting";
        if (lines.includes("ActiveState=deactivating")) return "stopping";
        if (lines.includes("ActiveState=failed")) return "failed";
        return "unavailable";
    }
    function completed(code: int, output: string): void {
        if (phase === "action") {
            // The recording CLI can print an error while exiting successfully.
            actionFailed = code !== 0 || (action === "record"
                && !/^\[SUCCESS\] Recording (started|stopped)$/.test(output));
            readUnit("verifyUnit");
            return;
        }
        if (phase === "unit" || phase === "verifyUnit") {
            const observed = observedUnit(code, output);
            if (unitState !== observed) {
                powerError = "";
                recordError = "";
                recordState = "idle";
                unitState = observed;
            }
            if (phase === "unit" && action !== "") {
                // CONTRACT: confirm current availability before any recording
                // command. Only the power button can request a systemd start.
                if (action === "record" && observed === "on") {
                    launch("action", ["hyprwhspr", "record", "toggle"], "3s");
                    return;
                }
                if ((action === "start" && (observed === "off" || observed === "failed"))
                        || (action === "stop" && observed === "on")) {
                    // A normal systemd stop may take up to 90 s to reap the cgroup.
                    launch("action", ["systemctl", "--user", action, "hyprwhspr.service"], "100s");
                    return;
                }
                action = "";
            } else if (phase === "verifyUnit" && action !== "record") {
                if (action === "start" && (actionFailed || (observed !== "on" && observed !== "starting")))
                    powerError = "Échec du démarrage de Hyprwhspr";
                if (action === "stop" && (actionFailed || (observed !== "off" && observed !== "stopping")))
                    powerError = "Échec de l’arrêt de Hyprwhspr";
                action = "";
            }
            // The CLI reports Idle even with no daemon or a stale runtime file.
            if (observed === "on")
                launch(action === "record" ? "verifyStatus" : "status",
                    ["hyprwhspr", "record", "status"], "3s");
            else
                finish();
            return;
        }
        if (phase === "status" && action !== "") {
            // A click arrived during the recording status read. Recheck systemd
            // before acting so a stale read cannot dispatch an old click.
            readUnit("unit");
            return;
        }
        if (phase === "verifyStatus" && actionFailed) {
            recordState = "error";
            recordError = "Échec de la commande Hyprwhspr";
        } else if (code === 0 && output === "[INFO] Status: Recording in progress") {
            recordState = "recording";
            recordError = "";
        } else if (code === 0 && output === "[INFO] Status: Idle") {
            recordState = "idle";
            recordError = "";
        } else {
            recordState = "error";
            recordError = "État Hyprwhspr illisible ou délai dépassé";
        }
        finish();
    }
    Process {
        id: runner
        // CONTRACT: capture control/status text only; never log stdout/stderr,
        // audio or transcription. timeout bounds each invocation's lifetime.
        stdout: StdioCollector { id: output; waitForEnd: true }
        stderr: StdioCollector { }
        onExited: (code, status) => service.completed(code, output.text.trim())
    }
    FileView {
        id: recordingMarker
        // Native change notification reports keyboard starts and stops, also
        // when the file is recreated. Polling still covers service loss.
        path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR")
            + "/hyprwhspr/recording_status" : ""
        watchChanges: true
        printErrors: false
        onFileChanged: { reload(); service.refresh(); }
    }
    FileView {
        id: visualizer
        path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR")
            + "/hyprwhspr/visualizer_state" : ""
        watchChanges: true
        printErrors: false
        // State labels only; the bar does not need any transcription text.
        onFileChanged: reload()
    }
    FileView {
        id: meter
        path: service.state === "recording" && service.runtimeDirectory
            ? service.runtimeDirectory + "/hyprwhspr/audio_level" : ""
        printErrors: false
        blockLoading: false
    }
    Timer {
        interval: 100
        repeat: true
        running: meter.path !== ""
        onTriggered: meter.reload()
    }
    Timer {
        id: poll
        interval: service.pollInterval
        onTriggered: {
            if (visualizer.path !== "")
                visualizer.reload();
            // WHY: la surveillance ne prend pas si le dossier hyprwhspr
            // n'existait pas encore ; une relecture la réarme.
            if (!recordingMarker.loaded)
                recordingMarker.reload();
            service.refresh();
        }
    }
    Component.onCompleted: refresh()
    IpcHandler {
        target: "dictationStatus"
        // Read-only diagnosis: no IPC entry point can start a recording.
        function state(): string {
            return JSON.stringify({state: service.state, tooltip: service.tooltip,
                unitState: service.unitState, powerState: service.powerState, powerTooltip: service.powerTooltip,
                busy: service.commandBusy, running: runner.running,
                interval: service.pollInterval, inlineOsd: true, audioLevel: service.audioLevel});
        }
    }
}
