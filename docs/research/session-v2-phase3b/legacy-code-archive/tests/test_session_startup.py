"""STEP19E : stockage automatique et choix explicite au démarrage."""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import fcntl
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from tests.test_session_snapshot import fixture


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "quickshell/.config/quickshell/labfy-sway/session/session_snapshot.py"
SPEC = importlib.util.spec_from_file_location("session_startup_backend", SOURCE)
backend = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(backend)

SESSION_A = "a" * 64
SESSION_B = "b" * 64


def valid_snapshot():
    version, outputs, workspaces, tree, entries = fixture()
    with mock.patch.object(backend, "_basename_from_pid", return_value=None):
        return backend.build_snapshot(
            version,
            outputs,
            workspaces,
            tree,
            captured_at="2026-01-01T00:00:00.000Z",
            environment={"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "sway"},
            desktop_entries=entries,
            managed_autostart={"float-app"},
        )


class AutomaticSessionTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.state = self.root / "state"
        self.runtime = self.root / "runtime"
        self.runtime.mkdir(mode=0o700)
        self.environment = {
            "XDG_STATE_HOME": str(self.state),
            "XDG_RUNTIME_DIR": str(self.runtime),
        }

    def tearDown(self):
        self.temporary.cleanup()

    def checkpoint(self, *, reason="test", key=SESSION_A, snapshot=None, **kwargs):
        value = valid_snapshot() if snapshot is None else snapshot
        return backend.checkpoint_last(
            reason,
            environment=self.environment,
            home=self.root,
            collector=lambda _path: copy.deepcopy(value),
            retry_delay=0,
            session_key=key,
            **kwargs,
        )

    def firefox_profile(self, prefs='user_pref("example.keep", true);\n'):
        root = self.root / ".mozilla/firefox"
        profile = root / "abcd.default-release"
        profile.mkdir(parents=True, mode=0o700)
        root.chmod(0o700)
        (root / "profiles.ini").write_text(
            "[InstallA1]\nDefault=abcd.default-release\nLocked=1\n\n"
            "[Profile0]\nName=default-release\nIsRelative=1\n"
            "Path=abcd.default-release\nDefault=1\n",
            encoding="utf-8",
        )
        (root / "installs.ini").write_text(
            "[A1]\nDefault=abcd.default-release\nLocked=1\n", encoding="utf-8"
        )
        (profile / "prefs.js").write_text(prefs, encoding="utf-8")
        (profile / "prefs.js").chmod(0o600)
        return profile, {**self.environment, "HOME": str(self.root)}

    def firefox_process(self, proc_root, profile, *, pid="4242", owns_profile=False):
        process = proc_root / pid
        descriptors = process / "fd"
        descriptors.mkdir(parents=True)
        (process / "comm").write_text("firefox\n", encoding="utf-8")
        (process / "exe").symlink_to("/usr/lib/firefox/firefox")
        (process / "cwd").symlink_to(profile if owns_profile else self.root)
        if owns_profile:
            (descriptors / "7").symlink_to(profile / ".parentlock")
        return process

    def test_firefox_auto_restore_audit_uses_exact_active_profile_and_native_pref(self):
        profile, environment = self.firefox_profile()
        status = backend.firefox_auto_restore_status(environment=environment)
        self.assertEqual(status["installation_id"], "A1")
        self.assertEqual(status["profile_name"], "default-release")
        self.assertEqual(status["profile_path"], str(profile.resolve()))
        self.assertEqual(status["preference"], "browser.startup.page")
        self.assertEqual(status["format"], "integer")
        self.assertEqual(status["restore_value"], 3)
        self.assertEqual(status["current_value"], 1)
        self.assertEqual(status["current_source"], "application-default")
        self.assertEqual(status["browser_session_auto_restore"], "disabled")

    def test_firefox_enable_is_explicit_atomic_and_preserves_other_preferences(self):
        profile, environment = self.firefox_profile()
        result = backend.enable_firefox_auto_restore(environment=environment)
        self.assertEqual(result["status"], "success")
        self.assertTrue(result["changed"])
        self.assertEqual(result["browser_session_auto_restore"], "enabled")
        payload = (profile / "prefs.js").read_text(encoding="utf-8")
        self.assertIn('user_pref("example.keep", true);', payload)
        self.assertEqual(payload.count('user_pref("browser.startup.page", 3);'), 1)
        self.assertEqual(stat.S_IMODE((profile / "prefs.js").stat().st_mode), 0o600)
        second = backend.enable_firefox_auto_restore(environment=environment)
        self.assertFalse(second["changed"])

    def test_firefox_enable_refuses_live_profile_without_modification(self):
        profile, environment = self.firefox_profile()
        before = (profile / "prefs.js").read_bytes()
        (profile / ".parentlock").touch()
        descriptor = os.open(profile / ".parentlock", os.O_RDWR)
        try:
            fcntl.lockf(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Les verrous fcntl sont attachés au processus : injecter le
            # verdict d'un détenteur externe pour ce test d'activation.
            with mock.patch.object(
                backend, "_firefox_profile_write_guard",
                side_effect=backend.SnapshotError("FIREFOX_PROFILE_IN_USE"),
            ):
                with self.assertRaisesRegex(backend.SnapshotError, "FIREFOX_PROFILE_IN_USE"):
                    backend.enable_firefox_auto_restore(environment=environment)
        finally:
            fcntl.lockf(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)
        self.assertEqual((profile / "prefs.js").read_bytes(), before)

    def test_firefox_real_lock_held_is_refused(self):
        profile, _environment = self.firefox_profile()
        lock = profile / ".parentlock"
        lock.touch()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        ready_read, ready_write = os.pipe()
        release_read, release_write = os.pipe()
        child = os.fork()
        if child == 0:
            try:
                os.close(ready_read)
                os.close(release_write)
                descriptor = os.open(lock, os.O_RDWR)
                fcntl.lockf(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                os.write(ready_write, b"1")
                os.read(release_read, 1)
                os.close(descriptor)
            finally:
                os._exit(0)
        os.close(ready_write)
        os.close(release_read)
        try:
            self.assertEqual(os.read(ready_read, 1), b"1")
            usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
            self.assertEqual(usage["state"], "in-use")
            self.assertEqual(usage["reason"], "real-lock-held")
        finally:
            os.write(release_write, b"1")
            os.close(release_write)
            os.close(ready_read)
            os.waitpid(child, 0)

    def test_firefox_no_process_and_no_lock_is_unlocked(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertTrue(usage["profile_unlocked"])
        self.assertEqual(usage["reason"], "no-lock")

    def test_firefox_stale_lock_artifacts_are_unlocked_and_preserved(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        parentlock = profile / ".parentlock"
        parentlock.touch()
        lock = profile / "lock"
        lock.symlink_to("127.0.0.1:+999999")
        before = {
            path.name: (path.lstat().st_ino, path.lstat().st_mtime_ns)
            for path in (parentlock, lock)
        }
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertTrue(usage["profile_unlocked"])
        self.assertEqual(usage["reason"], "stale-lock-artifact")
        self.assertEqual(
            before,
            {path.name: (path.lstat().st_ino, path.lstat().st_mtime_ns) for path in (parentlock, lock)},
        )

    def test_firefox_stale_lock_artifact_allows_synthetic_activation(self):
        profile, environment = self.firefox_profile()
        (profile / ".parentlock").touch()
        (profile / "lock").symlink_to("127.0.0.1:+999999")
        result = backend.enable_firefox_auto_restore(environment=environment)
        self.assertTrue(result["changed"])
        self.assertTrue((profile / "lock").is_symlink())

    def test_unrelated_firefox_process_does_not_own_target_profile(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        self.firefox_process(proc_root, profile, owns_profile=False)
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertEqual(usage["process_ownership"], "unrelated")
        self.assertTrue(usage["profile_unlocked"])

    def test_firefox_process_with_target_profile_is_refused(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        self.firefox_process(proc_root, profile, owns_profile=True)
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertEqual(usage["state"], "in-use")
        self.assertEqual(usage["reason"], "profile-process-owner")

    def test_ambiguous_firefox_process_ownership_fails_closed(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        process = proc_root / "4242"
        process.mkdir(parents=True)
        (process / "comm").write_text("firefox\n", encoding="utf-8")
        (process / "exe").symlink_to("/usr/lib/firefox/firefox")
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertEqual(usage["state"], "unknown")
        self.assertEqual(usage["reason"], "ambiguous-ownership")

    def test_symlink_parentlock_is_not_followed_and_fails_closed(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        external = self.root / "external-lock"
        external.write_bytes(b"unchanged")
        (profile / ".parentlock").symlink_to(external)
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        self.assertEqual(usage["state"], "unknown")
        self.assertEqual(external.read_bytes(), b"unchanged")

    def test_parentlock_probe_and_detection_do_not_modify_profile(self):
        profile, _environment = self.firefox_profile()
        proc_root = self.root / "proc"
        proc_root.mkdir()
        parentlock = profile / ".parentlock"
        parentlock.touch()
        prefs = profile / "prefs.js"
        before_lock = parentlock.stat()
        before_prefs = prefs.read_bytes()
        usage = backend._firefox_profile_usage(profile, proc_root=proc_root)
        after_lock = parentlock.stat()
        self.assertTrue(usage["profile_unlocked"])
        self.assertEqual(before_prefs, prefs.read_bytes())
        self.assertEqual(
            (before_lock.st_ino, before_lock.st_size, before_lock.st_mtime_ns),
            (after_lock.st_ino, after_lock.st_size, after_lock.st_mtime_ns),
        )

    def test_firefox_status_reads_only_allowlisted_pref_and_user_override(self):
        profile, environment = self.firefox_profile(
            'user_pref("browser.startup.page", 1);\nuser_pref("secret.other", "untouched");\n'
        )
        (profile / "user.js").write_text(
            'user_pref("browser.startup.page", 3);\n', encoding="utf-8"
        )
        (profile / "user.js").chmod(0o600)
        status = backend.firefox_auto_restore_status(environment=environment)
        self.assertEqual(status["current_source"], "user.js")
        self.assertEqual(status["browser_session_auto_restore"], "enabled")

    def test_firefox_enable_never_overrides_conflicting_user_js(self):
        profile, environment = self.firefox_profile()
        (profile / "user.js").write_text(
            'user_pref("browser.startup.page", 1);\n', encoding="utf-8"
        )
        (profile / "user.js").chmod(0o600)
        before = (profile / "prefs.js").read_bytes()
        with self.assertRaisesRegex(
            backend.SnapshotError, "FIREFOX_PREF_CONTROLLED_BY_USER_JS"
        ):
            backend.enable_firefox_auto_restore(environment=environment)
        self.assertEqual((profile / "prefs.js").read_bytes(), before)

    def test_checkpoint_creation_envelope_and_permissions(self):
        envelope = self.checkpoint(reason="logout")
        automatic = self.state / "labfy-sway/automatic"
        target = automatic / "last-session.json"
        lock = automatic / ".automatic.lock"
        self.assertEqual(envelope["schema"], "labfy.sway.last-session")
        self.assertEqual(envelope["version"], 1)
        self.assertEqual(envelope["reason"], "logout")
        backend.validate_snapshot(envelope["snapshot"])
        self.assertEqual(stat.S_IMODE(automatic.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(lock.stat().st_mode), 0o600)

    def test_checkpoint_replaces_logical_session_without_named_metadata(self):
        first = self.checkpoint(reason="logout", key=SESSION_A)
        second_snapshot = valid_snapshot()
        second_snapshot["metadata"]["captured_at"] = "2026-02-02T02:02:02.000Z"
        second = self.checkpoint(reason="reboot", key=SESSION_B, snapshot=second_snapshot)
        loaded = backend.load_last_session(environment=self.environment, home=self.root)
        self.assertEqual(loaded, second)
        self.assertNotEqual(first["source_session_key"], loaded["source_session_key"])
        self.assertNotIn("created_at", loaded["snapshot"]["metadata"])
        self.assertNotIn("updated_at", loaded["snapshot"]["metadata"])
        self.assertNotIn("session_name", loaded["snapshot"]["metadata"])

    def test_failed_atomic_replace_keeps_previous_checkpoint(self):
        first = self.checkpoint(reason="logout")

        def interrupt(_temporary):
            raise RuntimeError("interruption simulée")

        with self.assertRaisesRegex(RuntimeError, "interruption simulée"):
            self.checkpoint(reason="poweroff", key=SESSION_B, before_replace=interrupt)
        self.assertEqual(
            backend.load_last_session(environment=self.environment, home=self.root),
            first,
        )

    def test_last_envelope_and_nested_snapshot_validation(self):
        envelope = self.checkpoint()
        broken_reason = copy.deepcopy(envelope)
        broken_reason["reason"] = "unknown"
        with self.assertRaisesRegex(backend.SnapshotError, "reason"):
            backend.validate_last_session(broken_reason)
        broken_snapshot = copy.deepcopy(envelope)
        broken_snapshot["snapshot"]["schema"] = "invalid"
        with self.assertRaisesRegex(backend.SnapshotError, "snapshot V1 invalide"):
            backend.validate_last_session(broken_snapshot)

    def test_session_key_uses_boot_session_and_swaysock(self):
        boot = self.root / "boot_id"
        boot.write_text("boot-one\n", encoding="ascii")
        first = backend.current_session_key(
            {"XDG_SESSION_ID": "3", "SWAYSOCK": "/run/user/1/sway.sock"},
            boot_id_path=boot,
        )
        same = backend.current_session_key(
            {"XDG_SESSION_ID": "3", "SWAYSOCK": "/run/user/1/sway.sock"},
            boot_id_path=boot,
        )
        new_login = backend.current_session_key(
            {"XDG_SESSION_ID": "4", "SWAYSOCK": "/run/user/1/sway-new.sock"},
            boot_id_path=boot,
        )
        boot.write_text("boot-two\n", encoding="ascii")
        new_boot = backend.current_session_key(
            {"XDG_SESSION_ID": "3", "SWAYSOCK": "/run/user/1/sway.sock"},
            boot_id_path=boot,
        )
        self.assertEqual(first, same)
        self.assertNotEqual(first, new_login)
        self.assertNotEqual(first, new_boot)

    def test_no_last_session(self):
        status = backend.startup_status(
            environment=self.environment, home=self.root, session_key=SESSION_A
        )
        self.assertFalse(status["prompt"])
        self.assertFalse(status["last_session"]["available"])
        self.assertFalse((self.state / "labfy-sway").exists())
        self.assertFalse((self.runtime / "labfy-sway").exists())

    def test_current_session_suppression_and_new_session_detection(self):
        self.checkpoint(key=SESSION_A)
        same = backend.startup_status(
            environment=self.environment, home=self.root, session_key=SESSION_A
        )
        other = backend.startup_status(
            environment=self.environment, home=self.root, session_key=SESSION_B
        )
        self.assertFalse(same["prompt"])
        self.assertTrue(other["prompt"])
        self.assertTrue(other["last_session"]["available"])
        self.assertEqual(other["last_session"]["windows"], len(valid_snapshot()["windows"]))

    def test_ack_new_and_restored_suppress_same_session_restart(self):
        self.checkpoint(key=SESSION_A)
        for choice in ("new", "restored"):
            with self.subTest(choice=choice):
                marker = backend.acknowledge_startup(
                    choice, environment=self.environment, session_key=SESSION_B
                )
                self.assertEqual(marker["choice"], choice)
                marker_path = self.runtime / "labfy-sway/startup-choice.json"
                self.assertEqual(
                    stat.S_IMODE(marker_path.parent.stat().st_mode), 0o700
                )
                self.assertEqual(stat.S_IMODE(marker_path.stat().st_mode), 0o600)
                status = backend.startup_status(
                    environment=self.environment, home=self.root, session_key=SESSION_B
                )
                self.assertFalse(status["prompt"])
                self.assertTrue(status["already_handled"])

        persisted = json.loads(marker_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["choice"], "restored")
        self.assertEqual(persisted["session_key"], SESSION_B)

    def test_new_login_reprompts_despite_previous_runtime_marker(self):
        self.checkpoint(key=SESSION_A)
        backend.acknowledge_startup("new", environment=self.environment, session_key=SESSION_B)
        status = backend.startup_status(
            environment=self.environment, home=self.root, session_key="c" * 64
        )
        self.assertTrue(status["prompt"])
        self.assertFalse(status["already_handled"])

    def test_corrupted_last_session_is_reported_without_restore(self):
        self.checkpoint(key=SESSION_A)
        target = self.state / "labfy-sway/automatic/last-session.json"
        target.write_text("{broken", encoding="utf-8")
        target.chmod(0o600)
        status = backend.startup_status(
            environment=self.environment, home=self.root, session_key=SESSION_B
        )
        self.assertTrue(status["prompt"])
        self.assertFalse(status["last_session"]["available"])
        self.assertTrue(status["last_session"]["invalid"])

    def test_plan_last_is_read_only_and_keeps_checkpoint_bytes(self):
        self.checkpoint(key=SESSION_A)
        target = self.state / "labfy-sway/automatic/last-session.json"
        before = target.read_bytes()
        seen = {}

        def planner(source, live):
            seen["source"] = source
            seen["live"] = live
            return {"schema": "labfy.sway.restore-plan", "read_only": True, "actions": []}

        result = backend.plan_last(
            last_loader=lambda: backend.load_last_session(
                environment=self.environment, home=self.root
            ),
            live_collector=lambda _path: valid_snapshot(),
            planner=planner,
        )
        self.assertTrue(result["read_only"])
        self.assertEqual(seen["source"]["schema"], backend.SCHEMA)
        self.assertEqual(target.read_bytes(), before)

    def test_plan_last_uses_real_restore_planner_without_persisting_name(self):
        self.checkpoint(key=SESSION_A)
        target = self.state / "labfy-sway/automatic/last-session.json"
        before = target.read_bytes()
        result = backend.plan_last(
            last_loader=lambda: backend.load_last_session(
                environment=self.environment, home=self.root
            ),
            live_collector=lambda _path: valid_snapshot(),
        )
        self.assertEqual(result["source_session"], "automatic-last-session")
        self.assertTrue(result["read_only"])
        self.assertEqual(target.read_bytes(), before)
        persisted = backend.load_last_session(
            environment=self.environment, home=self.root
        )["snapshot"]
        self.assertNotIn("session_name", persisted["metadata"])

    def test_apply_last_delegates_to_existing_apply_with_fresh_loader(self):
        self.checkpoint(key=SESSION_A)
        report = {"status": "success"}
        loader = lambda: backend.load_last_session(
            environment=self.environment, home=self.root
        )
        with mock.patch.object(backend, "apply_session", return_value=report) as apply:
            self.assertEqual(
                backend.apply_last(last_loader=loader, automatic_path=self.state), report
            )
        kwargs = apply.call_args.kwargs
        self.assertEqual(apply.call_args.args[0], "automatic-last-session")
        self.assertEqual(kwargs["snapshot_loader"]("ignored")["schema"], backend.SCHEMA)
        self.assertIsNone(kwargs["live_collector"])

    def test_apply_last_reuses_real_executor_and_builds_fresh_plan(self):
        envelope = self.checkpoint(key=SESSION_A)
        automatic = self.state / "labfy-sway/automatic"

        def forbidden_runner(_argv, _timeout):
            self.fail("une session identique ne doit lancer aucune commande")

        report = backend.apply_last(
            last_loader=lambda: backend.load_last_session(
                environment=self.environment, home=self.root
            ),
            live_collector=lambda _path: copy.deepcopy(envelope["snapshot"]),
            automatic_path=automatic,
            desktop_loader=lambda: [],
            runner=forbidden_runner,
            timeout=0.01,
            environment=self.environment,
        )
        self.assertEqual(report["status"], "success")
        self.assertTrue(report["snapshot_unchanged"])
        self.assertTrue(report["plan"]["read_only"])
        self.assertEqual(report["plan"]["source_session"], "automatic-last-session")
        self.assertEqual(report["mutating_commands_executed"], 0)
        self.assertEqual(report["applications_launched"], 0)

    def test_restore_attempt_running_state_permissions_and_read_only_status(self):
        self.assertEqual(backend.restore_status(environment=self.environment), {"available": False})
        self.assertFalse((self.runtime / "labfy-sway").exists())
        recorder = backend.RestoreAttemptRecorder(
            valid_snapshot(), "automatic-last-session", environment=self.environment,
            journal=lambda *_args: None,
        )
        report = backend.restore_status(environment=self.environment)
        target = self.runtime / "labfy-sway/last-restore-attempt.json"
        self.assertEqual(report["status"], "running")
        self.assertEqual(report["phase"], "source-validation")
        self.assertIsNone(report["finished_at"])
        self.assertEqual(stat.S_IMODE(target.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        recorder.close()

    def test_restore_attempt_success_report_and_phase_history(self):
        journals = []
        source = valid_snapshot()
        source_id = source["windows"][0]["window_id"]
        recorder = backend.RestoreAttemptRecorder(
            source, "dev", environment=self.environment,
            journal=lambda *args: journals.append(args),
        )
        for phase in ("initial-collect", "cohort-build", "capability-gate", "final-verification"):
            recorder.phase(phase)
        report = recorder.finish({
            "status": "success", "reason": None, "applications_launched": 1,
            "operation_counts": {
                "windows_reused": 1, "workspace_moves": 2, "tree_operations": 3,
                "floating_operations": 1, "fullscreen_operations": 1,
                "scratchpad_operations": 0, "focus_operations": 1,
            },
            "actions": [{
                "action_id": "a001", "action": "reuse-window",
                "source_window": source_id, "status": "success", "reason": None,
            }],
        })
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["final_verification"], "pass")
        self.assertEqual(report["summary"]["tree_operations"], 3)
        self.assertEqual(report["summary"]["applications_launched"], 1)
        self.assertEqual(report["actions"][0]["snapshot_identity"], source["windows"][0]["snapshot_identity"])
        self.assertEqual(journals, [("success", None, "final-verification")])
        self.assertEqual(backend.restore_status(environment=self.environment), report)

    def test_restore_attempt_records_deferred_cohort_match_as_non_terminal_event(self):
        source = valid_snapshot()
        source_id = source["windows"][0]["window_id"]
        recorder = backend.RestoreAttemptRecorder(
            source, "dev", environment=self.environment,
            journal=lambda *_args: None,
        )
        recorder.phase("initial-global-match")
        recorder.deferred_matches({
            "diagnostics": {
                "deferred_cohort_matches": [{
                    "source_window": source_id,
                    "snapshot_identity": "ignored-untrusted-value",
                    "cohort_id": "firefox.desktop|firefox|generic-desktop|",
                    "target_window_count": 2,
                    "observed_window_count": 1,
                }],
            },
        })

        running = backend.restore_status(environment=self.environment)
        self.assertEqual(running["status"], "running")
        self.assertEqual(running["phase"], "initial-global-match")
        self.assertEqual(running["events"], [{
            "phase": "initial-global-match",
            "event": "deferred-cohort-match",
            "source_window": source_id,
            "snapshot_identity": source["windows"][0]["snapshot_identity"],
            "cohort_id": "firefox.desktop|firefox|generic-desktop|",
            "target_window_count": 2,
            "observed_window_count": 1,
        }])
        self.assertEqual(running["blocking"], [])
        recorder.close()

    def test_restore_attempt_unsupported_action_keeps_exact_findings(self):
        source = valid_snapshot()
        source_id = source["windows"][0]["window_id"]
        finding = {
            "action_id": "a007", "action": "restore-tree-position",
            "source_window": source_id,
            "snapshot_identity": source["windows"][0]["snapshot_identity"],
            "reason": "unsupported-nested-tree", "capability": "unsupported",
        }
        recorder = backend.RestoreAttemptRecorder(
            source, "dev", environment=self.environment, journal=lambda *_args: None,
        )
        recorder.phase("capability-gate")
        report = recorder.finish({
            "status": "blocked",
            "reason": "RESTORE_BLOCKED_UNSUPPORTED_ACTION: " + json.dumps([finding]),
            "actions": [{**finding, "status": "blocked"}],
        })
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["reason"], "RESTORE_BLOCKED_UNSUPPORTED_ACTION")
        self.assertEqual(report["blocking"], [finding])
        self.assertEqual(report["phase"], "capability-gate")

    def test_restore_attempt_browser_incomplete_details(self):
        details = {
            "desktop_entry": "firefox.desktop", "adapter": "browser",
            "expected": 2, "observed": 1, "missing": 1,
        }
        recorder = backend.RestoreAttemptRecorder(
            valid_snapshot(), "dev", environment=self.environment, journal=lambda *_args: None,
        )
        recorder.phase("global-rematch")
        report = recorder.finish({
            "status": "failed",
            "reason": "RESTORE_APPLICATION_WINDOWS_INCOMPLETE: " + json.dumps(details),
            "actions": [], "applications_launched": 1,
        })
        self.assertEqual(report["details"], details)
        self.assertEqual(report["reason"], "RESTORE_APPLICATION_WINDOWS_INCOMPLETE")

    def test_restore_attempt_browser_runtime_events_are_allowlisted_and_private(self):
        recorder = backend.RestoreAttemptRecorder(
            valid_snapshot(), "automatic-last-session",
            environment=self.environment, journal=lambda *_args: None,
        )
        event = {
            "phase": "cohort-stabilization",
            "event": "browser-bootstrap-created",
            "cohort_id": "firefox.desktop|app_id:firefox|browser|",
            "desktop_entry": "firefox.desktop", "adapter": "browser",
            "expected": 2, "observed": 1, "bootstrap_con_ids": [61],
        }
        recorder.runtime_event(event)
        recorder.phase("global-rematch")
        report = recorder.finish({
            "status": "failed",
            "reason": "RESTORE_BROWSER_INTERNAL_RECOVERY_REQUIRED: " + json.dumps({
                "desktop_entry": "firefox.desktop", "adapter": "browser",
                "expected": 2, "observed": 1, "bootstrap_windows": 1,
            }),
            "actions": [], "runtime_state": {
                "cohort_id": event["cohort_id"], "desktop_entry": "firefox.desktop",
                "adapter": "browser", "expected": 2, "observed": 1,
                "bootstrap_con_ids": [61],
                "phase": "browser-internal-recovery-required",
            },
        })
        self.assertEqual(report["events"], [event])
        self.assertEqual(report["runtime"]["bootstrap_con_ids"], [61])
        encoded = json.dumps(report).casefold()
        self.assertNotIn("title", encoded)
        self.assertNotIn("url", encoded)
        self.assertNotIn("archlinux", encoded)

    def test_restore_attempt_tree_iteration_contains_only_safe_hashes(self):
        recorder = backend.RestoreAttemptRecorder(
            valid_snapshot(), "dev", environment=self.environment,
            journal=lambda *_args: None,
        )
        trace = {
            "tree_operation": "move-relative", "source_window": "w1",
            "reference_window": "w2", "workspace": "3",
            "fingerprint_before": "a" * 64, "fingerprint_after": "b" * 64,
            "recompile_result": "success", "error_code": None,
        }
        recorder.tree_iteration(trace)
        report = recorder.finish({"status": "success", "reason": None, "actions": []})
        self.assertEqual(report["tree_iterations"], [trace])
        self.assertNotIn("argv", json.dumps(report))

    def test_restore_attempt_tree_timeout_and_ambiguous_failures(self):
        cases = (
            ("tree-apply", "RESTORE_TREE_DRIFTED: arbre modifié: workspace 3", "3"),
            ("cohort-launch", "RESTORE_LAUNCH_TIMEOUT: w1", None),
            ("cohort-stabilization", "RESTORE_LAUNCH_AMBIGUOUS: w1", None),
        )
        for phase, reason, workspace in cases:
            with self.subTest(reason=reason):
                recorder = backend.RestoreAttemptRecorder(
                    valid_snapshot(), "dev", environment=self.environment,
                    journal=lambda *_args: None,
                )
                recorder.phase(phase)
                report = recorder.finish({"status": "failed", "reason": reason, "actions": []})
                self.assertEqual(report["reason"], reason.split(":", 1)[0])
                self.assertEqual(report["phase"], phase)
                if workspace is not None:
                    self.assertEqual(report["details"]["workspace"], workspace)
                    self.assertEqual(report["details"]["target_capability"], "supported-subset")

        source = valid_snapshot()
        source_id = source["windows"][0]["window_id"]
        recorder = backend.RestoreAttemptRecorder(
            source, "dev", environment=self.environment, journal=lambda *_args: None,
        )
        recorder.phase("tree-apply")
        report = recorder.finish({
            "status": "failed", "reason": "RESTORE_TEMPORARY_MARK_LEAK: labfy-restore-mark",
            "actions": [{
                "action_id": "a007", "action": "restore-tree-position",
                "source_window": source_id, "status": "failed",
                "reason": "RESTORE_TEMPORARY_MARK_LEAK: labfy-restore-mark",
            }],
        })
        self.assertEqual(report["details"]["workspace"], source["windows"][0]["workspace"])
        self.assertEqual(report["details"]["target_capability"], "supported-subset")

    def test_restore_attempt_atomic_replacement_keeps_previous_report(self):
        first = backend.RestoreAttemptRecorder(
            valid_snapshot(), "dev", environment=self.environment, journal=lambda *_args: None,
        )
        first.close()
        target = self.runtime / "labfy-sway/last-restore-attempt.json"
        before = target.read_bytes()

        def interrupt(_temporary):
            raise RuntimeError("interruption simulée")

        with self.assertRaisesRegex(RuntimeError, "interruption simulée"):
            backend.RestoreAttemptRecorder(
                valid_snapshot(), "dev", environment=self.environment,
                before_replace=interrupt, journal=lambda *_args: None,
            )
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list(target.parent.glob(".last-restore-attempt.json.*.tmp")), [])

    def test_restore_status_rejects_malformed_report(self):
        directory = backend.runtime_directory(self.environment)
        target = directory / "last-restore-attempt.json"
        target.write_text('{"schema":"wrong"}\n', encoding="utf-8")
        target.chmod(0o600)
        with self.assertRaisesRegex(backend.SnapshotError, "Restore Attempt V1"):
            backend.restore_status(environment=self.environment)

    def test_resume_last_requires_runtime_browser_and_forwards_cleanup_consent(self):
        runtime = {
            "cohort_id": "firefox", "desktop_entry": "firefox.desktop",
            "adapter": "browser", "expected": 2, "observed": 1,
            "bootstrap_con_ids": [61],
            "phase": "browser-internal-recovery-required",
        }
        previous = {"source": "automatic-last-session", "runtime": runtime}
        expected = {"status": "failed", "reason": "RESTORE_BROWSER_BOOTSTRAP_EXTRA"}
        with mock.patch.object(backend, "restore_status", return_value=previous), mock.patch.object(
            backend, "apply_last", return_value=expected
        ) as apply:
            self.assertEqual(
                backend.resume_last(browser_cleanup_confirmed=True, environment=self.environment),
                expected,
            )
        apply.assert_called_once_with(
            None, environment=self.environment, recovery_state=runtime,
            browser_cleanup_confirmed=True,
        )

        with mock.patch.object(backend, "restore_status", return_value={"available": False}):
            with self.assertRaisesRegex(backend.SnapshotError, "RECOVERY_NOT_AVAILABLE"):
                backend.resume_last(environment=self.environment)

    def test_restore_attempt_never_persists_titles_urls_or_raw_snapshot(self):
        source = valid_snapshot()
        source["windows"][0]["title_hint"] = "https://secret.example/private"
        recorder = backend.RestoreAttemptRecorder(
            source, "dev", environment=self.environment, journal=lambda *_args: None,
        )
        recorder.finish({
            "status": "success", "reason": None,
            "actions": [{
                "action_id": "a001", "action": "reuse-window",
                "source_window": source["windows"][0]["window_id"],
                "status": "success", "reason": None,
            }],
        })
        payload = (self.runtime / "labfy-sway/last-restore-attempt.json").read_text(encoding="utf-8")
        self.assertNotIn("secret.example", payload)
        self.assertNotIn("title_hint", payload)
        self.assertNotIn('"snapshot"', payload)

    def test_restore_status_cli_absent_and_valid(self):
        stdout = io.StringIO()
        with mock.patch.object(backend, "restore_status", return_value={"available": False}) as status, mock.patch(
            "sys.stdout", stdout
        ):
            self.assertEqual(backend.main(("restore-status", "--compact")), 0)
        status.assert_called_once()
        self.assertEqual(json.loads(stdout.getvalue()), {"available": False})

        recorder = backend.RestoreAttemptRecorder(
            valid_snapshot(), "dev", environment=self.environment, journal=lambda *_args: None,
        )
        expected = recorder.finish({"status": "success", "reason": None, "actions": []})
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, self.environment), mock.patch("sys.stdout", stdout):
            self.assertEqual(backend.main(("restore-status", "--compact")), 0)
        self.assertEqual(json.loads(stdout.getvalue()), expected)
        self.assertFalse((self.state / "labfy-sway/last-restore-attempt.json").exists())

    def test_named_session_list_is_unaffected(self):
        self.checkpoint(key=SESSION_A)
        backend.save_session(
            "dev",
            environment=self.environment,
            home=self.root,
            collector=lambda _path: valid_snapshot(),
            retry_delay=0,
        )
        sessions, warnings = backend.list_sessions(
            environment=self.environment, home=self.root
        )
        self.assertEqual([item["name"] for item in sessions], ["dev"])
        self.assertEqual(warnings, [])

    def test_invalid_choices_are_rejected(self):
        with self.assertRaisesRegex(backend.SnapshotError, "raison"):
            self.checkpoint(reason="invalid")
        with self.assertRaisesRegex(backend.SnapshotError, "choix"):
            backend.acknowledge_startup(
                "later", environment=self.environment, session_key=SESSION_A
            )

    def test_cli_requires_execute_and_routes_automatic_commands(self):
        stderr = io.StringIO()
        with mock.patch.object(backend, "apply_last") as apply, mock.patch(
            "sys.stderr", stderr
        ):
            self.assertEqual(backend.main(("apply-last",)), 1)
        apply.assert_not_called()
        self.assertIn("REQUIRES_EXPLICIT_EXECUTE", stderr.getvalue())

        report = {"status": "success"}
        stdout = io.StringIO()
        with mock.patch.object(backend, "apply_last", return_value=report) as apply, mock.patch(
            "sys.stdout", stdout
        ):
            self.assertEqual(backend.main(("apply-last", "--execute", "--compact")), 0)
        apply.assert_called_once()
        self.assertEqual(json.loads(stdout.getvalue()), report)

        envelope = self.checkpoint(reason="logout")
        stdout = io.StringIO()
        with mock.patch.object(backend, "checkpoint_last", return_value=envelope) as checkpoint, mock.patch(
            "sys.stdout", stdout
        ):
            self.assertEqual(
                backend.main(("checkpoint-last", "--reason", "logout", "--compact")), 0
            )
        checkpoint.assert_called_once()
        self.assertEqual(json.loads(stdout.getvalue())["status"], "success")


if __name__ == "__main__":
    unittest.main()
