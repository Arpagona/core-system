// Cas dégradés réels de la salle technique B70 — vérifie que l'écran ne montre jamais de valeur inventée.
// Usage : BASE_ABSENTE=http://127.0.0.1:8746 BASE_SANS_VENTILO=http://127.0.0.1:8747 TOKEN=sandbox-token \
//         node tests/e2e/atelier_b70_cas.mjs <captures> <préfixe>
//   - carte absente (sysfs vide) : plaque « — °C · INDISPONIBLE », panneau qui explique, aucun chiffre ;
//   - capteur de ventilateur absent (sysfs sans fan1_input, /proc et moteur réels) : marque « vent. ? »,
//     rotation figée, voyant de calcul animé quand le calcul est actif.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const BASE_ABSENTE = (process.env.BASE_ABSENTE || "http://127.0.0.1:8746").replace(/\/$/, "");
const BASE_SANS_VENTILO = (process.env.BASE_SANS_VENTILO || "http://127.0.0.1:8747").replace(/\/$/, "");
const TOKEN = process.env.TOKEN || "";
const CAPTURES = process.argv[2] || ".";
const PREFIXE = process.argv[3] || "b70-cas";
const PORT_CDP = Number(process.env.CDP_PORT || 9396);

const controles = [];
function controle(nom, ok, detail) {
  controles.push({ nom, ok: !!ok, detail: detail === undefined ? "" : String(detail) });
  console.log((ok ? "  ok  " : " FAIL ") + nom + (detail !== undefined ? " — " + detail : ""));
}

const navigateur = await launch(PORT_CDP);
try {
  mkdirSync(CAPTURES, { recursive: true });

  // -- 1) carte absente ------------------------------------------------------------------------------
  const p = await newPage(navigateur.port, { width: 1440, height: 900 });
  await p.goto(BASE_ABSENTE + "/?t=" + TOKEN, 900);
  await p.goto(BASE_ABSENTE + "/atelier?monde=reel", 2800);
  const pret = await p.waitFor("!!(window.__atelier && window.__atelier.b70 && window.__atelier.b70().donnees)", 15000);
  controle("carte absente : l'annexe reste montée (pas de plantage)", pret === true);
  await sleep(900);
  const abs = await p.eval(`(()=>{const a=window.__atelier; const b=a.b70(); return {visible:b.visible, lecture:b.lecture, plaque:b.plaques, afficheur:b.afficheur, raison:(b.donnees||{}).raison, vent:b.ventilateur};})()`);
  controle("carte absente : annexe visible en mode réel", abs.visible === true);
  controle("carte absente : plaque « — °C · INDISPONIBLE »", abs.plaque.texte === "— °C · INDISPONIBLE", abs.plaque.texte);
  controle("carte absente : aucun chiffre de mesure sur la plaque", !/\d/.test(abs.plaque.texte), abs.plaque.texte);
  controle("carte absente : afficheur sans valeur inventée", abs.afficheur.l1 === "— °C" && /INDISPONIBLE/i.test(abs.afficheur.l2), `${abs.afficheur.l1} / ${abs.afficheur.l2}`);
  controle("carte absente : ventilateur inconnu, rotation nulle", abs.vent.rpm === null && abs.vent.etat === "inconnu" && (abs.vent.rotation === null || abs.vent.rotation === 0), JSON.stringify(abs.vent));
  controle("carte absente : raison explicite transmise par la sonde", /introuvable|1002|aucune carte/i.test(abs.raison || ""), abs.raison);
  await p.eval("window.__atelier.entrerB70()");
  await sleep(1200);
  const pan = await p.eval("document.querySelector('#p-corps').innerText");
  controle("carte absente : panneau explique l'indisponibilité", /INDISPONIBLE/i.test(pan) && /Sonde\s*:/i.test(pan) && /Aucune valeur/i.test(pan), pan.split("\n").slice(0, 4).join(" | "));
  controle("carte absente : aucun chiffre de température dans le panneau", !/\d+(\.\d+)?\s*°C/.test(pan), pan.slice(0, 120));
  await p.shot(join(CAPTURES, `${PREFIXE}-01-indisponible.png`));
  p.close();

  // -- 2) capteur de ventilateur absent --------------------------------------------------------------
  const q = await newPage(navigateur.port, { width: 1440, height: 900 });
  await q.goto(BASE_SANS_VENTILO + "/?t=" + TOKEN, 900);
  await q.goto(BASE_SANS_VENTILO + "/atelier?monde=reel", 2800);
  const pret2 = await q.waitFor("!!(window.__atelier && window.__atelier.b70 && window.__atelier.b70().donnees)", 15000);
  controle("ventilateur absent : premier relevé reçu", pret2 === true);
  await sleep(900);
  const sv = await q.eval("window.__atelier.b70()");
  controle("ventilateur absent : rpm null et état inconnu (jamais 0)", sv.donnees.ventilateur.rpm === null && sv.donnees.ventilateur.etat === "inconnu",
    JSON.stringify(sv.donnees.ventilateur));
  controle("ventilateur absent : marque « vent. ? » affichée", sv.ventilateur.marqueInconnu === true);
  controle("ventilateur absent : température et état toujours mesurés", /\d+\.\d °C/.test(sv.plaques.texte) && /(ACTIF|CHARGÉ|ARRÊTÉ|INCONNU)/.test(sv.plaques.texte), sv.plaques.texte);
  controle("ventilateur absent : avertissement explicite dans la source", (sv.donnees.avertissements || []).some(a => /ventilateur/i.test(a)),
    (sv.donnees.avertissements || []).join(" | ").slice(0, 160));
  const r1 = sv.ventilateur.rotation;
  await sleep(800);
  const sv2 = await q.eval("window.__atelier.b70()");
  controle("ventilateur absent : rotation figée", sv2.ventilateur.rotation === r1, `${r1} → ${sv2.ventilateur.rotation}`);
  // voyant de calcul : il pulse quand et seulement quand le calcul est actif (mesure réelle)
  const echant = [];
  for (let i = 0; i < 18; i++) {
    echant.push(await q.eval("(()=>{const b=window.__atelier.b70(); return {etat:b.lecture.etat, alpha:Number(b.voyant.alpha)};})()"));
    await sleep(160);
  }
  const actifs = echant.filter(e => e.etat === "actif");
  const repos = echant.filter(e => e.etat !== "actif");
  const trace = echant.map(e => e.etat[0] + ":" + e.alpha.toFixed(2)).join(" ");
  if (actifs.length >= 4) {
    controle("ventilateur absent + calcul actif : le voyant de calcul pulse", new Set(actifs.map(e => e.alpha.toFixed(2))).size >= 3, trace);
  } else {
    controle("ventilateur absent : pas de phase active assez longue pour mesurer la pulsation (non concluant)", true, trace);
  }
  if (repos.length) {
    controle("ventilateur absent + calcul au repos : voyant fixe (aucune fausse activité)", new Set(repos.map(e => e.alpha.toFixed(2))).size === 1 && repos[0].alpha === 1, trace);
  }
  await q.eval("window.__atelier.entrerB70()");
  await sleep(1200);
  const pan2 = await q.eval("document.querySelector('#p-corps').innerText");
  controle("ventilateur absent : le panneau dit que le capteur manque", /capteur fan absent/i.test(pan2), (pan2.match(/Ventilateur \(mesuré\)[^\n]*/) || [""])[0]);
  await q.shot(join(CAPTURES, `${PREFIXE}-02-sans-ventilateur.png`));
  q.close();

  const echecs = controles.filter(c => !c.ok);
  console.log(`\n${controles.length - echecs.length}/${controles.length} contrôles OK`);
  if (echecs.length) { console.log("ÉCHECS :"); echecs.forEach(e => console.log("  - " + e.nom + " — " + e.detail)); process.exitCode = 1; }
} catch (e) {
  console.error("ERREUR e2e cas B70 :", e && e.stack || e);
  process.exitCode = 1;
} finally {
  navigateur.close();
}
