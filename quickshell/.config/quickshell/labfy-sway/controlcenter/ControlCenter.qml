import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Networking
import Quickshell.Bluetooth
import "../components"
import "../theme"
import "../rgbkeyboard"

PopupWindow {
    id: popup

    required property var barWindow
    required property var keepAwakeController
    // CONTRACT: ces indices suivent l'ordre des enfants du StackLayout et ne
    // servent qu'à lui ; partout ailleurs, une page est désignée par son nom.
    readonly property var pages: ({ main: 0, wifi: 1, bluetooth: 2, session: 3,
        confirmation: 4, battery: 5, appearance: 6, wallpaper: 7, theme: 8,
        nightLight: 9, sunMode: 10, locationTime: 11, avatar: 12,
        audio: 13, keepAwake: 14, RGB_KEYBOARD: 15 })
    property string currentPage: "main"
    function openPage(name) { if (pages[name] !== undefined) currentPage = name; }
    signal thresholdApplied()
    // CONTRACT: la barre appelle les mêmes instances que les curseurs du
    // panneau ; les valeurs affichées restent celles des backends observés.
    readonly property bool volumeAvailable: volumeSlider.sinkAudio !== null
    readonly property bool volumeMuted: volumeSlider.muted
    readonly property int volumePercent: volumeSlider.percent
    readonly property var volumeIdentity: volumeSlider.sink
    readonly property real volumeRaw: volumeSlider.sinkAudio ? volumeSlider.sinkAudio.volume : NaN
    readonly property bool brightnessAvailable: brightnessSlider.available
    readonly property int brightnessPercent: brightnessSlider.percent
    readonly property string brightnessIdentity: brightnessSlider.backlightPath
    readonly property real brightnessRaw: brightnessSlider.brightness
    function adjustVolume(steps) { volumeSlider.adjustBy(steps); }
    function adjustBrightness(steps) { brightnessSlider.adjustBy(steps); }
    readonly property var pendingAction: sessionExitGate.pendingAction
    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME")
        || ((Quickshell.env("HOME") || "") + "/.config")
    // Une seule table associe les libellés, confirmations et commandes de session.
    readonly property var sessionActions: [
        { id: "lock", label: "Verrouiller", icon: "", accent: Theme.accent, command: [(Quickshell.env("HOME") || "") + "/.local/bin/labfy-lock"] },
        { id: "suspend", label: "Veille", icon: "", accent: Theme.accent,
            confirmTitle: "Mettre l'ordinateur en veille ?",
            description: "La session sera verrouillée avant la veille.",
            command: ["systemctl", "suspend"] },
        { id: "logout", label: "Déconnexion", icon: "", accent: Theme.urgent,
            confirmTitle: "Se déconnecter ?",
            description: "La session SwayFX en cours sera fermée.",
            command: ["uwsm", "stop"] },
        { id: "reboot", label: "Redémarrer", icon: "", accent: Theme.warning,
            confirmTitle: "Redémarrer l'ordinateur ?",
            description: "La session en cours sera fermée.",
            command: ["systemctl", "reboot"] },
        { id: "poweroff", label: "Éteindre", icon: "", accent: Theme.danger,
            confirmTitle: "Éteindre l'ordinateur ?",
            description: "La session en cours sera fermée.",
            command: ["systemctl", "poweroff"] }
    ]
    readonly property var wifiDevice: Networking.devices.values.find(device => device.type === DeviceType.Wifi) || null
    readonly property var adapter: Bluetooth.defaultAdapter
    // WHY: ce singleton restaure la couleur au démarrage et publie l'IPC
    // rgbKeyboard. Sa page n'étant plus créée d'office, c'est ici qu'il est chargé.
    readonly property var rgbService: RgbKeyboardService

    // Une nouvelle ouverture recommence sur MAIN ; les pages libèrent leurs scans à la fermeture.
    onVisibleChanged: if (!visible) {
        openPage("main");
        sessionExitGate.cancel();
    }

    function requestSessionAction(id) {
        sessionExitGate.requestAction(id);
    }

    function confirmSessionAction(id) {
        sessionExitGate.confirmAction(id);
    }

    SessionExitGate {
        id: sessionExitGate
        actions: popup.sessionActions
        onConfirmationRequested: popup.openPage("confirmation")
        onCommandRequested: command => {
            // CONTRACT: UWSM possède le cycle de vie de Sway ; lock/suspend et
            // les sorties utilisent toujours exactement l'argv de sessionActions.
            popup.visible = false;
            Quickshell.execDetached(command);
        }
    }

    anchor.window: barWindow
    anchor.rect.x: barWindow.width - implicitWidth - 8
    anchor.rect.y: barWindow.height + 6
    anchor.edges: Edges.Top | Edges.Left
    anchor.gravity: Edges.Bottom | Edges.Right

    implicitWidth: 400
    implicitHeight: currentPage === "main" ? mainPage.implicitHeight + 32
        : currentPage === "session" ? sessionLoader.implicitHeight + 32
        : currentPage === "confirmation" ? confirmationLoader.implicitHeight + 32
        : currentPage === "battery" ? batteryLoader.implicitHeight + 32
        : currentPage === "wallpaper" ? 550
        : currentPage === "appearance" ? 610
        : currentPage === "locationTime" ? 650
        : currentPage === "RGB_KEYBOARD" ? 610
        : currentPage === "audio" ? 620 : 440
    visible: false
    // CONTRACT: PopupWindow n'applique un changement de grabFocus qu'après
    // fermeture/réouverture ; le prendre dès MAIN garde le clavier disponible
    // pour le mot de passe Wi-Fi et l'alias Bluetooth après navigation interne.
    grabFocus: true
    color: "transparent"

    Rectangle {
        anchors.fill: parent
        radius: 4
        color: Theme.popupBackground
        border.color: Theme.outline

        // Le raccourci appartient à la fenêtre du panneau, même quand un champ a le focus.
        Shortcut {
            sequence: "Escape"
            context: Qt.WindowShortcut
            enabled: popup.visible
            onActivated: popup.visible = false
        }

        StackLayout {
            anchors.fill: parent
            anchors.margins: 16
            currentIndex: popup.pages[popup.currentPage]

            Column {
                id: mainPage
                spacing: 18

                Text {
                    text: "Réglages rapides"
                    color: Theme.foreground
                    font.pixelSize: 16
                    font.bold: true
                }

                Row {
                    width: parent.width
                    spacing: 8

                    WifiTile {
                        width: (parent.width - parent.spacing) / 2
                        wifiDevice: popup.wifiDevice
                        onDetailsRequested: popup.openPage("wifi")
                    }
                    BluetoothTile {
                        width: (parent.width - parent.spacing) / 2
                        adapter: popup.adapter
                        onDetailsRequested: popup.openPage("bluetooth")
                    }
                }

                VolumeSlider { id: volumeSlider; width: parent.width }
                BrightnessSlider { id: brightnessSlider; width: parent.width }
                PowerProfile { width: parent.width }

                Rectangle {
                    width: parent.width; height: 38; radius: 4
                    color: popup.keepAwakeController.keepAwake ? Theme.accent
                        : keepAwakePointer.containsMouse ? Theme.buttonHover : Theme.buttonBackground
                    NerdIcon {
                        anchors.left: parent.left; anchors.leftMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: "󰅶"
                        color: popup.keepAwakeController.keepAwake ? Theme.onAccent : Theme.accent
                        font.pixelSize: 18
                    }
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 42
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Maintenir éveillé"
                        color: popup.keepAwakeController.keepAwake ? Theme.onAccent : Theme.foreground
                        font.pixelSize: 13
                    }
                    MouseArea {
                        id: keepAwakePointer
                        anchors.fill: parent; hoverEnabled: true
                        onClicked: popup.openPage("keepAwake")
                    }
                }

                Rectangle {
                    width: parent.width; height: 38; radius: 4
                    color: appearancePointer.containsMouse ? Theme.buttonHover : Theme.buttonBackground
                    NerdIcon { anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter; text: "󰸉"; color: Theme.accent; font.pixelSize: 18 }
                    Text { anchors.left: parent.left; anchors.leftMargin: 42; anchors.verticalCenter: parent.verticalCenter; text: "Apparence"; color: Theme.foreground; font.pixelSize: 13 }
                    MouseArea { id: appearancePointer; anchors.fill: parent; hoverEnabled: true; onClicked: popup.openPage("appearance") }
                }

                Rectangle {
                    width: parent.width; height: 38; radius: 4
                    color: rgbPointer.containsMouse ? Theme.buttonHover : Theme.buttonBackground
                    NerdIcon { anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter; text: "󰌌"; color: Theme.lavender; font.pixelSize: 18 }
                    Text { anchors.left: parent.left; anchors.leftMargin: 42; anchors.verticalCenter: parent.verticalCenter; text: "Clavier RGB"; color: Theme.foreground; font.pixelSize: 13 }
                    MouseArea { id: rgbPointer; anchors.fill: parent; hoverEnabled: true; onClicked: popup.openPage("RGB_KEYBOARD") }
                }

                Item {
                    width: parent.width
                    height: 30

                    Rectangle {
                        anchors.right: parent.right
                        width: 40
                        height: 30
                        radius: 4
                        color: powerPointer.containsMouse ? Theme.border : Theme.buttonBackground

                        NerdIcon {
                            anchors.centerIn: parent
                            text: ""
                        }
                        MouseArea {
                            id: powerPointer
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton
                            onClicked: popup.openPage("session")
                        }
                    }
                }
            }

            LazyPage {
                wanted: popup.currentPage === "wifi"
                sourceComponent: WifiPage {
                    wifiDevice: popup.wifiDevice
                    activePage: popup.visible && popup.currentPage === "wifi"
                    onBackRequested: popup.openPage("main")
                }
            }

            LazyPage {
                wanted: popup.currentPage === "bluetooth"
                sourceComponent: BluetoothPage {
                    onFileChooserRequested: popup.visible = false
                    adapter: popup.adapter
                    activePage: popup.visible && popup.currentPage === "bluetooth"
                    onBackRequested: popup.openPage("main")
                }
            }

            LazyPage {
                id: sessionLoader
                wanted: popup.currentPage === "session"
                sourceComponent: SessionPage {
                    actions: popup.sessionActions
                    onBackRequested: popup.openPage("main")
                    onActionRequested: id => popup.requestSessionAction(id)
                }
            }

            LazyPage {
                id: confirmationLoader
                wanted: popup.currentPage === "confirmation"
                sourceComponent: ConfirmAction {
                    actionInfo: popup.pendingAction || ({ id: "", label: "", confirmTitle: "",
                        description: "", accent: Theme.foreground })
                    onCancelled: {
                        sessionExitGate.cancel();
                        popup.openPage("session");
                    }
                    onConfirmed: id => {
                        if (popup.pendingAction && popup.pendingAction.id === id)
                            popup.confirmSessionAction(id);
                    }
                }
            }

            LazyPage {
                id: batteryLoader
                wanted: popup.currentPage === "battery"
                sourceComponent: BatterySettings {
                    activePage: popup.visible && popup.currentPage === "battery"
                    onBackRequested: popup.openPage("main")
                    onThresholdApplied: popup.thresholdApplied()
                }
            }

            LazyPage {
                wanted: popup.currentPage === "appearance"
                sourceComponent: AppearancePage {
                    onBackRequested: popup.openPage("main")
                    onWallpaperRequested: popup.openPage("wallpaper")
                    onThemeRequested: popup.openPage("theme")
                    onNightLightRequested: popup.openPage("nightLight")
                    onSunModeRequested: popup.openPage("sunMode")
                    onLocationTimeRequested: popup.openPage("locationTime")
                    onAvatarRequested: popup.openPage("avatar")
                }
            }

            LazyPage {
                wanted: popup.currentPage === "wallpaper"
                sourceComponent: WallpaperPage {
                    activePage: popup.visible && popup.currentPage === "wallpaper"
                    onBackRequested: popup.openPage("appearance")
                }
            }

            LazyPage {
                wanted: popup.currentPage === "theme"
                sourceComponent: ThemePage {
                    onBackRequested: popup.openPage("appearance")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "nightLight"
                sourceComponent: NightLightPage {
                    onBackRequested: popup.openPage("appearance")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "sunMode"
                sourceComponent: SunModePage {
                    onBackRequested: popup.openPage("appearance")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "locationTime"
                sourceComponent: LocationTimePage {
                    onBackRequested: popup.openPage("appearance")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "avatar"
                sourceComponent: AvatarPage {
                    activePage: popup.visible && popup.currentPage === "avatar"
                    onBackRequested: popup.openPage("appearance")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "audio"
                sourceComponent: AudioMixerPage {
                    activePage: popup.visible && popup.currentPage === "audio"
                    volumeControl: volumeSlider
                    onBackRequested: popup.openPage("main")
                }
            }
            // Les pages suivantes sont aussi ouvertes par leur nom depuis la barre.
            LazyPage {
                wanted: popup.currentPage === "keepAwake"
                sourceComponent: KeepAwakePage {
                    controller: popup.keepAwakeController
                    onBackRequested: popup.openPage("main")
                }
            }
            LazyPage {
                wanted: popup.currentPage === "RGB_KEYBOARD"
                sourceComponent: RgbKeyboardPage {
                    activePage: popup.visible && popup.currentPage === "RGB_KEYBOARD"
                    onBackRequested: popup.openPage("main")
                }
            }
        }
    }
}
