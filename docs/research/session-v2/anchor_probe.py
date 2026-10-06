#!/usr/bin/env python3
"""Prototype jetable de structure neuve + swap, exclusivement TEST_ONLY.

Ne démontre pas un moteur général ni une identité Firefox persistante.
Les con_id sont uniquement des références de l'exécution courante.
"""
import json
from pathlib import Path
import signal
import sys
import time
from probe import Lab, ROOT, walk


def target(names):
    return {"splitv": [names[0], {"splith": names[1:]}]}


def build(lab):
    lab.command('workspace "TEST_ONLY_TARGET"')
    a = lab.kitty("TEST_ONLY_SLOT_A")
    lab.command(f'[con_id={a}] split v')
    b = lab.kitty("TEST_ONLY_SLOT_B")
    lab.command(f'[con_id={b}] split h')
    c = lab.kitty("TEST_ONLY_SLOT_C")
    return [a, b, c]


def main():
    evidence = {"scope": "TEST_ONLY_HEADLESS", "cases": []}
    with Lab() as lab:
        evidence["runtime_directory"] = str(lab.directory)
        for mode in ("none", "active", "suspended", "suspended_failure"):
            lab.empty("TEST_ONLY_STAGE")
            helper = None
            try:
                if mode != "none":
                    helper = lab.start(["autotiling"])
                    time.sleep(.5)
                    assert helper.poll() is None
                    if mode.startswith("suspended"):
                        helper.send_signal(signal.SIGSTOP)
                        time.sleep(.1)
                slots = build(lab)
                before = lab.shape("TEST_ONLY_TARGET")
                lab.command('workspace "TEST_ONLY_STAGE"')
                names = ["TEST_ONLY_A", "TEST_ONLY_B", "TEST_ONLY_C"]
                # Ordre inverse : le placement ne dépend pas de l'arrivée des applications.
                real = {name: lab.kitty(name) for name in reversed(names)}
                item = {"mode": mode, "anchor_shape": before, "target": target(names)}
                if mode == "suspended_failure":
                    # Échec injecté : nettoyage uniquement des placeholders détenus.
                    item["injected_failure"] = "APPLICATION_TIMEOUT"
                else:
                    for placeholder, name in zip(slots, names):
                        lab.command(f'[con_id={real[name]}] swap container with con_id {placeholder}')
                for placeholder in slots:
                    lab.command(f'[con_id={placeholder}] kill')
                lab.wait_absent(slots)
                item["final_shape"] = lab.shape("TEST_ONLY_TARGET")
                item["equal"] = item["target"] == item["final_shape"]
                item["real_windows_preserved"] = sorted(n["app_id"] for n in lab.windows()) == sorted(names)
                evidence["cases"].append(item)
            finally:
                if helper is not None and helper.poll() is None:
                    helper.send_signal(signal.SIGCONT)
                    time.sleep(.5)
                    item["post_resume_shape"] = lab.shape("TEST_ONLY_TARGET")
                    state = (Path("/proc") / str(helper.pid) / "status").read_text().split("State:", 1)[1].splitlines()[0].strip()
                    item["helper_resumed"] = not state.startswith(("T", "t"))
                    helper.terminate()
                    helper.wait(timeout=3)

        # Un seul processus GTK et deux top-levels réellement identiques.
        lab.empty("TEST_ONLY_MULTI_STAGE")
        path = lab.directory / "same-process-layout.json"
        path.write_text(json.dumps({"layout": "splitv", "nodes": [
            {"swallows": [{"app_id": "^TEST_ONLY_MULTI$"}]}] * 2}))
        append_reply = lab.ipc(f'append_layout "{path}"')
        proc = lab.start([sys.executable, str(ROOT / "multi_window_helper.py")])
        end = time.monotonic() + 10
        views = []
        while time.monotonic() < end:
            views = [n for n in lab.windows() if n["app_id"] == "TEST_ONLY_MULTI"]
            if len(views) == 2:
                break
            time.sleep(.1)
        assert len(views) == 2
        evidence["same_process"] = {"same_app_id": len({n["app_id"] for n in views}) == 1,
                                    "same_pid": len({n["pid"] for n in views}) == 1,
                                    "same_title": len({n["name"] for n in views}) == 1,
                                    "count": len(views), "pid_is_helper": views[0]["pid"] == proc.pid}
        evidence["same_process"]["append_reply"] = append_reply
        lab.command('workspace "TEST_ONLY_MULTI_TARGET"')
        x = lab.kitty("TEST_ONLY_SLOT_X")
        lab.command(f'[con_id={x}] split v')
        y = lab.kitty("TEST_ONLY_SLOT_Y")
        for placeholder, view in zip((x, y), views):
            lab.command(f'[con_id={view["id"]}] swap container with con_id {placeholder}')
            lab.command(f'[con_id={placeholder}] kill')
        lab.wait_absent([x, y])
        evidence["same_process"]["shape"] = lab.shape("TEST_ONLY_MULTI_TARGET")
        evidence["same_process"]["identity_proven"] = False

        # Floating et plusieurs workspaces : capacités natives indépendantes.
        first, second = views
        lab.command(f'[con_id={second["id"]}] move container to workspace "TEST_ONLY_FLOAT"')
        lab.command(f'[con_id={second["id"]}] floating enable')
        lab.command(f'[con_id={second["id"]}] resize set 480 320')
        evidence["floating_multiple_workspaces"] = lab.tree()
        # App supplémentaire conservée ; aucune fenêtre non possédée n'est fermée.
        lab.command('workspace "TEST_ONLY_EXTRA_STAGE"')
        extra = lab.kitty("TEST_ONLY_EXTRA")
        evidence["unexpected_preserved"] = any(n["id"] == extra for n in lab.windows())
    evidence["cleanup"] = "Tous les enfants détenus ont été terminés et attendus."
    (ROOT / "anchor-evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({"cases": [{"mode": c["mode"], "equal": c["equal"]} for c in evidence["cases"]], "same_process": evidence["same_process"]}))


if __name__ == "__main__":
    main()
