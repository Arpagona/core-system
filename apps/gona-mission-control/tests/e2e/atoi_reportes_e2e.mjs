// Banc « À toi — reports datés » (01/01/2027, carte t_9fbfee51) : navigateur réel (CDP), bureau 1440×900 et mobile 390×844.
// Vérifie : une question reportée sort de la liste, des compteurs et de la pastille ; deux reports dans le même lot ;
// cas mixte (questions restantes visibles) ; rechargement bureau et mobile ; ancien report local (localStorage)
// transmis au serveur sans être modifié ; réapparition à l'échéance dans un onglet resté ouvert, sans rechargement.
// Horloge de page contrôlée (fausse Date) ; données synthétiques (banc atoi_reportes_banc.py).
// Usage : node atoi_reportes_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";

const BASE = process.env.GONA || "http://127.0.0.1:8851";
const QCM = process.env.BANC_QCM;
const OUT = process.argv[2] || ".";
const SET = "veille-2027-01-01";
const IDS = ["a-fluid", "b-lbke", "c-autre", "d-plus"];
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const dayISO = (off = 0) => { const d = new Date(); d.setDate(d.getDate() + off); return d.toLocaleDateString("sv-SE"); };
const epochLocal = (iso, hms) => new Date(iso + "T" + hms).getTime();

// Fausse horloge de page : Date.now() et new Date() suivent un décalage réglable (pour le passage de minuit).
const HORLOGE = `(() => {
  const R = Date; window.__horloge = {base: R.now(), t0: R.now()};
  const now = () => window.__horloge.base + (R.now() - window.__horloge.t0);
  class D extends R { constructor(...a) { if (a.length === 0) super(now()); else super(...a); } static now() { return now(); } }
  window.Date = D;
  window.__reglerHorloge = t => { window.__horloge.base = t; window.__horloge.t0 = R.now(); };
})()`;

const rep = () => { try { return JSON.parse(readFileSync(join(QCM, "reports.json"), "utf8")); } catch { return {}; } };
const setRep = o => writeFileSync(join(QCM, "reports.json"), JSON.stringify(o));
const badge = p => p.eval(`(()=>{const b=document.getElementById("atoi-badge");return b&&!b.hidden?b.textContent:""})()`);
const navBadge = p => p.eval(`(()=>{const b=document.getElementById("nav-badge");return b&&!b.hidden?b.textContent:""})()`);
const cards = p => p.eval(`[...document.querySelectorAll('#atoi-qcm article')].map(a=>a.dataset.item)`);
const waitBadge = (p, v, ms = 12000) => p.waitFor(`(()=>{const b=document.getElementById("atoi-badge");return b&&!b.hidden&&b.textContent===${JSON.stringify(v)}})()`, ms);
const qcmIds = p => p.eval(`fetch('/api/qcm').then(r=>r.json()).then(j=>j.items.map(i=>i.id))`);
const notifPdca = p => p.eval(`fetch('/api/notifs').then(r=>r.json()).then(j=>((j.rub&&j.rub.pdca&&j.rub.pdca.action)||0))`);

async function ouvrirAToi(p) {
  await p.eval(`document.querySelector('#nav .tab[data-view="pdca"]').click()`);
  return p.waitFor(`document.getElementById('view-pdca') && !document.getElementById('view-pdca').hidden`, 6000);
}
async function recharger(p) {
  await p.cmd("Page.reload", { ignoreCache: true });
  await sleep(900);
  const ok = await p.waitFor(`!document.getElementById("app-view").hidden`, 12000);
  await ouvrirAToi(p);
  return ok;
}
async function reporter(p, item, date) {
  const n0 = await p.eval(`document.querySelectorAll('#atoi-qcm article').length`);
  const ouvert = await p.eval(`(()=>{const a=[...document.querySelectorAll('#atoi-qcm article')].find(x=>x.dataset.item===${JSON.stringify(item)});if(!a)return false;a.querySelector('.at-foot button').click();return true;})()`);
  if (!ouvert) return false;
  await sleep(120);
  await p.eval(`(()=>{const a=[...document.querySelectorAll('#atoi-qcm article')].find(x=>x.dataset.item===${JSON.stringify(item)});const i=a.querySelector('.at-picker input[type=date]');i.value=${JSON.stringify(date)};i.dispatchEvent(new Event('input',{bubbles:true}));a.querySelector('.at-picker button').click();})()`);
  return p.waitFor(`document.querySelectorAll('#atoi-qcm article').length===${n0 - 1}`, 6000);
}

const bD = await launch(9381), bM = await launch(9382);
let d, m;
try {
  const TOM = dayISO(1), TODAY = dayISO(0);

  // ---------- Bureau ----------
  d = await newPage(bD.port, { width: 1440, height: 900 });
  await d.cmd("Page.addScriptToEvaluateOnNewDocument", { source: HORLOGE });
  await d.goto(BASE + "/?t=sandbox-token", 2500);
  check("bureau : application chargée", await d.waitFor(`!document.getElementById("app-view").hidden`, 10000));
  check("bureau : pastille À toi = 4 au départ", await waitBadge(d, "4", 15000));
  check("bureau : onglet À toi ouvert", await ouvrirAToi(d));
  check("bureau : 4 questions visibles", await d.waitFor(`document.querySelectorAll('#atoi-qcm article').length===4`, 10000));
  check("bureau : aucun bouton ni libellé « Reportées »", await d.eval(`!/Reportées/.test(document.getElementById('pdca-root').innerText)`));

  // Report A (1re question) → 3 restantes
  check("bureau : report de A accepté", await reporter(d, IDS[0], TOM));
  check("bureau : après report de A, 3 questions visibles", await d.waitFor(`document.querySelectorAll('#atoi-qcm article').length===3`, 8000), JSON.stringify(await cards(d)));
  check("bureau : pastille = 3", await waitBadge(d, "3", 6000), "pastille=" + await badge(d));
  check("bureau : API /api/qcm = 3 questions", (await qcmIds(d)).length === 3);
  check("bureau : report A daté au " + TOM + " dans reports.json", rep()[SET + "/" + IDS[0]] === TOM, JSON.stringify(rep()));
  check("bureau : aucune clé de report écrite dans localStorage", await d.eval(`Object.keys(localStorage).filter(k=>k.startsWith('atoi.')&&k!=='atoi.classic').length===0`));

  // Report B → 2 restantes (cas mixte)
  check("bureau : report de B accepté", await reporter(d, IDS[1], TOM));
  check("bureau : cas mixte, 2 questions visibles", await d.waitFor(`JSON.stringify([...document.querySelectorAll('#atoi-qcm article')].map(a=>a.dataset.item))===JSON.stringify(['c-autre','d-plus'])`, 8000), JSON.stringify(await cards(d)));
  check("bureau : pastille = 2", await waitBadge(d, "2", 6000), "pastille=" + await badge(d));
  check("bureau : API /api/notifs pdca = 2", (await notifPdca(d)) === 2);

  // Rechargement bureau : les reports tiennent côté serveur
  check("bureau rechargé : application chargée", await recharger(d));
  check("bureau rechargé : pastille = 2", await waitBadge(d, "2", 12000));
  check("bureau rechargé : 2 questions visibles (C, D)", await d.waitFor(`JSON.stringify([...document.querySelectorAll('#atoi-qcm article')].map(a=>a.dataset.item))===JSON.stringify(['c-autre','d-plus'])`, 10000), JSON.stringify(await cards(d)));

  // Ancien report local (comme sur le téléphone de Thibaud) : clé localStorage lue, transmise, jamais modifiée
  await d.eval(`localStorage.setItem('atoi.${SET}/d-plus', ${JSON.stringify(TOM)})`);
  check("bureau : ancien report local posé pour D", await d.eval(`localStorage.getItem('atoi.${SET}/d-plus')===${JSON.stringify(TOM)}`));
  check("bureau (legacy) rechargé", await recharger(d));
  check("bureau legacy : pastille = 1", await waitBadge(d, "1", 12000), "pastille=" + await badge(d));
  check("bureau legacy : 1 seule question visible (C)", await d.waitFor(`JSON.stringify([...document.querySelectorAll('#atoi-qcm article')].map(a=>a.dataset.item))===JSON.stringify(['c-autre'])`, 10000), JSON.stringify(await cards(d)));
  check("bureau legacy : report D créé côté serveur", rep()[SET + "/" + IDS[3]] === TOM, JSON.stringify(rep()));
  check("bureau legacy : clé locale de D intacte", await d.eval(`localStorage.getItem('atoi.${SET}/d-plus')===${JSON.stringify(TOM)}`));
  check("bureau legacy : API /api/notifs pdca = 1", (await notifPdca(d)) === 1);

  // Échéance : le serveur considère les reports dus (date du jour) ; l'onglet ouvert passe minuit sans rechargement
  const dus = {}; for (const i of [IDS[0], IDS[1], IDS[3]]) dus[SET + "/" + i] = TODAY;
  setRep(dus);
  await d.eval(`window.__pageMarque='ouvert-bureau'`);
  await d.eval(`window.__reglerHorloge(${epochLocal(TODAY, "23:59:57")}); PdcaUI._planifierJour(); true`);
  check("bureau échéance : 4 questions reviennent sans rechargement", await d.waitFor(`document.querySelectorAll('#atoi-qcm article').length===4`, 15000), JSON.stringify(await cards(d)));
  check("bureau échéance : la page n'a pas été rechargée", (await d.eval(`window.__pageMarque`)) === "ouvert-bureau");
  check("bureau échéance : pastille = 4", await waitBadge(d, "4", 32000), "pastille=" + await badge(d));
  await d.shot(join(OUT, "atoi-reportes-bureau.png"));
  check("bureau : aucune erreur console", JSON.stringify(d.consoleErrors()) === "[]", JSON.stringify(d.consoleErrors()));

  // ---------- Mobile ----------
  setRep({});   // banc remis à zéro des reports pour le scénario mobile (4 questions à nouveau visibles)
  m = await newPage(bM.port, { width: 390, height: 844, mobile: true });
  await m.cmd("Page.addScriptToEvaluateOnNewDocument", { source: HORLOGE });
  await m.goto(BASE + "/?t=sandbox-token", 2500);
  check("mobile : application chargée", await m.waitFor(`!document.getElementById("app-view").hidden`, 10000));
  check("mobile : pastille menu = 4", await m.waitFor(`(()=>{const b=document.getElementById("nav-badge");return b&&!b.hidden&&b.textContent==="4"})()`, 15000), "menu=" + await navBadge(m));
  check("mobile : onglet À toi ouvert", await ouvrirAToi(m));
  check("mobile : 4 questions visibles", await m.waitFor(`document.querySelectorAll('#atoi-qcm article').length===4`, 10000));

  for (const id of IDS) check("mobile : report de " + id, await reporter(m, id, TOM));
  check("mobile : liste vide après les 4 reports", await m.waitFor(`document.querySelectorAll('#atoi-qcm article').length===0`, 10000), JSON.stringify(await cards(m)));
  check("mobile : message « Aucune réponse en attente. »", await m.eval(`document.getElementById('atoi-qcm').innerText.includes('Aucune réponse en attente')`));
  check("mobile : pastille À toi masquée à zéro", await m.waitFor(`(()=>{const b=document.getElementById("atoi-badge");return !b || b.hidden || b.textContent===""})()`, 8000), "pastille=" + await badge(m));
  check("mobile : pastille du menu masquée à zéro", await m.waitFor(`(()=>{const b=document.getElementById("nav-badge");return !b || b.hidden || b.textContent===""})()`, 8000), "menu=" + await navBadge(m));
  check("mobile : API /api/notifs pdca = 0", (await notifPdca(m)) === 0, "pdca=" + await notifPdca(m));
  check("mobile : les 4 reports sont dans reports.json", IDS.every(i => rep()[SET + "/" + i] === TOM), JSON.stringify(rep()));

  check("mobile rechargé : application chargée", await recharger(m));
  check("mobile rechargé : toujours 0 question et pastille masquée", await m.waitFor(`document.querySelectorAll('#atoi-qcm article').length===0 && (()=>{const b=document.getElementById("atoi-badge");return !b||b.hidden||b.textContent===""})()`, 12000), "pastille=" + await badge(m));

  // Échéance mobile : les 4 reports arrivent à date, l'onglet ouvert passe minuit sans rechargement
  setRep(Object.fromEntries(IDS.map(i => [SET + "/" + i, TODAY])));
  await m.eval(`window.__pageMarque='ouvert-mobile'`);
  await m.eval(`window.__reglerHorloge(${epochLocal(TODAY, "23:59:57")}); PdcaUI._planifierJour(); true`);
  check("mobile échéance : les 4 questions reviennent sans rechargement", await m.waitFor(`document.querySelectorAll('#atoi-qcm article').length===4`, 15000), JSON.stringify(await cards(m)));
  check("mobile échéance : la page n'a pas été rechargée", (await m.eval(`window.__pageMarque`)) === "ouvert-mobile");
  check("mobile échéance : pastille À toi = 4", await waitBadge(m, "4", 32000), "pastille=" + await badge(m));
  check("mobile échéance : pastille menu = 4", await m.waitFor(`(()=>{const b=document.getElementById("nav-badge");return b&&!b.hidden&&b.textContent==="4"})()`, 8000), "menu=" + await navBadge(m));
  await m.shot(join(OUT, "atoi-reportes-mobile.png"));
  check("mobile : aucune erreur console", JSON.stringify(m.consoleErrors()) === "[]", JSON.stringify(m.consoleErrors()));
} catch (e) {
  check("exécution sans exception", false, String(e && e.stack || e));
} finally {
  try { d && d.close(); } catch {}
  try { m && m.close(); } catch {}
  bD.close(); bM.close();
}
console.log(fails ? "ÉCHEC " + fails + " vérification(s)" : "PASS reports datés (bureau + mobile)");
process.exit(fails ? 1 : 0);
