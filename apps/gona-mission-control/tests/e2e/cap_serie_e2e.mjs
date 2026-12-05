// Cap : bandeau du jour (missions, niveau, série, progression par projet) et récompense sobre, desktop + mobile + Fold ouvert.
// Banc : serveur MC temporaire (sandbox.py) avec une COPIE de l'état Pilotage (6 jours de série déjà faits, case du jour décochée)
// et une COPIE du fichier PDCA. Jamais les vrais fichiers.
// Usage : STATE=<copie.json> TOKEN=<jeton> node cap_serie_e2e.mjs <dossier captures> ; env GONA (défaut http://127.0.0.1:8798), VP=desktop|mobile|fold
import { readFileSync } from "node:fs";
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8798", STATE = process.env.STATE, TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true }, fold: { width: 841, height: 700, mobile: true } };
const vp = VPS[name];
const disk = () => JSON.parse(readFileSync(STATE, "utf8"));
const b = await launch(Number(process.env.CDP_PORT || 9352));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pilotage"]').click()`);
  check(name + " : bandeau rendu", await p.waitFor(`!!document.querySelector("#cap-bandeau .cap-serie")`, 8000));
  const api = JSON.parse(await p.eval(`fetch("/api/pilotage").then(r => r.text())`));
  check(name + " : API : série 6 jours (avant la coche du jour)", api.calcul.serie.jours === 6 && api.calcul.serie.aujourdhui_fait === false, JSON.stringify(api.calcul.serie));
  check(name + " : API : progression par projet (≥ 3 projets)", Array.isArray(api.calcul.projets) && api.calcul.projets.length >= 3, String((api.calcul.projets || []).length));
  const txt = await p.eval(`document.getElementById("cap-bandeau").textContent`);
  check(name + " : « Série : 6 jours » affichée", txt.includes("Série : 6 jours"));
  check(name + " : texte neutre, jamais d'échec ni de pénalité", !/perdu|échec|dommage|raté/i.test(txt.replace(/Échec : la case/g, "")));
  check(name + " : missions du jour en premier dans le bandeau", await p.eval(`document.getElementById("cap-bandeau").firstElementChild.id === "pilotage-aujourdhui"`));
  check(name + " : niveau + barre XP « /… XP »", /\d+\/\d+ XP/.test(txt));
  const nProj = await p.eval(`document.querySelectorAll("#cap-projets .cap-projet").length`);
  check(name + " : une ligne par projet avec barre de progression", nProj === api.calcul.projets.length && await p.eval(`[...document.querySelectorAll("#cap-projets .cap-projet")].every(r => r.querySelector('[role=progressbar]') && /\\d+\\/\\d+/.test(r.textContent))`), String(nProj));
  check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`), await p.eval(`document.documentElement.scrollWidth + "/" + window.innerWidth`));
  check(name + " : pas de son (aucun audio dans la page)", await p.eval(`document.querySelectorAll("audio").length === 0`));
  await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.mobile ? 3200 : 1500, deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile });
  await sleep(400);
  await p.shot(`${OUT}/${name}-cap-1-avant.png`);
  // Coche du jour → 7e jour de série → récompense (confettis ≤ 1,5 s)
  await p.eval(`document.querySelector("#pilotage-aujourdhui input[type=checkbox]:not(:checked):not(:disabled)").click()`);
  check(name + " : confettis affichés au 7e jour", await p.waitFor(`!!document.querySelector(".cap-confetti")`, 4000));
  await p.shot(`${OUT}/${name}-cap-2-confettis.png`);
  check(name + " : message « 7 jours de suite »", await p.waitFor(`/7 jours de suite/.test(document.getElementById("pilotage-root").textContent)`, 4000));
  check(name + " : série = 7 jours à l'écran", await p.waitFor(`/Série : 7 jours/.test(document.getElementById("cap-bandeau").textContent)`, 4000));
  check(name + " : confettis retirés après 1,7 s", await p.waitFor(`!document.querySelector(".cap-confetti")`, 3000));
  const d = disk();
  check(name + " : la coche est écrite dans le fichier", d.actions.some(a => a.id === "a-1205-1" && a.fait));
  // Décocher : série redescend, aucun confetti
  await p.eval(`document.querySelector("#pilotage-aujourdhui input[type=checkbox]:checked").click()`);
  check(name + " : décoche → série à 6, pas de confettis", await p.waitFor(`/Série : 6 jours/.test(document.getElementById("cap-bandeau").textContent) && !document.querySelector(".cap-confetti")`, 4000));
  // Désactiver l'animation : recoche sans confettis
  await p.eval(`document.getElementById("cap-confetti").click()`);
  await p.eval(`document.querySelector("#pilotage-aujourdhui input[type=checkbox]:not(:checked):not(:disabled)").click()`);
  await p.waitFor(`/Série : 7 jours/.test(document.getElementById("cap-bandeau").textContent)`, 4000);
  await sleep(300);
  check(name + " : animation désactivée = aucun confetti", await p.eval(`!document.querySelector(".cap-confetti") && localStorage.getItem("cap.confetti") === "off"`));
  await p.shot(`${OUT}/${name}-cap-3-apres.png`);
  const errs = p.consoleErrors();
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
