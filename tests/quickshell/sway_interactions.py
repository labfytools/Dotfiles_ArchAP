#!/usr/bin/env python3
"""Real title events and Escape shortcuts in a private Sway session."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "quickshell/.config/quickshell/labfy-sway"
sys.path.insert(0, str(ROOT / "tests/session_v2/fixtures"))
from headless import Lab


FIXTURE = """//@ pragma UseQApplication
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "SOURCE/applications" as Apps
import "SOURCE/controlcenter" as Controls
import "SOURCE/datecenter" as Date
import "SOURCE/scratchpad" as Drawer
import "SOURCE/notifications" as Notes
ShellRoot {
    id: fixture
    Notes.NotificationService { id: notifications }
    Drawer.DrawerService { id: drawer }
    QtObject { id: keepAwake; property bool keepAwake: false }
    PanelWindow {
        id: bar
        anchors { top: true; left: true; right: true }
        implicitHeight: 32
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        Item {
            id: clock
            width: 200; height: 32
            Shortcut { sequence: "F6"; onActivated: calendar.requestOpen() }
            Shortcut {
                sequence: "F7"
                onActivated: {
                    controls.openPage("battery");
                    controls.visible = true;
                }
            }
        }
    }
    Date.DateCenter { id: calendar; barWindow: bar; clockItem: clock; notificationService: notifications }
    Controls.ControlCenter { id: controls; barWindow: bar; keepAwakeController: keepAwake }
    function hasFocusedInput(item) {
        return item && ((item.activeFocus && item.maximumLength === 3)
            || item.children.some(child => hasFocusedInput(child)));
    }
    IpcHandler {
        target: "interactions"
        function hideBar(): void { bar.visible = false; }
        function state(): string {
            return JSON.stringify({
                calendarOpen: calendar.visible, controlsOpen: controls.visible,
                inputFocused: controls.visible && fixture.hasFocusedInput(controls.contentItem),
                windows: Apps.FavoritesService.windows, drawer: drawer.entries
            });
        }
    }
}
"""

# Capture the real snapshot before blocking its delivery. This lets the test
# produce a genuine new compositor title while an older response is in flight.
TRACE_PYTHON = """#!/usr/bin/python3
import os
from pathlib import Path
import subprocess
import sys
import time

args = sys.argv[1:]
root = Path(os.environ["INTERACTIONS_TEST_DIR"])
if len(args) == 3 and (args[1].endswith("/scratchpad/backend.py") and args[2] == "list"
                       or args[1].endswith("/applications/backend.py") and args[2] == "windows"):
    trace = root / (args[2] + ".trace")
    with trace.open("a") as output:
        output.write("start\\n")
    result = subprocess.run(["/usr/bin/python3", *args], stdout=subprocess.PIPE, timeout=8)
    gate = root / "hold"
    if gate.exists():
        (root / (args[2] + ".held")).touch()
        deadline = time.monotonic() + 6
        while gate.exists() and time.monotonic() < deadline:
            time.sleep(.02)
    sys.stdout.buffer.write(result.stdout)
    sys.exit(result.returncode)
os.execv("/usr/bin/python3", ["/usr/bin/python3", *args])
"""

KITTY_TITLES = """
from pathlib import Path
import sys
import time

path = Path(sys.argv[1])
previous = None
deadline = time.monotonic() + 90
while time.monotonic() < deadline:
    title = path.read_text()
    if title != previous:
        print(f"\\x1b]2;{title}\\x07", end="", flush=True)
        previous = title
    time.sleep(.025)
"""


def wait_for(check, description, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := check():
            return result
        time.sleep(.05)
    raise AssertionError(description)


def run_fixture(lab):
    tools = lab.directory / "tools"
    tools.mkdir()
    wrapper = tools / "python3"
    wrapper.write_text(TRACE_PYTHON)
    wrapper.chmod(0o700)
    config = Path(lab.env["XDG_CONFIG_HOME"]) / "quickshell"
    config.mkdir()
    (config / "labfy-sway").symlink_to(SOURCE)
    lab.env.update(
        PATH=f"{tools}:{lab.env['PATH']}",
        QT_QPA_PLATFORM="wayland",
        DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={lab.directory / 'no-system-bus'}",
        INTERACTIONS_TEST_DIR=str(lab.directory),
    )
    quickshell = os.environ.get("LABFY_TEST_QUICKSHELL", "quickshell")
    fixture = lab.directory / "interactions.qml"
    fixture.write_text(FIXTURE.replace("SOURCE", SOURCE.as_uri()))
    lab.start(["dbus-run-session", "--", quickshell, "-p", str(fixture), "--no-color"])

    def call(*argv, check=True):
        return subprocess.run(argv, env=lab.env, text=True, capture_output=True, check=check, timeout=5)

    def ipc(method, check=True):
        return call(quickshell, "-p", str(fixture), "ipc", "call", "interactions", method, check=check)

    def state():
        result = ipc("state", check=False)
        return json.loads(result.stdout) if result.returncode == 0 else {}

    # The headless seat has no hardware keyboard. Keep a virtual keyboard
    # registered while observing which production item currently has focus.
    lab.start(["wtype", "-s", "18000"])
    wait_for(state, "Quickshell fixture has no IPC")
    call("wtype", "-k", "F6")
    wait_for(lambda: state().get("calendarOpen"), "Calendar did not open")
    call("wtype", "-k", "Escape")
    wait_for(lambda: state().get("calendarOpen") is False, "Escape did not close the calendar")
    call("wtype", "-k", "F7")
    wait_for(lambda: state().get("inputFocused"), "Battery input did not receive focus")
    call("wtype", "-k", "Escape")
    wait_for(lambda: state().get("controlsOpen") is False, "Escape did not close the focused input's panel")
    ipc("hideBar")
    print("Escape closes both panels, including from a focused input")

    def kitty(role):
        title_file = lab.directory / f"{role}.title"
        title_file.write_text(role)
        identity = f"TEST_ONLY.{role}"
        lab.start(["kitty", "--config", "NONE", "--class", identity, "-o", "linux_display_server=wayland",
                   "-o", "confirm_os_window_close=0",
                   "/usr/bin/python3", "-u", "-c", KITTY_TITLES, str(title_file)])
        identifier = wait_for(lambda: next((w["id"] for w in lab.windows()
                                            if w["app_id"] == identity), None), f"{role} absent")
        return identifier, title_file

    normal_id, normal_titles = kitty("normal")
    drawer_id, drawer_titles = kitty("drawer")
    lab.command(f"[con_id={drawer_id}] move scratchpad")

    def row(model, identifier, current=None):
        rows = (state() if current is None else current).get(model, [])
        return next((item for item in rows if str(item["id"]) == str(identifier)), {})

    def set_title(identifier, title_file, title):
        temporary = title_file.with_suffix(".tmp")
        temporary.write_text(title)
        temporary.replace(title_file)
        wait_for(lambda: any(w["id"] == identifier and w["name"] == title for w in lab.windows()),
                 f"Compositor did not receive {title!r}")

    wait_for(lambda: row("drawer", drawer_id) and row("windows", normal_id), "Initial snapshot missing")
    time.sleep(.35)
    traces = [lab.directory / f"{operation}.trace" for operation in ("list", "windows")]

    def snapshots():
        return [len(trace.read_text().splitlines()) for trace in traces]

    baseline = snapshots()
    for index in range(8):
        set_title(normal_id, normal_titles, f"normal {index}")
        set_title(drawer_id, drawer_titles, f"drawer {index}")
    try:
        wait_for(lambda: row("windows", normal_id).get("title") == "normal 7"
                 and row("drawer", drawer_id).get("title") == "drawer 7", "Live titles did not arrive")
    except AssertionError as error:
        sway_titles = [(node["id"], node.get("name")) for node in lab.windows()]
        raise AssertionError(str(error), state(), sway_titles) from error
    time.sleep(.25)
    assert snapshots() == baseline, (baseline, snapshots())
    assert not row("drawer", normal_id)
    print("16 title events, zero snapshots, live titles in dock and drawer")

    gate = lab.directory / "hold"
    gate.touch()
    try:
        lab.command(f"[con_id={drawer_id}] scratchpad show")
        wait_for(lambda: all((lab.directory / f"{path.stem}.held").exists() for path in traces),
                 "Structural event did not start both snapshots")
        set_title(normal_id, normal_titles, "normal during read")
        set_title(drawer_id, drawer_titles, "drawer during read")
        wait_for(lambda: row("windows", normal_id).get("title") == "normal during read"
                 and row("drawer", drawer_id).get("title") == "drawer during read",
                 "Live titles did not arrive during snapshots")
    finally:
        gate.unlink()
    wait_for(lambda: row("drawer", drawer_id).get("shown")
             and row("windows", drawer_id).get("workspace") not in (None, "__i3_scratch"),
             "Snapshot did not restore live membership and workspace")
    assert row("windows", normal_id)["title"] == "normal during read"
    assert row("drawer", drawer_id)["title"] == "drawer during read"
    lab.command(f"[con_id={normal_id}] kill")
    lab.wait_absent([normal_id])
    wait_for(lambda: not row("windows", normal_id), "Closed window stayed in the dock")
    print("Structural changes stay authoritative, and snapshots preserve newer titles")


if __name__ == "__main__":
    with Lab() as lab:
        print(f"Test directory {lab.directory}", flush=True)
        run_fixture(lab)
