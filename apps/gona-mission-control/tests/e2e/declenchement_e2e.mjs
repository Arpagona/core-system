// Déclenchement « À toi » : chaque validation démarre sa tâche, une seule fois. Banc isolé (QCM jetable, cartes SIMULÉES : aucun Kanban, aucun effet externe).
// Usage : QCMDIR=<dossier qcm jetable> TOKEN=<jeton> GONA=http://127.0.0.1:8760 VP=desktop|mobile node declenchement_e2e.mjs <captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { readFileSync, existsSync, appendFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8760", TOKEN = process.env.TOKEN, QCMDIR = process.env.QCMDIR;
const name = process.env.VP || "desktop";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true } };
const b = await launch(Number(process.env.CDP_PORT || 9371));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const DECL = QCMDIR + "/../declenchements";
const cartes = () => existsSync(DECL + "/cartes-factices.jsonl") ? readFileSync(DECL + "/cartes-factices.jsonl", "utf8").split("\n").filter(Boolean).map(JSON.parse) : [];
const creees = () => cartes().filter((c) => c.corps);
try {
  const p = await newPage(b.port, VPS[name]);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  if (VPS[name].mobile) await p.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check(name + " : bloc « À compléter » rendu", await p.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000));
  const post = (path, body, headers = {}) => p.eval(`fetch(${JSON.stringify(path)}, {method:"POST", headers:Object.assign({}, HEADERS, ${JSON.stringify(headers)}), body: JSON.stringify(${JSON.stringify(body)})}).then(async r => JSON.stringify({s:r.status, b: await r.json().catch(()=>({}))}))`).then(JSON.parse);
  const snap = async () => JSON.parse(await p.eval(`fetch("/api/qcm").then(r => r.text())`));
  const clic = async (item, choix) => { await p.eval(`window.__q = ${JSON.stringify(item)}`); };

  // 1. oui par clic réel sur la question affichée
  const q1 = await p.eval(`document.querySelector("#atoi-qcm .atoi-qtexte").textContent`);
  check(name + " : première question = « oui » lance", /Lancer/.test(q1), q1);
  await p.eval(`document.querySelector('#atoi-qcm .atoi-choix[data-choice="oui"]').click()`);
  check(name + " : après le clic, une tâche est lancée et visible (▶ Lancé)", await p.waitFor(`!!document.querySelector("#atoi-qcm .atoi-lance[data-etat=lance]")`, 8000));
  check(name + " : exactement 1 carte créée", creees().length === 1, creees().length + "");
  check(name + " : portée bornée + garde dans la carte", /Portée \(rien d'autre\)/.test(creees()[0].corps) && /declencheur\.py verifier/.test(creees()[0].corps));
  check(name + " : message de confirmation cite la tâche lancée", await p.eval(`/Tâche lancée/.test(document.querySelector("#atoi-qcm [role=status]")?.textContent || "")`));
  await p.eval(`document.getElementById("atoi-qcm").scrollIntoView()`);
  await p.shot(`${OUT}/${name}-declenche-1.png`);

  // 2. double clic : 6 requêtes simultanées identiques sur la 4e question => 1 seule carte
  const n0 = creees().length;
  const rafale = await p.eval(`Promise.all([1,2,3,4,5,6].map(() => fetch("/api/qcm/answer", {method:"POST", headers:HEADERS, body: JSON.stringify({set:"banc", item:"b-dbl", choice:"oui"})}).then(r => r.json()))).then(a => JSON.stringify(a.map(x => x.declenchement && x.declenchement.etat)))`);
  const etats = JSON.parse(rafale);
  check(name + " : double clic (6 requêtes) = 1 lancé + 5 « deja »", etats.filter((e) => e === "lance").length === 1 && etats.filter((e) => e === "deja").length === 5, etats.join(","));
  check(name + " : une seule carte de plus", creees().length === n0 + 1, creees().length + "");

  // 3. refus : rien ne démarre
  const n1 = creees().length;
  const r3 = await post("/api/qcm/answer", { set: "banc", item: "b-refus", choice: "non" });
  check(name + " : refus enregistré, rien lancé", r3.s === 200 && r3.b.declenchement.etat === "aucun" && creees().length === n1, JSON.stringify(r3.b.declenchement));

  // 4. modification = correction seulement
  const r4 = await post("/api/qcm/answer", { set: "banc", item: "b-modif", choice: "modif", other: "texte plus court" });
  const last = creees()[creees().length - 1];
  check(name + " : « à corriger » lance une mission de correction seulement", r4.s === 200 && /CORRECTION SEULEMENT/.test(last.corps) && /texte plus court/.test(last.corps) && !/Exécute exactement/.test(last.corps));

  // 5. révocation : oui puis non => carte non démarrée archivée, garde en échec
  const base5 = (await post("/api/qcm/answer", { set: "banc", item: "b-revoc", choice: "oui" })).b.declenchement.base;
  const g1 = (() => { try { return JSON.parse(execFileSync("python3", ["../../declencheur.py", "verifier", base5], { env: { ...process.env, GONA_QCM_DIR: QCMDIR }, cwd: process.cwd() }).toString()).ok; } catch { return false; } })();
  await post("/api/qcm/answer", { set: "banc", item: "b-revoc", choice: "non" });
  let g2 = true; try { execFileSync("python3", ["../../declencheur.py", "verifier", base5], { env: { ...process.env, GONA_QCM_DIR: QCMDIR }, cwd: process.cwd(), stdio: "pipe" }); } catch (e) { g2 = e.status === 3 ? false : true; }
  check(name + " : garde OK avant révocation, refusée (code 3) après", g1 === true && g2 === false, g1 + "/" + g2);
  check(name + " : carte non démarrée archivée à la révocation", cartes().some((c) => c.archive));

  // 6. validation réservée : jeton d'agent seul (sans session) refusé, rien d'enregistré
  const r6 = await p.eval(`fetch("/api/qcm/answer", {method:"POST", credentials:"omit", headers:Object.assign({}, HEADERS, {"X-MC-Token":${JSON.stringify(TOKEN)}}), body: JSON.stringify({set:"banc", item:"b-agent", choice:"oui"})}).then(async r => JSON.stringify({s:r.status, b: await r.json()}))`).then(JSON.parse);
  const rep = readFileSync(QCMDIR + "/answers.jsonl", "utf8");
  check(name + " : agent seul refusé pour une validation qui lance une tâche", r6.s >= 400 && !/b-agent/.test(rep), r6.s + " " + JSON.stringify(r6.b));

  // 7. reprise sûre : réponse écrite sans suite (crash simulé) => reprise une seule fois ; passé non rejoué
  appendFileSync(QCMDIR + "/answers.jsonl", JSON.stringify({ ts: "2020-01-01T00:00:00", set: "banc", item: "b-passe", choice: "oui", other: null, source: "mission-control" }) + "\n");
  appendFileSync(QCMDIR + "/answers.jsonl", JSON.stringify({ ts: "2099-01-01T00:00:00", set: "banc", item: "b-reprise", choice: "oui", other: null, source: "mission-control" }) + "\n");
  const n7 = creees().length;
  const bal = () => JSON.parse(execFileSync("python3", ["../../declencheur.py", "balayer"], { env: { ...process.env, GONA_QCM_DIR: QCMDIR }, cwd: process.cwd() }).toString());
  const b1 = bal(), b2 = bal();
  check(name + " : balayage reprend UNE réponse sans suite, pas le passé, pas deux fois", b1.length === 1 && b2.length === 0 && creees().length === n7 + 1, JSON.stringify(b1) + JSON.stringify(b2));

  // 8. suivi visible dans l'interface
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  const s = await snap();
  check(name + " : suivi visible : ≥ 4 lancements listés par l'API", (s.declenchements || []).filter((d) => d.etat === "lance").length >= 4, (s.declenchements || []).map((d) => d.etat).join(","));
  check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join("|").slice(0, 200));
} catch (e) { console.log("FAIL exception", e && e.stack || e); fails++; }
finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT VERT");
process.exit(fails ? 1 : 0);
