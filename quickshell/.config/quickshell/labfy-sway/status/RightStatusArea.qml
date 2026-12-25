import QtQuick
import "../controlcenter"
import "../theme"
import "StatusColorRoles.js" as StatusColorRoles

Row {
    id: area
    required property var hyprwhsprService
    required property var barWindow
    required property var wifiDevice
    required property var adapter
    required property bool controlCenterOpen
    required property bool clipboardOpen
    required property var audioBrightnessController
    required property var keepAwakeController
    signal openPageRequested(string page)
    signal toggleControlCenterRequested()
    signal toggleRemovableMediaRequested()
    signal toggleUpdatesRequested()
    signal togglePrintingRequested()
    signal togglePhotoBackupRequested()
    signal toggleClipboardRequested()
    signal adjustedFromBar(string kind)
    function refreshBatteryThreshold() { batteryIndicator.refreshThreshold() }
    function closeRemovableMedia() { removableMediaIndicator.popupOpen = false }
    function setRemovableMediaOpen(open) { removableMediaIndicator.popupOpen = open }
    readonly property bool removableMediaOpen: removableMediaIndicator.popupOpen
    function closeUpdates() { updatesIndicator.popupOpen = false }
    function setUpdatesOpen(open) { updatesIndicator.popupOpen = open }
    readonly property bool updatesOpen: updatesIndicator.popupOpen
    function closePrinting() { printingIndicator.popupOpen = false }
    function setPrintingOpen(open) { printingIndicator.popupOpen = open }
    readonly property bool printingOpen: printingIndicator.popupOpen
    function closePhotoBackup() { photoBackupIndicator.popupOpen = false }
    function setPhotoBackupOpen(open) { photoBackupIndicator.popupOpen = open }
    function photoBackupState() { return photoBackupIndicator.diagnostics() }
    readonly property bool photoBackupOpen: photoBackupIndicator.popupOpen
    readonly property bool photoBackupVisible: photoBackupIndicator.visible
    // INVARIANT: huit pixels de part et d'autre des deux séparateurs identiques.
    spacing: 8
    height: 26

    // CONTRACT: statuts, actions, puis tray en dernier ; callbacks inchangés.
    Row {
        spacing: 6
        height: 26
        NetworkIndicator { wifiDevice: area.wifiDevice; onActivated: area.openPageRequested("wifi") }
        HyprwhsprIndicator {
            service: area.hyprwhsprService
            authenticationActive: area.barWindow.authenticationActive
        }
        HyprwhsprPowerButton {
            service: area.hyprwhsprService
            authenticationActive: area.barWindow.authenticationActive
        }
        BluetoothIndicator { adapter: area.adapter; onActivated: area.openPageRequested("bluetooth") }
        BatteryIndicator { id: batteryIndicator; onActivated: area.openPageRequested("battery") }
        ScrollIcon {
            glyph: area.audioBrightnessController.volumeMuted ? "󰝟" : "󰕾"
            glyphColor: Theme[StatusColorRoles.volume(
                area.audioBrightnessController.volumeAvailable,
                area.audioBrightnessController.volumeMuted)]
            glyphPixelSize: 28
            label: "Volume"
            percent: area.audioBrightnessController.volumePercent
            available: area.audioBrightnessController.volumeAvailable
            clickable: true
            onActivated: area.openPageRequested("audio")
            onAdjusted: steps => {
                area.adjustedFromBar("volume");
                area.audioBrightnessController.adjustVolume(steps);
            }
        }
        ScrollIcon {
            glyph: "󰖨"
            glyphColor: Theme.yellow
            glyphPixelSize: 26
            label: "Luminosité"
            percent: area.audioBrightnessController.brightnessPercent
            available: area.audioBrightnessController.brightnessAvailable
            onAdjusted: steps => {
                area.adjustedFromBar("brightness");
                area.audioBrightnessController.adjustBrightness(steps);
            }
        }
    }
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: 1; height: 14
        color: Theme.separator
    }
    Row {
        spacing: 5
        height: 26
        KeepAwakeIndicator {
            manualActive: area.keepAwakeController.keepAwake
            automaticActive: area.keepAwakeController.applicationRequestCount > 0
            remainingSeconds: area.keepAwakeController.keepAwakeRemainingSeconds
            unlimited: area.keepAwakeController.keepAwakeMinutes === 0
            onActivated: area.openPageRequested("keepAwake")
        }
        UpdatesIndicator {
            id: updatesIndicator
            barWindow: area.barWindow
            onToggleRequested: area.toggleUpdatesRequested()
        }
        RemovableMediaIndicator {
            id: removableMediaIndicator
            onToggleRequested: area.toggleRemovableMediaRequested()
        }
        PhotoBackupIndicator {
            id: photoBackupIndicator
            onToggleRequested: area.togglePhotoBackupRequested()
        }
        PrintingIndicator {
            id: printingIndicator
            onToggleRequested: area.togglePrintingRequested()
        }
        ClipboardIndicator { open: area.clipboardOpen; onToggled: area.toggleClipboardRequested() }
        ControlCenterButton { open: area.controlCenterOpen; onToggled: area.toggleControlCenterRequested() }
    }
    Rectangle {
        visible: tray.implicitWidth > 0
        anchors.verticalCenter: parent.verticalCenter
        width: 1; height: 14
        color: Theme.separator
    }
    Tray { id: tray; barWindow: area.barWindow }
}
