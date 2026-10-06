#!/usr/bin/env python3
"""Expériences TEST_ONLY ; jamais importé ni lancé par le code de production.

CONTRAT : IPC exclusivement vers le socket du compositeur enfant headless.
Les seuls processus arrêtés sont des enfants détenus par cette expérience.
Les arbres conservés ne contiennent que des fenêtres synthétiques.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent


def run(argv, **kwargs):
    return subprocess.run(argv, text=True, capture_output=True, timeout=10, **kwargs)


def walk(node):
    yield node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        yield from walk(child)


class Lab:
    def __init__(self):
        self.directory = Path(tempfile.mkdtemp(prefix="labfy-session-v2-TEST_ONLY-"))
        self.children = []
        self.logs = []
        self.socket = None
        self.env = dict(os.environ)
        for key in ("SWAYSOCK", "I3SOCK", "DISPLAY", "WAYLAND_DISPLAY"):
            self.env.pop(key, None)
        self.env.update(XDG_RUNTIME_DIR=str(self.directory), TMPDIR=str(self.directory), WLR_BACKENDS="headless",
                        WLR_HEADLESS_OUTPUTS="1", WLR_RENDERER="gles2",
                        WLR_RENDERER_ALLOW_SOFTWARE="1", LIBGL_ALWAYS_SOFTWARE="true")

    def start(self, argv):
        log = (self.directory / f"child-{len(self.children)}.log").open("w")
        self.logs.append(log)
        proc = subprocess.Popen(argv, env=self.env, stdout=log, stderr=log,
                                start_new_session=True)
        self.children.append(proc)
        return proc

    def __enter__(self):
        try:
            self.sway = self.start(["sway", "-c", str(ROOT / "headless.conf")])
            end = time.monotonic() + 15
            while time.monotonic() < end:
                sockets = list(self.directory.glob("sway-ipc.*.sock"))
                displays = [p for p in self.directory.glob("wayland-*") if p.is_socket()]
                if sockets and displays:
                    self.socket = str(sockets[0])
                    self.env.update(SWAYSOCK=self.socket, WAYLAND_DISPLAY=displays[0].name)
                    self.tree()
                    return self
                if self.sway.poll() is not None:
                    raise RuntimeError((self.directory / "child-0.log").read_text()[-6000:])
                time.sleep(.1)
            raise RuntimeError("Délai de démarrage headless dépassé")
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def ipc(self, command=None, kind=None):
        assert self.socket and self.socket.startswith(str(self.directory) + "/")
        args = ["swaymsg", "-s", self.socket, "-r"]
        args += ["-t", kind] if kind else [command]
        result = run(args, env=self.env)
        return json.loads(result.stdout)

    def command(self, text):
        reply = self.ipc(text)
        if not all(item.get("success") for item in reply):
            raise RuntimeError((text, reply))
        return reply

    def tree(self):
        return self.ipc(kind="get_tree")

    def windows(self):
        return [n for n in walk(self.tree()) if n.get("app_id")]

    def kitty(self, identity):
        before = {n["id"] for n in self.windows()}
        self.start(["kitty", "--config", "NONE", "--class", identity,
                    "--title", "TEST_ONLY", "-o", "linux_display_server=wayland",
                    "-o", "confirm_os_window_close=0", "/usr/bin/sleep", "180"])
        end = time.monotonic() + 10
        while time.monotonic() < end:
            found = [n for n in self.windows() if n["id"] not in before and n["app_id"] == identity]
            if len(found) == 1:
                return found[0]["id"]
            time.sleep(.1)
        raise RuntimeError("Fenêtre Kitty TEST_ONLY absente")

    def empty(self, workspace):
        old = self.windows()
        for n in old:
            assert n["app_id"].startswith("TEST_ONLY")
            self.command(f'[con_id={n["id"]}] kill')
        self.wait_absent([n["id"] for n in old])
        self.command(f'workspace "{workspace}"')
        time.sleep(.15)

    def wait_absent(self, ids):
        # Une réponse IPC à kill ne prouve pas encore le retrait du top-level.
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if not set(ids).intersection(n["id"] for n in self.windows()):
                return
            time.sleep(.05)
        raise RuntimeError("Fenêtre TEST_ONLY encore présente après fermeture")

    def shape(self, workspace):
        def node(n):
            if n.get("app_id"):
                return n["app_id"]
            children = [node(c) for c in n.get("nodes", [])]
            if len(children) == 1:
                return children[0]
            return {n.get("layout"): children}
        found = [n for n in walk(self.tree()) if n.get("type") == "workspace" and n.get("name") == workspace]
        return node(found[0]) if found else None

    def __exit__(self, *_):
        # INVARIANT : même après exception, aucun helper détenu ne reste stoppé.
        for proc in reversed(self.children):
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGCONT)
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=3)
        for log in self.logs:
            log.close()


def main():
    evidence = {"scope": "TEST_ONLY_HEADLESS", "version": run(["sway", "--version"]).stdout.strip(), "cases": []}
    with Lab() as lab:
        evidence["runtime_directory"] = str(lab.directory)
        def leaf(name, criterion="app_id"):
            return {"type": "con", "swallows": [{criterion: f"^{name}$"}]}
        nested = {"type": "con", "layout": "splitv", "nodes": [leaf("TEST_ONLY_A"),
                  {"type": "con", "layout": "splith", "nodes": [leaf("TEST_ONLY_B"), leaf("TEST_ONLY_C")]}]}
        variants = [
            ("A_three_kitty", nested, ["TEST_ONLY_A", "TEST_ONLY_B", "TEST_ONLY_C"]),
            ("B_nested", nested, ["TEST_ONLY_A", "TEST_ONLY_B", "TEST_ONLY_C"]),
            ("C_same_app_id", {"layout": "splith", "nodes": [leaf("TEST_ONLY_SAME"), leaf("TEST_ONLY_SAME")]}, ["TEST_ONLY_SAME"] * 2),
            ("D_late", nested, ["TEST_ONLY_A"]),
            ("E_floating", {"layout": "splith", "floating_nodes": [leaf("TEST_ONLY_FLOAT")]}, ["TEST_ONLY_FLOAT"]),
            ("F_multiple_workspaces", nested, ["TEST_ONLY_A"]),
            ("G_autotiling_active", nested, ["TEST_ONLY_A", "TEST_ONLY_B", "TEST_ONLY_C"]),
            ("H_autotiling_suspended", nested, ["TEST_ONLY_A", "TEST_ONLY_B", "TEST_ONLY_C"]),
            ("I_unfilled", nested, []),
            ("J_unexpected", nested, ["TEST_ONLY_A", "TEST_ONLY_EXTRA"]),
        ]
        helper = None
        for name, layout, identities in variants:
            lab.empty("TEST_ONLY_" + name)
            path = lab.directory / (name + ".json")
            path.write_text(json.dumps(layout))
            if name.startswith(("G_", "H_")):
                helper = lab.start(["autotiling"])
                time.sleep(.5)
                if helper.poll() is not None:
                    raise RuntimeError("autotiling TEST_ONLY absent")
                if name.startswith("H_"):
                    helper.send_signal(signal.SIGSTOP)
                    time.sleep(.1)
            try:
                before = lab.tree()
                reply = lab.ipc(f'append_layout "{path}"')
                after_append = lab.tree()
                ids = [lab.kitty(identity) for identity in identities]
                time.sleep(.25)
                item = {"name": name, "layout": layout, "append_reply": reply,
                        "append_mutated_tree": before != after_append,
                        "windows": ids, "live_shape": lab.shape("TEST_ONLY_" + name),
                        "swallow_status": "UNAVAILABLE" if not reply[0].get("success") else "TO_VERIFY"}
                if name.startswith("D_"):
                    time.sleep(1)
                    item["late_window"] = lab.kitty("TEST_ONLY_B")
                    item["late_shape"] = lab.shape("TEST_ONLY_" + name)
                if name.startswith("E_"):
                    lab.command(f'[con_id={ids[0]}] floating enable')
                    item["floating_tree"] = lab.tree()
                if name.startswith("F_"):
                    lab.command('workspace "TEST_ONLY_SECOND"')
                    item["second_append_reply"] = lab.ipc(f'append_layout "{path}"')
                    lab.kitty("TEST_ONLY_B")
                    item["two_workspaces_tree"] = lab.tree()
                evidence["cases"].append(item)
            finally:
                if helper:
                    helper.send_signal(signal.SIGCONT)
                    time.sleep(.3)
                    evidence["cases"][-1]["after_resume_shape"] = lab.shape("TEST_ONLY_" + name)
                    helper.terminate()
                    helper.wait(timeout=3)
                    helper = None
        lab.empty("TEST_ONLY_CRITERIA")
        one = lab.kitty("TEST_ONLY_CRITERIA")
        evidence["criteria"] = {}
        for criterion, value in (("app_id", "TEST_ONLY_CRITERIA"), ("class", "TEST_ONLY_CRITERIA"),
                                 ("instance", "TEST_ONLY_CRITERIA"), ("title", "TEST_ONLY")):
            reply = lab.ipc(f'[{criterion}="^{value}$"] mark --add TEST_ONLY_{criterion}')
            current = next(n for n in lab.windows() if n["id"] == one)
            evidence["criteria"][criterion] = {"reply": reply, "matched": f"TEST_ONLY_{criterion}" in current["marks"]}
        evidence["criteria_window"] = next(n for n in lab.windows() if n["id"] == one)
    evidence["cleanup"] = "Tous les enfants détenus ont été attendus ; SIGCONT avant terminaison."
    (ROOT / "append-layout-evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({"cases": len(evidence["cases"]), "append_supported": any(c["append_reply"][0].get("success") for c in evidence["cases"]), "runtime": evidence["runtime_directory"]}))


if __name__ == "__main__":
    main()
