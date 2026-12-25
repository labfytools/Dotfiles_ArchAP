#!/usr/bin/python -B
"""Run under dbus-run-session: exercise actual D-Bus owner replacement in isolation."""
import os
from pathlib import Path
import subprocess
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

APP = "proton.vpn.app.gtk"
ITEM = "org.kde.StatusNotifierItem-" + APP + "-" + str(os.getpid())
WATCHER = "org.kde.StatusNotifierWatcher"
SCRIPT = Path(__file__).resolve().parents[1] / "bin/.local/bin/labfy-proton-vpn"


class Watcher(dbus.service.Object):
    def __init__(self):
        self.bus = dbus.SessionBus(private=True)
        self.bus.set_exit_on_disconnect(False)
        self.name = dbus.service.BusName(WATCHER, bus=self.bus, do_not_queue=True)
        self.items = []
        super().__init__(self.name, "/StatusNotifierWatcher")

    @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="ss", out_signature="v")
    def Get(self, interface, property_name):
        assert interface == WATCHER and property_name == "RegisteredStatusNotifierItems"
        return dbus.Array(self.items, signature="s")

    @dbus.service.method(WATCHER, in_signature="s", out_signature="")
    def RegisterStatusNotifierItem(self, name):
        self.items.append(str(name) + "/StatusNotifierItem")

    def stop(self):
        self.remove_from_connection()
        self.bus.release_name(WATCHER)
        self.name = None
        self.bus.close()


def main():
    # Refuse a run on the desktop session, even when invoked by mistake.
    if (not os.environ.get("LABFY_PROTON_PRIVATE_BUS")
            or not os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").startswith("unix:")
            or "/run/user/" in os.environ["DBUS_SESSION_BUS_ADDRESS"]):
        raise SystemExit("Use LABFY_PROTON_PRIVATE_BUS=1 dbus-run-session -- python -B tests/proton-vpn-watcher-restart.py")
    DBusGMainLoop(set_as_default=True)
    app_bus = dbus.SessionBus(private=True)
    app_bus.set_exit_on_disconnect(False)
    app_name = dbus.service.BusName(APP, bus=app_bus, do_not_queue=True)
    item_name = dbus.service.BusName(ITEM, bus=app_bus, do_not_queue=True)
    first = Watcher()
    state = {"watcher": first, "phase": 0, "ticks": 0, "ok": False}
    child = subprocess.Popen([str(SCRIPT), "--watch"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    loop = GLib.MainLoop()

    def check():
        state["ticks"] += 1
        current = state["watcher"]
        expected = [ITEM + "/StatusNotifierItem"]
        if child.poll() is not None or state["ticks"] > 100 or len(current.items) > 1:
            loop.quit()
            return False
        if state["phase"] == 0 and current.items == expected:
            # Release the original name and export a fresh watcher on a new connection.
            current.stop()
            state["watcher"] = Watcher()
            state["phase"] = 1
        elif state["phase"] == 1 and current.items == expected:
            state["phase"] = 2
            state["ticks"] = 0
        elif state["phase"] == 2 and state["ticks"] >= 8:
            state["ok"] = current.items == expected
            loop.quit()
            return False
        return True

    GLib.timeout_add(100, check)
    try:
        loop.run()
    finally:
        if child.poll() is None:
            child.terminate()
        output, errors = child.communicate(timeout=3)
        state["watcher"].stop()
        del item_name, app_name
        app_bus.close()
    print(output, end="")
    if errors:
        print(errors, file=sys.stderr, end="")
    assert state["ok"], "Watcher restart did not restore exactly one Proton icon"
    assert output.count("Icône Proton VPN réinscrite") == 2, output
    print("PASS : inscription initiale, remplacement du propriétaire D-Bus, réinscription unique.")


if __name__ == "__main__":
    main()
