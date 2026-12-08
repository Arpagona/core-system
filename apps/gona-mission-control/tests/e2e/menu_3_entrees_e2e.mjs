// Menu à 3 entrées (08/12/2026) : Conversation, À toi, Compta en premier plan ; Kanban, Tâches, Comptes rendus (Atelier) puis
// Stratégie, Relances, Mémoire, Paramètres (Plus) en second plan, à 1 clic ; badges conservés ; Décisions fusionné dans « À toi ».
// Usage : TOKEN=<jeton> node menu_3_entrees_e2e.mjs <dossier captures> ; env GONA (défaut http://127.0.0.1:8751), VP=desktop|mobile,
//   CDP_INSECURE=1, ACTIONS=1 : joue « Vu » sur une question (banc isolé SEULEMENT : GONA_LOOP_DIR/GONA_PROPOSITIONS_DIR jetables).
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8751", TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true } };
const vp = VPS[name];
const b = await launch(Number(process.env.CDP_PORT || 9364));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  await sleep(800);
  const ouvrirMenu = async () => { if (vp.mobile) { await p.eval(`document.body.classList.contains("nav-open") || document.getElementById("nav-toggle").click()`); await sleep(150); } };
  const visibles = (sel) => `[...document.querySelectorAll('${sel}')].filter(t => !t.hidden).map(t => t.textContent.replace(/\\d+$/, "").trim())`;
  await ouvrirMenu();
  const main = await p.eval(visibles(".rail .tab.tab-main"));
  check(name + " : premier plan = Conversation, À toi, Compta", JSON.stringify(main) === JSON.stringify(["Conversation", "À toi", "Compta"]), main.join("|"));
  const sec = await p.eval(visibles(".rail .tab.tab-sec"));
  for (const t of ["Kanban", "Tâches", "Comptes rendus", "Stratégie", "Relances", "Paramètres"]) check(name + " : « " + t + " » en second plan", sec.includes(t));
  check(name + " : second plan plus discret que le premier plan (taille de texte)", await p.eval(`(() => { const f = (s) => parseFloat(getComputedStyle(document.querySelector(s)).fontSize); return f(".rail .tab-sec") < f(".rail .tab-main"); })()`));
  check(name + " : plus d'onglet ni de vue Décisions", await p.eval(`!document.querySelector('.tab[data-view="drafts"]') && !document.getElementById("view-drafts") && !/Décisions/.test(document.getElementById("nav").textContent)`));
  check(name + " : onglet caché Engagements intact", await p.eval(`!!document.querySelector('.tab[data-view="engagements"]') && document.querySelector('.tab[data-view="engagements"]').hidden && !!document.getElementById("view-engagements")`));
  // 1 clic depuis le menu (mobile : menu déjà ouvert) vers chaque entrée de second plan
  for (const [v, titre] of [["kanban", "Kanban"], ["tasks", "Tâches"], ["reports", "Comptes rendus"], ["pilotage", "Stratégie"], ["relances", "Relances"], ["settings", "Paramètres"], ["pdca", "À toi"], ["compta", "Compta"], ["chat", "Conversation"]]) {
    await ouvrirMenu();
    await p.eval(`document.querySelector('.rail .tab[data-view="${v}"]').click()`);
    await sleep(250);
    const ok = await p.eval(`(() => { const vues = [...document.querySelectorAll(".workspace > section")].filter(s => getComputedStyle(s).display !== "none").map(s => s.id); return JSON.stringify(vues) === JSON.stringify(["view-${v}"]) && document.querySelector('.rail .tab[data-view="${v}"]').getAttribute("aria-current") === "page"; })()`);
    check(name + " : 1 clic → « " + titre + " »", ok);
  }
  // Badges : leur total remonte sur « ☰ Menu » (menu replié) ; chacun reste sur son entrée
  await p.eval(`(() => { const set = (id, n) => { const e = document.getElementById(id); e.textContent = String(n); e.hidden = false; }; set("reports-badge", 3); set("relances-badge", 2); })()`);
  await sleep(250);
  check(name + " : badges sur leurs entrées (Comptes rendus 3, Relances 2)", await p.eval(`document.querySelector('.tab[data-view="reports"] .badge').textContent === "3" && document.querySelector('.tab[data-view="relances"] .badge').textContent === "2"`));
  check(name + " : total (5) remonté sur « Menu »" + (vp.mobile ? "" : " (masqué au bureau : le rail est visible)"), await p.eval(`(() => { const n = document.getElementById("nav-badge"); return n.textContent === "5" && (${vp.mobile ? "true" : "false"} ? getComputedStyle(n).display !== "none" : getComputedStyle(n).display === "none"); })()`));
  await p.eval(`(() => { for (const id of ["reports-badge", "relances-badge"]) { const e = document.getElementById(id); e.hidden = true; e.textContent = ""; } })()`);
  await sleep(250);
  check(name + " : badge « Menu » s'efface avec les badges", await p.eval(`document.getElementById("nav-badge").hidden`));
  // retour sur « À toi » : questions GONA = mêmes actions
  await p.eval(`document.getElementById("nav-toggle") && document.body.classList.contains("nav-open") || (document.getElementById("nav-toggle") && getComputedStyle(document.getElementById("nav-toggle")).display !== "none" && document.getElementById("nav-toggle").click())`);
  await p.eval(`document.querySelector('.rail .tab[data-view="pdca"]').click()`);
  check(name + " : « À toi » rendu", await p.waitFor(`!!document.querySelector("#atoi-decider")`, 8000));
  await sleep(500);
  const nq = (JSON.parse(await p.eval(`fetch("/api/decisions").then(r => r.text())`)).text.match(/^\d+\. /gm) || []).length;
  check(name + " : " + nq + " question(s) ask.py dans « À décider »", await p.eval(`document.querySelectorAll("#atoi-decider .atoi-question").length === ${nq}`));
  await p.shot(`${OUT}/${name}-menu-a-toi.png`);
  if (vp.mobile) { await p.eval(`document.getElementById("nav-toggle").click()`); await sleep(300); await p.shot(`${OUT}/${name}-menu-ouvert.png`); await p.eval(`document.getElementById("nav-toggle").click()`); }
  if (nq && process.env.ACTIONS) {
    // « Voir tout » déplie ; « Vu » (avec confirmation) enregistre la décision, la ligne disparaît ; rien n'est envoyé
    const avant = await p.eval(`document.querySelectorAll("#atoi-decider .atoi-liste > li").length`);
    const vt = await p.eval(`!!document.querySelector("#atoi-decider .atoi-voirtout")`);
    if (vt) { await p.eval(`document.querySelector("#atoi-decider .atoi-voirtout").click()`); await sleep(300); }
    check(name + " : « Voir tout » montre toutes les lignes", await p.eval(`[...document.querySelectorAll("#atoi-decider .atoi-liste > li")].every(x => !x.hidden)`));
    await p.shot(`${OUT}/${name}-a-decider-tout.png`);
    await p.eval(`window.confirm = () => true; document.querySelector('#atoi-decider .atoi-question button[data-action="seen"]').click()`);
    check(name + " : « Vu » enregistré, la question quitte « À décider »", await p.waitFor(`document.querySelectorAll("#atoi-decider .atoi-question").length === ${nq - 1}`, 8000));
    const apres = JSON.parse(await p.eval(`fetch("/api/decisions").then(r => r.text())`)).text.match(/^\d+\. /gm) || [];
    check(name + " : ask.py confirme (" + apres.length + " question(s) ouverte(s))", apres.length === nq - 1);
  }
  check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  const errs = p.consoleErrors().filter((e) => !/Requête invalide/.test(e));
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
