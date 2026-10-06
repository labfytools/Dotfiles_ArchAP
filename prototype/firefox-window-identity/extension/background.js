/* TEST_ONLY : aucun accès tabs, contenu, URL ou titre. Le pilote natif séparé
 * injecte uniquement des opérations de test allowlistées, jamais du JavaScript.
 * L'UUID appartient à la fenêtre ; le windowId n'est qu'une adresse runtime.
 */
"use strict";
const KEY = "labfy.session.window_uuid";
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const HOST = "labfy_test_identity";
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let chain = Promise.resolve();
let events = [];
let control;
const windowIds = async () => (await browser.windows.getAll({populate: false, windowTypes: ["normal"]})).map(w => w.id);
async function inventory(create = false) {
  const rows = [];
  for (const windowId of await windowIds()) {
    let uuid = await browser.sessions.getWindowValue(windowId, KEY);
    const existed = uuid !== undefined;
    if (!existed && create) {
      uuid = crypto.randomUUID();
      await browser.sessions.setWindowValue(windowId, KEY, uuid);
    }
    if (uuid !== undefined && !UUID.test(uuid)) throw new Error("INVALID_UUID");
    rows.push({windowId, uuid: uuid ?? null, existed});
  }
  return rows;
}
function validate(rows) {
  if (rows.some(r => r.uuid === null)) throw new Error("EXACT_WINDOW_IDENTITY_MISSING");
  if (new Set(rows.map(r => r.uuid)).size !== rows.length) throw new Error("EXACT_WINDOW_IDENTITY_COLLISION");
}
async function mapAll(mode = "normal") {
  const start = performance.now();
  const rows = await inventory(false);
  const retrieval_ms = performance.now() - start;
  validate(rows);
  const mapped = [];
  const times = {retrieval_ms, preface_ms: 0, correlation_ms: 0, cleanup_ms: 0};
  for (const row of rows) {
    const token = crypto.randomUUID().replaceAll("-", "");
    let t;
    try {
      t = performance.now();
      await browser.windows.update(row.windowId, {titlePreface: `[LABFY:${token}] `});
      times.preface_ms += performance.now() - t;
      if (mode === "exception") throw new Error("TEST_EXCEPTION");
      if (mode === "changing") await sleep(350);
      t = performance.now();
      // Le timeout synthétique demande un token absent, sans contenu sensible.
      const runtime_token = mode === "timeout" ? "0".repeat(32) : token;
      let answer;
      try {
        answer = await browser.runtime.sendNativeMessage(HOST, {op: "map-window", uuid: row.uuid, runtime_token});
      } catch (_) { throw new Error("FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE"); }
      times.correlation_ms += performance.now() - t;
      if (answer.result !== "OK") throw new Error(answer.result);
      if (answer.uuid !== row.uuid || !Number.isSafeInteger(answer.con_id)) throw new Error("INVALID_HOST_RESPONSE");
      mapped.push({...row, con_id: answer.con_id});
    } finally {
      t = performance.now();
      await browser.windows.update(row.windowId, {titlePreface: ""});
      times.cleanup_ms += performance.now() - t;
    }
  }
  if (new Set(mapped.map(r => r.con_id)).size !== mapped.length) throw new Error("SURFACE_COLLISION");
  return {rows: mapped, times};
}
async function execute(cmd) {
  if (!cmd || typeof cmd !== "object") throw new Error("INVALID_CONTROL");
  switch (cmd.op) {
    case "inventory": return {rows: await inventory(false), events: events.splice(0)};
    case "assign": return {rows: await inventory(true)};
    case "create-test-window": {
      // Page locale de l'extension, destination fixe ; aucun input URL ni lecture.
      const created = await browser.windows.create({url: browser.runtime.getURL("B.html")});
      await inventory(true);
      return {windowId: created.id, rows: await inventory(false)};
    }
    case "remove-test-window":
      await browser.windows.remove(cmd.windowId); return {result: "OK"};
    case "map": return await mapAll(cmd.mode);
    case "remove-value":
      await browser.sessions.removeWindowValue(cmd.windowId, KEY); return {result: "OK"};
    case "set-value":
      if (!UUID.test(cmd.uuid)) throw new Error("INVALID_UUID");
      await browser.sessions.setWindowValue(cmd.windowId, KEY, cmd.uuid); return {result: "OK"};
    case "close-restore": {
      const before = await inventory(false);
      await browser.windows.remove(cmd.windowId);
      await sleep(300);
      // Aucun getRecentlyClosed, aucune inspection du retour (qui peut porter tabs).
      await browser.sessions.restore();
      await sleep(800);
      return {before, rows: await inventory(false)};
    }
    case "reload":
      setTimeout(() => browser.runtime.reload(), 100); return {result: "RELOADING"};
    case "reload-with-preface": {
      const ids = await windowIds();
      await browser.windows.update(ids[0], {titlePreface: `[LABFY:${crypto.randomUUID().replaceAll("-", "")}] `});
      setTimeout(() => browser.runtime.reload(), 500); return {result: "RELOADING"};
    }
    default: throw new Error("UNKNOWN_CONTROL_OP");
  }
}
function enqueue(fn) {
  const result = chain.then(fn);
  chain = result.catch(() => {});
  return result;
}
browser.windows.onCreated.addListener(w => {
  events.push({state: "created", windowId: w.id});
  if (events.length > 100) events.shift();
  enqueue(async () => { await sleep(300); await inventory(true); }).catch(() => {});
});
browser.windows.onRemoved.addListener(windowId => {
  events.push({state: "removed", windowId});
  if (events.length > 100) events.shift();
});
async function startup() {
  // Nettoyage idempotent, y compris après redémarrage du background.
  for (const id of await windowIds()) await browser.windows.update(id, {titlePreface: ""});
  await sleep(500);
  const first = await inventory(true);
  control = browser.runtime.connectNative("labfy_test_control");
  control.onMessage.addListener(cmd => enqueue(async () => {
    try { control.postMessage({request: cmd.request, result: "OK", ...await execute(cmd)}); }
    catch (e) { control.postMessage({request: cmd.request, result: String(e.message).match(/^[A-Z_]+$/)?.[0] ?? "BRIDGE_ERROR"}); }
  }));
  control.postMessage({state: "ready", rows: first});
}
enqueue(startup).catch(() => {});
