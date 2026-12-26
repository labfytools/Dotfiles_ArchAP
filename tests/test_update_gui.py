"""Fenêtre de mise à jour : lecture de la sortie, puis parcours complet avec faux sudo et yay."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "quickshell/.config/quickshell/labfy-sway/bin"
sys.path.insert(0, str(BIN))
sys.dont_write_bytecode = True
from update_progress import Progress, Screen  # noqa: E402

spec = importlib.util.spec_from_file_location("update_gui", BIN / "update-gui.py")
gui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gui)


class ParserTests(unittest.TestCase):
    def test_screen_rewrites_pacman_bars(self):
        screen = Screen()
        screen.feed("a  10%\ra  90%\r\nb\r\n\x1b[1Fc\x1b[K\r\n\x1b[1")
        screen.feed("mgras\x1b[0m")
        self.assertEqual(screen.text(), "a  90%\nc\ngras")

    def test_progress_never_goes_back(self):
        progress, seen = Progress(), []
        for line in (":: Synchronizing package databases...", " Total (1/2) 1 MiB [##--]  50%",
                     "(1/2) checking keys in keyring", "(2/2) upgrading mesa",
                     ":: Running post-transaction hooks...", "(1/2) Arming ConditionNeedsUpdate..."):
            progress.feed(line)
            seen.append(progress.fraction)
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(progress.fraction, 0.9)
        progress.feed("==> Making package: exemple 1.0-1")
        self.assertTrue(progress.building)
        self.assertEqual(progress.label, "Construction AUR : exemple")
        progress.feed("(1/1) installation de exemple...")
        self.assertEqual(progress.label, "Installation de exemple (1/1)")
        self.assertTrue(progress.installing)

    def test_questions(self):
        for text in (":: Proceed with installation? [Y/n] ", "==> ", "Enter a number (default=1): "):
            screen = Screen()
            screen.feed(text)
            self.assertTrue(screen.question(), text)
        screen.feed("\r\n(1/1) upgrading mesa\r\n")
        self.assertFalse(screen.question())

    def test_argv(self):
        silent, asking = gui.yay_command(False), gui.yay_command(True)
        for command in (silent, asking):
            self.assertEqual(command[:2], ["yay", "-Syu"])
            self.assertIn("--sudoflags=-A", command)
            self.assertIn("--useask=false", command)
        self.assertIn("--noconfirm", silent)
        self.assertNotIn("--noconfirm", asking)


SUDO = '''#!/usr/bin/python3
import os, subprocess, sys
if "-S" in sys.argv:
    sys.exit(0 if sys.stdin.readline() == "bon\\n" else 1)
secret = subprocess.run([os.environ["SUDO_ASKPASS"]], capture_output=True, text=True).stdout
sys.exit(0 if secret == "bon\\n" else 7)
'''
YAY = '''#!/bin/sh
echo ":: Synchronizing package databases..."
sudo -A pacman -Sy || exit $?
echo "(1/1) upgrading factice"
'''
DRIVER = '''
import importlib.util, os, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("update_gui", sys.argv[1])
gui = importlib.util.module_from_spec(spec); spec.loader.exec_module(gui)
Application = gui.build(False)
from gi.repository import GLib
app, seen = Application(), []
def step():
    window = app.get_active_window()
    if window is None:
        return True
    if not seen:
        window.entry.set_text("faux"); window.submit(); seen.append("faux")
    elif seen == ["faux"] and window.error.get_visible():
        window.entry.set_text("bon"); window.submit(); seen.append("bon")
    elif seen == ["faux", "bon"] and window.process and not window.running:
        print("CODE", window.process.returncode, "SECRET", repr(window.password), window.headline.get_label(), flush=True)
        app.quit()
    return True
GLib.timeout_add(100, step)
GLib.timeout_add_seconds(15, app.quit)
app.run([])
'''


class WindowTests(unittest.TestCase):
    def test_password_reaches_only_sudo_of_our_yay(self):
        if not os.environ.get("WAYLAND_DISPLAY"):
            self.skipTest("Session Wayland requise")
        with tempfile.TemporaryDirectory(prefix="labfy-update-gui-") as folder:
            path = Path(folder)
            (path / "runtime").mkdir(mode=0o700)
            for name, body in (("sudo", SUDO), ("yay", YAY), ("systemctl", "#!/bin/sh\n")):
                (path / name).write_text(body)
                (path / name).chmod(0o755)
            (path / "driver.py").write_text(DRIVER)
            display = str(Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"])
            env = dict(os.environ, PATH=f"{path}:/usr/bin", XDG_RUNTIME_DIR=str(path / "runtime"),
                       WAYLAND_DISPLAY=display)
            result = subprocess.run([sys.executable, "-B", str(path / "driver.py"), str(BIN / "update-gui.py")],
                                    env=env, capture_output=True, text=True, timeout=25)
            self.assertIn("CODE 0 SECRET '' Mise à jour terminée", result.stdout, result.stderr)
            self.assertEqual(list((path / "runtime").glob("labfy-askpass-*")), [])
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
