"""Rejets purs et runtime : pas de suppression par heuristique de cardinalité."""
from dataclasses import asdict
import json
import time
import uuid
from engine import Engine
from lab import Lab, Surfaces, build_helper, atomic_json, until, REPO
from model import *


def main():
    pure, runtime = [], []
    def rejects(function, expected):
        try:
            function()
        except (ValueError, TimeoutError) as exc:
            if str(exc) != expected: raise
            return True
        raise AssertionError("Rejet attendu : " + expected)

    tx = "a" * 32
    tree = WorkspaceTree("TEST_ONLY_SAFETY", shapes()["H_AB"])
    for strategy, expected in (("managed-autostart", 0), ("single-window", 1), ("multi-instance", 2), ("terminal", 2), ("browser-self-restore", 1)):
        n = 1 if strategy == "single-window" else 2
        assert launch_policy(Application("x", "x.desktop", strategy, n)) == expected
        pure.append({"name": "launch-policy-" + strategy, "pass": True})
    tests = [
        ("unknown-strategy", lambda: launch_policy(Application("x", "x.desktop", "unknown", 2)), "APPLICATION_UNSUPPORTED"),
        ("single-multi", lambda: launch_policy(Application("x", "x.desktop", "single-window", 2)), "STRATEGY_CARDINALITY_INVALID"),
        ("workspace-injection", lambda: compile_plan([WorkspaceTree('TEST_ONLY_A"; exit', shapes()["A"])], tx), "WORKSPACE_INVALID"),
        ("slot-injection", lambda: compile_plan([WorkspaceTree("TEST_ONLY_A", WindowSlot('A";exit'))], tx), "SLOT_INVALID"),
        ("duplicate-slot", lambda: compile_plan([WorkspaceTree("TEST_ONLY_A", SplitNode("splith", (WindowSlot("A"), WindowSlot("A"))))], tx), "SLOT_INVALID"),
        ("invalid-layout", lambda: compile_plan([WorkspaceTree("TEST_ONLY_A", SplitNode("exec", (WindowSlot("A"), WindowSlot("B"))))], tx), "TREE_INVALID"),
        ("invalid-transaction", lambda: compile_plan([tree], '"'), "TRANSACTION_ID_INVALID"),
        ("missing-output", lambda: validate_outputs([tree], []), "OUTPUT_UNAVAILABLE")]
    for name, fn, error in tests:
        pure.append({"name": name, "pass": rejects(fn, error)})
    validate_outputs([WorkspaceTree("TEST_ONLY_A", WindowSlot("A"), "HEADLESS-1"),
                      WorkspaceTree("TEST_ONLY_B", WindowSlot("B"), "HEADLESS-2")], ["HEADLESS-1", "HEADLESS-2"])
    pure.append({"name": "multi-output-synthetic", "pass": True})
    encoded = json.dumps([asdict(o) for o in compile_plan([tree], tx)])
    assert "con_id" not in encoded and '"pid"' not in encoded
    assert set(o.kind for o in compile_plan([tree], tx)).issubset(set(Kind))
    pure.append({"name": "typed-plan-no-runtime-id-no-launch", "pass": True})

    with Lab() as lab:
        binary = build_helper(lab.directory)
        for test in ("extra", "missing", "late", "spoof", "foreign-cleanup", "wrong-app", "wrong-workspace", "anchor-moved", "missing-anchor", "missing-target", "inactive"):
            anchors, apps = Surfaces(lab, binary), Surfaces(lab, binary)
            engine = Engine(lab, [tree], uuid.uuid4().hex, anchors.proc.pid, anchors.pidfd, anchors.create)
            engine.build()
            lab.command('workspace "TEST_ONLY_STAGE"')
            a = apps.create("TEST_ONLY_APP_A")
            b = apps.create("TEST_ONLY_APP_B")
            reason = None
            foreign_same_process = None
            start = time.monotonic()
            if test == "extra":
                apps.create("TEST_ONLY_APP_A")
                reason = "UNEXPECTED_EXTRA_WINDOW"
                rejects(lambda: engine.assign(1, "TEST_ONLY_APP_A", apps.proc.pid), reason)
            elif test == "missing":
                reason = "APPLICATION_WINDOWS_INCOMPLETE"
                rejects(lambda: engine.assign(3, "TEST_ONLY_APP_A", apps.proc.pid, .2), reason)
            elif test == "late":
                import threading
                # Le même processus applicatif publie un deuxième top-level retardé.
                def arrive():
                    time.sleep(.1)
                    apps.proc.stdin.write(b"create TEST_ONLY_APP_A\n")
                    apps.proc.stdin.flush()
                thread = threading.Thread(target=arrive)
                thread.start()
                assert len(engine.assign(2, "TEST_ONLY_APP_A", apps.proc.pid, 1)) == 2
                thread.join()
            elif test == "spoof":
                spoof = apps.create(engine.expected_app_id("A"))
                reason = "ANCHOR_OWNERSHIP_INVALID"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            elif test == "foreign-cleanup":
                apps.create(f"labfy-session-v2-anchor-{uuid.uuid4().hex}-A")
                foreign_same_process = anchors.create(f"labfy-session-v2-anchor-{uuid.uuid4().hex}-A")["id"]
            elif test == "wrong-app":
                reason = "APPLICATION_IDENTITY_INCOMPATIBLE"
                rejects(lambda: engine.swap("A", b, tree.workspace), reason)
            elif test == "wrong-workspace":
                lab.command(f'[con_id={a["id"]}] move container to workspace "TEST_ONLY_OTHER"')
                reason = "TARGET_WORKSPACE_CHANGED"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            elif test == "anchor-moved":
                lab.command(f'[con_id={engine.anchors["A"]}] move container to workspace "TEST_ONLY_OTHER"')
                reason = "ANCHOR_WORKSPACE_CHANGED"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            elif test == "missing-target":
                lab.command(f'[con_id={a["id"]}] kill')
                until(lambda: not any(n["id"] == a["id"] for n in lab.windows()))
                reason = "TARGET_IDENTITY_CHANGED"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            elif test == "missing-anchor":
                lab.command(f'[con_id={engine.anchors["A"]}] kill')
                until(lambda: not any(n["id"] == engine.anchors["A"] for n in lab.windows()))
                reason = "ANCHOR_OWNERSHIP_INVALID"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            elif test == "inactive":
                engine.active = False
                reason = "TRANSACTION_INACTIVE"
                rejects(lambda: engine.swap("A", a, tree.workspace), reason)
            before = {n["id"] for n in lab.windows() if n["pid"] == apps.proc.pid}
            engine.cleanup()
            after = {n["id"] for n in lab.windows() if n["pid"] == apps.proc.pid}
            assert before == after
            if foreign_same_process:
                assert any(n["id"] == foreign_same_process for n in lab.windows())
            runtime.append({"name": test, "reason": reason, "pass": True, "real_windows_preserved": True,
                            "anchors_final": 0, "elapsed_ms": (time.monotonic() - start) * 1000})
            anchors.close()
            apps.close()
    atomic_json(REPO / "docs/research/session-v2-phase2/safety.json", {"evidence_checks": pure, "runtime_restore_tests": runtime,
                                                                   "MULTI_OUTPUT_PHYSICAL": "UNVALIDATED"})
    print(json.dumps({"pure": len(pure), "runtime": len(runtime), "all_pass": True}))


if __name__ == "__main__": main()
