#!/usr/bin/env node
/* Captures de la vraie interface de la démo PME, côté Atlas, en vertical et horizontal.
   Node 22+ (WebSocket et fetch natifs). Chromium headless via CDP. Aucun appel automatique
   vers GONA : les fichiers restent dans /var/lib/arpagona-demo/captures/ sur Atlas.
   Usage :
     DEMO_URL=https://127.0.0.1:8701 DEMO_LOGIN=thibaud DEMO_PASSWORD=... \
       node scripts/demo_pme_capture.mjs [--sortie /var/lib/arpagona-demo/captures/2026-12-23]
   Le mot de passe est lu dans l'environnement (jamais écrit). */
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";

const args = process.argv.slice(2);
const opt = (nom, defaut) => { const i = args.indexOf(nom); return i >= 0 ? args[i + 1] : defaut; };
const BASE = process.env.DEMO_URL || "http://127.0.0.1:8701";
const LOGIN = process.env.DEMO_LOGIN || "thibaud";
const PASSWORD = process.env.DEMO_PASSWORD || "";
const SORTIE = opt("--sortie", "/var/lib/arpagona-demo/captures");
const PROFIL = opt("--profil", "/tmp/arpagona-demo-chrome");
const PORT_CDP = Number(opt("--cdp", "9333"));
const SECTIONS = (opt("--sections", "entreprise,devis,production,fournisseurs,factures,anomalies,journal,scenes")).split(",");
const FORMATS = [
  { nom: "vertical", width: 390, height: 844, scale: 2, mobile: true },
  { nom: "horizontal", width: 1440, height: 900, scale: 1, mobile: false },
];

if (!PASSWORD) { console.error("DEMO_PASSWORD manquant"); process.exit(2); }
mkdirSync(SORTIE, { recursive: true });
rmSync(PROFIL, { recursive: true, force: true });

const chrome = spawn("chromium", [
  "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
  "--no-first-run", "--no-default-browser-check", "--disable-dev-shm-usage",
  `--remote-debugging-port=${PORT_CDP}`, `--user-data-dir=${PROFIL}`, "about:blank",
], { stdio: "ignore" });

const attendre = (ms) => new Promise((r) => setTimeout(r, ms));
async function cible() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${PORT_CDP}/json/list`);
      const pages = await r.json();
      const page = pages.find((p) => p.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch (e) { /* démarrage */ }
    await attendre(250);
  }
  throw new Error("Chromium ne répond pas en CDP");
}

let id = 0; const attentes = new Map();
let ws;
function envoyer(method, params = {}) {
  return new Promise((res, rej) => {
    const n = ++id; attentes.set(n, { res, rej });
    ws.send(JSON.stringify({ id: n, method, params }));
    setTimeout(() => { if (attentes.has(n)) { attentes.delete(n); rej(new Error("délai CDP : " + method)); } }, 20000);
  });
}
async function evaluer(expression) {
  const r = await envoyer("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error("JS : " + JSON.stringify(r.exceptionDetails).slice(0, 300));
  return r.result && r.result.value;
}
async function capturer(fichier) {
  const r = await envoyer("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
  writeFileSync(fichier, Buffer.from(r.data, "base64"));
}

try {
  ws = new WebSocket(await cible());
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data); if (m.id && attentes.has(m.id)) { const p = attentes.get(m.id); attentes.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); }
  }; });
  await envoyer("Page.enable"); await envoyer("Runtime.enable"); await envoyer("Network.enable");
  await envoyer("Page.navigate", { url: BASE + "/" });
  await attendre(1200);
  const login = await evaluer(`(async () => {
    const r = await fetch('/api/login', {method:'POST', headers:{'Content-Type':'application/json','X-Arpagona':'1'},
      body: JSON.stringify({login: ${JSON.stringify(LOGIN)}, password: ${JSON.stringify(PASSWORD)}})});
    const txt = await r.text(); return r.status + ' ' + txt.slice(0, 120);
  })()`);
  console.log("connexion :", login);
  if (!login.startsWith("200")) throw new Error("connexion refusée");

  const manifeste = [];
  for (const fmt of FORMATS) {
    await envoyer("Emulation.setDeviceMetricsOverride", { width: fmt.width, height: fmt.height,
      deviceScaleFactor: fmt.scale, mobile: fmt.mobile });
    for (const section of SECTIONS) {
      await envoyer("Page.navigate", { url: `${BASE}/?shot=1#pme/${section}` });
      await attendre(1500);
      const infos = await evaluer(`(() => { const j = document.querySelector('.pme-daynum'); const r = document.querySelector('.pme-root');
        return JSON.stringify({jour: j ? j.textContent.trim() : '', debordement: r ? r.scrollWidth > r.clientWidth + 2 : null,
          sections: document.querySelectorAll('.pme-card').length}); })()`);
      const fichier = join(SORTIE, `${fmt.nom}-${section}.png`);
      await capturer(fichier);
      console.log(fmt.nom, section, fichier, infos);
      manifeste.push({ format: fmt.nom, section, fichier, infos: JSON.parse(infos), base: BASE, le: new Date().toISOString() });
    }
  }
  writeFileSync(join(SORTIE, "manifeste.json"), JSON.stringify(manifeste, null, 2));
  console.log("captures terminées :", SORTIE);
} finally {
  try { ws && ws.close(); } catch (e) { /* rien */ }
  chrome.kill("SIGTERM");
}
