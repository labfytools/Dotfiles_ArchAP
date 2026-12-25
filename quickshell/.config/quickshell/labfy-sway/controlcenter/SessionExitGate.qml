import QtQuick

// Confirme les actions de session, puis émet leur commande. Rien n'est
// sauvegardé avant une déconnexion, un redémarrage ou un arrêt.
QtObject {
    id: gate

    required property var actions
    property var pendingAction: null

    signal confirmationRequested()
    signal commandRequested(var command)

    function actionFor(id) {
        return actions.find(item => item.id === id);
    }

    function requestAction(id) {
        const selected = actionFor(id);
        if (!selected) return;
        if (id === "lock") {
            commandRequested(selected.command);
            return;
        }
        pendingAction = selected;
        confirmationRequested();
    }

    function confirmAction(id) {
        if (!pendingAction || pendingAction.id !== id) return;
        const command = pendingAction.command;
        // INVARIANT: une confirmation n'émet sa commande qu'une seule fois.
        pendingAction = null;
        commandRequested(command);
    }

    function cancel() {
        pendingAction = null;
    }
}
