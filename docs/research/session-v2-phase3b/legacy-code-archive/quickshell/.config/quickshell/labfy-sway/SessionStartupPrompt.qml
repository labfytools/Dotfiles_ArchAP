import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "controlcenter"
import "theme"

PanelWindow {
    id: popup

    required property var barWindow
    required property bool startupHost

    // WHY: le chooser est une frontière de consentement, pas un mécanisme d'auto-restore.
    // CONTRACT: apply-last --execute ne peut être construit que par restoreRequested().
    // INVARIANT: un seul Process sérialise status, plan, apply et acknowledgement.
    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME")
        || ((Quickshell.env("HOME") || "") + "/.config")
    readonly property string backend: configHome
        + "/quickshell/labfy-sway/session/session_snapshot.py"
    property string operation: "idle"
    property var startupStatus: null
    property var restorePlan: null
    property string errorMessage: ""
    property string technicalDetails: ""
    property bool detailsVisible: false
    property bool restored: false
    property bool restoreAcknowledged: false
    property bool interactionArmed: false
    readonly property bool busy: backendProcess.running
    readonly property bool invalidSnapshot: startupStatus
        && startupStatus.last_session && startupStatus.last_session.invalid === true
    readonly property bool available: startupStatus
        && startupStatus.last_session && startupStatus.last_session.available === true

    function commandFor(kind) {
        const argv = ["python3", backend, "--compact"];
        if (kind === "status") argv.push("startup-status");
        else if (kind === "plan") argv.push("plan-last");
        else if (kind === "apply") argv.push("--execute", "apply-last");
        else if (kind === "ackNew") argv.push("acknowledge-startup", "--choice", "new");
        else if (kind === "ackRestored") argv.push("acknowledge-startup", "--choice", "restored");
        return argv;
    }

    function run(kind) {
        if (busy) return false;
        operation = kind;
        backendProcess.command = commandFor(kind);
        backendProcess.running = true;
        return true;
    }

    function restoreRequested() {
        // L'unique événement qui autorise la restauration réelle est ce bouton.
        if (!interactionArmed || !available || busy) return;
        errorMessage = "";
        technicalDetails = "";
        detailsVisible = false;
        run("apply");
    }

    function newSessionRequested() {
        if (!interactionArmed || busy) return;
        errorMessage = "";
        technicalDetails = "";
        detailsVisible = false;
        run("ackNew");
    }

    function parseJson(text) {
        try { return JSON.parse(text); }
        catch (_) { return undefined; }
    }

    function countAction(action) {
        if (!restorePlan || !Array.isArray(restorePlan.actions)) return 0;
        return restorePlan.actions.filter(item => item.action === action).length;
    }

    function reusableWindowCount() {
        if (!restorePlan || !Array.isArray(restorePlan.actions)) return 0;
        // CONTRACT: une vue ambiguë différée n'est pas présentée comme déjà
        // matchée ; sa bijection individuelle attend le rematching global.
        // WHY: une fenêtre possédée par sway-autostart (Limusic notamment) est
        // déjà assurée par le démarrage du desktop ; la présenter comme une vue
        // utilisateur « réutilisée » rend le résumé du preview trompeur.
        // INVARIANT: ce filtre est uniquement visuel et ne change aucune action.
        return restorePlan.actions.filter(item => item.action === "reuse-window"
            && item.confidence !== "ambiguous"
            && (!item.live_window || !item.live_window.classification
                || item.live_window.classification.category
                    !== "autostart-managed-application")).length;
    }

    function hasDeferredCohortMatch() {
        return restorePlan && restorePlan.diagnostics
            && Array.isArray(restorePlan.diagnostics.deferred_cohort_matches)
            && restorePlan.diagnostics.deferred_cohort_matches.length > 0;
    }

    function deferredCohortText() {
        if (!hasDeferredCohortMatch()) return "";
        const item = restorePlan.diagnostics.deferred_cohort_matches[0];
        const application = safeIdentity(item).split(" #", 1)[0];
        return application + " : correspondance finalisée après lancement";
    }

    function plural(count, singular, pluralValue) {
        return count + " " + (count === 1 ? singular : pluralValue);
    }

    function capturedText() {
        if (!available) return "";
        const date = new Date(startupStatus.last_session.captured_at);
        if (isNaN(date.getTime())) return "Date de sauvegarde inconnue";
        const now = new Date();
        const sameDay = date.getFullYear() === now.getFullYear()
            && date.getMonth() === now.getMonth() && date.getDate() === now.getDate();
        const time = date.toLocaleTimeString(Qt.locale(), "HH:mm");
        return sameDay ? "Sauvegardée aujourd’hui à " + time
            : "Sauvegardée le " + date.toLocaleDateString(Qt.locale(), "dd/MM/yyyy")
                + " à " + time;
    }

    function attemptFrom(value) {
        return value && value.attempt && value.attempt.schema === "labfy.sway.restore-attempt"
            ? value.attempt : null;
    }

    function safeIdentity(item) {
        const identity = item && item.snapshot_identity ? item.snapshot_identity : "fenêtre inconnue";
        const parts = identity.split("#");
        const application = parts[0].charAt(0).toUpperCase() + parts[0].slice(1);
        return parts.length === 2 ? application + " #" + parts[1] : application;
    }

    function technicalSummary(value, raw) {
        const attempt = attemptFrom(value);
        const code = attempt && attempt.reason ? attempt.reason
            : ((raw || "RESTORE_FAILED").split(":", 1)[0]);
        const phase = attempt && attempt.phase ? attempt.phase : "unknown";
        const reason = attempt && attempt.blocking && attempt.blocking.length > 0
            ? attempt.blocking[0].reason : code;
        return "code: " + code + "\nphase: " + phase + "\nreason: " + reason;
    }

    function restoreError(raw, value) {
        return "Impossible de restaurer complètement la session.";
    }

    Timer {
        id: startupDelay
        interval: 350
        repeat: false
        running: popup.startupHost
        onTriggered: popup.run("status")
    }

    Timer {
        id: interactionArmTimer
        interval: 750
        repeat: false
        // WHY: ignorer les touches et presses déjà en transit quand la surface
        // layer-shell reçoit le focus empêche une décision de session accidentelle.
        // CONTRACT: ce timer ne lance aucun backend et ne fait qu'armer l'entrée.
        // INVARIANT: une surface cachée reste toujours désarmée.
        onTriggered: if (popup.visible) popup.interactionArmed = true
    }

    Timer {
        id: successCloseDelay
        interval: 900
        repeat: false
        onTriggered: popup.visible = false
    }

    Process {
        id: backendProcess
        running: false
        stdout: StdioCollector { id: backendOutput; waitForEnd: true }
        stderr: StdioCollector { id: backendError; waitForEnd: true }
        onExited: (exitCode, exitStatus) => {
            const stdoutText = backendOutput.text;
            const stderrText = backendError.text.trim();
            const value = popup.parseJson(stdoutText);
            if (exitCode !== 0 || exitStatus !== 0 || value === undefined) {
                // FAIL OPEN: status backend défaillant => aucune fenêtre bloquante.
                if (popup.operation === "status") {
                    console.warn("Session startup status indisponible:", stderrText || stdoutText);
                    popup.visible = false;
                    return;
                }
                if (popup.operation === "ackRestored") {
                    popup.restored = false;
                    popup.errorMessage = "Impossible de restaurer complètement la session.";
                    popup.technicalDetails = "code: RESTORE_ACKNOWLEDGEMENT_FAILED\n"
                        + "phase: final-verification\nreason: acknowledgement absent";
                    return;
                }
                const raw = (value && value.reason) || stderrText || stdoutText;
                popup.errorMessage = popup.operation === "apply"
                    ? popup.restoreError(raw, value) : "L’opération de session a échoué.";
                popup.technicalDetails = popup.technicalSummary(value, raw);
                return;
            }
            if (popup.operation === "status") {
                popup.startupStatus = value;
                if (value.prompt !== true) {
                    popup.visible = false;
                    return;
                }
                popup.visible = true;
                if (value.last_session && value.last_session.available === true)
                    Qt.callLater(() => popup.run("plan"));
            } else if (popup.operation === "plan") {
                if (!value || value.read_only !== true || !Array.isArray(value.actions)) {
                    popup.errorMessage = "Le plan de restauration est indisponible.";
                    popup.technicalDetails = "Réponse plan-last invalide";
                    return;
                }
                popup.restorePlan = value;
            } else if (popup.operation === "apply") {
                if (!value || value.status !== "success") {
                    const raw = (value && value.reason) || "RESTORE_FAILED";
                    popup.errorMessage = popup.restoreError(raw, value);
                    popup.technicalDetails = popup.technicalSummary(value, raw);
                    return;
                }
                popup.restored = true;
                Qt.callLater(() => popup.run("ackRestored"));
            } else if (popup.operation === "ackNew") {
                if (!value || value.choice !== "new") {
                    popup.errorMessage = "Impossible de mémoriser le choix de nouvelle session.";
                    return;
                }
                popup.visible = false;
            } else if (popup.operation === "ackRestored") {
                if (!value || value.choice !== "restored") {
                    popup.restored = false;
                    popup.errorMessage = "Impossible de restaurer complètement la session.";
                    popup.technicalDetails = "code: RESTORE_ACKNOWLEDGEMENT_FAILED\n"
                        + "phase: final-verification\nreason: acknowledgement absent";
                    return;
                }
                popup.restoreAcknowledged = true;
                popup.errorMessage = "";
                successCloseDelay.start();
            }
        }
    }

    // WHY: un xdg_popup grabbing ouvert sans événement utilisateur ne possède
    // aucun serial Wayland valide. Une surface layer-shell autonome peut être
    // affichée au démarrage sans dépendre d'un clic sur la barre.
    // CONTRACT: le chooser couvre uniquement l'écran de son unique startupHost,
    // reste au-dessus des fenêtres et ne réserve jamais d'espace de travail.
    // INVARIANT: aucune fermeture du fond modal ne vaut choix ou acknowledgement.
    screen: barWindow.screen
    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }
    exclusionMode: ExclusionMode.Ignore
    exclusiveZone: 0
    aboveWindows: true
    focusable: true
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "labfy-session-startup"
    visible: false
    color: "transparent"
    onVisibleChanged: {
        popup.interactionArmed = false;
        if (popup.visible) interactionArmTimer.restart();
        else interactionArmTimer.stop();
    }

    FocusScope {
        id: modalRoot
        anchors.fill: parent
        focus: popup.visible
        Keys.onPressed: event => {
            const startupActivationKey = event.key === Qt.Key_Enter
                || event.key === Qt.Key_Return || event.key === Qt.Key_Space;
            if (event.key === Qt.Key_Escape
                    || (!popup.interactionArmed && startupActivationKey))
                event.accepted = true;
        }

        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(Theme.popupBackground.r, Theme.popupBackground.g,
                Theme.popupBackground.b, 0.72)
        }

        // Le fond absorbe les clics sans fermer le chooser ni choisir une action.
        MouseArea {
            anchors.fill: parent
            onClicked: mouse => mouse.accepted = true
        }

        Rectangle {
            id: card
            width: Math.min(460, Math.max(280, modalRoot.width - 32))
            height: content.implicitHeight + 40
            anchors.centerIn: parent
            radius: 8
            color: Theme.popupBackground
            border.width: 1
            border.color: Theme.lavender

            Column {
                id: content
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 20
                spacing: 12

                Text {
                    width: parent.width
                    text: "Session précédente"
                    color: Theme.lavender
                    font.pixelSize: 19
                    font.bold: true
                }
                Text {
                    width: parent.width
                    text: popup.invalidSnapshot
                        ? "La session précédente ne peut pas être restaurée."
                        : "Une session précédente est disponible.\nQue voulez-vous faire ?"
                    color: Theme.foreground
                    font.pixelSize: 14
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    visible: popup.available
                    text: popup.available
                        ? popup.plural(popup.startupStatus.last_session.windows, "fenêtre", "fenêtres")
                            + " • " + popup.plural(popup.startupStatus.last_session.workspaces,
                                "espace", "espaces") : ""
                    color: Theme.foreground
                    font.pixelSize: 13
                    font.bold: true
                }
                Text {
                    width: parent.width
                    visible: popup.available
                    text: popup.capturedText()
                    color: Theme.secondaryForeground
                    font.pixelSize: 12
                }
                Text {
                    width: parent.width
                    visible: popup.available && popup.restorePlan !== null
                    text: popup.plural(popup.reusableWindowCount(),
                        "fenêtre sera réutilisée", "fenêtres seront réutilisées")
                        + "\n" + popup.plural(popup.countAction("launch-application"),
                            "application sera lancée", "applications seront lancées")
                    color: Theme.secondaryForeground
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    visible: popup.available && popup.hasDeferredCohortMatch()
                    text: popup.deferredCohortText()
                    color: Theme.disabledForeground
                    font.pixelSize: 11
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    visible: popup.busy
                    text: popup.operation === "apply" ? "Restauration en cours…"
                        : popup.operation === "plan" ? "Préparation du plan…" : "Traitement en cours…"
                    color: Theme.lavender
                    font.pixelSize: 12
                }
                Text {
                    width: parent.width
                    visible: popup.restoreAcknowledged
                    text: "Session restaurée"
                    color: Theme.successForeground
                    font.pixelSize: 13
                    font.bold: true
                }
                Text {
                    width: parent.width
                    visible: popup.errorMessage.length > 0
                    text: popup.errorMessage
                    color: Theme.warningForeground
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                }
                Text {
                    width: parent.width
                    visible: popup.detailsVisible && popup.technicalDetails.length > 0
                    text: popup.technicalDetails
                    color: Theme.disabledForeground
                    font.pixelSize: 10
                    wrapMode: Text.Wrap
                }
                Row {
                    spacing: 10
                    visible: !popup.restored
                    ActionButton {
                        visible: popup.available && popup.errorMessage.length === 0
                        label: "Restaurer"
                        // ActionButton désactive son MouseArea : un press commencé
                        // pendant la garde ne peut pas devenir un clic après armement.
                        enabled: popup.interactionArmed && !popup.busy
                        onClicked: popup.restoreRequested()
                    }
                    ActionButton {
                        label: popup.invalidSnapshot
                            ? "Ouvrir une nouvelle session" : "Nouvelle session"
                        enabled: popup.interactionArmed && !popup.busy
                        onClicked: popup.newSessionRequested()
                    }
                }
                ActionButton {
                    visible: popup.technicalDetails.length > 0
                    label: "Détails"
                    enabled: !popup.busy
                    onClicked: popup.detailsVisible = !popup.detailsVisible
                }
            }
        }
    }
}
