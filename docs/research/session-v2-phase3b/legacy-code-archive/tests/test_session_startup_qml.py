"""Contrats QML STEP19E sans jamais exécuter une sortie de session."""

from __future__ import annotations

import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
QML_ROOT = ROOT / "quickshell/.config/quickshell/labfy-sway"
PROMPT = QML_ROOT / "SessionStartupPrompt.qml"
CONTROL = QML_ROOT / "controlcenter/ControlCenter.qml"
BAR = QML_ROOT / "Bar.qml"
SHELL = QML_ROOT / "shell.qml"
ACTION_BUTTON = QML_ROOT / "controlcenter/ActionButton.qml"
SESSION_EXIT_GATE = QML_ROOT / "controlcenter/SessionExitGate.qml"


class SessionStartupQmlTest(unittest.TestCase):
    def setUp(self):
        self.prompt = PROMPT.read_text(encoding="utf-8")
        self.control = CONTROL.read_text(encoding="utf-8")
        self.bar = BAR.read_text(encoding="utf-8")
        self.shell = SHELL.read_text(encoding="utf-8")
        self.action_button = ACTION_BUTTON.read_text(encoding="utf-8")
        self.session_exit_gate = SESSION_EXIT_GATE.read_text(encoding="utf-8")

    def test_prompt_is_loaded_once_from_primary_bar_after_short_delay(self):
        self.assertIn("SessionStartupPrompt {", self.bar)
        self.assertIn("startupHost: bar.startupHost", self.bar)
        self.assertIn("modelData === Quickshell.screens[0]", self.shell)
        self.assertIn("interval: 350", self.prompt)
        self.assertIn('onTriggered: popup.run("status")', self.prompt)
        self.assertIn('argv.push("startup-status")', self.prompt)

    def test_startup_chooser_is_single_non_exclusive_layer_shell_surface(self):
        self.assertRegex(self.prompt, re.compile(r"^PanelWindow\s*\{", re.MULTILINE))
        self.assertNotRegex(self.prompt, re.compile(r"^PopupWindow\s*\{", re.MULTILINE))
        self.assertNotIn("grabFocus", self.prompt)
        self.assertNotIn("anchor.window", self.prompt)
        self.assertNotIn("anchor.rect", self.prompt)
        self.assertNotIn("anchor.edges", self.prompt)
        self.assertNotIn("anchor.gravity", self.prompt)
        self.assertIn("screen: barWindow.screen", self.prompt)
        self.assertIn("focusable: true", self.prompt)
        self.assertIn("exclusionMode: ExclusionMode.Ignore", self.prompt)
        self.assertIn("exclusiveZone: 0", self.prompt)
        self.assertIn("WlrLayershell.layer: WlrLayer.Overlay", self.prompt)
        self.assertIn('WlrLayershell.namespace: "labfy-session-startup"', self.prompt)
        self.assertEqual(self.bar.count("SessionStartupPrompt {"), 1)

    def test_modal_surface_absorbs_background_clicks_and_escape_without_choice(self):
        self.assertIn("anchors.centerIn: parent", self.prompt)
        self.assertIn("MouseArea {", self.prompt)
        self.assertIn("mouse.accepted = true", self.prompt)
        self.assertIn("Keys.onPressed", self.prompt)
        self.assertIn("Qt.Key_Escape", self.prompt)
        self.assertIn("event.accepted = true", self.prompt)
        modal = self.prompt.split("FocusScope {", 1)[1]
        self.assertNotIn('run("apply")', modal.split("ActionButton {", 1)[0])
        self.assertNotIn('run("ackNew")', modal.split("ActionButton {", 1)[0])

    def test_input_arming_has_bounded_backend_free_lifecycle(self):
        self.assertIn("property bool interactionArmed: false", self.prompt)
        timer = self.prompt.split("id: interactionArmTimer", 1)[1].split("Timer {", 1)[0]
        self.assertIn("interval: 750", timer)
        self.assertIn("repeat: false", timer)
        self.assertIn("popup.interactionArmed = true", timer)
        self.assertNotIn("popup.run(", timer)
        self.assertNotIn("backendProcess", timer)
        self.assertNotIn("command", timer)
        lifecycle = self.prompt.split("onVisibleChanged:", 1)[1].split("FocusScope {", 1)[0]
        self.assertIn("popup.interactionArmed = false", lifecycle)
        self.assertIn("interactionArmTimer.restart()", lifecycle)
        self.assertIn("interactionArmTimer.stop()", lifecycle)

    def test_new_and_restore_have_visual_and_business_guards(self):
        restore_function = self.prompt.split("function restoreRequested()", 1)[1].split(
            "function newSessionRequested()", 1
        )[0]
        new_function = self.prompt.split("function newSessionRequested()", 1)[1].split(
            "function parseJson", 1
        )[0]
        self.assertIn("if (!interactionArmed || !available || busy) return", restore_function)
        self.assertIn("if (!interactionArmed || busy) return", new_function)
        self.assertEqual(
            self.prompt.count("enabled: popup.interactionArmed && !popup.busy"), 2
        )

    def test_startup_keys_are_absorbed_without_default_action_focus(self):
        for key in ("Qt.Key_Enter", "Qt.Key_Return", "Qt.Key_Space", "Qt.Key_Escape"):
            self.assertIn(key, self.prompt)
        self.assertNotRegex(
            self.prompt, re.compile(r"ActionButton\s*\{[^}]*focus\s*:\s*true", re.DOTALL)
        )
        self.assertNotIn("Keys.onReturnPressed", self.prompt)
        self.assertNotIn("Keys.onEnterPressed", self.prompt)
        self.assertNotIn("Keys.onSpacePressed", self.prompt)

    def test_disabled_action_button_cannot_accept_a_press_before_arming(self):
        self.assertIn("enabled: button.enabled", self.action_button)
        self.assertIn("onClicked: button.clicked()", self.action_button)

    def test_prompt_text_buttons_style_and_no_countdown(self):
        self.assertIn('text: "Session précédente"', self.prompt)
        self.assertIn("Une session précédente est disponible.", self.prompt)
        self.assertIn("Que voulez-vous faire ?", self.prompt)
        self.assertIn('label: "Restaurer"', self.prompt)
        self.assertIn('"Nouvelle session"', self.prompt)
        self.assertIn('"Ouvrir une nouvelle session"', self.prompt)
        self.assertIn("Theme.lavender", self.prompt)
        self.assertNotRegex(self.prompt, re.compile(r"countdown", re.IGNORECASE))

    def test_status_no_prompt_and_corruption_are_safe(self):
        self.assertIn("if (value.prompt !== true)", self.prompt)
        self.assertIn("popup.visible = false", self.prompt)
        self.assertIn("La session précédente ne peut pas être restaurée.", self.prompt)
        self.assertIn("FAIL OPEN", self.prompt)
        self.assertIn("console.warn", self.prompt)

    def test_plan_is_read_only_summary_only(self):
        self.assertIn('argv.push("plan-last")', self.prompt)
        self.assertIn("value.read_only !== true", self.prompt)
        self.assertIn("function reusableWindowCount()", self.prompt)
        self.assertIn('item.confidence !== "ambiguous"', self.prompt)
        self.assertIn('!== "autostart-managed-application"', self.prompt)
        self.assertIn('countAction("launch-application")', self.prompt)
        self.assertIn("function hasDeferredCohortMatch()", self.prompt)
        self.assertIn("function deferredCohortText()", self.prompt)
        self.assertIn("correspondance finalisée après lancement", self.prompt)

    def test_apply_requires_click_and_explicit_execute(self):
        self.assertEqual(self.prompt.count('run("apply")'), 1)
        restore_function = self.prompt.split("function restoreRequested()", 1)[1].split(
            "function newSessionRequested()", 1
        )[0]
        self.assertIn('run("apply")', restore_function)
        self.assertIn('argv.push("--execute", "apply-last")', self.prompt)
        self.assertIn("onClicked: popup.restoreRequested()", self.prompt)
        self.assertNotIn("running: true", self.prompt)

    def test_acknowledgements_are_ordered_after_user_choice_or_success(self):
        self.assertIn('"acknowledge-startup", "--choice", "new"', self.prompt)
        self.assertIn('"acknowledge-startup", "--choice", "restored"', self.prompt)
        apply_success = self.prompt.split('popup.operation === "apply"', 2)[-1]
        self.assertIn('popup.run("ackRestored")', apply_success)
        self.assertIn('value.status !== "success"', self.prompt)
        self.assertIn('popup.operation === "ackNew"', self.prompt)
        self.assertIn("popup.restoreAcknowledged = true", self.prompt)
        self.assertIn("visible: popup.restoreAcknowledged", self.prompt)

    def test_restore_failure_keeps_new_session_choice_available(self):
        self.assertIn("Impossible de restaurer complètement la session.", self.prompt)
        self.assertIn('label: popup.invalidSnapshot', self.prompt)
        self.assertIn("visible: !popup.restored", self.prompt)

    def test_restore_failure_uses_safe_structured_attempt_details(self):
        self.assertIn('value.attempt.schema === "labfy.sway.restore-attempt"', self.prompt)
        self.assertIn("attempt.blocking[0]", self.prompt)
        self.assertIn('return "code: " + code + "\\nphase: " + phase + "\\nreason: " + reason', self.prompt)
        self.assertIn('label: "Détails"', self.prompt)
        self.assertIn("popup.detailsVisible", self.prompt)
        details = self.prompt.split("function technicalSummary", 1)[1].split("function restoreError", 1)[0]
        self.assertNotIn("restorePlan", details)
        self.assertNotIn("title_hint", details)
        self.assertNotIn("live_window", details)

    def test_restore_click_has_no_followup_interaction_path(self):
        forbidden = (
            "Continuer sur le bureau", "Reprendre la restauration",
            "Restaurer la session", "continueDesktopRequested",
            "resume-last", "cleanup-browser-bootstrap",
        )
        for text in forbidden:
            self.assertNotIn(text, self.prompt)
        self.assertNotIn('label: "Fermer"', self.prompt)
        self.assertEqual(self.prompt.count('run("apply")'), 1)
        self.assertIn('label: "Détails"', self.prompt)
        self.assertIn('"Nouvelle session"', self.prompt)

    def test_control_center_checkpoints_only_destructive_exit_actions(self):
        self.assertIn('checkpointReason: "logout"', self.control)
        self.assertIn('checkpointReason: "reboot"', self.control)
        self.assertIn('checkpointReason: "poweroff"', self.control)
        lock_block = self.control.split('{ id: "lock"', 1)[1].split(
            '{ id: "suspend"', 1
        )[0]
        suspend_block = self.control.split('{ id: "suspend"', 1)[1].split(
            '{ id: "logout"', 1
        )[0]
        self.assertNotIn("checkpointReason", lock_block)
        self.assertNotIn("checkpointReason", suspend_block)

    def test_each_exit_keeps_confirmation_checkpoint_and_exact_final_command(self):
        expected = {
            "logout": ("Se déconnecter ?", '["uwsm", "stop"]'),
            "reboot": ("Redémarrer l’ordinateur ?", '["systemctl", "reboot"]'),
            "poweroff": ("Éteindre l’ordinateur ?", '["systemctl", "poweroff"]'),
        }
        # Les apostrophes du QML sont droites ; la table conserve ici le texte
        # utilisateur attendu tout en vérifiant chaque argv final séparément.
        for action, (title, command) in expected.items():
            with self.subTest(action=action):
                block = self.control.split(f'{{ id: "{action}"', 1)[1].split(" },", 1)[0]
                self.assertIn(f'checkpointReason: "{action}"', block)
                self.assertIn(title.replace("’", "'"), block)
                self.assertIn(f"command: {command}", block)
        self.assertIn("onConfirmed: id =>", self.control)
        self.assertIn("popup.confirmSessionAction(id)", self.control)

    def test_exit_command_only_follows_checkpoint_success(self):
        self.assertIn('"checkpoint-last", "--reason", reason', self.control)
        self.assertIn('response.status === "success"', self.session_exit_gate)
        success_branch = self.session_exit_gate.split('response.status === "success"', 1)[1].split(
            "errorMessage =", 1
        )[0]
        self.assertIn("commandRequested(completedAction.command)", success_branch)
        self.assertIn("checkpointAction = pendingAction", self.session_exit_gate)
        failure_branch = self.session_exit_gate.split("errorMessage = stderrText.trim()", 1)[1].split(
            "function cancel", 1
        )[0]
        self.assertNotIn("commandRequested", failure_branch)
        self.assertIn("checkpointFailed()", failure_branch)
        self.assertIn('popup.openPage("checkpointFailure")', self.control)

    def test_checkpoint_failure_has_explicit_escape_path(self):
        self.assertIn("Impossible de sauvegarder la session actuelle.", self.control)
        self.assertIn('label: "Annuler"', self.control)
        self.assertIn('"Quitter sans sauvegarder"', self.control)
        self.assertIn('"Redémarrer sans sauvegarder"', self.control)
        self.assertIn('"Éteindre sans sauvegarder"', self.control)
        self.assertIn("onClicked: popup.quitWithoutCheckpoint()", self.control)

    def test_all_backend_invocations_are_argv_without_hardcoded_home_or_shell(self):
        combined = self.prompt + self.control
        self.assertNotIn("/home/fy59", combined)
        self.assertNotRegex(combined, re.compile(r"\b(?:sh|bash|zsh)\s+-c\b"))
        self.assertIn('const argv = ["python3", backend, "--compact"]', self.prompt)
        self.assertIn('checkpointProcess.command = ["python3", popup.sessionBackend', self.control)


if __name__ == "__main__":
    unittest.main()
