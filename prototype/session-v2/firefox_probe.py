"""Firefox TEST_ONLY : profil neuf explicite, HOME/XDG privés, dix relances.

CONTRAT : aucun fichier Firefox utilisateur ni sessionstore (même test) lu.
Marionette sert uniquement à ouvrir une session d'automatisation puis demander
la fermeture globale propre. Les pages locales modifient elles-mêmes leur titre.
Les observations de résultat viennent exclusivement des top-levels Sway.
"""
import json
import os
from pathlib import Path
import socket
import struct
import sys
import threading
import time
from lab import Lab, ROOT, REPO, atomic_json, until, location

OUT = REPO / "docs/research/session-v2-phase2/firefox.json"


class Marionette:
    def __init__(self, port):
        self.port = port
        self.serial = 0
        end = time.monotonic() + 20
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=2)
                break
            except OSError:
                if time.monotonic() > end: raise
                time.sleep(.1)
        self.sock.settimeout(20)
        self.read()
        self.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"acceptInsecureCerts": False}}})

    def read(self):
        length = bytearray()
        while True:
            c = self.sock.recv(1)
            if not c: raise EOFError("MARIONETTE_CLOSED")
            if c == b":": break
            length.extend(c)
            if len(length) > 8: raise ValueError("MARIONETTE_BOUNDS")
        size = int(length)
        if size > 1024 * 1024: raise ValueError("MARIONETTE_BOUNDS")
        data = bytearray()
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk: raise EOFError("MARIONETTE_CLOSED")
            data.extend(chunk)
        return json.loads(data)

    def call(self, command, parameters=None):
        self.serial += 1
        payload = json.dumps([0, self.serial, command, parameters or {}]).encode()
        self.sock.sendall(str(len(payload)).encode() + b":" + payload)
        response = self.read()
        if response[0] != 1 or response[1] != self.serial or response[2]:
            raise RuntimeError(response)
        return response[3]

    def quit(self):
        self.call("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        self.sock.close()


class Events:
    def __init__(self, path):
        self.connection = socket.socket(socket.AF_UNIX)
        self.connection.settimeout(1)
        self.connection.connect(path)
        payload = b'["window"]'
        self.connection.sendall(struct.pack("<6sII", b"i3-ipc", len(payload), 2) + payload)
        self.stop = False
        self.rows = []
        self.error = None
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        data = bytearray()
        try:
            while not self.stop:
                try:
                    part = self.connection.recv(65536)
                except socket.timeout:
                    continue
                if not part: break
                data.extend(part)
                if len(data) > 4 * 1024 * 1024: raise ValueError("EVENT_BOUNDS")
                while len(data) >= 14:
                    magic, size, kind = struct.unpack("<6sII", data[:14])
                    if magic != b"i3-ipc" or size > 4 * 1024 * 1024: raise ValueError("EVENT_BOUNDS")
                    if len(data) < 14 + size: break
                    item = json.loads(data[14:14 + size])
                    del data[:14 + size]
                    if kind & (1 << 31):
                        container = item.get("container", {})
                        # Seul ce compositeur de test existe sur ce socket.
                        self.rows.append({"change": item.get("change"), "con_id": container.get("id"),
                                          "title": container.get("name"), "app_id": container.get("app_id")})
                        if len(self.rows) > 2000: raise ValueError("EVENT_COUNT_BOUNDS")
        except Exception as exc:
            self.error = str(exc)

    def close(self):
        self.stop = True
        self.thread.join(timeout=2)
        self.connection.close()


def metadata(lab):
    tree = lab.tree()
    return [{"con_id": n["id"], "app_id": n["app_id"], "pid": n.get("pid"),
             "title": n.get("name"), "class": n.get("window_properties", {}).get("class"),
             "instance": n.get("window_properties", {}).get("instance"),
             "marks": n.get("marks"), "position": location(tree, n["id"]),
             "focused": n.get("focused")} for n in lab.windows()]


def label(row):
    title = row.get("title") or ""
    return "A" if "TEST_ONLY_A" in title else "B" if "TEST_ONLY_B" in title else "UNKNOWN"


def main():
    cycles = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    output = OUT if cycles else OUT.with_name("firefox-title.json")
    result = {"scope": "NEW_TEST_PROFILE_ONLY", "cycles": [], "user_profile_access": False,
              "sessionstore_read": False, "web_content_read": False}
    with Lab() as lab:
        private = lab.directory / "firefox-test"
        profile = private / "profile"
        profile.mkdir(parents=True, mode=0o700)
        env = dict(lab.env)
        # Il s'agit de l'environnement du SEUL enfant de test, jamais du shell
        # utilisateur. L'isolation empêche tout fallback de profil vers le home réel.
        for key, name in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state")):
            path = private / name
            path.mkdir(mode=0o700)
            env[key] = str(path)
        env.update(MOZ_ENABLE_WAYLAND="1", MOZ_NO_REMOTE="1", GTK_USE_PORTAL="0",
                   DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(private / "no-user-bus"))
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        prefs = {"browser.startup.page": 3, "browser.shell.checkDefaultBrowser": False,
                 "browser.aboutwelcome.enabled": False, "browser.startup.homepage_override.mstone": "ignore",
                 "browser.sessionstore.resume_from_crash": True, "browser.sessionstore.interval": 1000,
                 "browser.warnOnQuitShortcut": False, "browser.tabs.warnOnClose": False,
                 "browser.sessionstore.warnOnQuit": False, "browser.sessionstore.restore_on_demand": False,
                 "browser.newtabpage.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
                 "toolkit.telemetry.enabled": False, "app.update.auto": False,
                 "marionette.port": port, "marionette.debugging.clicktostart": False,
                 "remote.prefs.recommended": False}
        (profile / "user.js").write_text("\n".join(f'user_pref({json.dumps(k)}, {json.dumps(v)});' for k, v in prefs.items()) + "\n")
        result["profile_directory"] = str(profile)
        result["version"] = __import__("subprocess").run(["firefox", "--version"], capture_output=True, text=True).stdout.strip()
        def launch(initial=False):
            args = ["firefox", "--no-remote", "--profile", str(profile), "--marionette"]
            if initial:
                args += ["--new-window", (ROOT / "pages/A.html").as_uri(), "--new-window", (ROOT / "pages/B.html").as_uri()]
            return lab.spawn(args, env=env)

        lab.command('workspace "TEST_ONLY_FIREFOX"')
        process = launch(initial=True)
        client = Marionette(port)
        until(lambda: sorted(label(n) for n in metadata(lab)) == ["A", "B"], 20)
        result["initial_metadata"] = metadata(lab)
        print("initial", [label(n) for n in result["initial_metadata"]], flush=True)
        if cycles == 0:
            # Le premier démarrage présente des variantes de suffixe de marque.
            # Le test d'identité compare deux fenêtres issues du même chemin natif.
            client.quit()
            process.wait(timeout=20)
            until(lambda: not lab.windows())
            process = launch()
            client = Marionette(port)
            until(lambda: sorted(label(n) for n in metadata(lab)) == ["A", "B"], 20)
            result["identity_setup_native_relaunch"] = True
        # Un même contenu synthétique peut changer de titre : les hashes changent
        # aussi, et deux contenus différents peuvent publier le même titre.
        until(lambda: len(metadata(lab)) == 2 and all("TEST_ONLY_SHARED" in n["title"] for n in metadata(lab)), 15)
        # Firefox peut ajouter le suffixe de marque après le premier événement.
        # Attendre l'égalité effective des titres top-level, pas seulement un préfixe.
        if cycles == 0:
            until(lambda: len({n["title"] for n in metadata(lab)}) == 1, 3)
        result["title_collision_metadata"] = metadata(lab)
        until(lambda: sorted(label(n) for n in metadata(lab)) == ["A", "B"], 15)
        for cycle in range(1, cycles + 1):
            before = metadata(lab)
            # Le snapshot logique A,B est aussi un état Sway réellement observé.
            if [label(n) for n in before] == ["B", "A"]:
                a = next(n["con_id"] for n in before if label(n) == "A")
                b = next(n["con_id"] for n in before if label(n) == "B")
                lab.command(f'[con_id={a}] swap container with con_id {b}')
            before = metadata(lab)
            assert [label(n) for n in before] == ["A", "B"]
            # Alterner le dernier focus teste une cause plausible de permutation.
            wanted = "A" if cycle % 2 else "B"
            focus = next(n["con_id"] for n in before if label(n) == wanted)
            lab.command(f'[con_id={focus}] focus')
            lab.command(f'[con_id={focus}] mark --add TEST_ONLY_PREVIOUS_CYCLE')
            client.quit()
            process.wait(timeout=20)
            until(lambda: not lab.windows(), 10)
            clean_exit = process.returncode
            events = Events(lab.socket)
            started = time.monotonic()
            process = launch()
            client = Marionette(port)
            until(lambda: sorted(label(n) for n in metadata(lab)) == ["A", "B"], 25)
            time.sleep(.3)
            after = metadata(lab)
            events.close()
            ids = []
            for e in events.rows:
                if e["change"] == "new" and e["con_id"] not in ids:
                    ids.append(e["con_id"])
            by_id = {n["con_id"]: label(n) for n in after}
            row = {"cycle": cycle, "last_focus": wanted, "logical_snapshot": ["A", "B"],
                   "snapshot_tree_order": [label(n) for n in before],
                   "clean_exit": clean_exit, "creation_order": [by_id.get(i, "TRANSIENT") for i in ids],
                   "get_tree_order": [label(n) for n in after], "top_levels": after,
                   "new_event_initial_titles": [e["title"] for e in events.rows if e["change"] == "new"],
                   "event_error": events.error, "elapsed_ms": (time.monotonic() - started) * 1000,
                   "marks_persisted": any(n["marks"] for n in after), "count": len(after)}
            result["cycles"].append(row)
            atomic_json(output, result)
            print("cycle", cycle, row["creation_order"], row["get_tree_order"], "exit", clean_exit, flush=True)
        client.quit()
        process.wait(timeout=20)
        until(lambda: not lab.windows(), 10)
        result["final_exit"] = process.returncode
        result["cleanup"] = "Firefox TEST_ONLY quitté proprement, compositeur arrêté par le harness"
        result["identity_verdict"] = "UNPROVEN"
        result["title_verdict"] = "UNSTABLE_AND_INSUFFICIENT"
        result["order_contractually_stable"] = False
        result["order_empirically_stable"] = len({tuple(c["creation_order"]) for c in result["cycles"]}) == 1
        atomic_json(output, result)


if __name__ == "__main__": main()
