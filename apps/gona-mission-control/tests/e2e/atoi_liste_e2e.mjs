// Banc « À toi — toutes les questions visibles » (26/12/2026) : navigateur réel (CDP), bureau 1440×900 et mobile 390×844.
// Vérifie : 5 questions visibles d'un coup (nombre annoncé = nombre affiché, aucun « Passer »), aide repliée, boutons ≥ 44 px,
// « Oui » (geste fait) fait repartir la carte, « Non » l'arrête, « Autre » transmet le texte (chemin Atlas par le pont),
// refus de format (message en français, question ouverte, texte gardé), page périmée (liste rechargée), « sans effet » visible,
// journal des refus sans contenu. Base et lots jetables (atoi_liste_banc.py).
// Usage : node atoi_liste_e2e.mjs <banc.json> <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { readFileSync, writeFileSync, renameSync } from "node:fs";
import { execFileSync } from "node:child_process";

const BANC = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const OUT = process.argv[3] || ".";
const BASE = "http://127.0.0.1:" + BANC.port;
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const S1 = "atoi-aaaaaaaa-0001", S2 = "atoi-aaaaaaaa-0002", S3 = "atoi-aaaaaaaa-0003", S4 = "atoi-aaaaaaaa-0004", S5 = "atoi-aaaaaaaa-0005";

const py = (code) => execFileSync("python3", ["-c", code], { env: { ...process.env, BANC_DB: BANC.db, BANC_ROOT: BANC.root } }).toString().trim();

const b = await launch(Number(process.env.CDP_PORT || 9373));
let d, m;
try {
  d = await newPage(b.port, { width: 1440, height: 900 });
  await d.goto(BASE + "/?t=" + BANC.token, 2500);
  check("bureau : appli chargée", await d.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  await d.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check("bureau : bloc « À compléter » rendu", await d.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000));

  const liste = async (p) => JSON.parse(await p.eval(`(() => { const cs = [...document.querySelectorAll("#atoi-qcm .atoi-qcm-carte")];
    return JSON.stringify({ n: cs.length, ids: cs.map(c => c.dataset.set), titre: (document.getElementById("atoi-q") || {}).textContent || "",
      textes: cs.map(c => ((c.querySelector(".atoi-qtexte") || {}).textContent || "").trim()),
      rects: cs.map(c => { const r = c.getBoundingClientRect(); return [r.left, r.right, r.width, r.height]; }),
      passer: document.querySelectorAll("#atoi-qcm .atoi-passer").length,
      detOpen: document.querySelectorAll("#atoi-qcm details[open]").length,
      aideVisible: [...document.querySelectorAll("#atoi-qcm .atoi-qaide")].filter(e => e.getBoundingClientRect().height > 0 && e.checkVisibility()).length,
      petits: [...document.querySelectorAll("#atoi-qcm .atoi-choix")].filter(x => x.getBoundingClientRect().height < 44).length,
      vw: window.innerWidth, sw: document.documentElement.scrollWidth }); })()`));

  let L = await liste(d);
  check("bureau : 5 questions annoncées = 5 affichées", L.n === 5 && /5 questions/.test(L.titre) && L.ids.join() === [S1, S2, S3, S4, S5].join(), JSON.stringify(L.titre) + " n=" + L.n);
  check("bureau : chaque question a un texte non vide et visible", L.textes.every(t => t.length > 10) && L.rects.every(r => r[2] > 200 && r[3] > 40 && r[0] >= 0 && r[1] <= L.vw + 1), JSON.stringify(L.rects));
  check("bureau : aucun bouton « Passer »", L.passer === 0);
  check("bureau : aide repliée par défaut (aucun détail ouvert, aucune aide visible)", L.detOpen === 0 && L.aideVisible === 0, L.detOpen + "/" + L.aideVisible);
  check("bureau : boutons de réponse ≥ 44 px", L.petits === 0, L.petits + " trop petits");
  check("bureau : le geste dit où le faire (iMac, Firefox) et le site", /Sur ton iMac, dans Firefox/.test(L.textes[0]) && /hellowork\.com/.test(L.textes[0]), L.textes[0]);
  await d.shot(`${OUT}/bureau-1-liste.png`, true);
  check("bureau : aucune erreur console au chargement", d.consoleErrors().length === 0, d.consoleErrors().join("|").slice(0, 200));

  // Mobile : les 5 questions visibles, pas de débordement horizontal, boutons ≥ 44 px.
  m = await newPage(b.port, { width: 390, height: 844, mobile: true });
  await m.goto(BASE + "/?t=" + BANC.token, 2500);
  await m.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await m.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check("mobile : liste rendue", await m.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000));
  const M = await liste(m);
  check("mobile : 5 questions annoncées = 5 affichées", M.n === 5 && /5 questions/.test(M.titre), M.titre);
  check("mobile : aucune question hors écran en largeur, aucun débordement", M.rects.every(r => r[0] >= -1 && r[1] <= M.vw + 1 && r[2] > 150) && M.sw <= M.vw + 1, JSON.stringify([M.rects, M.sw, M.vw]));
  check("mobile : aucun « Passer », aide repliée, boutons ≥ 44 px", M.passer === 0 && M.detOpen === 0 && M.aideVisible === 0 && M.petits === 0, [M.passer, M.detOpen, M.aideVisible, M.petits].join("/"));
  // Aide dépliable : ouvrir le détail de la première question, l'aide devient lisible.
  await m.eval(`document.querySelector("#atoi-qcm .atoi-qcm-carte details summary").click()`);
  check("mobile : l'aide s'ouvre et affiche la page à ouvrir", await m.waitFor(`[...document.querySelectorAll("#atoi-qcm .atoi-qaide")].some(e => e.getBoundingClientRect().height > 0 && e.checkVisibility() && /hellowork\\.com/.test(e.textContent))`, 3000));
  await m.shot(`${OUT}/mobile-1-liste.png`, true);
  await m.eval(`document.querySelector("#atoi-qcm .atoi-qcm-carte details summary").click()`);

  const dansCarte = (p, set, js) => p.eval(`(() => { const c = document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${set}"]'); if (!c) return null; ${js} })()`);

  // 1) « Oui, c'est fait » sur un lot geste : la carte repart.
  check("bureau : clic « Oui, c'est fait » sur la question 1", await dansCarte(d, S1, `const b = c.querySelector('.atoi-choix[data-choice="oui"]'); if (!b) return false; b.click(); return true;`));
  check("bureau : la question répondue disparaît, 4 restent, titre à jour", await d.waitFor(`document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === 4 && /4 questions/.test(document.getElementById("atoi-q").textContent)`, 8000));
  let msg = await d.eval(`(document.querySelector("#atoi-qcm [role=status]") || {}).textContent || ""`);
  check("bureau : message clair « Enregistré » + « la carte repart »", /Enregistré/.test(msg) && /La carte repart/.test(msg), msg);
  check("banc : la carte geste 1 est repartie (statut ready)", py(`import sqlite3;print(sqlite3.connect(__import__('os').environ['BANC_DB']).execute("select status from tasks where id='t_aaaaaaa1'").fetchone()[0])`) === "ready");

  // 2) « Non, arrêter cette action » : la carte est arrêtée proprement.
  check("bureau : clic « Non » sur la question 2", await dansCarte(d, S2, `const b = c.querySelector('.atoi-choix[data-choice="non"]'); if (!b) return false; b.click(); return true;`));
  check("bureau : 3 questions restent", await d.waitFor(`document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === 3 && /3 questions/.test(document.getElementById("atoi-q").textContent)`, 8000));
  msg = await d.eval(`(document.querySelector("#atoi-qcm [role=status]") || {}).textContent || ""`);
  check("bureau : message d'arrêt propre", /Action arrêtée/.test(msg) && /archivée/.test(msg), msg);

  // 3) Chemin Atlas (pont, cookie gona_bridge signé) : « Autre » transmet le texte.
  const txt = "le compte est reconnecté sur mon iMac";
  const r3 = await fetch(BASE + "/api/qcm/answer", { method: "POST", headers: { "Content-Type": "application/json", "X-Gona": "1", Origin: BASE, Cookie: "gona_bridge=" + BANC.pont },
    body: JSON.stringify({ set: S3, item: "q1", choice: "autre", other: txt }) });
  const j3 = await r3.json();
  check("Atlas (pont) : « Autre » accepté et carte reprise", r3.status === 200 && j3.reprise && j3.reprise.etat === "faite" && /repart/.test(j3.reprise.msg || ""), r3.status + " " + JSON.stringify(j3.reprise));
  const etat3 = JSON.parse(py(`import sqlite3,json;c=sqlite3.connect(__import__('os').environ['BANC_DB']);print(json.dumps({'s':c.execute("select status from tasks where id='t_aaaaaaa3'").fetchone()[0],'c':[x[0] for x in c.execute("select body from task_comments where task_id='t_aaaaaaa3' order by id")]}))`));
  check("banc : carte 3 repartie, texte transmis en commentaire", etat3.s === "ready" && etat3.c.some(x => x.includes(txt)), JSON.stringify(etat3.s));
  await d.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check("bureau : après Atlas, rechargement → 2 questions restantes", await d.waitFor(`document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === 2`, 8000));

  // 4) Refus de format : raison simple, question ouverte, texte tapé conservé.
  check("bureau : ouverture de « Autre » sur la question 4", await dansCarte(d, S4, `const b = c.querySelector('.atoi-choix[data-choice="autre"]'); if (!b) return false; b.click(); return true;`));
  check("bureau : champ « Autre » visible avec textarea", await d.waitFor(`(() => { const c = document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${S4}"]'); const t = c && c.querySelector(".atoi-qcm-autre:not([hidden]) textarea"); return !!t && t.getBoundingClientRect().height > 20; })()`, 4000));
  const style = await dansCarte(d, S4, `const t = c.querySelector(".atoi-qcm-autre textarea"); const cs = getComputedStyle(t); return JSON.stringify({f: parseFloat(cs.fontSize), m: t.maxLength});`);
  check("bureau : champ « Autre » ≥ 16 px, borné (600 car.)", JSON.parse(style).f >= 16 && JSON.parse(style).m === 600, style);
  await dansCarte(d, S4, `const t = c.querySelector(".atoi-qcm-autre textarea"); t.value = "abc"; t.dispatchEvent(new Event("input", {bubbles: true})); t.form.requestSubmit(); return true;`);
  check("bureau : refus affiché (raison simple) dans la carte", await d.waitFor(`(() => { const c = document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${S4}"]'); return c && /4 chiffres/.test((c.querySelector(".atoi-erreur") || {}).textContent || ""); })()`, 5000));
  const apres4 = await dansCarte(d, S4, `const t = c.querySelector(".atoi-qcm-autre textarea"); return JSON.stringify({v: t.value, dis: t.disabled, n: document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length, err: (c.querySelector(".atoi-erreur") || {}).textContent || ""});`);
  check("bureau : question toujours ouverte, texte « abc » conservé, champ réactivé", JSON.parse(apres4).n === 2 && JSON.parse(apres4).v === "abc" && JSON.parse(apres4).dis === false, apres4);
  await d.shot(`${OUT}/bureau-2-refus.png`);
  // Réponse valide ensuite : « sans effet » visible (carte déjà terminée).
  await dansCarte(d, S4, `const t = c.querySelector(".atoi-qcm-autre textarea"); t.value = "2024"; t.dispatchEvent(new Event("input", {bubbles: true})); t.form.requestSubmit(); return true;`);
  check("bureau : réponse valide acceptée → 1 question restante", await d.waitFor(`document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === 1 && /1 question/.test(document.getElementById("atoi-q").textContent)`, 8000));
  msg = await d.eval(`(document.querySelector("#atoi-qcm [role=alert]") || {}).textContent || (document.querySelector("#atoi-qcm [role=status]") || {}).textContent || ""`);
  check("bureau : réponse sans effet annoncée clairement (carte non reprise)", /n’a pas repris|non reprise|n'a pas repris/i.test(msg), msg);

  // 5) Page périmée : le lot 5 est fermé côté serveur ; clic sur « Oui » → raison + liste rechargée.
  const f5 = BANC.qcm + "/sets/" + S5 + ".json";
  const l5 = JSON.parse(readFileSync(f5, "utf-8")); l5.ferme = { motif: "rangé pour test", le: new Date().toISOString() };
  writeFileSync(f5, JSON.stringify(l5), "utf-8");
  check("bureau : clic « Oui » sur la question 5 (page périmée)", await dansCarte(d, S5, `const b = c.querySelector('.atoi-choix[data-choice="oui"]'); if (!b) return false; b.click(); return true;`));
  check("bureau : page périmée → « plus ouverte » + liste rechargée", await d.waitFor(`/plus ouverte/.test((document.querySelector("#atoi-qcm [role=alert]") || {}).textContent || "") && document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === 0 && /tout est rempli/.test((document.getElementById("atoi-q") || {}).textContent || "")`, 8000));
  await d.shot(`${OUT}/bureau-3-perimee.png`);

  // Contrôles serveur : journal des refus (sans contenu), réponses enregistrées, statuts des cartes.
  const refus = readFileSync(BANC.qcm + "/refus.jsonl", "utf-8").trim().split("\n").map(x => JSON.parse(x));
  const codes = refus.map(x => x.code);
  check("serveur : refus journalisés (code + appareil + heure + lot)", codes.includes("format_invalide") && codes.includes("question_inconnue") && refus.every(x => x.ts && x.appareil && x.set !== undefined), JSON.stringify(codes));
  const brut = readFileSync(BANC.qcm + "/refus.jsonl", "utf-8");
  check("serveur : le journal ne contient aucun contenu de réponse", !/abc/.test(brut) && !/reconnecté/.test(brut) && !/2024/.test(brut));
  const fin = JSON.parse(py(`import sqlite3,json,os;c=sqlite3.connect(os.environ['BANC_DB']);print(json.dumps({r[0]:r[1] for r in c.execute("select id,status from tasks")}))`));
  check("banc : statuts finaux des 5 cartes (1 ready, 2 archived, 3 ready, 4 done, 5 blocked)", fin.t_aaaaaaa1 === "ready" && fin.t_aaaaaaa2 === "archived" && fin.t_aaaaaaa3 === "ready" && fin.t_aaaaaaa4 === "done" && fin.t_aaaaaaa5 === "blocked", JSON.stringify(fin));
  const ans = readFileSync(BANC.qcm + "/answers.jsonl", "utf-8").trim().split("\n").map(x => JSON.parse(x));
  check("banc : 4 réponses enregistrées (oui, non, autre, autre)", ans.length === 4 && ans.map(a => a.choice).join() === "oui,non,autre,autre", ans.map(a => a.choice).join());

  // Mobile après : plus de question, état vide lisible, aucune erreur.
  await m.goto(BASE + "/?t=" + BANC.token, 2000);
  await m.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await m.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check("mobile : plus aucune question après réponses, aucune erreur affichée", await m.waitFor(`!document.querySelector("#atoi-qcm .atoi-qcm-carte") && !document.querySelector("#atoi-qcm .atoi-erreur")`, 8000));
  await m.shot(`${OUT}/mobile-2-vide.png`);
  check("mobile : aucune erreur console", m.consoleErrors().length === 0, m.consoleErrors().join("|").slice(0, 200));
} catch (e) {
  console.log("ERREUR " + (e && e.stack || e)); fails++;
} finally {
  try { d && d.close(); } catch {}
  try { m && m.close(); } catch {}
  b.close();
}
console.log(fails ? `ECHEC ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
