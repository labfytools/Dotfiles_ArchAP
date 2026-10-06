"""Matrice réelle headless ; ne transforme pas les checks en restaurations."""
from dataclasses import asdict
import json
import random
import signal
import time
import uuid
from pathlib import Path
from lab import Lab, Surfaces, build_helper, shape, atomic_json, until, REPO
from model import WorkspaceTree, leaves, normalized, shapes, WindowSlot, SplitNode
from engine import Engine

OUT = REPO / "docs/research/session-v2-phase2"


def orderings(slots):
    result = [list(slots), list(reversed(slots))]
    if len(slots) >= 3:
        result += [[slots[1], slots[0], *slots[2:]], [slots[1], slots[2], slots[0], *slots[3:]]]
    for seed in (19, 73):
        order = list(slots)
        random.Random(seed).shuffle(order)
        result.append(order)
    return result


def case(lab, binary, trees, order, mode="none", same=False, floating=False):
    anchors, apps = Surfaces(lab, binary), Surfaces(lab, binary)
    helper = None
    engine = Engine(lab, trees, uuid.uuid4().hex, anchors.proc.pid, anchors.pidfd, anchors.create,
                    expected_app_ids={s: "TEST_ONLY_SAME" if same else "TEST_ONLY_APP_" + s for t in trees for s in leaves(t.root)})
    evidence = {"target": {t.workspace: normalized(t.root) for t in trees},
                "anchor_plan": [asdict(o) for o in engine.plan], "arrival_order": order,
                "autotiling": mode, "same_app": same}
    mapping = {}
    try:
        if mode != "none":
            helper = lab.spawn(["autotiling"])
            time.sleep(.2)
            if helper.poll() is not None: raise RuntimeError("HELPER_ABSENT")
            if mode == "suspended":
                helper.send_signal(signal.SIGSTOP)
                until(lambda: "State:\tT" in Path(f"/proc/{helper.pid}/status").read_text())
        evidence["anchors_shape"] = engine.build()
        lab.command('workspace "TEST_ONLY_STAGE"')
        waiting = time.monotonic()
        views = {}
        for slot in order:
            views[slot] = apps.create("TEST_ONLY_SAME" if same else "TEST_ONLY_APP_" + slot)
        evidence["application_wait_ms"] = (time.monotonic() - waiting) * 1000
        evidence["during_arrival"] = {t.workspace: shape(lab.tree(), t.workspace, {v: k for k, v in engine.anchors.items()}) for t in trees}
        if same:
            observed = engine.assign(len(order), "TEST_ONLY_SAME", apps.proc.pid)
            evidence["same_app_observed"] = [{"con_id": n["id"], "app_id": n["app_id"], "pid": n["pid"], "title": n["name"]} for n in observed]
            if any(len({n[key] for n in evidence["same_app_observed"]}) != 1 for key in ("app_id", "pid", "title")):
                raise ValueError("SAME_APP_FIXTURE_INVALID")
        for tree in trees:
            for slot in leaves(tree.root):
                engine.swap(slot, views[slot], tree.workspace)
                mapping[slot] = views[slot]["id"]
        evidence["after_swaps"] = engine.verify(mapping)
        engine.cleanup()
        evidence["final_live_normalized"] = engine.verify(mapping)
        if floating:
            lab.command('workspace "TEST_ONLY_FLOAT"')
            view = apps.create("TEST_ONLY_FLOAT")
            lab.command(f'[con_id={view["id"]}] floating enable')
            lab.command(f'[con_id={view["id"]}] resize set 400 240')
            lab.command(f'[con_id={view["id"]}] move position 30 40')
            current = next(n for n in lab.windows() if n["id"] == view["id"])
            evidence["floating"] = {"rect": current["rect"], "anchor_used": False,
                                     "verified": current["rect"]["width"] == 400 and current["rect"]["height"] == 240}
        focus_slot = leaves(trees[0].root)[0]
        engine.focus(mapping[focus_slot])
        evidence["target_focus_slot"] = focus_slot
        evidence["focus_verified"] = True
        if helper and mode == "suspended":
            helper.send_signal(signal.SIGCONT)
        if helper: time.sleep(.2)
        evidence["post_resume"] = engine.verify(mapping)
        if not any(n["id"] == mapping[focus_slot] and n.get("focused") for n in lab.windows()):
            raise ValueError("FINAL_FOCUS_CHANGED")
        evidence["status"] = "PASS"
        evidence["slot_cardinality"] = "PROVEN"
        evidence["semantic_window_identity"] = "UNPROVEN" if same else "SYNTHETIC_APP_ID_EXACT"
    except Exception as exc:
        evidence.update(status="FAIL", reason=str(exc))
        evidence["failure_shapes"] = {t.workspace: shape(lab.tree(), t.workspace, {v: k for k, v in engine.anchors.items()} | {v: k for k, v in mapping.items()}) for t in trees}
    finally:
        engine.cleanup()
        if helper and helper.poll() is None:
            helper.send_signal(signal.SIGCONT)
            helper.terminate()
            helper.wait(timeout=3)
        evidence["anchors_final"] = len([n for n in lab.windows() if engine.owned(n)])
        evidence["swaps"] = engine.swaps
        evidence["timings_ms"] = engine.times
        anchors.close()
        apps.close()
    return evidence


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--same-only", action="store_true")
    args = parser.parse_args()
    results = []
    with Lab() as lab:
        binary = build_helper(lab.directory)
        if args.same_only:
            saved = json.loads((OUT / "runtime.json").read_text())
            for count in (2, 3):
                slots = [chr(65+i) for i in range(count)]
                root = SplitNode("splitv", tuple(WindowSlot(s, "same", "interchangeable") for s in slots))
                result = case(lab, binary, [WorkspaceTree("TEST_ONLY_TARGET", root)], slots[::-1], same=True)
                result["same_app_count"] = count
                result["runtime_directory"] = str(lab.directory)
                index = next(i for i, r in enumerate(saved["runtime_restore_tests"]) if r.get("same_app_count") == count)
                saved["runtime_restore_tests"][index] = result
                print("same-app", count, result["status"], flush=True)
            atomic_json(OUT / "runtime.json", saved)
            return
        for name, root in shapes().items():
            for index, order in enumerate(orderings(leaves(root))[:1 if args.smoke else None]):
                result = case(lab, binary, [WorkspaceTree("TEST_ONLY_TARGET", root)], order)
                result.update(shape_name=name, order_index=index)
                results.append(result)
                print(name, index, result["status"], result.get("reason", ""), flush=True)
                atomic_json(OUT / ("smoke.json" if args.smoke else "runtime.json"), {"runtime_restore_tests": results})
        if not args.smoke:
            for mode in ("active", "suspended"):
                for name in ("H_ABC", "DEEP", "V_HAB_HCD", "TABBED", "V_A_TBC"):
                    root = shapes()[name]
                    result = case(lab, binary, [WorkspaceTree("TEST_ONLY_TARGET", root)], list(reversed(leaves(root))), mode)
                    result.update(shape_name=name, comparison=True)
                    results.append(result)
                    print(mode, name, result["status"], flush=True)
            for count in (2, 3):
                slots = [chr(65+i) for i in range(count)]
                root = SplitNode("splitv", tuple(WindowSlot(s, "same", "interchangeable") for s in slots))
                result = case(lab, binary, [WorkspaceTree("TEST_ONLY_TARGET", root)], slots[::-1], same=True)
                result["same_app_count"] = count
                results.append(result)
            trees = [WorkspaceTree("TEST_ONLY_WS_A", shapes()["V_A_HBC"]),
                     WorkspaceTree("TEST_ONLY_WS_B", SplitNode("splith", (WindowSlot("D"), WindowSlot("E"))))]
            result = case(lab, binary, trees, list("EDCBA"), floating=True)
            result["multi_workspace"] = True
            results.append(result)
            for count in (3, 5, 10):
                slots = [chr(65+i) for i in range(count)]
                root = SplitNode("splith", tuple(WindowSlot(s) for s in slots))
                result = case(lab, binary, [WorkspaceTree("TEST_ONLY_TARGET", root)], slots[::-1])
                result["performance_windows"] = count
                results.append(result)
            atomic_json(OUT / "runtime.json", {"runtime_restore_tests": results, "runtime_directory": str(lab.directory)})


if __name__ == "__main__": main()
