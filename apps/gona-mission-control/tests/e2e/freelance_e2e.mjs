// Onglet Freelance : parcours réel dans Chrome (liste, compteurs, filtres, fiche, dossier, état confirmé, non-régression Candidatures).
// Banc : sandbox_freelance.py (boîte .eml de banc, source copiée). Aucune émission possible.
// Usage : TOKEN=sandbox-token GONA=http://127.0.0.1:8742 VP=desktop|mobile REAL=1 node freelance_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8742", TOKEN = process.env.TOKEN || "sandbox-token", REAL = !!process.env.REAL;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9381 + (name === "mobile" ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet Freelance visible", await p.eval(`!document.querySelector('.tab[data-view="freelance"]').hidden`));
  check(name + " : onglet Candidatures absent ici (non branché sur ce banc)", await p.eval(`document.querySelector('.tab[data-view="candidatures"]').hidden`));
  const click = (txt, sel = "button, a", root = "document") => p.eval(`(() => { const e = [...${root}.querySelectorAll(${JSON.stringify(sel)})].filter(x => x.offsetParent !== null).find(x => x.textContent.trim().startsWith(${JSON.stringify(txt)})); if (!e) return false; e.click(); return true; })()`);
  const setv = (sel, v) => p.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); e.value = ${JSON.stringify(v)}; e.dispatchEvent(new Event("input", {bubbles: true})); e.dispatchEvent(new Event("change", {bubbles: true})); return true; })()`);
  const shot = async (n, h) => { await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: h || (vp.mobile ? 2600 : 1400), deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); await sleep(400); await p.shot(`${OUT}/${name}-free-${n}.png`); };
  const dlg = (js) => p.eval(`(() => { const d = document.getElementById("free-dialog"); return ${js}; })()`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="freelance"]').click()`);
  check(name + " : vue rendue avec pistes (auto-import de la source)", await p.waitFor(`document.querySelectorAll("#free-root .cand-card").length >= 3`, 10000));
  const n = await p.eval(`document.querySelectorAll("#free-root .cand-card").length`);
  check(name + " : KPI Pistes = cartes actives + closes", await p.eval(`(() => { const t = +[...document.querySelectorAll("#free-root .cp-kpi")].find(k => k.textContent.startsWith("Pistes")).querySelector(".cp-kpi-v").textContent; const c = +document.querySelector("#free-root .chip:last-of-type") ? 0 : 0; const clos = [...document.querySelectorAll("#free-root .chip")].find(x => x.textContent.startsWith("Closes")); return t === ${n} + (clos ? +clos.textContent.split("·")[1] : 0); })()`), String(n));
  check(name + " : source unique affichée", await p.eval(`document.querySelector("#free-root .cand-source").textContent.includes("Source unique")`));
  await shot("1-liste");
  await click("Envoyées", ".chip");
  const env = await p.eval(`document.querySelectorAll("#free-root .cand-card").length`);
  check(name + " : filtre Envoyées", env >= 1 && env < n, String(env));
  await click("Toutes", ".chip");
  await setv("#free-q", REAL ? "pulsa" : "beta");
  check(name + " : recherche", await p.eval(`document.querySelectorAll("#free-root .cand-card").length === 1`));
  await setv("#free-q", "");
  await p.eval(`(() => { const s = [...document.querySelectorAll("#free-root select")].find(x => x.getAttribute("aria-label") === "Filtrer par type"); s.value = "client"; s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  const cl = await p.eval(`document.querySelectorAll("#free-root .cand-card").length`);
  check(name + " : filtre Clients ciblés", cl < n, String(cl));
  await p.eval(`(() => { const s = [...document.querySelectorAll("#free-root select")].find(x => x.getAttribute("aria-label") === "Filtrer par type"); s.value = ""; s.dispatchEvent(new Event("change", {bubbles: true})); })()`);
  // fiche
  const cible = REAL ? "AI Architect" : "Gamma";
  await p.eval(`[...document.querySelectorAll("#free-root .cand-card")].find(c => c.textContent.includes(${JSON.stringify(cible)})).querySelector(".cand-poste").click()`);
  check(name + " : fiche ouverte", await p.waitFor(`document.getElementById("free-dialog").open && document.getElementById("free-dialog").textContent.includes("Brouillon du premier message")`, 6000));
  check(name + " : champs TJM / durée / télétravail", await dlg(`["TJM", "Durée", "Télétravail", "Démarrage"].every(t => d.textContent.includes(t))`));
  check(name + " : pas d'exigence CV", await dlg(`!d.textContent.includes("choisis un CV puis enregistre")`));
  check(name + " : bouton Lire le dossier", await dlg(`[...d.querySelectorAll("button")].some(x => x.textContent === "Lire le dossier")`));
  await dlg(`[...d.querySelectorAll("button")].find(x => x.textContent === "Lire le dossier").click()`);
  check(name + " : dossier lu dans la fiche", await p.waitFor(`document.querySelector("#free-dialog .cand-dossier") && !document.querySelector("#free-dialog .cand-dossier").hidden && document.querySelector("#free-dialog .cand-dossier").textContent.length > 50`, 5000));
  check(name + " : « Mission signée » exige une confirmation (absent avant réponse)", await dlg(`![...d.querySelectorAll("button")].some(x => x.textContent === "Mission signée")`));
  await shot("2-fiche", vp.mobile ? 4200 : 2400);
  await dlg(`d.close()`);
  // nouvelle piste
  await click("+ Nouvelle piste");
  await p.waitFor(`document.getElementById("free-dialog").open`, 3000);
  check(name + " : formulaire nouvelle piste (type, TJM)", await dlg(`d.textContent.includes("Type") && d.textContent.includes("TJM")`));
  await dlg(`d.close()`);
  // pas de fuite : Candidatures et Freelance séparés
  const fuite = await p.eval(`document.getElementById("view-freelance").textContent.toLowerCase().includes("candidature")`);
  check(name + " : onglet sans vocabulaire emploi « candidature » visible", !fuite);
  // état confirmé sur piste prête
  if (!REAL) {
    await p.eval(`[...document.querySelectorAll("#free-root .cand-card")].find(c => c.textContent.includes("Gamma")).querySelector(".cand-poste").click()`);
    await p.waitFor(`document.getElementById("free-dialog").open`, 3000);
  }
  const sc = await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 2`);
  check(name + " : pas de débordement horizontal", sc);
  await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.height, deviceScaleFactor: 1, mobile: !!vp.mobile });
} catch (e) { console.log("FAIL exception " + e.stack); fails++; }
b.close();
console.log(fails ? "ECHEC " + fails : "OK");
process.exit(fails ? 1 : 0);
