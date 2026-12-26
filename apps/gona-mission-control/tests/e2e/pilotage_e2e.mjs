// Onglet Pilotage : rendu, case du jour qui écrit dans le fichier d'état, points, décoche, futur non cochable,
// desktop + mobile. Banc : serveur MC temporaire avec une COPIE de l'état (jamais le vrai fichier).
// Usage : STATE=<copie.json> TOKEN=<jeton> node pilotage_e2e.mjs <dossier captures> ; env GONA (défaut http://127.0.0.1:8799), VP=desktop|mobile
import { readFileSync } from "node:fs";
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8799", STATE = process.env.STATE, TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const disk = () => JSON.parse(readFileSync(STATE, "utf8"));
const b = await launch(9351);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet Pilotage visible", await p.eval(`!document.querySelector('.tab[data-view="pilotage"]').hidden`));
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pilotage"]').click()`);
  check(name + " : vue rendue", await p.waitFor(`document.querySelectorAll("#pilotage-root .cap-block").length >= 6`, 8000));
  const txt = await p.eval(`document.getElementById("pilotage-root").textContent`);
  for (const k of ["Amorçage", "Vision", "Objectifs par horizon", "Missions de la semaine", "Dernier bilan hebdo", "Échéances", "Opportunités", "Historique des points"])
    check(name + " : contient « " + k + " »", txt.includes(k));
  if (disk().revue_quotidienne?.derniere) {   // revue quotidienne : bloc, cartes d'axes, liens https, pas de débordement horizontal
    check(name + " : bloc « Revue du jour »", txt.includes("Revue du jour") && await p.eval(`document.querySelectorAll("#cap-revue .cap-axe").length >= 1`));
    check(name + " : liens d'actualité https", await p.eval(`[...document.querySelectorAll("#cap-revue a")].every(a => a.href.startsWith("https://"))`));
    check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  }
  const n0 = await p.eval(`document.querySelectorAll("#pilotage-aujourdhui input[type=checkbox]").length`);
  check(name + " : 3 cases du jour au plus", n0 >= 1 && n0 <= 3, String(n0));
  await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.mobile ? 5200 : 3300, deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile });
  await sleep(400);
  await p.shot(`${OUT}/${name}-pilotage-1-avant.png`);
  const avant = disk().historique.length;
  await p.eval(`document.querySelector("#pilotage-aujourdhui input[type=checkbox]").click()`);
  check(name + " : coche → +10 pts affichés", await p.waitFor(`/10 points/.test(document.getElementById("pilotage-root").textContent)`, 6000));
  const d1 = disk();
  check(name + " : la coche est écrite dans le fichier", d1.historique.length === avant + 1 && d1.historique.at(-1).points === 10 && d1.actions.some(a => a.fait));
  check(name + " : points à la clé affichés", txt.includes("+10 pts à la clé"));
  check(name + " : message de confirmation", await p.eval(`/\\+10 pts/.test(document.getElementById("pilotage-root").textContent)`));
  await p.shot(`${OUT}/${name}-pilotage-2-apres-coche.png`);
  await p.eval(`document.querySelector("#pilotage-aujourdhui input[type=checkbox]").click()`);
  check(name + " : décoche → 0 pt", await p.waitFor(`/(^|[^0-9])0 points/.test(document.getElementById("pilotage-root").textContent)`, 6000));
  check(name + " : total fichier = 0", disk().historique.reduce((s, h) => s + h.points, 0) === 0);
  const fut = await p.eval(`fetch("/api/pilotage/cocher",{method:"POST",headers:HEADERS,body:JSON.stringify({id:"a-1207-1",fait:true})}).then(r=>r.status)`);
  check(name + " : le futur ne se coche pas (409)", fut === 409);
  const errs = p.consoleErrors();
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
