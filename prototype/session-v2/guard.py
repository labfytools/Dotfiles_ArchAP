"""Guard expérimental indépendant du worker, uniquement processus TEST_ONLY.

CONTRAT : pidfds hérités du harness propriétaire ; le worker ne possède pas
le mécanisme de reprise. Aucun scan global ni signal sur un PID non épinglé.
La mort du guard lui-même reste une limite explicite, pas une promesse ACID.
"""
import json
import os
from pathlib import Path
import select
import signal
import sys
import time
from lab import IPC, atomic_json, until


def main(config_path):
    config = json.loads(Path(config_path).read_text())
    ipc = IPC(config["socket"])
    directory = Path(config["directory"])
    engine_fd, helper_fd, anchor_fd = config["engine_fd"], config["helper_fd"], config["anchor_fd"]
    poll = select.poll()
    poll.register(engine_fd, select.POLLIN)
    initial = Path(f'/proc/{config["helper_pid"]}/status').read_text().split("State:\t", 1)[1][0]
    resumed, suspended = False, False
    result = {"initial_state": initial, "helpers_suspended": 0, "helpers_resumed": 0,
              "anchors_detected": 0, "anchors_cleaned": 0, "phase": "guard-armed"}
    try:
        if initial not in ("T", "t"):
            signal.pidfd_send_signal(helper_fd, signal.SIGSTOP)
            suspended = True
            until(lambda: "State:\tT" in Path(f'/proc/{config["helper_pid"]}/status').read_text())
            result["helpers_suspended"] = 1
        atomic_json(directory / "guard-ready.json", result)
        end = time.monotonic() + config.get("deadline_seconds", 25)
        reason = "ENGINE_EXITED"
        while not poll.poll(50):
            if time.monotonic() >= end:
                signal.pidfd_send_signal(engine_fd, signal.SIGKILL)
                until(lambda: bool(poll.poll(0)))
                reason = "ENGINE_DEADLINE"
                break
        detected = time.monotonic()
        # Reprise prioritaire : le temps IPC/nettoyage ne retarde jamais SIGCONT.
        if suspended:
            signal.pidfd_send_signal(helper_fd, signal.SIGCONT)
            resumed = True
            result["helpers_resumed"] = 1
        result["resume_after_detection_ms"] = (time.monotonic() - detected) * 1000
        completed = directory / "engine-result.json"
        result["reason"] = "SUCCESS" if completed.exists() and json.loads(completed.read_text()).get("success") else reason
        result["phase"] = "finished" if result["reason"] == "SUCCESS" else "interrupted"
        ids = set(config["anchor_ids"])
        def owned(node):
            signal.pidfd_send_signal(anchor_fd, 0)
            return node.get("pid") == config["anchor_pid"] and node.get("app_id") in ids
        orphans = [n for n in ipc.windows() if owned(n)]
        result["anchors_detected"] = len(orphans)
        for old in orphans:
            node = next((n for n in ipc.windows() if n["id"] == old["id"]), None)
            if node and owned(node):
                ipc.command(f'[con_id={node["id"]}] kill')
                result["anchors_cleaned"] += 1
        until(lambda: not any(owned(n) for n in ipc.windows()))
        result["anchors_final"] = 0
    except Exception as exc:
        result.update(phase="guard-error", reason=str(exc))
    finally:
        if suspended and not resumed:
            try:
                signal.pidfd_send_signal(helper_fd, signal.SIGCONT)
                result["helpers_resumed"] = 1
            except ProcessLookupError:
                result["helper_exited"] = True
        atomic_json(directory / "guard-result.json", result)


if __name__ == "__main__": main(sys.argv[1])
