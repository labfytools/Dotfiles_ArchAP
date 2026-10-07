"""STEP19C : compilation pure du sous-ensemble d'arbre Sway prouvé."""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "quickshell/.config/quickshell/labfy-sway/session/session_tree_restore.py"


def load_module():
    spec = importlib.util.spec_from_file_location("session_tree_restore_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tree = load_module()


def load_executor():
    path = ROOT / "quickshell/.config/quickshell/labfy-sway/session/session_executor.py"
    spec = importlib.util.spec_from_file_location("session_tree_executor_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


executor = load_executor()


def make_snapshot(
    *,
    live=False,
    layout="splith",
    order=(1, 2, 3),
    nested=False,
    workspace_layout="splith",
    floating_four=False,
):
    prefix = "l" if live else "w"
    con_base = 100 if live else 900
    windows = []
    for number in range(1, 5 if floating_four else 4):
        window_id = f"{prefix}{number}"
        parent = f"{prefix}root"
        branch = "tiling"
        index = order.index(number) if number in order else 0
        floating = False
        if number == 4:
            parent = None
            branch = "floating"
            index = 0
            floating = True
        elif nested and number in {2, 3}:
            parent = f"{prefix}nested"
            index = number - 2
        windows.append({
            "window_id": window_id,
            "runtime": {"con_id": con_base + number, "pid": 200 + number},
            "workspace": "8",
            "floating": floating,
            "percent": 0.5 if nested and number in {2, 3} else 1 / 3,
            "tree_position": {"parent_container_id": parent, "branch": branch, "index": index},
        })
    children = []
    for number in order:
        if nested and number == 2:
            children.append({"kind": "container", "id": f"{prefix}nested"})
            continue
        if nested and number == 3:
            continue
        children.append({"kind": "window", "id": f"{prefix}{number}"})
    containers = [{
        "container_id": f"{prefix}root",
        "layout": layout,
        "percent": 1.0,
        "children": children,
        "floating_children": [],
    }]
    if nested:
        containers.append({
            "container_id": f"{prefix}nested",
            "layout": "splitv" if layout == "splith" else "splith",
            "percent": 2 / 3,
            "children": [
                {"kind": "window", "id": f"{prefix}2"},
                {"kind": "window", "id": f"{prefix}3"},
            ],
            "floating_children": [],
        })
    roots = {
        "tiling": [{"kind": "container", "id": f"{prefix}root"}],
        "floating": ([{"kind": "window", "id": f"{prefix}4"}] if floating_four else []),
    }
    return {
        "workspaces": [{"name": "8", "layout": workspace_layout, "roots": roots}],
        "containers": containers,
        "windows": windows,
    }


def make_plan(source, live, *, omit=()):
    actions = []
    for number in range(1, len(source["windows"]) + 1):
        if number in omit:
            continue
        live_window = live["windows"][number - 1]
        actions.append({
            "action": "reuse-window",
            "source_window": f"w{number}",
            "live_window": copy.deepcopy(live_window),
        })
    actions.append({"action": "restore-tree-position", "source_window": "w1"})
    return {"actions": actions}


def make_redundant_target(*, live=False):
    """V[H[A],H[B,H[C]]] : fixture exacte du restore réel STEP19F."""
    prefix = "l" if live else "w"
    windows = []
    parents = ("a", "b", "c")
    for number, parent in enumerate(parents, 1):
        windows.append({
            "window_id": f"{prefix}{number}",
            "runtime": {"con_id": 400 + number, "pid": 500 + number},
            "workspace": "8",
            "floating": False,
            "percent": 1.0,
            "tree_position": {
                "parent_container_id": f"{prefix}{parent}",
                "branch": "tiling",
                "index": 0 if number != 2 else 0,
            },
        })
    windows[2]["tree_position"]["index"] = 0
    containers = [
        {"container_id": f"{prefix}a", "layout": "splith", "percent": 0.3,
         "children": [{"kind": "window", "id": f"{prefix}1"}], "floating_children": []},
        {"container_id": f"{prefix}b", "layout": "splith", "percent": 0.7,
         "children": [{"kind": "window", "id": f"{prefix}2"},
                      {"kind": "container", "id": f"{prefix}c"}], "floating_children": []},
        {"container_id": f"{prefix}c", "layout": "splith", "percent": 0.5,
         "children": [{"kind": "window", "id": f"{prefix}3"}], "floating_children": []},
    ]
    return {
        "workspaces": [{
            "name": "8", "layout": "splitv",
            "roots": {"tiling": [
                {"kind": "container", "id": f"{prefix}a"},
                {"kind": "container", "id": f"{prefix}b"},
            ], "floating": []},
        }],
        "containers": containers,
        "windows": windows,
    }


class TreeCompilerTest(unittest.TestCase):
    def compile(self, source, live, **kwargs):
        return tree.compile_tree_restore(source, live, make_plan(source, live, **kwargs))

    def test_identical_tree_has_no_operations(self):
        result = self.compile(make_snapshot(), make_snapshot(live=True))
        self.assertEqual(result["operations"], [])

    def test_root_splith(self):
        result = self.compile(make_snapshot(layout="splith"), make_snapshot(live=True, layout="tabbed"))
        self.assertEqual(result["operations"][-1]["layout"], "splith")

    def test_root_splitv(self):
        result = self.compile(make_snapshot(layout="splitv"), make_snapshot(live=True, layout="splith"))
        self.assertEqual(result["operations"][-1]["layout"], "splitv")

    def test_root_tabbed(self):
        result = self.compile(make_snapshot(layout="tabbed"), make_snapshot(live=True, layout="splith"))
        self.assertEqual(result["operations"][-1]["layout"], "tabbed")

    def test_root_stacked(self):
        result = self.compile(make_snapshot(layout="stacked"), make_snapshot(live=True, layout="splith"))
        self.assertEqual(result["operations"][-1]["layout"], "stacked")

    def test_child_order_diff_uses_typed_relative_moves(self):
        result = self.compile(make_snapshot(order=(1, 2, 3)), make_snapshot(live=True, order=(3, 1, 2)))
        self.assertEqual([item["operation"] for item in result["operations"]], ["move-relative"])
        self.assertEqual(result["operations"][0]["relation"], "after")

    def test_nested_supported_tree(self):
        result = self.compile(make_snapshot(nested=True), make_snapshot(live=True))
        self.assertEqual(
            [item["operation"] for item in result["operations"]],
            ["set-split-orientation", "move-relative"],
        )

    def test_existing_single_child_split_wrapper_skips_redundant_orientation(self):
        source = make_snapshot(nested=True)
        live = make_snapshot(live=True)
        root = live["containers"][0]
        root["children"] = [
            {"kind": "window", "id": "l1"},
            {"kind": "container", "id": "lprep"},
            {"kind": "window", "id": "l3"},
        ]
        live["containers"].append({
            "container_id": "lprep",
            "layout": "splitv",
            "percent": None,
            "children": [{"kind": "window", "id": "l2"}],
            "floating_children": [],
        })
        live["windows"][1]["tree_position"]["parent_container_id"] = "lprep"
        result = self.compile(source, live)
        self.assertEqual(
            [item["operation"] for item in result["operations"]],
            ["move-relative"],
        )

    def test_physical_fingerprint_observes_canonical_wrapper(self):
        flat = make_snapshot(live=True)
        wrapped = copy.deepcopy(flat)
        wrapped["containers"][0]["children"] = [
            {"kind": "window", "id": "l1"},
            {"kind": "container", "id": "lprep"},
            {"kind": "window", "id": "l3"},
        ]
        wrapped["containers"].append({
            "container_id": "lprep", "layout": "splitv", "percent": None,
            "children": [{"kind": "window", "id": "l2"}], "floating_children": [],
        })
        wrapped["windows"][1]["tree_position"]["parent_container_id"] = "lprep"
        runtime = {"w1": 101, "w2": 102, "w3": 103}
        self.assertNotEqual(
            tree.tree_fingerprint(flat, "8", runtime),
            tree.tree_fingerprint(wrapped, "8", runtime),
        )

    def test_nested_unsupported_tree(self):
        source = make_snapshot(nested=True)
        nested = source["containers"][1]
        nested["children"] = [{"kind": "container", "id": "wdeep"}]
        source["containers"].append({
            "container_id": "wdeep", "layout": "splith", "percent": 1.0,
            "children": [{"kind": "window", "id": "w2"}, {"kind": "window", "id": "w3"}],
            "floating_children": [],
        })
        with self.assertRaisesRegex(tree.TreeRestoreError, "unsupported-nested-tree|redundant-nested-split"):
            self.compile(source, make_snapshot(live=True))

    def test_canonical_target_collapses_only_single_child_splits(self):
        source = make_redundant_target()
        result = tree.canonical_target_preflight(source)
        workspace = result["workspaces"][0]
        self.assertEqual(workspace["target_shape"]["kind"], "two-level")
        self.assertEqual(workspace["target_shape"]["layout"], "splitv")
        self.assertEqual(workspace["target_shape"]["nested_layout"], "splith")
        self.assertEqual(workspace["canonical_tree"], [
            ("window", "w1"),
            ("container", "splith", [("window", "w2"), ("window", "w3")]),
        ])

    def test_canonicalizer_does_not_flatten_multi_child_split(self):
        nodes = (
            tree.TreeNode("window", "w1", None, 0.5),
            tree.TreeNode("container", None, "splith", 0.5, (
                tree.TreeNode("window", "w2", None, 0.5),
                tree.TreeNode("window", "w3", None, 0.5),
            )),
        )
        self.assertEqual(tree.canonicalize_tree(nodes), nodes)

    def test_tabbed_and_stacked_single_child_are_not_collapsed(self):
        for layout in ("tabbed", "stacked"):
            with self.subTest(layout=layout):
                node = tree.TreeNode("container", None, layout, 1.0, (
                    tree.TreeNode("window", "w1", None, 1.0),
                ))
                self.assertEqual(tree.canonicalize_tree((node,)), (node,))

    def test_raw_wrapper_difference_is_canonically_equal(self):
        source = make_redundant_target()
        live = make_redundant_target(live=True)
        live["containers"].append({
            "container_id": "ld", "layout": "splitv", "percent": 0.3,
            "children": [{"kind": "container", "id": "la"}], "floating_children": [],
        })
        live["workspaces"][0]["roots"]["tiling"][0] = {"kind": "container", "id": "ld"}
        result = self.compile(source, live)
        self.assertEqual(result["operations"], [])
        self.assertEqual(result["workspaces"][0]["target_tree"], result["workspaces"][0]["live_tree"])

    def test_complete_final_verification_does_not_require_a_tree_action(self):
        source = make_redundant_target()
        live = make_redundant_target(live=True)
        plan = make_plan(source, live)
        plan["actions"] = [
            action for action in plan["actions"]
            if action["action"] == "reuse-window"
        ]
        result = tree.compile_tree_restore(
            source, live, plan, include_all_matched=True
        )
        self.assertEqual(result["operations"], [])
        self.assertEqual(len(result["workspaces"]), 1)
        self.assertEqual(result["workspaces"][0]["target_tree"], result["workspaces"][0]["live_tree"])

    def test_single_root_container_is_only_a_logical_root_carrier(self):
        source = make_redundant_target()
        live = make_redundant_target(live=True)
        live["containers"].append({
            "container_id": "lroot", "layout": "splitv", "percent": 1.0,
            "children": copy.deepcopy(live["workspaces"][0]["roots"]["tiling"]),
            "floating_children": [],
        })
        live["workspaces"][0]["layout"] = "splith"
        live["workspaces"][0]["roots"]["tiling"] = [{"kind": "container", "id": "lroot"}]
        result = self.compile(source, live)
        self.assertEqual(result["operations"], [])
        self.assertEqual(result["workspaces"][0]["target_tree"], result["workspaces"][0]["live_tree"])
        # Le container interne B,C subsiste dans la forme logique : aucun
        # flatten multi-enfants n'a lieu sous la racine.
        self.assertIn("container", repr(result["workspaces"][0]["live_tree"]))

    def test_symmetric_two_level_live_tree_can_rebuild_canonical_target(self):
        source = make_redundant_target()
        live = make_redundant_target(live=True)
        live["workspaces"][0]["layout"] = "splith"
        next(
            item for item in live["containers"] if item["container_id"] == "lb"
        )["layout"] = "splitv"
        result = self.compile(source, live)
        self.assertEqual(
            [item["operation"] for item in result["operations"]],
            ["move-relative"],
        )
        self.assertEqual(result["operations"][0]["source_window"], "w2")
        self.assertEqual(result["operations"][0]["reference_window"], "w1")

    def test_missing_target_window(self):
        with self.assertRaisesRegex(tree.TreeRestoreError, "missing-target-window"):
            self.compile(make_snapshot(), make_snapshot(live=True), omit=(3,))

    def test_unexpected_live_window(self):
        source = make_snapshot(floating_four=True)
        live = make_snapshot(live=True, floating_four=True)
        live["workspaces"][0]["roots"]["floating"] = []
        live["workspaces"][0]["roots"]["tiling"].append({"kind": "window", "id": "l4"})
        live["windows"][3]["floating"] = False
        with self.assertRaisesRegex(tree.TreeRestoreError, "unexpected-live-window"):
            self.compile(source, live)

    def test_floating_branch_is_preserved_and_excluded(self):
        result = self.compile(make_snapshot(floating_four=True), make_snapshot(live=True, floating_four=True))
        self.assertEqual(result["operations"], [])
        self.assertNotIn("w4", repr(result["workspaces"][0]["target_tree"]))

    def test_percent_is_explicitly_unsupported(self):
        source = make_snapshot()
        live = make_snapshot(live=True)
        live["windows"][0]["percent"] = 0.9
        result = self.compile(source, live)
        self.assertEqual(result["percent_capability"], "unsupported")
        self.assertEqual(result["operations"], [])

    def test_determinism(self):
        source = make_snapshot(layout="stacked", order=(1, 2, 3))
        live = make_snapshot(live=True, layout="splitv", order=(3, 2, 1))
        self.assertEqual(self.compile(source, live), self.compile(copy.deepcopy(source), copy.deepcopy(live)))

    def test_hostile_values_are_rejected(self):
        with self.assertRaisesRegex(tree.TreeRestoreError, "invalid-operation-layout"):
            tree.validate_operation({
                "operation": "set-container-layout", "workspace": "8", "source_window": "w1",
                "layout": "tabbed; exec evil",
            })

    def test_workspace_layout_focuses_anchor_without_parent_climb(self):
        live = make_snapshot(live=True)
        operation = {
            "operation": "set-container-layout",
            "workspace": "8",
            "source_window": "w1",
            "layout": "splitv",
            "scope": "workspace",
        }
        self.assertEqual(
            executor._workspace_layout_argvs(
                operation, {"w1": 101}, live, tree
            ),
            [
                ["swaymsg", "-r", "[con_id=101] focus"],
                ["swaymsg", "-r", "layout splitv"],
            ],
        )
        with self.assertRaisesRegex(tree.TreeRestoreError, "invalid-operation-workspace"):
            tree.validate_operation({
                "operation": "move-relative", "workspace": "8; exec evil", "source_window": "w1",
                "relation": "after", "reference_window": "w2",
            })

    def test_runtime_tree_drift_stops_before_second_command(self):
        source = make_snapshot(layout="tabbed")
        live_before = make_snapshot(live=True, layout="splith")
        live_after_first = make_snapshot(live=True, layout="tabbed")
        live_drifted = make_snapshot(live=True, layout="tabbed", order=(2, 1, 3))
        states = iter((live_before, live_after_first, live_drifted))
        commands = []
        traces = []

        class Planner:
            @staticmethod
            def match_windows(saved, candidates):
                return {str(saved[0]["window_id"]): {"confidence": "exact", "live_index": 0}}, []

        compilation = {
            "operations": [
                {"operation": "set-container-layout", "workspace": "8", "source_window": "w1", "layout": "tabbed"},
                {"operation": "set-container-layout", "workspace": "8", "source_window": "w1", "layout": "stacked"},
            ]
        }
        with self.assertRaisesRegex(executor.RestoreExecutionError, "RESTORE_TREE_DRIFTED"):
            executor._execute_tree_compilation(
                source,
                make_plan(source, live_before),
                compilation,
                {"w1": 101, "w2": 102, "w3": 103},
                collector=lambda: copy.deepcopy(next(states)),
                planner_module=Planner,
                tree_module=tree,
                runner=lambda argv, _timeout: commands.append(list(argv)) or SimpleNamespace(
                    returncode=0, stdout='[{"success":true}]', stderr=""
                ),
                monotonic=lambda: 0.0,
                sleeper=lambda _delay: None,
                tree_observer=traces.append,
            )
        self.assertEqual(len(commands), 1)
        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0]["tree_operation"], "set-container-layout")
        self.assertEqual(traces[0]["source_window"], "w1")
        self.assertEqual(traces[0]["workspace"], "8")
        self.assertRegex(traces[0]["fingerprint_before"], r"\A[0-9a-f]{64}\Z")
        self.assertRegex(traces[0]["fingerprint_after"], r"\A[0-9a-f]{64}\Z")
        self.assertEqual(traces[0]["recompile_result"], "success")
        self.assertNotIn("argv", traces[0])


if __name__ == "__main__":
    unittest.main()
