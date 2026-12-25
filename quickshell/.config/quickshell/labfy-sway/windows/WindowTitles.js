.pragma library

function fromEvent(event) {
    const container = event && event.change === "title" ? event.container : null;
    if (!container || !Number.isSafeInteger(container.id) || container.id <= 0
            || (container.name !== null && typeof container.name !== "string"))
        return null;
    return {id: String(container.id), title: container.name};
}

// Retenir un seul titre par fenêtre pendant un relevé. Si une rafale touche
// plus de 256 fenêtres, l'appelant demande un nouveau relevé de réconciliation.
function record(updates, update) {
    if (updates.size >= 256 && !updates.has(update.id)) return false;
    updates.set(update.id, update.title);
    return true;
}

// Un titre ne change ni l'ordre ni l'appartenance. Conserver les lignes et
// le tableau d'origine lorsque l'événement ne modifie aucun titre affiché.
function apply(rows, updates, fallback) {
    if (!updates.size) return rows;
    let result = rows;
    for (let index = 0; index < rows.length; ++index) {
        const row = rows[index];
        const id = String(row.id);
        if (!updates.has(id)) continue;
        const title = updates.get(id) || fallback(row);
        if (title === row.title) continue;
        if (result === rows) result = rows.slice();
        result[index] = Object.assign({}, row, {title: title});
    }
    return result;
}
