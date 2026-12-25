#!/usr/bin/env python3
"""Exclusion des panneaux de la barre, par IPC dans un Sway privé."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SHELL = ROOT / "quickshell/.config/quickshell/labfy-sway/shell.qml"
sys.path.insert(0, str(ROOT / "tests/fixtures"))
from headless import Lab

QS = os.environ.get("LABFY_TEST_QUICKSHELL", "quickshell")

with Lab() as lab:
    lab.env.update(DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={lab.directory / 'no-system-bus'}",
                   QT_QPA_PLATFORM="wayland")
    lab.start(["dbus-run-session", "--", QS, "-p", str(SHELL), "--no-color"])

    def ipc(*argv, check=True):
        return subprocess.run([QS, "-p", str(SHELL), "ipc", *argv], env=lab.env,
                              text=True, capture_output=True, check=check, timeout=5).stdout

    def wait(check, description):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if check():
                return
            time.sleep(.05)
        raise AssertionError(description + "\n" + (lab.directory / "child-1.log").read_text()[-3000:])

    wait(lambda: "updatesUi-" in ipc("show", check=False), "IPC indisponible")
    screen = next(line.split("updatesUi-")[1].strip()
                  for line in ipc("show").splitlines() if "updatesUi-" in line)

    def call(target, *argv):
        return ipc("call", f"{target}-{screen}", *argv).strip()

    # WHY: les popups à grab (mises à jour, centre de contrôle…) exigent une entrée
    # réelle avant de s'afficher ; seuls les panneaux layer-shell sont observés.
    is_open = {
        "overview": lambda: call("overviewUi", "active") == "true",
        "clipboard": lambda: json.loads(call("clipboardUi", "state"))["visible"],
        "applications": lambda: json.loads(call("applicationsUi", "state"))["loaded"],
    }
    openers = {
        "overview": ("overviewUi", "open"),
        "clipboard": ("clipboardUi", "toggle"),
        "applications": ("applicationsUi", "toggle"),
    }
    others = {"page": ("appearanceUi", "openPage", "battery"),
              "windowMenu": ("appearanceUi", "openWindowMenu")}

    for name, opener in openers.items():
        # Chaque autre ouverture, y compris l'IPC du centre de contrôle, ferme ce panneau.
        for rival, command in {**openers, **others}.items():
            if rival == name:
                continue
            assert call(*opener) == "true", name
            wait(is_open[name], f"{name} ne s'ouvre pas")
            call(*command)
            wait(lambda: not is_open[name](), f"{rival} laisse {name} ouvert")
            if rival in is_open:
                wait(is_open[rival], f"{rival} ne s'ouvre pas après {name}")
            call("appearanceUi", "openPage", "main")
            call("appearanceUi", "close")
            wait(lambda: not any(check() for check in is_open.values()), "nettoyage incomplet")
    # Une bascule relue avant la fermeture générale referme bien son propre panneau.
    call("applicationsUi", "toggle")
    wait(is_open["applications"], "applications ne s'ouvre pas")
    call("applicationsUi", "toggle")
    wait(lambda: not is_open["applications"](), "applications ne se referme pas")
    log = (lab.directory / "child-1.log").read_text()
    assert "ReferenceError" not in log and "Binding loop" not in log, log
    print("Exclusion des panneaux de la barre: PASS")
