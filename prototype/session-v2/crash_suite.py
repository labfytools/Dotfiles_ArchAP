"""SIGKILL réels à six étapes, puis récupération par un autre processus."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid
from engine import Engine
from lab import Lab, IPC, Surfaces, build_helper, until, ROOT, REPO, atomic_json, shape
from model import WorkspaceTree, shapes, leaves, normalized

OUT = REPO / "docs/research/session-v2-phase2/crash.json"


def worker(path):
    config = json.loads(Path(path).read_text())
    ipc = IPC(config["socket"])
    directory = Path(config["directory"])
    until(lambda: (directory / "guard-ready.json").exists(), 10)
    writer = os.fdopen(config["writer_fd"], "wb", buffering=0)
    def create(identity):
        before = {n["id"] for n in ipc.windows()}
        writer.write(f"create {identity}\n".encode())
        return until(lambda: next((n for n in ipc.windows() if n["id"] not in before and n["app_id"] == identity and n["pid"] == config["anchor_pid"]), None))
    def checkpoint(phase, count):
        if [phase, count] == config["crash_at"]:
            atomic_json(directory / "kill-ready.json", {"phase": phase, "count": count})
            # Le harness tue réellement ce processus ; ce bloc n'a pas de finally.
            while True: time.sleep(1)
    trees = [WorkspaceTree("TEST_ONLY_CRASH", shapes()["V_HAB_HCD"])]
    engine = Engine(ipc, trees, config["tx"], config["anchor_pid"], config["anchor_fd"], create, checkpoint)
    engine.build()
    mapped = {}
    for slot, target in zip(leaves(trees[0].root), config["targets"]):
        engine.swap(slot, target, "TEST_ONLY_CRASH")
        mapped[slot] = target["id"]
    engine.cleanup()
    engine.verify(mapped)
    engine.focus(mapped["A"])
    atomic_json(directory / "engine-result.json", {"success": True, "mapping": mapped})


def main():
    rows = []
    with Lab() as lab:
        binary = build_helper(lab.directory)
        points = [("anchor", 1), ("all-anchors", 4), ("swap", 1), ("swap", 3),
                  ("before-cleanup", 0), ("cleanup", 1), ("normal", 0), ("initial-stopped", 0), ("deadline", 0)]
        for index, point in enumerate(points):
            directory = lab.directory / f"crash-{index}"
            directory.mkdir(mode=0o700)
            anchors, apps = Surfaces(lab, binary), Surfaces(lab, binary)
            tx = uuid.uuid4().hex
            lab.command('workspace "TEST_ONLY_STAGE"')
            targets = [apps.create("TEST_ONLY_APP_" + s) for s in "ABCD"]
            # Fenêtre d'une autre transaction : ne doit jamais être nettoyée.
            foreign = apps.create(f"labfy-session-v2-anchor-{uuid.uuid4().hex}-A")
            helper = lab.spawn(["autotiling"])
            time.sleep(.2)
            assert helper.poll() is None
            helper_fd = os.pidfd_open(helper.pid)
            if point[0] == "initial-stopped":
                signal.pidfd_send_signal(helper_fd, signal.SIGSTOP)
                until(lambda: "State:\tT" in Path(f"/proc/{helper.pid}/status").read_text())
            config = {"directory": str(directory), "socket": lab.socket, "anchor_pid": anchors.proc.pid,
                      "anchor_fd": anchors.pidfd, "writer_fd": anchors.proc.stdin.fileno(), "tx": tx,
                      "targets": targets, "crash_at": list(("anchor", 1) if point[0] == "deadline" else point),
                      "helper_pid": helper.pid, "helper_fd": helper_fd,
                      "anchor_ids": [f"labfy-session-v2-anchor-{tx}-{s}" for s in "ABCD"]}
            atomic_json(directory / "worker.json", config)
            process = lab.spawn([sys.executable, "-B", str(ROOT / "crash_suite.py"), "--worker", str(directory / "worker.json")],
                                pass_fds=(anchors.pidfd, anchors.proc.stdin.fileno()))
            engine_fd = os.pidfd_open(process.pid)
            config["engine_fd"] = engine_fd
            config["deadline_seconds"] = 2 if point[0] == "deadline" else 25
            atomic_json(directory / "guard.json", config)
            guard = lab.spawn([sys.executable, "-B", str(ROOT / "guard.py"), str(directory / "guard.json")],
                              pass_fds=(anchors.pidfd, engine_fd, helper_fd))
            killed = None
            if point[0] not in ("normal", "initial-stopped", "deadline"):
                until(lambda: (directory / "kill-ready.json").exists() or process.poll() is not None, 15)
                assert process.poll() is None, (directory / "worker.json")
                killed = time.monotonic()
                signal.pidfd_send_signal(engine_fd, signal.SIGKILL)
            process.wait(timeout=30)
            until(lambda: (directory / "guard-result.json").exists(), 10)
            guard.wait(timeout=5)
            result = json.loads((directory / "guard-result.json").read_text())
            result["crash_point"] = point
            result["engine_returncode"] = process.returncode
            result["kill_to_guard_complete_ms"] = (time.monotonic() - killed) * 1000 if killed else None
            state = Path(f"/proc/{helper.pid}/status").read_text().split("State:\t", 1)[1][0]
            result["initial_state_preserved"] = (state == "T") if point[0] == "initial-stopped" else state != "T"
            result["all_real_preserved"] = {n["id"] for n in targets}.issubset(n["id"] for n in lab.windows())
            result["foreign_transaction_preserved"] = any(n["id"] == foreign["id"] for n in lab.windows())
            result["desktop_responds"] = bool(lab.ipc(kind="get_outputs"))
            result["pass"] = (result.get("anchors_final") == 0 and result["initial_state_preserved"] and
                              result["all_real_preserved"] and result["foreign_transaction_preserved"] and result["desktop_responds"])
            if point[0] in ("normal", "initial-stopped"):
                result["pass"] &= result["reason"] == "SUCCESS"
                time.sleep(.2)
                mapping = json.loads((directory / "engine-result.json").read_text())["mapping"]
                result["post_resume_shape"] = shape(lab.tree(), "TEST_ONLY_CRASH", {v: k for k, v in mapping.items()})
                result["final_tree_verified"] = result["post_resume_shape"] == normalized(shapes()["V_HAB_HCD"])
                result["final_focus_verified"] = any(n["id"] == mapping["A"] and n.get("focused") for n in lab.windows())
                result["pass"] &= result["final_tree_verified"] and result["final_focus_verified"]
            else:
                result["pass"] &= process.returncode == -signal.SIGKILL and result["phase"] == "interrupted"
            rows.append(result)
            print(point, result["pass"], result["reason"], flush=True)
            atomic_json(OUT, {"crash_tests": rows, "runtime_directory": str(lab.directory)})
            signal.pidfd_send_signal(helper_fd, signal.SIGCONT)
            helper.terminate()
            helper.wait(timeout=3)
            anchors.close()
            apps.close()
            os.close(engine_fd)
            os.close(helper_fd)


if __name__ == "__main__":
    if len(sys.argv) > 1: worker(sys.argv[2])
    else: main()
