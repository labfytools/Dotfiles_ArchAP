import QtQuick
import QtQuick.Controls
import Quickshell
import Quickshell.Io
import "../components"
import "../theme"

PopupWindow {
    id: center
    required property var barWindow
    required property var indicator
    required property var updateState
    property string query: ""
    property string origin: "Tous"
    // WHY: Process.running may change on the next event-loop turn. Synchronous
    // admission flags reject two clicks delivered in the same turn.
    property bool refreshPending: false
    property bool terminalPending: false
    property bool confirming: false
    property string actionError: ""
    property var maintenance: ({history: [], files: [], failed: [], errors: [], reboot: ""})
    property var news: ({items: []})
    readonly property string backend: Qt.resolvedUrl("../bin/check-updates.py").toString().replace("file://", "")
    readonly property string terminalBackend: Qt.resolvedUrl("../bin/update-terminal.py").toString().replace("file://", "")
    property double tick: Date.now()
    readonly property bool staleCheck: Boolean(center.updateState.checking) && (!center.updateState.checkStarted || tick - new Date(center.updateState.checkStarted).getTime() > 270000)
    readonly property bool checking: refreshPending || refreshProcess.running || (Boolean(center.updateState.checking) && !staleCheck)
    readonly property var filtered: (center.updateState.packages || []).filter(p =>
        (origin === "Tous" || p.origin === origin) && p.name.toLowerCase().includes(query.toLowerCase()))
    anchor.window: barWindow
    anchor.rect.x: Math.max(8, barWindow.width - implicitWidth - 8)
    anchor.rect.y: barWindow.height + 6
    anchor.edges: Edges.Top | Edges.Left
    anchor.gravity: Edges.Bottom | Edges.Right
    implicitWidth: Math.min(600, barWindow.screen.width - 24)
    implicitHeight: Math.min(720, barWindow.screen.height - barWindow.height - 30)
    color: "transparent"
    visible: false
    // CONTRACT: grab is fixed before mapping; outside click and Escape close the popup.
    grabFocus: true
    onVisibleChanged: {
        confirming = false;
        tick = Date.now();
        if (visible) {
            if (!maintenanceProcess.running) maintenanceProcess.running = true;
            if (!newsProcess.running) newsProcess.running = true;
        }
    }
    function refresh() {
        if (checking || terminalPending) return;
        actionError = "";
        refreshPending = true;
        refreshProcess.running = true;
    }
    function terminal(preview) {
        if (terminalPending || checking || (!preview && !confirming)) return;
        confirming = false;
        // CONTRACT: direct argv, never a shell, package name or remote command.
        // The dedicated app_id selects only this terminal for the Sway floating rule.
        terminalProcess.command = ["kitty", "--class", "labfy-update-center", "--title", "Labfy Update Center", "python3", "-B", terminalBackend];
        if (preview) terminalProcess.command = terminalProcess.command.concat(["--dry-run"]);
        terminalPending = true;
        terminalProcess.running = true;
        visible = false;
    }
    Process {
        id: refreshProcess
        command: ["systemctl", "--user", "start", "labfy-quickshell-updates.service"]
        stderr: StdioCollector { id: refreshError }
        onExited: (code, status) => {
            center.refreshPending = false;
            indicator.reload();
            if (code !== 0) center.actionError = refreshError.text || "Échec du service de vérification";
        }
    }
    Process {
        id: terminalProcess
        onExited: (code, status) => {
            center.terminalPending = false;
            indicator.reload();
            if (code !== 0) center.actionError = "Terminal terminé avec le code " + code;
        }
    }
    Process {
        id: maintenanceProcess
        command: ["python3", "-B", center.backend, "maintenance"]
        stdout: StdioCollector { id: maintenanceOutput; waitForEnd: true }
        onExited: (code, status) => {
            try { center.maintenance = JSON.parse(maintenanceOutput.text); }
            catch (_) { center.maintenance = {history: [], files: [], failed: [], errors: ["Maintenance indisponible"], reboot: "État inconnu"}; }
        }
    }
    Process {
        id: newsProcess
        command: ["python3", "-B", center.backend, "news"]
        stdout: StdioCollector { id: newsOutput; waitForEnd: true }
        onExited: (code, status) => {
            try { center.news = JSON.parse(newsOutput.text); }
            catch (_) { center.news = {items: [], error: "Flux indisponible"}; }
        }
    }
    function glyph(code) { return String.fromCodePoint(code); }
    function when(value) {
        const date = new Date(value);
        if (!value || isNaN(date.getTime())) return "";
        const time = Qt.formatTime(date, "HH:mm");
        return date.toDateString() === new Date(tick).toDateString()
            ? "à " + time : "le " + Qt.formatDate(date, "dd/MM") + " à " + time;
    }
    // Index du premier composant de version qui change, pour ne colorer que lui.
    function versionSplit(before, after) {
        let i = 0;
        while (i < before.length && i < after.length && before[i] === after[i]) i++;
        while (i > 0 && !/[.\-:_+]/.test(after[i - 1])) i--;
        return i;
    }
    function count(origin) {
        const packages = center.updateState.packages || [];
        return origin === "Tous" ? packages.length : packages.filter(p => p.origin === origin).length;
    }
    readonly property var transactions: (maintenance.history || []).map(line => {
        const m = /^\[\d{4}-(\d\d)-(\d\d)T(\d\d:\d\d)[^\]]*\] \[ALPM\] (upgraded|installed|removed|downgraded|reinstalled) (\S+) \((.*)\)$/.exec(line);
        return m ? {date: m[2] + "/" + m[1] + " " + m[3], action: m[4], name: m[5], version: m[6]} : null;
    }).filter(Boolean)
    // Les dossiers root de /etc sont refusés à chaque relevé : une seule ligne suffit.
    readonly property var problems: {
        const errors = maintenance.errors || [];
        const others = errors.filter(e => !/Permission denied: '\/etc\//.test(e));
        return others.length === errors.length ? others
            : others.concat(["Les dossiers de /etc réservés à root ne sont pas lus."]);
    }
    readonly property int attention: (maintenance.files || []).length + (maintenance.failed || []).length

    Rectangle {
        anchors.fill: parent
        focus: true
        Keys.onEscapePressed: center.visible = false
        radius: 16
        color: Theme.popupBackground
        border.color: Theme.outline
        Column {
            anchors.fill: parent; anchors.margins: 16; spacing: 12

            Item {
                width: parent.width; height: 48
                Rectangle {
                    id: emblem
                    readonly property color tint: center.updateState.error ? Theme.yellow : center.updateState.totalUpdates ? Theme.peach : Theme.green
                    width: 48; height: 48; radius: 14
                    color: Qt.rgba(tint.r, tint.g, tint.b, 0.16)
                    NerdIcon {
                        anchors.centerIn: parent
                        font.pixelSize: 28
                        color: emblem.tint
                        text: center.glyph(center.updateState.error ? 0xF0026 : center.updateState.totalUpdates ? 0xF06B0 : 0xF05E0)
                    }
                }
                Column {
                    anchors.left: emblem.right; anchors.leftMargin: 12
                    anchors.right: headerButtons.left; anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Text {
                        width: parent.width; elide: Text.ElideRight
                        text: center.updateState.totalUpdates
                            ? center.updateState.totalUpdates + (center.updateState.totalUpdates === 1 ? " mise à jour" : " mises à jour")
                            : center.updateState.error ? "État incertain" : "Système à jour"
                        color: Theme.foreground; font.pixelSize: 20; font.bold: true
                    }
                    Text {
                        width: parent.width; elide: Text.ElideRight
                        text: center.checking ? "Vérification en cours…"
                            : !center.updateState.lastCheck ? "En attente de la première vérification"
                            : center.updateState.repoUpdates + " Arch · " + center.updateState.aurUpdates + " AUR · vérifié " + center.when(center.updateState.lastCheck)
                        color: Theme.secondaryForeground; font.pixelSize: 12
                    }
                }
                Row {
                    id: headerButtons
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    UpdateAction { icon: center.glyph(0xF0450); spinning: center.checking; enabled: !center.checking && !center.terminalPending; onClicked: center.refresh() }
                    UpdateAction { icon: center.glyph(0xF0156); onClicked: center.visible = false }
                }
            }

            UpdateCard {
                visible: center.staleCheck || !!center.updateState.error
                color: Qt.rgba(Theme.yellow.r, Theme.yellow.g, Theme.yellow.b, 0.12)
                UpdateNote {
                    color: Theme.warningForeground
                    text: center.staleCheck ? "Vérification interrompue ou expirée. Actualisez pour réessayer."
                        : (center.updateState.offline ? "Connexion indisponible. " : "") + (center.updateState.error || "")
                            + "\nRésultats précédents conservés pour les sources en échec."
                            + (center.updateState.lastSuccess ? " Dernier succès " + center.when(center.updateState.lastSuccess) + "." : "")
                }
            }
            UpdateNote { visible: !!center.actionError; color: Theme.red; text: center.actionError }

            Row {
                visible: !center.confirming
                width: parent.width; spacing: 8
                UpdateAction {
                    width: parent.width - previewButton.width - 8
                    primary: center.updateState.totalUpdates > 0
                    icon: center.glyph(0xF01DA); text: "Tout mettre à jour"
                    enabled: !center.checking && !center.terminalPending
                    onClicked: center.confirming = true
                }
                UpdateAction { id: previewButton; icon: center.glyph(0xF0208); text: "Aperçu"; enabled: !center.checking && !center.terminalPending; onClicked: center.terminal(true) }
            }
            UpdateCard {
                visible: center.confirming
                border.color: Theme.yellow
                UpdateNote { color: Theme.foreground; font.pixelSize: 12; text: "Mise à jour complète Arch + AUR dans Kitty, avec une seconde confirmation dans le terminal. Lisez d’abord les annonces Arch." }
                Row {
                    spacing: 8
                    UpdateAction { primary: true; text: "Ouvrir le terminal"; onClicked: center.terminal(false) }
                    UpdateAction { text: "Annuler"; color: Theme.surface1; onClicked: center.confirming = false }
                }
            }

            TabBar {
                id: tabs; objectName: "updateTabs"; width: parent.width
                padding: 4; spacing: 4
                background: Rectangle { color: Theme.mantle; radius: 12 }
                Repeater {
                    model: ["Paquets", "Maintenance", "Annonces Arch"]
                    TabButton {
                        id: tab
                        required property string modelData
                        required property int index
                        text: modelData
                        implicitHeight: 30
                        contentItem: Row {
                            spacing: 6
                            leftPadding: Math.max(0, (width - tabText.implicitWidth - (tabBadge.visible ? tabBadge.width + 6 : 0)) / 2)
                            Text { id: tabText; height: parent.height; text: tab.text; verticalAlignment: Text.AlignVCenter; color: tab.checked ? Theme.accentForeground : Theme.secondaryForeground; font.pixelSize: 12; font.bold: tab.checked }
                            UpdateBadge { id: tabBadge; anchors.verticalCenter: parent.verticalCenter; visible: tab.index === 1 && center.attention > 0; text: center.attention; tint: Theme.peach }
                        }
                        background: Rectangle { radius: 9; color: tab.checked ? Theme.surface1 : tab.hovered ? Theme.surface0 : "transparent" }
                    }
                }
            }

            Item {
                width: parent.width
                height: parent.height - y

                Column {
                    anchors.fill: parent; spacing: 8; visible: tabs.currentIndex === 0
                    Row {
                        width: parent.width; spacing: 6
                        TextField {
                            id: search
                            width: parent.width - chips.width - 6; height: 32
                            leftPadding: 32
                            placeholderText: "Rechercher un paquet…"
                            color: Theme.foreground; placeholderTextColor: Theme.secondaryForeground
                            font.pixelSize: 12
                            background: Rectangle {
                                color: Theme.mantle; radius: 10
                                border.color: search.activeFocus ? Theme.focus : Theme.outline
                                NerdIcon { x: 8; anchors.verticalCenter: parent.verticalCenter; text: center.glyph(0xF0349); color: Theme.secondaryForeground; font.pixelSize: 16 }
                            }
                            onTextChanged: center.query = text
                        }
                        Row {
                            id: chips; spacing: 4
                            Repeater {
                                model: ["Tous", "Arch", "AUR"]
                                Rectangle {
                                    id: chip
                                    required property string modelData
                                    readonly property bool selected: center.origin === modelData
                                    width: chipText.implicitWidth + 20; height: 32; radius: 10
                                    color: selected ? Theme.accent : chipMouse.containsMouse ? Theme.buttonHover : Theme.buttonBackground
                                    border.width: activeFocus ? 2 : 0; border.color: Theme.foreground
                                    activeFocusOnTab: true
                                    Keys.onReturnPressed: center.origin = modelData
                                    Keys.onSpacePressed: center.origin = modelData
                                    Text { id: chipText; anchors.centerIn: parent; text: chip.modelData + " " + center.count(chip.modelData); color: chip.selected ? Theme.onAccent : Theme.foreground; font.pixelSize: 12; font.bold: chip.selected }
                                    MouseArea { id: chipMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: center.origin = chip.modelData }
                                }
                            }
                        }
                    }
                    Item {
                        width: parent.width; height: parent.height - y
                        Column {
                            visible: center.filtered.length === 0
                            anchors.centerIn: parent; spacing: 8
                            NerdIcon { anchors.horizontalCenter: parent.horizontalCenter; text: center.glyph(0xF05E0); color: Theme.green; font.pixelSize: 40 }
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Aucun paquet à afficher"; color: Theme.secondaryForeground; font.pixelSize: 12 }
                        }
                        ListView {
                            anchors.fill: parent; clip: true
                            objectName: "updatePackageList"
                            model: center.filtered; spacing: 2; boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { }
                            delegate: Rectangle {
                                id: row
                                required property var modelData
                                required property int index
                                readonly property int split: center.versionSplit(modelData.installed, modelData.available)
                                width: ListView.view ? ListView.view.width - 10 : 0
                                height: 32; radius: 8
                                color: hover.hovered ? Theme.surface1 : index % 2 ? "transparent" : Theme.surface0
                                HoverHandler { id: hover }
                                Text {
                                    id: name
                                    x: 10; anchors.verticalCenter: parent.verticalCenter
                                    width: Math.max(0, Math.min(implicitWidth, row.width - versions.width - badges.width - 40))
                                    text: row.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight
                                    color: Theme.foreground; font.pixelSize: 12; font.bold: true
                                }
                                Row {
                                    id: badges
                                    anchors.left: name.right; anchors.leftMargin: 8; anchors.verticalCenter: parent.verticalCenter
                                    spacing: 4
                                    UpdateBadge { visible: row.modelData.origin === "AUR"; text: "AUR"; tint: Theme.peach }
                                    UpdateBadge { visible: !!row.modelData.sensitive; text: row.modelData.sensitive || ""; tint: Theme.yellow }
                                }
                                Row {
                                    id: versions
                                    anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                    spacing: 6
                                    Text { text: row.modelData.installed; width: Math.min(implicitWidth, 120); elide: Text.ElideMiddle; textFormat: Text.PlainText; color: Theme.secondaryForeground; font.pixelSize: 11 }
                                    Text { text: "→"; color: Theme.overlay1; font.pixelSize: 11 }
                                    Row {
                                        Text { text: row.modelData.available.slice(0, row.split); width: Math.min(implicitWidth, 80); elide: Text.ElideLeft; textFormat: Text.PlainText; color: Theme.foreground; font.pixelSize: 11 }
                                        Text { text: row.modelData.available.slice(row.split); width: Math.min(implicitWidth, 90); elide: Text.ElideRight; textFormat: Text.PlainText; color: Theme.successForeground; font.pixelSize: 11; font.bold: true }
                                    }
                                }
                            }
                        }
                    }
                }

                Flickable {
                    anchors.fill: parent; clip: true; visible: tabs.currentIndex === 1
                    contentWidth: width; contentHeight: maintenanceColumn.implicitHeight; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { }
                    Column {
                        id: maintenanceColumn; width: parent.width - 10; spacing: 8
                        UpdateNote { text: maintenanceProcess.running ? "Lecture en cours…" : "Relevé " + (center.when(center.maintenance.time) || "indisponible") }
                        UpdateCard {
                            id: reboot
                            readonly property bool quiet: (center.maintenance.reboot || "").startsWith("Aucun")
                            Row {
                                width: parent.width; spacing: 10
                                NerdIcon { id: rebootIcon; text: center.glyph(0xF0709); color: reboot.quiet ? Theme.green : Theme.peach; font.pixelSize: 20 }
                                UpdateNote { width: parent.width - rebootIcon.width - 10; color: Theme.foreground; font.pixelSize: 12; text: center.maintenance.reboot || "État du redémarrage inconnu" }
                            }
                        }
                        UpdateCard {
                            visible: center.problems.length > 0
                            title: "Lecture incomplète"
                            UpdateNote { color: Theme.warningForeground; text: center.problems.join("\n") }
                        }
                        UpdateCard {
                            title: "Configurations à fusionner"; total: (center.maintenance.files || []).length; tint: Theme.peach
                            UpdateNote { text: ".pacnew et .pacsave dans /etc, en lecture seule" }
                            UpdateNote { visible: !!text; color: Theme.foreground; text: (center.maintenance.files || []).join("\n") }
                        }
                        UpdateCard {
                            title: "Services en échec"; total: (center.maintenance.failed || []).length; tint: Theme.red
                            UpdateNote { visible: !!text; color: Theme.danger; text: (center.maintenance.failed || []).join("\n") }
                        }
                        UpdateCard {
                            title: "Dernières transactions"
                            UpdateNote { visible: center.transactions.length === 0; text: "Aucune transaction lisible dans /var/log/pacman.log" }
                            Repeater {
                                model: center.transactions
                                Item {
                                    id: entry
                                    required property var modelData
                                    width: parent ? parent.width : 0; height: 18
                                    Text { id: entryDate; anchors.verticalCenter: parent.verticalCenter; width: 74; text: entry.modelData.date; color: Theme.secondaryForeground; font.pixelSize: 11 }
                                    Text {
                                        id: entryAction
                                        anchors.left: entryDate.right; anchors.verticalCenter: parent.verticalCenter; width: 22
                                        text: entry.modelData.action === "removed" ? "−" : entry.modelData.action === "installed" ? "+" : "↑"
                                        color: entry.modelData.action === "removed" ? Theme.red : entry.modelData.action === "installed" ? Theme.green : Theme.blue
                                        font.pixelSize: 13; font.bold: true
                                    }
                                    Text { anchors.left: entryAction.right; anchors.right: entryVersion.left; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: entry.modelData.name; textFormat: Text.PlainText; elide: Text.ElideRight; color: Theme.foreground; font.pixelSize: 11 }
                                    Text { id: entryVersion; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, 200); text: entry.modelData.version; textFormat: Text.PlainText; elide: Text.ElideMiddle; color: Theme.secondaryForeground; font.pixelSize: 11 }
                                }
                            }
                        }
                        Row {
                            spacing: 8
                            UpdateAction { text: "Journal système"; onClicked: Quickshell.execDetached(["kitty", "journalctl", "-b", "-p", "warning"]) }
                            UpdateAction { text: "Journal du collecteur"; onClicked: Quickshell.execDetached(["kitty", "journalctl", "--user", "-u", "labfy-quickshell-updates.service"]) }
                        }
                    }
                }

                ListView {
                    anchors.fill: parent; clip: true; visible: tabs.currentIndex === 2
                    model: center.news.items || []; spacing: 6; boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { }
                    header: Column {
                        width: parent ? parent.width - 10 : 0; spacing: 4; bottomPadding: 8
                        UpdateNote { text: "Flux officiel archlinux.org, gardé 6 h. Aucun croisement avec vos paquets installés." }
                        UpdateNote {
                            visible: !!text
                            color: Theme.warningForeground
                            text: newsProcess.running ? "Chargement…" : center.news.error || ""
                        }
                    }
                    delegate: Rectangle {
                        id: article
                        required property var modelData
                        width: ListView.view ? ListView.view.width - 10 : 0
                        height: articleBody.implicitHeight + 20; radius: 12
                        color: articleMouse.containsMouse ? Theme.surface1 : Theme.surface0
                        border.width: modelData.manual ? 1 : 0; border.color: Theme.peach
                        Column {
                            id: articleBody
                            x: 12; y: 10; width: article.width - 24; spacing: 4
                            UpdateNote { color: Theme.foreground; font.pixelSize: 12; font.bold: true; text: article.modelData.title }
                            Row {
                                spacing: 8
                                Text {
                                    readonly property var parsed: new Date(article.modelData.date)
                                    text: isNaN(parsed.getTime()) ? article.modelData.date : Qt.formatDate(parsed, "dd/MM/yyyy")
                                    textFormat: Text.PlainText; color: Theme.secondaryForeground; font.pixelSize: 11
                                }
                                UpdateBadge { visible: !!article.modelData.manual; text: "Intervention manuelle"; tint: Theme.peach }
                            }
                        }
                        MouseArea { id: articleMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { if (/^https:\/\/archlinux\.org\//.test(article.modelData.link)) Qt.openUrlExternally(article.modelData.link); } }
                    }
                }
            }
        }
    }
}
