from __future__ import annotations

import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONTROL_CENTER = ROOT / "quickshell/.config/quickshell/labfy-sway/controlcenter/ControlCenter.qml"
SESSION_PAGE = ROOT / "quickshell/.config/quickshell/labfy-sway/controlcenter/SessionPage.qml"
SESSION_MANAGER = ROOT / "quickshell/.config/quickshell/labfy-sway/controlcenter/SessionManager.qml"


class SessionManagerQmlTest(unittest.TestCase):
    def setUp(self) -> None:
        self.control = CONTROL_CENTER.read_text(encoding="utf-8")
        self.session_page = SESSION_PAGE.read_text(encoding="utf-8")
        self.manager = SESSION_MANAGER.read_text(encoding="utf-8")

    def test_navigation_preserves_power_session_and_adds_manager(self) -> None:
        self.assertIn('logout", label: "Déconnexion"', self.control)
        self.assertIn('command: ["uwsm", "stop"]', self.control)
        self.assertIn("sessionManager: 12", self.control)
        self.assertIn('onManagerRequested: popup.openPage("sessionManager")', self.control)
        self.assertIn('onBackRequested: popup.openPage("session")', self.control)
        self.assertIn('label: "Gestionnaire de sessions"', self.session_page)

    def test_backend_is_xdg_relative_and_every_command_is_argv(self) -> None:
        self.assertIn('Quickshell.env("XDG_CONFIG_HOME")', self.manager)
        self.assertIn('/quickshell/labfy-sway/session/session_snapshot.py', self.manager)
        self.assertNotIn("/home/fy59", self.manager)
        self.assertIn('const argv = ["python3", backend, "--compact"]', self.manager)
        self.assertNotRegex(self.manager, re.compile(r"\b(?:sh|bash)\s+-c\b"))
        self.assertNotIn("Quickshell.execDetached", self.manager)

    def test_user_mutations_are_explicit_and_restore_is_one_click(self) -> None:
        self.assertIn('view = exists ? "duplicate" : "create"', self.manager)
        self.assertIn('page.view = "deleteConfirm"', self.manager)
        self.assertNotIn('page.view = "restoreConfirm"', self.manager)
        self.assertIn('page.run("apply", page.selectedSession.name)', self.manager)
        self.assertIn('if (kind === "apply") argv.push("--execute")', self.manager)
        self.assertNotIn("Timer {", self.manager)
        self.assertNotIn("running: true", self.manager)

    def test_process_contract_keeps_streams_separate_and_checks_exit(self) -> None:
        self.assertIn("stdout: StdioCollector", self.manager)
        self.assertIn("stderr: StdioCollector", self.manager)
        self.assertIn("exitCode !== 0 || exitStatus !== 0", self.manager)
        self.assertIn("JSON.parse(text)", self.manager)
        self.assertIn('value.read_only !== true', self.manager)

    def test_required_limitations_and_preflight_authority_are_visible(self) -> None:
        self.assertIn("L’état interne des applications n’est pas garanti", self.manager)
        self.assertIn("Les proportions exactes des splits ne sont pas restaurées", self.manager)
        self.assertIn("L’état sera revérifié au moment de la restauration", self.manager)

    def test_automatic_last_session_is_separate_and_pending_only(self) -> None:
        self.assertIn('text: "Dernière session automatique"', self.manager)
        self.assertIn('text: "Sessions nommées"', self.manager)
        self.assertIn("value.last_session.available === true", self.manager)
        self.assertIn("value.already_handled !== true", self.manager)
        auto_block = self.manager.split('text: "Dernière session automatique"', 1)[1].split(
            "Repeater {", 1
        )[0]
        self.assertIn('label: "Prévisualiser"', auto_block)
        self.assertIn('label: "Restaurer"', auto_block)
        self.assertNotIn('run("delete"', auto_block)

    def test_automatic_last_uses_dedicated_backend_commands_and_post_success_ack(self) -> None:
        command = self.manager.split("function commandFor", 1)[1].split("function run", 1)[0]
        self.assertIn('argv.push("startup-status")', command)
        self.assertIn('argv.push("plan-last")', command)
        self.assertIn('argv.push("--execute", "apply-last")', command)
        self.assertNotIn('resume-last', command)
        self.assertNotIn('cleanup-browser-bootstrap', command)
        self.assertIn('argv.push("acknowledge-startup", "--choice", "restored")', command)
        success = self.manager.split("function acceptSuccess", 1)[1].split(
            "function formatDate", 1
        )[0]
        self.assertLess(
            success.index('value.status !== "success"'),
            success.index('run("ackRestored", "")'),
        )

    def test_browser_one_time_opt_in_and_no_manual_cleanup(self) -> None:
        self.assertIn('argv.push("firefox-auto-restore-status")', self.manager)
        self.assertIn('argv.push("--execute", "firefox-auto-restore-enable")', self.manager)
        self.assertIn('text: "Rouvrir automatiquement les fenêtres précédentes"', self.manager)
        self.assertIn('text: "Nécessaire pour une restauration de session en un seul clic."', self.manager)
        self.assertIn('label: "Activer"', self.manager)
        self.assertNotIn('run("resumeLast", "")', self.manager)
        self.assertNotIn('cleanupBrowser', self.manager)
        self.assertNotIn('Fermer la fenêtre temporaire et continuer', self.manager)
        self.assertNotIn("pkill", self.manager)
        self.assertNotIn("killall", self.manager)
        self.assertIn(
            "Firefox utilise encore ce profil. Fermez complètement Firefox puis réessayez.",
            self.manager,
        )
        self.assertIn(
            "Impossible de confirmer que le profil Firefox est libre.", self.manager
        )

    def test_incomplete_automatic_restore_keeps_last_session_available(self) -> None:
        failure = self.manager.split("function finishFailure", 1)[1].split(
            "function acceptSuccess", 1
        )[0]
        self.assertIn('["apply", "applyLast", "ackRestored"]', failure)
        self.assertNotIn("automaticLast = null", failure)

    def test_structured_restore_error_is_precise_and_details_are_bounded(self) -> None:
        self.assertIn('value.attempt.schema === "labfy.sway.restore-attempt"', self.manager)
        self.assertIn("attempt.blocking[0]", self.manager)
        self.assertIn("Impossible de restaurer complètement la session.", self.manager)
        self.assertIn('label: "Détails"', self.manager)
        self.assertIn("page.detailsVisible", self.manager)
        details = self.manager.split("function technicalSummary", 1)[1].split("function errorFor", 1)[0]
        self.assertNotIn("snapshot", details)
        self.assertNotIn("title_hint", details)
        self.assertNotIn("live_window", details)


if __name__ == "__main__":
    unittest.main()
