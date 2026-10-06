"""Pilote Phase 2B : profil, application Firefox et native manifests privés.

CONTRACT : tout navigateur lancé appartient au compositeur TEST_ONLY. Aucun
profil existant lu. L'application copiée reste binaire-identique au paquet local.
Les preuves ne contiennent ni titre, ni URL, ni état interne de navigation.
"""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import threading
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "prototype/session-v2"))
from lab import Lab, Surfaces, atomic_json, build_helper, until, location
from firefox_probe import Marionette
from engine import Engine
from model import WorkspaceTree, SplitNode, WindowSlot
from native_host import read_message, write_message

OUT = REPO / "docs/research/session-v2-phase2b/results.json"
EXTENSION = "labfy-window-identity-test@labfy.invalid"


class Research:
    def __init__(self, lab):
        self.lab = lab
        self.private = lab.directory / "identity"
        self.private.mkdir(mode=0o700)
        self.env = dict(lab.env)
        for key, name in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
                          ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state")):
            path = self.private / name
            path.mkdir(mode=0o700)
            self.env[key] = str(path)
        self.env.update(MOZ_ENABLE_WAYLAND="1", MOZ_NO_REMOTE="1", GTK_USE_PORTAL="0",
                        DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(self.private / "no-user-bus"))
        self.profile = self.private / "profile"
        self.profile.mkdir(mode=0o700)
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            self.port = reserve.getsockname()[1]
        prefs = {"browser.startup.page": 3, "browser.shell.checkDefaultBrowser": False,
                 "browser.aboutwelcome.enabled": False, "browser.startup.homepage_override.mstone": "ignore",
                 "browser.sessionstore.resume_from_crash": True, "browser.sessionstore.interval": 1000,
                 "browser.warnOnQuitShortcut": False, "browser.tabs.warnOnClose": False,
                 "browser.sessionstore.warnOnQuit": False, "browser.sessionstore.restore_on_demand": False,
                 "browser.newtabpage.enabled": False, "datareporting.policy.dataSubmissionEnabled": False,
                 "toolkit.telemetry.enabled": False, "app.update.auto": False,
                 "marionette.port": self.port, "remote.prefs.recommended": False,
                 "extensions.autoDisableScopes": 0, "extensions.enabledScopes": 15,
                 "extensions.sideloadScopes": 15, "extensions.startupScanScopes": 15}
        (self.profile / "user.js").write_text("\n".join(f'user_pref({json.dumps(k)}, {json.dumps(v)});' for k,v in prefs.items()) + "\n")
        # Pas de patch binaire, pas de désactivation globale de signature : le
        # paquet Arch autorise déjà son application scope non signé.
        self.app = self.private / "firefox"
        shutil.copytree("/usr/lib/firefox", self.app, symlinks=True)
        extensions = self.app / "browser/extensions"
        extensions.mkdir(exist_ok=True)
        with zipfile.ZipFile(extensions / (EXTENSION + ".xpi"), "w") as archive:
            for file in sorted((HERE / "extension").iterdir()): archive.write(file, file.name)
            archive.write(HERE / "pages/B.html", "B.html")
        self.listener = socket.socket(socket.AF_UNIX)
        self.control_path = str(self.private / "control.sock")
        self.listener.bind(self.control_path)
        os.chmod(self.control_path, 0o600)
        self.listener.listen(2)
        self.listener.settimeout(20)
        native_dir = Path(self.env["HOME"]) / ".mozilla/native-messaging-hosts"
        native_dir.mkdir(parents=True, mode=0o700)
        self.host_manifest = native_dir / "labfy_test_identity.json"
        for name, script, arg in (("labfy_test_identity", "native_host.py", lab.socket),
                                  ("labfy_test_control", "control_host.py", self.control_path)):
            launcher = self.private / name
            launcher.write_text("#!/usr/bin/python3\nimport sys\nsys.dont_write_bytecode=True\nsys.path.insert(0," + repr(str(HERE)) + ")\nfrom " + script[:-3] + " import main\nmain(" + repr(arg) + ")\n")
            launcher.chmod(0o700)
            atomic_json(native_dir / (name + ".json"), {"name": name, "description": "TEST_ONLY", "path": str(launcher),
                       "type": "stdio", "allowed_extensions": [EXTENSION]})
        self.request = 0
        self.connection = None
        self.stream = None
        self.proc = None

    def accept(self):
        if self.stream: self.stream.close()
        if self.connection: self.connection.close()
        self.connection, _ = self.listener.accept()
        self.stream = self.connection.makefile("rwb", buffering=0)
        ready = read_message(self.stream)
        assert ready["state"] == "ready", ready
        return ready

    def launch(self, initial=False, provider=True):
        args = [str(self.app / "firefox"), "--no-remote", "--profile", str(self.profile), "--marionette", "--name", "TEST_ONLY_FIREFOX"]
        if initial:
            args += ["--new-window", (HERE / "pages/A.html").as_uri()]
        self.proc = self.lab.spawn(args, env=self.env)
        self.client = Marionette(self.port)
        ready = self.accept() if provider else None
        until(lambda: len(self.firefox()) == (1 if initial else 2), 15)
        return ready

    def firefox(self): return [n for n in self.lab.windows() if n["app_id"] == "TEST_ONLY_FIREFOX"]

    def command(self, op, **fields):
        self.request += 1
        write_message(self.stream, {"request": self.request, "op": op, **fields})
        answer = read_message(self.stream)
        assert answer["request"] == self.request, answer
        return answer

    def mapped(self, **kwargs):
        answer = self.command("map", **kwargs)
        assert answer["result"] == "OK", answer
        self.clean()
        return answer

    def clean(self):
        until(lambda: all(not (n.get("name") or "").startswith("[LABFY:") for n in self.firefox()))

    def quit(self):
        self.client.quit()
        self.proc.wait(timeout=20)
        assert self.proc.returncode == 0
        until(lambda: not self.firefox())

    def close(self):
        if self.stream: self.stream.close()
        if self.connection: self.connection.close()
        self.listener.close()


def exact_assignment(expected, rows, available=True):
    """Preflight pur : aucune dégradation vers titre/ordre ou cardinalité seule."""
    if not available: return "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE"
    values = [r["uuid"] for r in rows]
    if len(values) != len(set(values)): return "EXACT_WINDOW_IDENTITY_COLLISION"
    if None in values or not set(expected).issubset(values): return "EXACT_WINDOW_IDENTITY_MISSING"
    if set(values) != set(expected): return "UNEXPECTED_EXTRA_WINDOW"
    return "OK"


def extended(research, expected, uuid_a, uuid_b, result):
    lab = research.lab
    checks = result["runtime_checks"] = []
    def record(name, ok, **fields):
        row = {"name": name, "pass": bool(ok), **fields}
        checks.append(row)
        atomic_json(OUT, result)
        assert ok, row
        print(name, "PASS", flush=True)

    rows = research.mapped()["rows"]
    until(lambda: len({n.get("name") for n in research.firefox()}) == 1, 5)
    record("duplicate_titles", len({r["uuid"] for r in rows}) == 2)
    samples = {"changed": False, "stop": False}
    def sample():
        previous = None
        while not samples["stop"]:
            # Comparaison transitoire TEST_ONLY ; aucune chaîne de titre conservée.
            current = tuple((n["id"], n.get("name")) for n in research.firefox())
            if previous is not None and current != previous: samples["changed"] = True
            previous = current
            time.sleep(.025)
    sampler = threading.Thread(target=sample)
    sampler.start()
    try: changing = research.mapped(mode="changing")
    finally:
        samples["stop"] = True
        sampler.join()
    record("changing_titles", samples["changed"] and {r["uuid"] for r in changing["rows"]} == expected,
           times=changing["times"])
    for mode, code in (("exception", "TEST_EXCEPTION"), ("timeout", "CORRELATION_TIMEOUT")):
        reply = research.command("map", mode=mode)
        research.clean()
        record("cleanup_" + mode, reply["result"] == code, result=reply["result"])

    manifest = research.host_manifest
    disabled = manifest.with_suffix(".disabled")
    manifest.rename(disabled)
    try:
        missing = research.command("map")
        research.clean()
        record("native_host_absent", missing["result"] == "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE")
    finally: disabled.rename(manifest)
    after_host = research.mapped()
    record("native_host_restart", {r["uuid"] for r in after_host["rows"]} == expected)
    research.command("reload")
    ready = research.accept()
    record("background_restart", {r["uuid"] for r in ready["rows"]} == expected)
    research.command("reload-with-preface")
    until(lambda: any((n.get("name") or "").startswith("[LABFY:") for n in research.firefox()))
    ready = research.accept()
    research.clean()
    record("background_restart_cleans_preface", {r["uuid"] for r in ready["rows"]} == expected)
    a = next(r for r in research.mapped()["rows"] if r["uuid"] == uuid_a)
    b = next(r for r in research.mapped()["rows"] if r["uuid"] == uuid_b)
    research.command("remove-value", windowId=a["windowId"])
    reply = research.command("map")
    record("missing_uuid", reply["result"] == "EXACT_WINDOW_IDENTITY_MISSING")
    research.command("set-value", windowId=a["windowId"], uuid=uuid_a)
    research.command("set-value", windowId=b["windowId"], uuid=uuid_a)
    reply = research.command("map")
    record("duplicate_uuid", reply["result"] == "EXACT_WINDOW_IDENTITY_COLLISION")
    research.command("set-value", windowId=b["windowId"], uuid=uuid_b)

    extra = research.command("create-test-window")
    extra_id = extra["windowId"]
    three = research.mapped()
    new_uuid = next(r["uuid"] for r in three["rows"] if r["windowId"] == extra_id)
    record("new_window_three_mapping", new_uuid not in expected and len(three["rows"]) == 3,
           result=exact_assignment(expected, three["rows"]), times=three["times"])
    assert exact_assignment(expected, three["rows"]) == "UNEXPECTED_EXTRA_WINDOW"
    research.command("create-test-window")
    research.command("create-test-window")
    five = research.mapped()
    record("five_window_mapping", len(five["rows"]) == 5, times=five["times"])
    for row in five["rows"]:
        if row["uuid"] not in expected: research.command("remove-test-window", windowId=row["windowId"])
    until(lambda: len(research.firefox()) == 2)
    research.clean()

    # Inverser réellement l'ordre de création : fermer/restaurer A tandis que B
    # reste présente. Les UUID persistantes constituent l'oracle, pas les titres.
    rows = research.mapped()["rows"]
    a = next(r for r in rows if r["uuid"] == uuid_a)
    reply = research.command("close-restore", windowId=a["windowId"])
    record("inverted_runtime_creation", [r["uuid"] for r in reply["rows"]] == [uuid_b, uuid_a],
           runtime_uuid_order=[r["uuid"] for r in reply["rows"]])
    research.quit()
    restored = research.launch()
    record("inverted_full_restart", [r["uuid"] for r in restored["rows"]] == [uuid_b, uuid_a],
           runtime_uuid_order=[r["uuid"] for r in restored["rows"]])
    mapped = research.mapped()
    by_uuid = {r["uuid"]: r["con_id"] for r in mapped["rows"]}
    # L'ordre tree est forcé B,A s'il diffère, uniquement sur ces deux surfaces.
    if [n["id"] for n in research.firefox()] != [by_uuid[uuid_b], by_uuid[uuid_a]]:
        lab.command(f'[con_id={by_uuid[uuid_a]}] swap container with con_id {by_uuid[uuid_b]}')
    until(lambda: len({n.get("name") for n in research.firefox()}) == 1)
    same = research.firefox()
    record("identical_titles_inverted_order", len({n["pid"] for n in same}) == 1 and
           len({n["app_id"] for n in same}) == 1 and [n["id"] for n in same] == [by_uuid[uuid_b], by_uuid[uuid_a]],
           uuid_tree_order=[uuid_b, uuid_a], same_pid=True, same_app_id=True, identical_titles=True)

    binary = build_helper(lab.directory)
    anchors = Surfaces(lab, binary)
    tree = WorkspaceTree("TEST_ONLY_EXACT", SplitNode("splitv", (
        WindowSlot("A"), SplitNode("splith", (WindowSlot("K"), WindowSlot("B"))))))
    engine = Engine(lab, [tree], uuid.uuid4().hex, anchors.proc.pid, anchors.pidfd, anchors.create,
                    expected_app_ids={"A": "TEST_ONLY_FIREFOX", "B": "TEST_ONLY_FIREFOX", "K": "TEST_ONLY_KITTY"})
    try:
        engine.build()
        lab.command('workspace "TEST_ONLY_STAGE"')
        kitty_id = lab.kitty("TEST_ONLY_KITTY")
        # Nouvelle corrélation, après création anchors ; aucune réutilisation d'un
        # con_id d'un cycle antérieur. Consommer volontairement B avant A.
        current = research.mapped()
        ids = {r["uuid"]: r["con_id"] for r in current["rows"]}
        slots = {"A": ids[uuid_a], "B": ids[uuid_b], "K": kitty_id}
        for slot in ("B", "K", "A"):
            node = next(n for n in lab.windows() if n["id"] == slots[slot])
            engine.swap(slot, node, "TEST_ONLY_EXACT")
        engine.cleanup()
        final = engine.verify(slots)
        engine.focus(slots["A"])
        final_mapping = research.mapped()
        observed = {r["uuid"]: location(lab.tree(), r["con_id"]) for r in final_mapping["rows"]}
        record("exact_firefox_anchors_swap", observed[uuid_a][0] == "TEST_ONLY_EXACT" and
               observed[uuid_b][0] == "TEST_ONLY_EXACT" and
               {r["uuid"]: r["con_id"] for r in final_mapping["rows"]} == ids,
               final_tree=final, uuid_positions=observed, swaps=engine.swaps,
               anchors_remaining=sum(n["app_id"].startswith("labfy-session-v2-anchor-") for n in lab.windows()))
    finally:
        engine.cleanup()
        anchors.close()
    record("provider_unavailable_preflight", exact_assignment(expected, [], False) == "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE")


def unavailable_extension(research, result):
    """Dernier test destructif du SEUL profil jetable : extension réellement absente.

Ne pas utiliser ensuite ce profil pour une preuve de persistance : Firefox peut
nettoyer les données d'une extension désinstallée. Pas de lecture de ces données.
"""
    xpi = research.app / "browser/extensions" / (EXTENSION + ".xpi")
    # Firefox nettoie les fichiers renommés à l'intérieur de son répertoire
    # extensions. Conserver le paquet hors du périmètre scanné du navigateur.
    disabled = research.private / "disabled-test-extension.xpi"
    xpi.rename(disabled)
    try:
        research.lab.command('workspace "TEST_ONLY_STAGE"')
        research.launch(provider=False)
        research.listener.settimeout(2)
        try:
            connection, _ = research.listener.accept()
            connection.close()
            raise AssertionError("PROVIDER_UNEXPECTEDLY_PRESENT")
        except socket.timeout:
            result["extension_absent"] = {"pass": True, "result": "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE", "timeout_s": 2}
        research.quit()
    finally: disabled.rename(xpi)


def main(cycles):
    result = {"phase": "2B", "cycles": [], "scope": "TEST_ONLY_HEADLESS_PRIVATE_FIREFOX",
              "navigation_data_read": False, "user_profile_access": False}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with Lab() as lab:
        research = Research(lab)
        result["laboratory"] = str(lab.directory)
        print("laboratory", lab.directory, flush=True)
        try:
            lab.command('workspace "TEST_ONLY_STAGE"')
            result["initial_ready"] = research.launch(True)
            uuid_a = result["initial_ready"]["rows"][0]["uuid"]
            created_b = research.command("create-test-window")
            uuid_b = next(r["uuid"] for r in created_b["rows"] if r["windowId"] == created_b["windowId"])
            result["logical_uuids"] = {"A": uuid_a, "B": uuid_b}
            initial = research.mapped()
            result["initial_mapping"] = initial
            print("initial mapping", initial, flush=True)
            expected = {r["uuid"] for r in initial["rows"]}
            close = research.command("close-restore", windowId=initial["rows"][0]["windowId"])
            result["close_restore"] = close
            assert {r["uuid"] for r in close["rows"]} == expected, close
            print("close-restore PASS", flush=True)
            before = research.mapped()
            for cycle in range(1, cycles + 1):
                research.quit()
                ready = research.launch()
                after = research.mapped()
                row = {"cycle": cycle, "old": before["rows"], "new": after["rows"],
                       "cardinality": len(after["rows"]), "collisions": len(after["rows"]) - len({r["uuid"] for r in after["rows"]}),
                       "missing": sorted(expected - {r["uuid"] for r in after["rows"]}), "ready": ready,
                       "times": after["times"], "clean_exit": True}
                result["cycles"].append(row)
                atomic_json(OUT, result)
                assert row["cardinality"] == 2 and not row["collisions"] and not row["missing"], row
                print("restart", cycle, "PASS", flush=True)
                before = after
            if cycles >= 20: extended(research, expected, uuid_a, uuid_b, result)
            research.quit()
            if cycles >= 20: unavailable_extension(research, result)
            result["result"] = "PASS"
        except Exception as exc:
            result["result"] = "FAIL"
            result["error"] = type(exc).__name__ + ":" + str(exc)
            raise
        finally:
            atomic_json(OUT, result)
            research.close()


if __name__ == "__main__": main(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
