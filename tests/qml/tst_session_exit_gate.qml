import QtQuick
import QtTest
import "../../quickshell/.config/quickshell/labfy-sway/controlcenter"

TestCase {
    name: "SessionExitGate"

    Component {
        id: gateComponent
        SessionExitGate {
            actions: [
                { id: "lock", label: "Verrouiller", command: ["/home/fy59/.local/bin/labfy-lock"] },
                { id: "suspend", label: "Veille", command: ["systemctl", "suspend"] },
                { id: "logout", label: "Déconnexion", command: ["uwsm", "stop"] },
                { id: "reboot", label: "Redémarrer", command: ["systemctl", "reboot"] },
                { id: "poweroff", label: "Éteindre", command: ["systemctl", "poweroff"] }
            ]
        }
    }

    Component {
        id: signalSpyComponent
        SignalSpy {}
    }

    function createGate() {
        return createTemporaryObject(gateComponent, this);
    }

    function createSpy(target) {
        return createTemporaryObject(signalSpyComponent, this, {
            target: target,
            signalName: "commandRequested"
        });
    }

    function test_exit_waits_for_confirmation_then_runs_once() {
        const expected = {
            suspend: ["systemctl", "suspend"],
            logout: ["uwsm", "stop"],
            reboot: ["systemctl", "reboot"],
            poweroff: ["systemctl", "poweroff"]
        };
        for (const actionId in expected) {
            const gate = createGate();
            const spy = createSpy(gate);
            gate.requestAction(actionId);
            compare(gate.pendingAction.id, actionId);
            compare(spy.count, 0);
            gate.confirmAction(actionId);
            compare(spy.count, 1);
            compare(spy.signalArguments[0][0], expected[actionId]);
            gate.confirmAction(actionId);
            compare(spy.count, 1);
        }
    }

    function test_cancel_or_wrong_id_never_dispatches() {
        const gate = createGate();
        const spy = createSpy(gate);
        gate.requestAction("logout");
        gate.confirmAction("reboot");
        compare(spy.count, 0);
        gate.cancel();
        compare(gate.pendingAction, null);
        gate.confirmAction("logout");
        compare(spy.count, 0);
    }

    function test_lock_is_immediate() {
        const gate = createGate();
        const spy = createSpy(gate);
        gate.requestAction("lock");
        compare(spy.count, 1);
        compare(spy.signalArguments[0][0], ["/home/fy59/.local/bin/labfy-lock"]);
        compare(gate.pendingAction, null);
    }
}
