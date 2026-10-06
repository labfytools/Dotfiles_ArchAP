"""Runner expérimental borné du plan typé ; aucune intégration production.

WHY : construire une topologie neuve, pas corriger un arbre utilisateur.
CONTRACT : socket headless uniquement ; identité helper épinglée par pidfd.
INVARIANT : app_id seul ne suffit jamais à autoriser la suppression.
"""
from dataclasses import asdict
import os
import signal
import time
from model import Kind, compile_plan, leaves, normalized
from lab import IPC, location, shape, until, workspace_node


class Engine:
    def __init__(self, ipc, trees, transaction_id, helper_pid, helper_pidfd, create, checkpoint=None, expected_app_ids=None):
        self.ipc = ipc
        self.trees = trees
        self.tx = transaction_id
        self.pid = helper_pid
        self.pidfd = helper_pidfd
        self.create = create
        self.plan = compile_plan(trees, transaction_id)
        self.anchors = {}
        self.active = True
        self.checkpoint = checkpoint or (lambda *_: None)
        self.audit = []
        self.swaps = []
        self.times = {}
        self.expected_app_ids = expected_app_ids or {
            slot: "TEST_ONLY_APP_" + slot for t in trees for slot in leaves(t.root)}

    def expected_app_id(self, slot):
        return f"labfy-session-v2-anchor-{self.tx}-{slot}"

    def owned(self, node):
        # Le pidfd maintient l'identité du processus, même si son PID est réutilisé.
        signal.pidfd_send_signal(self.pidfd, 0)
        return node.get("pid") == self.pid and node.get("app_id") in {
            self.expected_app_id(s) for t in self.trees for s in leaves(t.root)}

    def anchor(self, slot):
        if not self.active: raise ValueError("TRANSACTION_INACTIVE")
        found = [n for n in self.ipc.windows() if n.get("app_id") == self.expected_app_id(slot)]
        if len(found) != 1 or not self.owned(found[0]):
            raise ValueError("ANCHOR_OWNERSHIP_INVALID")
        return found[0]

    def mutate_anchor(self, slot, command):
        anchor = self.anchor(slot)
        self.ipc.command(f'[con_id={anchor["id"]}] {command}')

    def build(self):
        start = time.monotonic()
        for operation in self.plan:
            if operation.kind == Kind.WORKSPACE:
                existing = workspace_node(self.ipc.tree(), operation.workspace)
                if existing and (existing["nodes"] or existing["floating_nodes"]):
                    raise ValueError("WORKSPACE_OCCUPIED")
                self.ipc.command(f'workspace "{operation.workspace}"')
            elif operation.kind == Kind.CREATE:
                view = self.create(operation.anchor_id)
                if not self.owned(view): raise ValueError("ANCHOR_OWNERSHIP_INVALID")
                self.anchors[operation.slot_id] = view["id"]
                self.checkpoint("anchor", len(self.anchors))
            elif operation.kind == Kind.FOCUS:
                self.mutate_anchor(operation.slot_id, "focus")
            elif operation.kind == Kind.LAYOUT:
                self.mutate_anchor(operation.slot_id, "focus")
                # L'arbre IPC nomme ce layout stacked ; la commande s'appelle stacking.
                command_layout = "stacking" if operation.layout == "stacked" else operation.layout
                if operation.root:
                    # Les critères con_id Sway ciblent les conteneurs, pas le workspace.
                    # Avec cet unique enfant, layout agit sur le parent workspace.
                    self.mutate_anchor(operation.slot_id, "layout " + command_layout)
                else:
                    orientation = "v" if operation.layout == "splitv" else "h"
                    self.mutate_anchor(operation.slot_id, "split " + orientation)
                    if operation.layout in ("tabbed", "stacked"):
                        self.mutate_anchor(operation.slot_id, "layout " + command_layout)
            else:
                raise ValueError("OPERATION_UNSUPPORTED")
        self.times["anchor_structure_build_ms"] = (time.monotonic() - start) * 1000
        result = self.verify(self.anchors)
        self.checkpoint("all-anchors", len(self.anchors))
        return result

    def verify(self, mapping):
        start = time.monotonic()
        tree = self.ipc.tree()
        reverse = {identity: slot for slot, identity in mapping.items()}
        result = {t.workspace: shape(tree, t.workspace, reverse) for t in self.trees}
        target = {t.workspace: normalized(t.root) for t in self.trees}
        self.times["verification_ms"] = self.times.get("verification_ms", 0) + (time.monotonic() - start) * 1000
        if result != target:
            raise ValueError({"reason": "FINAL_TREE_MISMATCH", "target": target, "live": result})
        return result

    def assign(self, expected, app_id, pid, timeout=.5):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            nodes = [n for n in self.ipc.windows() if n["app_id"] == app_id and n["pid"] == pid]
            if len(nodes) > expected: raise ValueError("UNEXPECTED_EXTRA_WINDOW")
            if len(nodes) == expected: return nodes
            time.sleep(.02)
        raise ValueError("APPLICATION_WINDOWS_INCOMPLETE")

    def swap(self, slot, target, expected_workspace):
        start = time.monotonic()
        anchor = self.anchor(slot)
        before = self.ipc.tree()
        live = next((n for n in self.ipc.windows() if n["id"] == target["id"]), None)
        if not live or any(live.get(k) != target.get(k) for k in ("app_id", "pid")):
            raise ValueError("TARGET_IDENTITY_CHANGED")
        if live["app_id"] != self.expected_app_ids.get(slot):
            raise ValueError("APPLICATION_IDENTITY_INCOMPATIBLE")
        if not live["app_id"].startswith("TEST_ONLY"):
            raise ValueError("NON_TEST_TARGET_FORBIDDEN")
        if location(before, anchor["id"])[0] != expected_workspace:
            raise ValueError("ANCHOR_WORKSPACE_CHANGED")
        prior_target = location(before, live["id"])
        prior_anchor = location(before, anchor["id"])
        if prior_target[0] != "TEST_ONLY_STAGE":
            raise ValueError("TARGET_WORKSPACE_CHANGED")
        if any(s["target"] == live["id"] for s in self.swaps):
            raise ValueError("TARGET_ALREADY_ASSIGNED")
        self.ipc.command(f'[con_id={live["id"]}] swap container with con_id {anchor["id"]}')
        after = self.ipc.tree()
        if location(after, live["id"]) != prior_anchor or location(after, anchor["id"]) != prior_target:
            raise ValueError("SWAP_POSTCONDITION_FAILED")
        current = next(n for n in self.ipc.windows() if n["id"] == live["id"])
        if current["app_id"] != target["app_id"] or not self.owned(self.anchor(slot)):
            raise ValueError("SWAP_IDENTITY_FAILED")
        self.swaps.append({"slot": slot, "target": live["id"], "anchor": anchor["id"],
                           "from": prior_target, "to": prior_anchor, "postcondition": True})
        self.times["swap_ms"] = self.times.get("swap_ms", 0) + (time.monotonic() - start) * 1000
        self.checkpoint("swap", len(self.swaps))

    def cleanup(self):
        start = time.monotonic()
        self.checkpoint("before-cleanup", 0)
        owned = [n for n in self.ipc.windows() if self.owned(n)]
        for count, node in enumerate(owned, 1):
            fresh = next((n for n in self.ipc.windows() if n["id"] == node["id"]), None)
            if fresh and self.owned(fresh):
                self.ipc.command(f'[con_id={fresh["id"]}] kill')
            self.checkpoint("cleanup", count)
        until(lambda: not [n for n in self.ipc.windows() if self.owned(n)])
        self.times["cleanup_ms"] = self.times.get("cleanup_ms", 0) + (time.monotonic() - start) * 1000

    def focus(self, identity):
        self.ipc.command(f'[con_id={identity}] focus')
        if not any(n["id"] == identity and n.get("focused") for n in self.ipc.windows()):
            raise ValueError("FOCUS_FAILED")
