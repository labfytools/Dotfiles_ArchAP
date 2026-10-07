"""STEP19B/19C : exécuteur contrôlé, tous les effets externes sont simulés."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

try:
    from tests.test_session_restore import session, window
except ModuleNotFoundError:  # unittest discovery ajoute directement tests/ à sys.path.
    from test_session_restore import session, window


ROOT = Path(__file__).resolve().parents[1]
SESSION_DIR = ROOT / "quickshell/.config/quickshell/labfy-sway/session"


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, SESSION_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


planner = load_module("session_restore_executor_test", "session_restore.py")
executor = load_module("session_executor_test", "session_executor.py")
snapshot_backend = load_module("session_snapshot_executor_test", "session_snapshot.py")


DESKTOP_ENTRIES = [{
    "desktop_entry": "kitty.desktop",
    "stem": "kitty",
    "startup_wm_class": "kitty",
    "name": "kitty",
    "categories": ("System", "TerminalEmulator"),
}, {
    "desktop_entry": "firefox.desktop",
    "stem": "firefox",
    "startup_wm_class": "firefox",
    "name": "Firefox",
    "categories": ("Network", "WebBrowser"),
}]


def kitty_saved(**kwargs):
    defaults = {"workspace": "3", "con_id": 10, "pid": 1000}
    defaults.update(kwargs)
    result = window("w1", "kitty", desktop_entry="kitty.desktop", executable="kitty", **defaults)
    result["restore_adapter"] = "terminal"
    return result


def firefox_saved(window_id="w1", **kwargs):
    defaults = {"workspace": "3", "con_id": 10, "pid": 1000}
    defaults.update(kwargs)
    # Fixture de backward compatibility : l'ancien snapshot disait encore
    # generic-desktop ; Categories=WebBrowser doit gagner au runtime.
    return window(window_id, "firefox", desktop_entry="firefox.desktop", executable="firefox", **defaults)


class FakeWorld:
    def __init__(self, windows=(), *, launch_window=None, focused_workspace=None):
        self.windows = [copy.deepcopy(item) for item in windows]
        self.launch_window = copy.deepcopy(launch_window)
        self.focused_workspace = focused_workspace
        self.commands = []

    def collect(self):
        focused = next((item["window_id"] for item in self.windows if item.get("focused")), None)
        value = session(self.windows, focused=focused)
        if self.focused_workspace is not None:
            if not any(item.get("name") == self.focused_workspace for item in value["workspaces"]):
                value["workspaces"].append({
                    "name": self.focused_workspace,
                    "output": "eDP-1",
                    "layout": "splith",
                    "orientation": "horizontal",
                })
            value["focus"]["workspace"] = self.focused_workspace
        return value

    def run(self, argv, timeout):
        self.commands.append(list(argv))
        if argv[:4] == ["uwsm", "app", "--", "kitty.desktop"]:
            if self.launch_window is not None:
                self.windows.append(copy.deepcopy(self.launch_window))
                self.launch_window = None
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        command = argv[-1]
        prefix, operation = command.split("] ", 1)
        con_id = int(prefix.removeprefix("[con_id="))
        target = next(item for item in self.windows if item["runtime"]["con_id"] == con_id)
        if operation.startswith("move container to workspace number "):
            target["workspace"] = operation.rsplit(" ", 1)[1]
        elif operation == "floating enable":
            target["floating"] = True
        elif operation == "floating disable":
            target["floating"] = False
        elif operation == "fullscreen enable":
            target["fullscreen_mode"] = 1
        elif operation == "fullscreen disable":
            target["fullscreen_mode"] = 0
        elif operation == "move scratchpad":
            target["scratchpad"] = {"member": True, "visibility": "hidden", "state": "fresh"}
            target["workspace"] = None
            target["output"] = None
        elif operation == "scratchpad show":
            target["scratchpad"] = {"member": True, "visibility": "visible", "state": "changed"}
            target["workspace"] = self.focused_workspace or "3"
            target["output"] = "eDP-1"
        elif operation == "focus":
            for item in self.windows:
                item["focused"] = item is target
        elif operation == "kill":
            # TEST_ONLY: simule exactement la fermeture Sway ciblée ; le PID
            # partagé des autres vues Firefox reste volontairement intact.
            self.windows.remove(target)
        return SimpleNamespace(returncode=0, stdout='[{"success":true}]', stderr="")


class CohortWorld(FakeWorld):
    def __init__(self, windows=(), *, launch_batches=None):
        super().__init__(windows)
        self.launch_batches = {
            key: [[copy.deepcopy(item) for item in batch] for batch in batches]
            for key, batches in (launch_batches or {}).items()
        }

    def run(self, argv, timeout):
        if argv[:3] == ["uwsm", "app", "--"]:
            self.commands.append(list(argv))
            batches = self.launch_batches.get(argv[3], [])
            if batches:
                self.windows.extend(batches.pop(0))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return super().run(argv, timeout)


class RecordingTree:
    def __init__(self, events):
        self.events = events

    def canonical_target_preflight(self, source):
        self.events.append("target-preflight")
        return {"capability": "supported-subset", "workspaces": []}

    def compile_tree_restore(self, source, live, plan, *, include_all_matched=False):
        workspaces = {
            item["window_id"]: item.get("workspace")
            for item in live.get("windows", [])
            if item.get("app_id") in {"firefox", "kitty"}
        }
        self.events.append(("tree-compile", workspaces))
        return {
            "capability": "supported-subset",
            "operations": [],
            "workspaces": [{"target_tree": ["canonical"], "live_tree": ["canonical"]}],
        }

    def validate_compilation(self, compilation):
        if compilation.get("capability") != "supported-subset":
            raise AssertionError("unexpected tree capability")


def execute(source, world, **kwargs):
    plan = planner.build_restore_plan(source, world.collect())
    return executor.execute_fresh_plan(
        source,
        plan,
        collector=world.collect,
        planner_module=planner,
        desktop_entries=DESKTOP_ENTRIES,
        resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
        runner=world.run,
        timeout=0.01,
        sleeper=lambda _delay: None,
        **kwargs,
    ), plan


class SessionExecutorTest(unittest.TestCase):
    def test_apply_requires_explicit_execute(self):
        stderr = io.StringIO()
        with mock.patch.object(snapshot_backend, "apply_session") as apply, mock.patch("sys.stderr", stderr):
            self.assertEqual(snapshot_backend.main(("apply", "dev")), 1)
        apply.assert_not_called()
        self.assertIn("REQUIRES_EXPLICIT_EXECUTE", stderr.getvalue())

    def test_apply_execute_reaches_executor(self):
        report = {"schema": executor.REPORT_SCHEMA, "status": "success"}
        output = io.StringIO()
        with mock.patch.object(snapshot_backend, "apply_session", return_value=report) as apply, mock.patch("sys.stdout", output):
            self.assertEqual(snapshot_backend.main(("apply", "dev", "--execute")), 0)
        apply.assert_called_once()
        self.assertEqual(json.loads(output.getvalue()), report)

    def test_plan_blocking_happens_before_mutation(self):
        saved = kitty_saved(parent="c1")
        live = copy.deepcopy(saved)
        live["tree_position"]["parent_container_id"] = None
        container = {
            "container_id": "c1", "parent_container_id": None,
            "tree_position": {"branch": "tiling", "index": 0},
            "layout": "splitv", "orientation": "vertical", "percent": 1.0,
        }
        source = session([saved], persistent=True, containers=[container])
        world = FakeWorld([live])
        plan = planner.build_restore_plan(source, world.collect())
        plan["actions"][0]["action"] = "unknown-action"
        with self.assertRaisesRegex(executor.RestoreExecutionError, "RESTORE_BLOCKED_UNSUPPORTED_ACTION"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_command_reconstruction_ignores_arbitrary_argv(self):
        saved = kitty_saved()
        source = session([saved], persistent=True)
        world = FakeWorld([], launch_window=kitty_saved(con_id=22, pid=2000, workspace="3"))
        plan = planner.build_restore_plan(source, world.collect())
        launch = next(item for item in plan["actions"] if item["action"] == "launch-application")
        launch["launch"]["argv"] = ["sh", "-c", "touch /tmp/forbidden"]
        result = executor.execute_fresh_plan(
            source, plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(world.commands[0], ["uwsm", "app", "--", "kitty.desktop"])

    def test_default_uwsm_launch_is_direct_and_nonblocking(self):
        process = SimpleNamespace(returncode=None)
        with mock.patch.object(executor.subprocess, "Popen", return_value=process) as popen, mock.patch.object(
            executor.subprocess, "run"
        ) as run:
            self.assertIs(
                executor._default_runner(["uwsm", "app", "--", "kitty.desktop"], 10.0),
                process,
            )
        popen.assert_called_once_with(
            ["uwsm", "app", "--", "kitty.desktop"],
            stdin=executor.subprocess.DEVNULL,
            stdout=executor.subprocess.DEVNULL,
            stderr=executor.subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
        run.assert_not_called()

    def test_desktop_entry_is_revalidated(self):
        source = session([kitty_saved()], persistent=True)
        world = FakeWorld([])
        plan = planner.build_restore_plan(source, world.collect())
        with self.assertRaisesRegex(executor.RestoreExecutionError, "DesktopEntry absente"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=[], resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_restore_lock_is_private_and_exclusive(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            path.chmod(0o700)
            with executor.restore_lock(path):
                self.assertEqual((path / ".restore.lock").stat().st_mode & 0o777, 0o600)
                with self.assertRaisesRegex(executor.RestoreExecutionError, "RESTORE_ALREADY_RUNNING"):
                    with executor.restore_lock(path):
                        self.fail("second lock unexpectedly acquired")

    def test_restore_lock_rejects_non_private_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            path.chmod(0o755)
            with self.assertRaisesRegex(executor.RestoreExecutionError, "répertoire sessions non privé"):
                with executor.restore_lock(path):
                    self.fail("unsafe directory unexpectedly accepted")

    def test_ambiguous_reuse_blocks_before_mutation(self):
        saved = kitty_saved()
        source = session([saved], persistent=True)
        world = FakeWorld([
            kitty_saved(con_id=81, pid=8001),
            kitty_saved(con_id=82, pid=8002),
        ])
        plan = planner.build_restore_plan(source, world.collect())
        self.assertEqual(plan["actions"][0]["confidence"], "ambiguous")
        with self.assertRaisesRegex(executor.RestoreExecutionError, "ambiguous-runtime-match"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_only_a_complete_cohort_can_authorize_ambiguous_reuse(self):
        source = session([
            firefox_saved("w1"),
            firefox_saved("w2", con_id=11, pid=1001),
        ], persistent=True)
        cohorts = executor.build_launch_cohorts(source, DESKTOP_ENTRIES)
        partial = {
            "actions": [{
                "action": "reuse-window", "source_window": "w1",
                "confidence": "ambiguous", "matched_by": ["app_id"],
            }],
        }
        authorized_partial = executor._authorize_complete_cohort_matches(partial, cohorts)
        self.assertEqual(authorized_partial["actions"][0]["confidence"], "ambiguous")

        complete = copy.deepcopy(partial)
        complete["actions"][0].update(
            ambiguity_scope="intra-cohort", cohort_id="firefox"
        )
        complete["actions"].append({
            "action": "reuse-window", "source_window": "w2",
            "confidence": "ambiguous", "matched_by": ["app_id"],
            "ambiguity_scope": "intra-cohort", "cohort_id": "firefox",
        })
        authorized_complete = executor._authorize_complete_cohort_matches(complete, cohorts)
        self.assertEqual(
            [item["confidence"] for item in authorized_complete["actions"]],
            ["ambiguous", "ambiguous"],
        )
        self.assertEqual(
            [item["match_resolution"] for item in authorized_complete["actions"]],
            ["complete-cohort-stable-order", "complete-cohort-stable-order"],
        )

    def test_complete_browser_ambiguity_on_retry_reaches_strict_final_gate(self):
        source = session([
            firefox_saved("w1", title=None),
            firefox_saved("w2", title=None, con_id=11, index=1),
        ], persistent=True)
        world = CohortWorld([
            firefox_saved("l1", title=None, con_id=51, pid=5000),
            firefox_saved("l2", title=None, con_id=52, pid=5000, index=1),
        ])
        phases = []

        result, initial_plan = execute(
            source,
            world,
            tree_module=RecordingTree([]),
            phase_observer=phases.append,
        )

        self.assertTrue(any(
            item.get("confidence") == "ambiguous"
            for item in initial_plan["actions"]
        ))
        self.assertFalse(any(
            item.get("action") == "launch-application"
            for item in initial_plan["actions"]
        ))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["applications_launched"], 0)
        self.assertEqual(world.commands, [])
        self.assertIn("fresh-plan", phases)
        final_firefox = [
            item for item in result["final_plan"]["actions"]
            if item.get("source_window") in {"w1", "w2"}
            and item.get("action") == "reuse-window"
        ]
        self.assertEqual(len(final_firefox), 2)
        self.assertTrue(all(
            item.get("match_resolution") == "complete-cohort-stable-order"
            for item in final_firefox
        ))

    def test_partial_browser_ambiguity_is_deferred_then_one_launch_completes_cohort(self):
        first = firefox_saved("w1", title=None)
        second = firefox_saved("w2", title=None, con_id=11, index=1)
        kitty = window(
            "w3", "kitty", desktop_entry="kitty.desktop", executable="kitty",
            workspace="3", con_id=30,
        )
        kitty["restore_adapter"] = "terminal"
        limusic = window(
            "w4", "limusic-app", desktop_entry="limusic.desktop",
            executable="limusic-app", category="autostart-managed-application",
            managed_by="sway-autostart", workspace="10", con_id=40,
        )
        source = session([first, kitty, second, limusic], persistent=True)
        live_firefox = firefox_saved("l1", title=None, con_id=51, pid=5000)
        live_limusic = copy.deepcopy(limusic)
        launched_kitty = window(
            "l3", "kitty", desktop_entry="kitty.desktop", executable="kitty",
            workspace="3", con_id=53, pid=5001,
        )
        launched_kitty["restore_adapter"] = "terminal"
        world = CohortWorld([live_firefox, live_limusic], launch_batches={
            "firefox.desktop": [[firefox_saved("l2", title=None, con_id=52, pid=5000)]],
            "kitty.desktop": [[launched_kitty]],
        })
        plan = planner.build_restore_plan(source, world.collect())
        deferred = next(
            item for item in plan["actions"]
            if item.get("match_resolution") == "deferred-cohort-match"
        )
        self.assertEqual(deferred["confidence"], "ambiguous")
        self.assertEqual(deferred["ambiguity_scope"], "intra-cohort")
        self.assertEqual(len(plan["diagnostics"]["deferred_cohort_matches"]), 1)

        tree = RecordingTree([])
        result = executor.execute_fresh_plan(
            source, plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            tree_module=tree,
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["applications_launched"], 2)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"] for command in world.commands),
            1,
        )
        firefox_launch = next(
            item for item in result["actions"]
            if item.get("action") == "launch-application"
            and item.get("source_window") == "w1"
        )
        self.assertEqual(firefox_launch["status"], "success")
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "kitty.desktop"] for command in world.commands),
            1,
        )
        self.assertFalse(any(
            command == ["uwsm", "app", "--", "limusic.desktop"] for command in world.commands
        ))
        final_firefox = [
            item for item in result["final_plan"]["actions"]
            if item.get("source_window") in {"w1", "w2"}
            and item.get("action") == "reuse-window"
        ]
        self.assertEqual(len(final_firefox), 2)
        self.assertTrue(all(item["confidence"] == "ambiguous" for item in final_firefox))
        self.assertTrue(all(
            item.get("match_resolution") == "complete-cohort-stable-order"
            for item in final_firefox
        ))
        self.assertFalse(any(
            item.get("action") == "launch-application"
            for item in result["final_plan"]["actions"]
        ))
        self.assertTrue(any(
            isinstance(event, tuple) and event[0] == "tree-compile"
            for event in tree.events
        ))

    def test_partial_browser_launch_once_then_reports_incomplete(self):
        source = session([
            firefox_saved("w1", title=None),
            firefox_saved("w2", title=None, con_id=11),
        ], persistent=True)
        world = CohortWorld([
            firefox_saved("l1", title=None, con_id=61, pid=6000),
        ], launch_batches={"firefox.desktop": [[]]})
        result, plan = execute(source, world)
        self.assertEqual(
            plan["actions"][0].get("match_resolution"), "deferred-cohort-match"
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("RESTORE_BROWSER_WINDOWS_INCOMPLETE", result["reason"])
        self.assertEqual(result["applications_launched"], 1)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"] for command in world.commands),
            1,
        )

    def test_external_identity_ambiguity_is_not_deferred(self):
        source = session([
            firefox_saved("w1", title=None),
            firefox_saved("w2", title=None, con_id=11),
        ], persistent=True)
        contradictory = window(
            "l1", "other-browser", desktop_entry="firefox.desktop",
            executable="firefox", workspace="3", con_id=71, pid=7000,
        )
        world = CohortWorld([contradictory], launch_batches={})
        plan = planner.build_restore_plan(source, world.collect())
        ambiguous = next(item for item in plan["actions"] if item.get("confidence") == "ambiguous")
        self.assertNotIn("match_resolution", ambiguous)
        ambiguous.update(
            ambiguity_scope="intra-cohort",
            match_resolution="deferred-cohort-match",
        )
        with self.assertRaisesRegex(executor.RestoreExecutionError, "ambiguous-runtime-match"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_lower_scored_external_candidate_also_forbids_deferral(self):
        source = session([
            firefox_saved("w1", title=None),
            firefox_saved("w2", title=None, con_id=11),
        ], persistent=True)
        safe = firefox_saved("l1", title=None, con_id=75, pid=7500)
        external = window(
            "l2", "other-browser", desktop_entry="firefox.desktop",
            executable="firefox", workspace="3", con_id=76, pid=7600,
        )
        world = CohortWorld([safe, external], launch_batches={})
        plan = planner.build_restore_plan(source, world.collect())
        ambiguous = next(item for item in plan["actions"] if item.get("confidence") == "ambiguous")
        self.assertNotIn("match_resolution", ambiguous)
        with self.assertRaisesRegex(executor.RestoreExecutionError, "ambiguous-runtime-match"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_final_external_ambiguity_remains_blocking(self):
        source = session([
            firefox_saved("w1", title=None),
            firefox_saved("w2", title=None, con_id=11),
        ], persistent=True)
        live = session([
            window("l1", "alien-one", desktop_entry="firefox.desktop", executable="firefox", con_id=81),
            window("l2", "alien-two", desktop_entry="firefox.desktop", executable="firefox", con_id=82),
        ])
        plan = planner.build_restore_plan(source, live)
        self.assertTrue(any(item.get("confidence") == "ambiguous" for item in plan["actions"]))
        self.assertFalse(any(item.get("ambiguity_scope") == "intra-cohort" for item in plan["actions"]))
        for item in plan["actions"]:
            if item.get("confidence") == "ambiguous":
                item.update(
                    ambiguity_scope="intra-cohort",
                    match_resolution="complete-cohort-stable-order",
                )
        cohorts = executor.build_launch_cohorts(source, DESKTOP_ENTRIES)
        with self.assertRaisesRegex(executor.RestoreExecutionError, "ambiguous-runtime-match"):
            executor.final_capability_gate(
                source, plan, live, cohorts, planner_module=planner,
                tree_module=RecordingTree([]), desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            )

    def test_reporting_never_marks_deferred_ambiguity_as_blocked(self):
        first = firefox_saved("w1", title=None)
        second = firefox_saved("w2", title=None, con_id=11)
        invalid_kitty = kitty_saved(workspace="workspace libre")
        invalid_kitty["window_id"] = "w3"
        invalid_kitty["snapshot_identity"] = "kitty#3"
        source = session([first, second, invalid_kitty], persistent=True)
        world = CohortWorld([
            firefox_saved("l1", title=None, con_id=91, pid=9000),
        ])
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            path.chmod(0o700)
            report = executor.apply_session(
                "test", None, sessions_path=path,
                snapshot_loader=lambda _name: copy.deepcopy(source),
                live_collector=lambda _path: world.collect(), planner_module=planner,
                desktop_loader=lambda: DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(report["status"], "blocked")
        deferred = next(
            item for item in report["actions"]
            if item.get("source_window") == "w1" and item.get("action") == "reuse-window"
        )
        self.assertEqual(deferred["status"], "pending")
        self.assertIsNone(deferred["reason"])
        self.assertTrue(any(
            item.get("status") == "blocked"
            and item.get("reason") == "unsupported-non-numeric-workspace"
            for item in report["actions"]
        ))

    def test_reuse_is_validated_noop(self):
        saved = kitty_saved(con_id=10)
        source = session([saved], persistent=True)
        world = FakeWorld([copy.deepcopy(saved)])
        result, _plan = execute(source, world)
        self.assertEqual(result["actions"][0]["status"], "success")
        self.assertEqual(world.commands, [])

    def test_autostart_skip_is_validated_noop(self):
        saved = kitty_saved(category="autostart-managed-application", managed_by="sway-autostart")
        source = session([saved], persistent=True)
        world = FakeWorld([])
        result, _plan = execute(source, world)
        self.assertEqual(result["actions"][0]["status"], "skipped")
        self.assertEqual(world.commands, [])

    def test_launch_waits_for_new_matching_window(self):
        source = session([kitty_saved()], persistent=True)
        launched = kitty_saved(con_id=55, pid=5000, workspace="3")
        world = FakeWorld([], launch_window=launched)
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["runtime_windows"], {"w1": 55})

    def test_old_firefox_snapshot_resolves_browser_from_xdg_categories(self):
        saved = firefox_saved()
        self.assertEqual(saved["restore_adapter"], "generic-desktop")
        self.assertEqual(executor.effective_restore_adapter(saved, DESKTOP_ENTRIES), "browser")
        self.assertEqual(saved["restore_adapter"], "generic-desktop")

    def test_browser_two_windows_uses_one_launch_and_global_rematch(self):
        first = firefox_saved("w1", title="A")
        second = firefox_saved("w2", title="B", con_id=11, pid=1000)
        source = session([first, second], persistent=True)
        launched_a = firefox_saved("l1", title="A", con_id=51, pid=5000)
        launched_b = firefox_saved("l2", title="B", con_id=52, pid=5000)
        world = CohortWorld([], launch_batches={"firefox.desktop": [[launched_a, launched_b]]})
        result, initial_plan = execute(source, world)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["applications_launched"], 1)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"] for command in world.commands),
            1,
        )
        self.assertEqual(sum(a["action"] == "launch-application" for a in initial_plan["actions"]), 1)
        self.assertEqual(sum(a["action"] == "await-cohort-window" for a in initial_plan["actions"]), 1)
        self.assertEqual(sum(a["action"] == "launch-application" for a in result["final_plan"]["actions"]), 0)
        reported_launches = [
            action for action in result["actions"]
            if action["action"] == "launch-application"
        ]
        self.assertEqual(len(reported_launches), 1)
        self.assertEqual(reported_launches[0]["status"], "success")
        self.assertEqual(len(result["final_plan"]["matches"]), 2)

    def test_observer_preserves_launch_matching_tree_and_final_status(self):
        first = firefox_saved("w1", title="A")
        second = firefox_saved("w2", title="B", con_id=11, pid=1000)
        source = session([first, second], persistent=True)

        def world():
            return CohortWorld([], launch_batches={"firefox.desktop": [[
                firefox_saved("l1", title="A", con_id=51, pid=5000),
                firefox_saved("l2", title="B", con_id=52, pid=5000),
            ]]})

        baseline_world = world()
        baseline, _plan = execute(source, baseline_world)
        observed_world = world()
        phases = []
        observed, _plan = execute(source, observed_world, phase_observer=phases.append)
        self.assertEqual(observed["status"], baseline["status"])
        self.assertEqual(observed["applications_launched"], baseline["applications_launched"])
        self.assertEqual(observed["operation_counts"], baseline["operation_counts"])
        self.assertEqual(observed["final_plan"]["matches"], baseline["final_plan"]["matches"])
        self.assertEqual(observed_world.commands, baseline_world.commands)
        expected_order = [
            "initial-collect", "cohort-build", "initial-global-match",
            "canonical-target-preflight", "capability-gate", "cohort-launch",
            "cohort-stabilization", "global-rematch", "fresh-plan",
            "final-verification",
        ]
        cursor = -1
        for phase in expected_order:
            cursor = phases.index(phase, cursor + 1)

    def test_browser_incomplete_never_blindly_launches_twice(self):
        source = session([
            firefox_saved("w1", title="A"),
            firefox_saved("w2", title="B", con_id=11),
        ], persistent=True)
        world = CohortWorld([], launch_batches={
            "firefox.desktop": [[firefox_saved("l1", title="A", con_id=61, pid=6000)]],
        })
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "failed")
        self.assertIn("RESTORE_BROWSER_WINDOWS_INCOMPLETE", result["reason"])
        self.assertIn('"adapter": "browser"', result["reason"])
        self.assertIn('"expected": 2', result["reason"])
        self.assertIn('"observed": 1', result["reason"])
        self.assertIn('"bootstrap_windows": 1', result["reason"])
        self.assertEqual(result["applications_launched"], 1)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"] for command in world.commands),
            1,
        )

    def test_browser_bootstrap_is_proven_and_cleaned_in_same_one_click_attempt(self):
        """TEST_ONLY B : 1 bootstrap, puis 2 historiques au PID partagé."""
        kitty = window(
            "w3", "kitty", desktop_entry="kitty.desktop", executable="kitty",
            workspace="3", con_id=12,
        )
        kitty["restore_adapter"] = "terminal"
        limusic = window(
            "w4", "limusic-app", desktop_entry="limusic.desktop",
            executable="limusic-app", category="autostart-managed-application",
            managed_by="sway-autostart", workspace="10", con_id=13,
        )
        source = session([
            firefox_saved("w1", title="Netflix", index=0),
            firefox_saved("w2", title="ChatGPT", con_id=11, index=1),
            kitty, limusic,
        ], persistent=True)
        live_limusic = copy.deepcopy(limusic)
        launched_kitty = copy.deepcopy(kitty)
        launched_kitty["window_id"] = "kitty-live"
        launched_kitty["runtime"] = {"con_id": 64, "pid": 6400}
        class NativeRestoreWorld(CohortWorld):
            def __init__(self):
                super().__init__([live_limusic], launch_batches={
                    "firefox.desktop": [[
                        firefox_saved("bootstrap", title="Arch Linux", con_id=61, pid=7000),
                    ]],
                    "kitty.desktop": [[launched_kitty]],
                })
                self.browser_collects = 0
                self.historical_added = False

            def collect(self):
                if any(item[0:4] == ["uwsm", "app", "--", "firefox.desktop"]
                       for item in self.commands):
                    self.browser_collects += 1
                    if self.browser_collects == 2 and not self.historical_added:
                        self.windows.extend([
                            firefox_saved("history-a", title="Netflix", con_id=62,
                                          pid=7000, index=0),
                            firefox_saved("history-b", title="ChatGPT", con_id=63,
                                          pid=7000, index=1),
                        ])
                        self.historical_added = True
                return super().collect()

        world = NativeRestoreWorld()
        events = []
        completed, _plan = execute(
            source, world, event_observer=events.append, tree_module=RecordingTree([])
        )
        self.assertEqual(completed["status"], "success")
        self.assertEqual(completed["runtime_state"]["bootstrap_con_ids"], [61])
        self.assertEqual(
            [item["event"] for item in events],
            ["browser-bootstrap-created", "browser-bootstrap-extra",
             "browser-bootstrap-cleanup-proven", "browser-bootstrap-cleanup-complete"],
        )
        self.assertEqual({item["runtime"]["con_id"] for item in world.windows}, {13, 62, 63, 64})
        self.assertIn(["swaymsg", "-r", "[con_id=61] kill"], world.commands)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"]
                for command in world.commands), 1
        )
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "kitty.desktop"]
                for command in world.commands), 1
        )
        self.assertFalse(any(
            command == ["uwsm", "app", "--", "limusic.desktop"] for command in world.commands
        ))
        self.assertFalse(any("pid" in " ".join(command).casefold() for command in world.commands))

    def test_browser_old_manual_recovery_primitive_remains_internal_only(self):
        """La primitive STEP19M reste testable, sans être exposée par le QML."""
        source = session([
            firefox_saved("w1", title="Netflix", index=0),
            firefox_saved("w2", title="ChatGPT", con_id=11, index=1),
        ], persistent=True)
        world = CohortWorld([], launch_batches={
            "firefox.desktop": [[
                firefox_saved("bootstrap", title="Arch Linux", con_id=61, pid=7000),
            ]],
        })
        events = []
        first, _plan = execute(source, world, event_observer=events.append)
        self.assertIn("RESTORE_BROWSER_WINDOWS_INCOMPLETE", first["reason"])
        self.assertEqual(first["runtime_state"]["bootstrap_con_ids"], [61])
        self.assertEqual(world.commands, [["uwsm", "app", "--", "firefox.desktop"]])

        world.windows.extend([
            firefox_saved("history-a", title="Netflix", con_id=62, pid=7000, index=0),
            firefox_saved("history-b", title="ChatGPT", con_id=63, pid=7000, index=1),
        ])
        resumed_plan = planner.build_restore_plan(source, world.collect())
        pending = executor.execute_fresh_plan(
            source, resumed_plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            tree_module=RecordingTree([]), recovery_state=first["runtime_state"],
        )
        self.assertIn("RESTORE_BROWSER_BOOTSTRAP_EXTRA", pending["reason"])
        self.assertFalse(any(command[-1].endswith("kill") for command in world.commands))

        completed = executor.execute_fresh_plan(
            source, resumed_plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            tree_module=RecordingTree([]), recovery_state=pending["runtime_state"],
            browser_cleanup_confirmed=True,
        )
        self.assertEqual(completed["status"], "success")
        self.assertEqual({item["runtime"]["con_id"] for item in world.windows}, {62, 63})
        self.assertIn(["swaymsg", "-r", "[con_id=61] kill"], world.commands)
        self.assertFalse(any("pid" in " ".join(command).casefold() for command in world.commands))
        self.assertFalse(any(
            item.get("action") == "launch-application"
            and item.get("desktop_entry") == "firefox.desktop"
            for item in completed["final_plan"]["actions"]
        ))

    def test_browser_direct_two_of_two_uses_both_bootstrap_windows_without_cleanup(self):
        source = session([
            firefox_saved("w1", title="Netflix", index=0),
            firefox_saved("w2", title="ChatGPT", con_id=11, index=1),
        ], persistent=True)
        world = CohortWorld([], launch_batches={"firefox.desktop": [[
            firefox_saved("l1", title="Netflix", con_id=71, pid=7100, index=0),
            firefox_saved("l2", title="ChatGPT", con_id=72, pid=7100, index=1),
        ]]})
        result, _plan = execute(source, world, tree_module=RecordingTree([]))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["runtime_state"]["bootstrap_con_ids"], [71, 72])
        self.assertFalse(any(command[-1].endswith("kill") for command in world.commands))

    def test_browser_three_live_with_ambiguous_bootstrap_fails_without_closing(self):
        """TEST_ONLY D : 3/2 sans bootstrap unique prouvable ne ferme rien."""
        source = session([
            firefox_saved("w1", title="Netflix", index=0),
            firefox_saved("w2", title="ChatGPT", con_id=11, index=1),
        ], persistent=True)
        world = CohortWorld([], launch_batches={"firefox.desktop": [[
            firefox_saved("a", title="Arch", con_id=81, pid=8000),
            firefox_saved("b", title="Netflix", con_id=82, pid=8000),
            firefox_saved("c", title="ChatGPT", con_id=83, pid=8000),
        ]]})
        result, _plan = execute(source, world, tree_module=RecordingTree([]))
        self.assertEqual(result["status"], "failed")
        self.assertIn("RESTORE_LAUNCH_AMBIGUOUS", result["reason"])
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "firefox.desktop"]
                for command in world.commands), 1
        )
        self.assertFalse(any(command[-1].endswith("kill") for command in world.commands))

    def test_autotiling_suspension_restores_only_processes_stopped_here(self):
        states = {101: False, 102: True}
        signals = []

        def send(pid, value):
            signals.append((pid, value))
            if value == executor.signal.SIGSTOP:
                states[pid] = True
            elif value == executor.signal.SIGCONT:
                states[pid] = False

        with mock.patch.object(executor, "_autotiling_pids", return_value=[101, 102]), \
                mock.patch.object(executor, "_process_is_stopped",
                                  side_effect=lambda pid: states[pid]), \
                mock.patch.object(executor.os, "kill", side_effect=send):
            with self.assertRaisesRegex(RuntimeError, "tree failure"):
                with executor._suspend_autotiling_for_tree(True):
                    raise RuntimeError("tree failure")
        self.assertEqual(signals, [
            (101, executor.signal.SIGSTOP), (101, executor.signal.SIGCONT),
        ])
        self.assertFalse(states[101])
        self.assertTrue(states[102])

    def test_one_click_tree_pipeline_reaches_v_firefox_h_kitty_firefox(self):
        """TEST_ONLY : V[Firefox A,H[Kitty,Firefox B]] atteint et vérifié."""
        firefox_a = firefox_saved("w1", title="A", parent="root", index=0, con_id=11)
        kitty = kitty_saved(title="Kitty", parent="nested", index=0, con_id=12)
        kitty["window_id"] = "w2"
        kitty["snapshot_identity"] = "kitty#2"
        firefox_b = firefox_saved(
            "w3", title="B", parent="nested", index=1, con_id=13
        )
        source = session([firefox_a, kitty, firefox_b], persistent=True, containers=[
            {"container_id": "root", "layout": "splitv", "percent": 1.0,
             "children": [{"kind": "window", "id": "w1"},
                          {"kind": "container", "id": "nested"}],
             "floating_children": []},
            {"container_id": "nested", "layout": "splith", "percent": 0.5,
             "children": [{"kind": "window", "id": "w2"},
                          {"kind": "window", "id": "w3"}],
             "floating_children": []},
        ])
        source["workspaces"][0]["roots"] = {
            "tiling": [{"kind": "container", "id": "root"}], "floating": []
        }
        live_windows = []
        for saved, con_id in zip((firefox_a, kitty, firefox_b), (101, 102, 103)):
            item = copy.deepcopy(saved)
            item["window_id"] = "l" + saved["window_id"][1:]
            item["runtime"] = {"con_id": con_id, "pid": 9000}
            item["tree_position"] = {
                "parent_container_id": "flat", "branch": "tiling",
                "index": len(live_windows),
            }
            live_windows.append(item)

        class TreeWorld(FakeWorld):
            def __init__(self):
                super().__init__(live_windows)
                self.canonical = False

            def collect(self):
                value = super().collect()
                value["test_tree_canonical"] = self.canonical
                return value

            def run(self, argv, timeout):
                if argv == ["swaymsg", "-r", "layout splitv"]:
                    self.commands.append(list(argv))
                    self.canonical = True
                    return SimpleNamespace(returncode=0, stdout='[{"success":true}]', stderr="")
                return super().run(argv, timeout)

        class TargetTree:
            target = ["V", "Firefox A", ["H", "Kitty", "Firefox B"]]

            @staticmethod
            def canonical_target_preflight(_source):
                return {"capability": "supported-subset", "workspaces": []}

            @staticmethod
            def compile_tree_restore(_source, live, _plan, *, include_all_matched=False):
                canonical = live.get("test_tree_canonical") is True
                return {
                    "capability": "supported-subset",
                    "operations": [] if canonical else [{
                        "operation": "set-container-layout", "workspace": "3",
                        "source_window": "w1", "layout": "splitv", "scope": "workspace",
                    }],
                    "workspaces": [{
                        "target_tree": TargetTree.target,
                        "live_tree": TargetTree.target if canonical else ["H", "flat"],
                    }],
                }

            @staticmethod
            def validate_compilation(value):
                if value.get("capability") != "supported-subset":
                    raise AssertionError("capability")

            @staticmethod
            def validate_operation(_operation):
                return None

            @staticmethod
            def tree_fingerprint(live, _workspace, _runtime):
                return {"canonical": live.get("test_tree_canonical") is True}

        world = TreeWorld()
        initial = planner.build_restore_plan(source, world.collect())
        self.assertTrue(any(
            item["action"] == "restore-tree-position" for item in initial["actions"]
        ))
        result = executor.execute_fresh_plan(
            source, initial, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            tree_module=TargetTree(),
        )
        self.assertEqual(result["status"], "success")
        workspace = result["final_tree_verification"]["workspaces"][0]
        self.assertEqual(workspace["target_tree"], TargetTree.target)
        self.assertEqual(workspace["live_tree"], TargetTree.target)

    def test_browser_ambiguous_or_disappeared_bootstrap_is_never_killed(self):
        source = session([
            firefox_saved("w1", title="Netflix", index=0),
            firefox_saved("w2", title="ChatGPT", con_id=11, index=1),
        ], persistent=True)
        world = CohortWorld([
            firefox_saved("a", title="Arch", con_id=81, pid=8000),
            firefox_saved("b", title="Netflix", con_id=82, pid=8000),
            firefox_saved("c", title="ChatGPT", con_id=83, pid=8000),
        ])
        plan = planner.build_restore_plan(source, world.collect())
        state = {
            "cohort_id": "firefox", "desktop_entry": "firefox.desktop",
            "adapter": "browser", "expected": 2, "observed": 1,
            "bootstrap_con_ids": [999], "phase": "browser-internal-recovery-required",
        }
        result = executor.execute_fresh_plan(
            source, plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            recovery_state=state, browser_cleanup_confirmed=True,
        )
        self.assertIn("RESTORE_RUNTIME_DIVERGED", result["reason"])
        self.assertEqual(world.commands, [])

        ambiguous = copy.deepcopy(state)
        ambiguous["bootstrap_con_ids"] = [81, 82]
        result = executor.execute_fresh_plan(
            source, plan, collector=world.collect, planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run, timeout=0.01, sleeper=lambda _delay: None,
            recovery_state=ambiguous, browser_cleanup_confirmed=True,
        )
        self.assertIn("RESTORE_LAUNCH_AMBIGUOUS", result["reason"])
        self.assertEqual(world.commands, [])

    def test_generic_multi_window_uses_one_launch_then_fails_incomplete(self):
        first = window("w1", "editor", desktop_entry="editor.desktop", executable="editor")
        second = window(
            "w2", "editor", desktop_entry="editor.desktop", executable="editor",
            con_id=11, pid=1001,
        )
        entries = [
            *DESKTOP_ENTRIES,
            {"desktop_entry": "editor.desktop", "stem": "editor", "name": "Editor", "categories": ()},
        ]
        source = session([first, second], persistent=True)
        launched = window(
            "l1", "editor", desktop_entry="editor.desktop", executable="editor",
            con_id=62, pid=6001,
        )
        world = CohortWorld([], launch_batches={"editor.desktop": [[launched]]})
        plan = planner.build_restore_plan(source, world.collect())
        result = executor.execute_fresh_plan(
            source,
            plan,
            collector=world.collect,
            planner_module=planner,
            desktop_entries=entries,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run,
            timeout=0.01,
            sleeper=lambda _delay: None,
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn('"adapter": "generic-desktop"', result["reason"])
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "editor.desktop"] for command in world.commands),
            1,
        )

    def test_canonical_target_preflight_blocks_before_first_launch(self):
        source = session([kitty_saved()], persistent=True)
        world = CohortWorld([], launch_batches={"kitty.desktop": [[kitty_saved(con_id=90)]]})
        plan = planner.build_restore_plan(source, world.collect())

        class UnsupportedTarget(RecordingTree):
            def canonical_target_preflight(self, source):
                raise RuntimeError("unsupported-nested-tree")

        with self.assertRaisesRegex(
            executor.RestoreExecutionError, "canonical-target-preflight: unsupported-nested-tree"
        ):
            executor.execute_fresh_plan(
                source,
                plan,
                collector=world.collect,
                planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
                timeout=0.01,
                sleeper=lambda _delay: None,
                tree_module=UnsupportedTarget([]),
            )
        self.assertEqual(world.commands, [])

    def test_terminal_two_windows_launches_one_at_a_time_bounded(self):
        first = kitty_saved(title="A")
        second = window("w2", "kitty", desktop_entry="kitty.desktop", executable="kitty",
                        workspace="3", con_id=11, pid=1001, title="B")
        second["restore_adapter"] = "terminal"
        source = session([first, second], persistent=True)
        launched_a = kitty_saved(con_id=71, pid=7001, title="A")
        launched_b = window("l2", "kitty", desktop_entry="kitty.desktop", executable="kitty",
                            workspace="3", con_id=72, pid=7002, title="B")
        launched_b["restore_adapter"] = "terminal"
        world = CohortWorld([], launch_batches={
            "kitty.desktop": [[launched_a], [launched_b]],
        })
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["applications_launched"], 2)
        self.assertEqual(
            sum(command == ["uwsm", "app", "--", "kitty.desktop"] for command in world.commands),
            2,
        )
        self.assertEqual(len(result["final_plan"]["matches"]), 2)

    def test_post_launch_global_replan_moves_then_recollects_before_tree(self):
        firefox_a = firefox_saved("w1", title="Firefox A", parent="target-top")
        kitty = kitty_saved(title="Kitty", con_id=12, pid=1002, parent="target-bottom")
        kitty["window_id"] = "w2"
        kitty["snapshot_identity"] = "kitty#2"
        firefox_b = firefox_saved(
            "w3", title="Firefox B", con_id=13, pid=1000, parent="target-right", index=1
        )
        limusic = window(
            "w0", "io.github.fastrizwaan.WaifuMusic", workspace="1", con_id=5,
            pid=900, category="autostart-managed-application", managed_by="sway-autostart",
        )
        source = session([firefox_a, kitty, firefox_b, limusic], persistent=True)
        live_limusic = copy.deepcopy(limusic)
        launched_a = firefox_saved("l1", title="Firefox A", con_id=51, pid=5000, workspace="2")
        launched_b = firefox_saved("l2", title="Firefox B", con_id=52, pid=5000, workspace="2")
        launched_kitty = kitty_saved(con_id=53, pid=5001, workspace="2", title="Kitty")
        events = []

        class OrderedWorld(CohortWorld):
            def run(self, argv, timeout):
                if argv[:3] == ["uwsm", "app", "--"]:
                    events.append(("launch", argv[3]))
                elif argv and argv[-1].endswith("move container to workspace number 3"):
                    events.append(("move", argv[-1]))
                return super().run(argv, timeout)

        world = OrderedWorld([live_limusic], launch_batches={
            "firefox.desktop": [[launched_a, launched_b]],
            "kitty.desktop": [[launched_kitty]],
        })
        initial_plan = planner.build_restore_plan(source, world.collect())
        result = executor.execute_fresh_plan(
            source,
            initial_plan,
            collector=world.collect,
            planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=world.run,
            timeout=0.01,
            sleeper=lambda _delay: None,
            tree_module=RecordingTree(events),
        )

        self.assertEqual(result["status"], "success")
        final_types = [item["action"] for item in result["final_plan"]["actions"]]
        self.assertIn("reuse-window", final_types)
        self.assertIn("move-to-workspace", final_types)
        self.assertIn("restore-tree-position", final_types)
        self.assertNotIn("launch-application", final_types)
        launch_indexes = [i for i, item in enumerate(events) if item[0] == "launch"]
        move_indexes = [i for i, item in enumerate(events) if item[0] == "move"]
        compile_indexes = [i for i, item in enumerate(events) if item[0] == "tree-compile"]
        self.assertLess(max(launch_indexes), min(move_indexes))
        self.assertLess(max(move_indexes), min(compile_indexes))
        for index in compile_indexes:
            self.assertEqual(set(events[index][1].values()), {"3"})

    def test_launch_timeout(self):
        source = session([kitty_saved()], persistent=True)
        world = FakeWorld([])
        ticks = iter((0.0, 0.0, 1.0))
        result, _plan = execute(source, world, monotonic=lambda: next(ticks))
        self.assertEqual(result["status"], "failed")
        self.assertIn("RESTORE_APPLICATION_WINDOWS_INCOMPLETE", result["reason"])

    def test_launch_aborts_if_inventory_drifted_before_uwsm(self):
        source = session([kitty_saved()], persistent=True)
        initial = session([])
        plan = planner.build_restore_plan(source, initial)
        intruder = window("w9", "other", desktop_entry="other.desktop", con_id=99, pid=9000)
        commands = []
        result = executor.execute_fresh_plan(
            source, plan, collector=lambda: session([intruder]), planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=lambda argv, _timeout: commands.append(list(argv)),
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("inventaire con_id modifié avant lancement", result["reason"])
        self.assertEqual(commands, [])

    def test_launch_ambiguous(self):
        source = session([kitty_saved()], persistent=True)
        first = kitty_saved(con_id=51, pid=5001, workspace="3")
        second = kitty_saved(con_id=52, pid=5002, workspace="3")
        world = FakeWorld([])

        def run(argv, timeout):
            world.commands.append(list(argv))
            world.windows.extend([first, second])
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        world.run = run
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "failed")
        self.assertIn("RESTORE_LAUNCH_AMBIGUOUS", result["reason"])

    def test_move_is_targeted_and_confirmed(self):
        saved = kitty_saved(workspace="3", con_id=10)
        live = kitty_saved(workspace="2", con_id=44)
        source = session([saved], persistent=True)
        world = FakeWorld([live])
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "success")
        self.assertIn("[con_id=44] move container to workspace number 3", world.commands[-1])

    def test_floating_enable_and_disable(self):
        for desired, current, expected in ((True, False, "floating enable"), (False, True, "floating disable")):
            with self.subTest(desired=desired):
                source = session([kitty_saved(floating=desired)], persistent=True)
                world = FakeWorld([kitty_saved(floating=current, con_id=88)])
                result, _plan = execute(source, world)
                self.assertEqual(result["status"], "success")
                self.assertTrue(any(expected in command[-1] for command in world.commands))

    def test_fullscreen_workspace_mode_and_disabled(self):
        for desired, current, expected in ((1, 0, "fullscreen enable"), (0, 1, "fullscreen disable")):
            with self.subTest(desired=desired):
                source = session([kitty_saved(fullscreen=desired)], persistent=True)
                world = FakeWorld([kitty_saved(fullscreen=current, con_id=89)])
                result, _plan = execute(source, world)
                self.assertEqual(result["status"], "success")
                self.assertTrue(any(expected in command[-1] for command in world.commands))

    def test_unsupported_fullscreen_blocks_before_mutation(self):
        source = session([kitty_saved(fullscreen=2)], persistent=True)
        world = FakeWorld([kitty_saved(fullscreen=0, con_id=90)])
        plan = planner.build_restore_plan(source, world.collect())
        with self.assertRaisesRegex(executor.RestoreExecutionError, "unsupported-fullscreen-mode"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_focus_is_last(self):
        saved = kitty_saved(workspace="3", focused=True)
        source = session([saved], persistent=True, focused="w1")
        world = FakeWorld([kitty_saved(workspace="2", con_id=91, focused=False)])
        result, plan = execute(source, world)
        self.assertEqual(plan["actions"][-1]["action"], "restore-focus")
        self.assertTrue(world.commands[-1][-1].endswith(" focus"))
        self.assertEqual(result["status"], "success")

    def test_postcondition_polling_accepts_delayed_focus_visibility(self):
        saved = kitty_saved(con_id=92)
        states = [kitty_saved(con_id=92, focused=False), kitty_saved(con_id=92, focused=True)]
        sleeps = []

        def collect():
            return session([states.pop(0) if len(states) > 1 else states[0]])

        result = executor._wait_for_postcondition(
            saved,
            92,
            lambda item: bool(item.get("focused")),
            "focus cible non atteint",
            collector=collect,
            planner_module=planner,
            monotonic=lambda: 0.0,
            sleeper=sleeps.append,
        )
        self.assertTrue(result["focused"])
        self.assertEqual(sleeps, [executor.POLL_INTERVAL_SECONDS])

    def test_runtime_con_id_disappeared(self):
        saved = kitty_saved()
        source = session([saved], persistent=True)
        initial = session([copy.deepcopy(saved)])
        plan = planner.build_restore_plan(source, initial)
        result = executor.execute_fresh_plan(
            source, plan, collector=lambda: session([]), planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=lambda *_args: self.fail("mutation must not run"),
        )
        self.assertIn("con_id disparu", result["reason"])

    def test_runtime_identity_changed(self):
        saved = kitty_saved()
        source = session([saved], persistent=True)
        plan = planner.build_restore_plan(source, session([copy.deepcopy(saved)]))
        changed = window("w9", "evil", desktop_entry="evil.desktop", con_id=10, pid=999)
        result = executor.execute_fresh_plan(
            source, plan, collector=lambda: session([changed]), planner_module=planner,
            desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
            runner=lambda *_args: self.fail("mutation must not run"),
        )
        self.assertIn("identité modifiée", result["reason"])

    def test_snapshot_hash_is_unchanged_and_plan_is_fresh(self):
        saved = kitty_saved()
        source = session([saved], persistent=True, name="fresh")
        world = FakeWorld([copy.deepcopy(saved)])
        loads = []

        def loader(name):
            loads.append(name)
            return copy.deepcopy(source)

        with tempfile.TemporaryDirectory() as temporary:
            report = executor.apply_session(
                "fresh", None, sessions_path=Path(temporary), snapshot_loader=loader,
                live_collector=lambda _path: world.collect(), planner_module=planner,
                desktop_loader=lambda: DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(loads, ["fresh", "fresh"])
        self.assertTrue(report["snapshot_unchanged"])
        self.assertEqual(report["snapshot_hash_before"], report["snapshot_hash_after"])
        self.assertEqual(report["plan"]["live"]["windows"][0]["runtime"]["con_id"], 10)

    def test_reporting_failure_does_not_change_restore_result(self):
        saved = kitty_saved(con_id=10)
        source = session([saved], persistent=True)
        world = FakeWorld([copy.deepcopy(saved)])

        def unavailable(_source, _name):
            raise OSError("runtime indisponible")

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            path.chmod(0o700)
            report = executor.apply_session(
                "fresh", None, sessions_path=path,
                snapshot_loader=lambda _name: copy.deepcopy(source),
                live_collector=lambda _path: world.collect(), planner_module=planner,
                desktop_loader=lambda: DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run, attempt_factory=unavailable,
            )
        self.assertEqual(report["status"], "success")
        self.assertEqual(world.commands, [])
        self.assertNotIn("attempt", report)

    def test_unsupported_and_manual_actions_abort(self):
        for action_type in ("restore-scratchpad-hidden", "restore-scratchpad-visible", "manual-required", "unknown-action"):
            with self.subTest(action=action_type):
                source = session([kitty_saved()], persistent=True)
                plan = planner.build_restore_plan(source, session([kitty_saved()]))
                injected = copy.deepcopy(plan["actions"][0])
                injected.update(action_id="a999", action=action_type, phase="tree-layout", depends_on=[])
                plan["actions"] = [injected]
                world = FakeWorld([kitty_saved()])
                with self.assertRaisesRegex(executor.RestoreExecutionError, "RESTORE_BLOCKED_UNSUPPORTED_ACTION"):
                    executor.execute_fresh_plan(
                        source, plan, collector=world.collect, planner_module=planner,
                        desktop_entries=DESKTOP_ENTRIES,
                        resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                        runner=world.run,
                    )
                self.assertEqual(world.commands, [])

    def test_malicious_workspace_is_never_a_command(self):
        source = session([kitty_saved(workspace="3")], persistent=True)
        world = FakeWorld([kitty_saved(workspace="2", con_id=77)])
        plan = planner.build_restore_plan(source, world.collect())
        move = next(item for item in plan["actions"] if item["action"] == "move-to-workspace")
        move["desired_workspace"] = "3; exec touch /tmp/forbidden"
        with self.assertRaisesRegex(executor.RestoreExecutionError, "unsupported-non-numeric-workspace"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_malicious_desktop_entry_is_blocked_before_command(self):
        saved = kitty_saved()
        saved["restore_identity"]["desktop_entry"] = "kitty.desktop;touch"
        source = session([saved], persistent=True)
        world = FakeWorld([])
        plan = planner.build_restore_plan(source, world.collect())
        with self.assertRaisesRegex(executor.RestoreExecutionError, "identité de lancement non exacte"):
            executor.execute_fresh_plan(
                source, plan, collector=world.collect, planner_module=planner,
                desktop_entries=[{
                    "desktop_entry": "kitty.desktop;touch", "stem": "kitty",
                    "startup_wm_class": "kitty", "name": "hostile",
                }],
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry,
                runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_title_and_app_id_are_not_interpolated_into_commands(self):
        malicious = kitty_saved(workspace="3")
        malicious["title_hint"] = "] exec touch /tmp/forbidden"
        source = session([malicious], persistent=True)
        world = FakeWorld([kitty_saved(workspace="2", con_id=73)])
        result, _plan = execute(source, world)
        self.assertEqual(result["status"], "success")
        serialized = json.dumps(world.commands)
        self.assertNotIn("touch", serialized)
        self.assertNotIn("title", serialized)

    def test_scratchpad_hidden_target_is_targeted_and_confirmed(self):
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace=None, output=None, scratchpad=hidden)
        live = kitty_saved(workspace="3", con_id=81)
        world = FakeWorld([live], focused_workspace="3")
        result, plan = execute(session([saved], persistent=True), world)
        self.assertEqual(result["status"], "success")
        self.assertIn("restore-scratchpad-hidden", [item["action"] for item in plan["actions"]])
        self.assertIn(["swaymsg", "-r", "[con_id=81] move scratchpad"], world.commands)

    def test_scratchpad_visible_target_uses_targeted_show(self):
        visible = {"member": True, "visibility": "visible", "state": "changed"}
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace="3", scratchpad=visible)
        live = kitty_saved(workspace=None, output=None, con_id=82, scratchpad=hidden)
        world = FakeWorld([live], focused_workspace="3")
        result, plan = execute(session([saved], persistent=True), world)
        self.assertEqual(result["status"], "success")
        self.assertIn("restore-scratchpad-visible", [item["action"] for item in plan["actions"]])
        self.assertEqual(world.commands, [["swaymsg", "-r", "[con_id=82] scratchpad show"]])

    def test_scratchpad_already_hidden_is_noop(self):
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace=None, output=None, scratchpad=hidden)
        live = kitty_saved(workspace=None, output=None, con_id=83, scratchpad=hidden)
        world = FakeWorld([live], focused_workspace="3")
        result, plan = execute(session([saved], persistent=True), world)
        self.assertEqual(result["status"], "success")
        self.assertNotIn("restore-scratchpad-hidden", [item["action"] for item in plan["actions"]])
        self.assertEqual(world.commands, [])

    def test_scratchpad_already_visible_is_noop(self):
        visible = {"member": True, "visibility": "visible", "state": "changed"}
        saved = kitty_saved(workspace="3", scratchpad=visible)
        live = kitty_saved(workspace="3", con_id=84, scratchpad=visible)
        world = FakeWorld([live], focused_workspace="3")
        result, plan = execute(session([saved], persistent=True), world)
        self.assertEqual(result["status"], "success")
        self.assertNotIn("restore-scratchpad-visible", [item["action"] for item in plan["actions"]])
        self.assertEqual(world.commands, [])

    def test_unexpected_user_scratchpad_is_never_cycled(self):
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace=None, output=None, scratchpad=hidden)
        target = kitty_saved(workspace="3", con_id=85)
        user = window(
            "w9", "firefox", desktop_entry="firefox.desktop", executable="firefox",
            workspace=None, output=None, con_id=99, pid=9999, scratchpad=hidden,
        )
        world = FakeWorld([target, user], focused_workspace="3")
        result, _plan = execute(session([saved], persistent=True), world)
        self.assertEqual(result["status"], "success")
        self.assertEqual(world.commands, [["swaymsg", "-r", "[con_id=85] move scratchpad"]])
        self.assertEqual(world.windows[1]["scratchpad"], hidden)

    def test_scratchpad_target_disappeared_stops(self):
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace=None, output=None, scratchpad=hidden)
        live = kitty_saved(workspace="3", con_id=86)
        world = FakeWorld([live], focused_workspace="3")
        plan = planner.build_restore_plan(session([saved], persistent=True), world.collect())
        world.windows.clear()
        result = executor.execute_fresh_plan(
            session([saved], persistent=True), plan, collector=world.collect,
            planner_module=planner, desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry, runner=world.run,
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("con_id disparu", result["reason"])
        self.assertEqual(world.commands, [])

    def test_scratchpad_identity_changed_stops(self):
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace=None, output=None, scratchpad=hidden)
        live = kitty_saved(workspace="3", con_id=87)
        world = FakeWorld([live], focused_workspace="3")
        plan = planner.build_restore_plan(session([saved], persistent=True), world.collect())
        world.windows[0]["app_id"] = "firefox"
        world.windows[0]["restore_identity"]["app_id"] = "firefox"
        world.windows[0]["restore_identity"]["desktop_entry"] = "firefox.desktop"
        world.windows[0]["executable_basename"] = "firefox"
        result = executor.execute_fresh_plan(
            session([saved], persistent=True), plan, collector=world.collect,
            planner_module=planner, desktop_entries=DESKTOP_ENTRIES,
            resolve_desktop_entry=snapshot_backend.resolve_desktop_entry, runner=world.run,
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("identité modifiée", result["reason"])
        self.assertEqual(world.commands, [])

    def test_multiple_scratchpad_identity_is_ambiguous(self):
        visible = {"member": True, "visibility": "visible", "state": "changed"}
        hidden = {"member": True, "visibility": "hidden", "state": "fresh"}
        saved = kitty_saved(workspace="3", scratchpad=visible)
        one = kitty_saved(workspace=None, output=None, con_id=88, pid=188, scratchpad=hidden)
        two = kitty_saved(workspace=None, output=None, con_id=89, pid=189, scratchpad=hidden)
        world = FakeWorld([one, two], focused_workspace="3")
        plan = planner.build_restore_plan(session([saved], persistent=True), world.collect())
        with self.assertRaisesRegex(executor.RestoreExecutionError, "ambiguous-runtime-match"):
            executor.execute_fresh_plan(
                session([saved], persistent=True), plan, collector=world.collect,
                planner_module=planner, desktop_entries=DESKTOP_ENTRIES,
                resolve_desktop_entry=snapshot_backend.resolve_desktop_entry, runner=world.run,
            )
        self.assertEqual(world.commands, [])

    def test_source_contains_no_shell_execution_primitive(self):
        source = (SESSION_DIR / "session_executor.py").read_text(encoding="utf-8")
        self.assertNotIn("shell=True", source)
        self.assertNotIn("os.system", source)
        self.assertNotIn("eval(", source)
        self.assertNotIn("exec(", source)
        self.assertNotIn("shell=True", source)


if __name__ == "__main__":
    unittest.main()
