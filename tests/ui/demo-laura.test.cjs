"use strict";
// Mode démo Laura : le garde-fou réseau du navigateur. Pendant la démo, aucun appel hors /api/demo/laura/* (et session) ne sort.
const test = require("node:test");
const assert = require("node:assert/strict");

const calls = [];
global.window = global;
global.location = { origin: "https://atlas.test", href: "https://atlas.test/", hash: "", pathname: "/" };
global.document = { getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] };
global.fetch = (input, init) => { calls.push(typeof input === "string" ? input : input.url); return Promise.resolve({ status: 200, ok: true, json: async () => ({}) }); };
const DemoLaura = require("../../apps/mission-control-web/demo-laura.js");

test("hors démo : tout passe, rien n'est compté", async () => {
  calls.length = 0;
  await window.fetch("/api/conversation");
  assert.deepEqual(calls, ["/api/conversation"]);
  assert.equal(DemoLaura.net().blocked, 0);
});

test("en démo : seuls les appels de démo et de session sortent", async () => {
  DemoLaura._forTest(true);
  calls.length = 0;
  for (const ok of ["/api/demo/laura/etat", "/api/demo/laura/section/ventes", "/api/me", "/api/logout", "/api/login", "/api/health"]) {
    const r = await window.fetch(ok);
    assert.equal(r.status, 200, ok);
  }
  assert.equal(calls.length, 6);
});

test("en démo : tout le reste est refusé avant le réseau (403), même déguisé", async () => {
  DemoLaura._forTest(true);
  calls.length = 0;
  const before = DemoLaura.net().blocked;
  const bad = ["/api/conversation", "/api/compta", "/api/compta/lab3d/devis", "/api/drafts", "/api/kanban/list", "/api/memoire", "/api/audit?limit=200",
    "/api/conversation?x=/api/me", "/api/demo/laura/../conversation", "/api/demo/laurax", "https://example.com/api/me", "//evil.example/api/me",
    "http://atlas.test/api/me", "/api/perso/compta/x", "/api/chat", "/modules/x/index.html"];
  for (const url of bad) {
    const r = await window.fetch(url, { method: "POST", body: "{}" });
    assert.equal(r.status, 403, url);
    assert.match((await r.json()).error, /démo/);
  }
  assert.deepEqual(calls, [], "aucun appel n'est parti");
  assert.equal(DemoLaura.net().blocked - before, bad.length);
  assert.ok(DemoLaura.net().urls.length > 0);
});

test("en démo : un objet Request est contrôlé comme une chaîne", async () => {
  DemoLaura._forTest(true);
  calls.length = 0;
  const r = await window.fetch({ url: "https://atlas.test/api/drafts" });
  assert.equal(r.status, 403);
  assert.deepEqual(calls, []);
});

test("après la démo : le garde-fou se retire", async () => {
  DemoLaura._forTest(false);
  calls.length = 0;
  await window.fetch("/api/conversation");
  assert.deepEqual(calls, ["/api/conversation"]);
});

test("les écrans de la démo : comptabilité complète et garde-fous", () => {
  const ids = DemoLaura.VIEWS.map(v => v.id);
  for (const id of ["briefing", "assistant", "agenda", "ventes", "planity", "reglements", "banque", "anomalies", "fournisseurs", "stocks", "immobilisations", "provisions", "brouillons", "relances", "journal"])
    assert.ok(ids.includes(id), id);
  assert.equal(new Set(ids).size, ids.length);
});
