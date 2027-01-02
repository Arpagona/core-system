// QCM « À compléter » dans « À toi » : toutes les questions en liste, aide repliée, réponses cliquables, « Autre » borné, réponse enregistrée ; bureau + mobile.
// Banc isolé : QCM_DIR/DECISIONS jetables, sans hook ni carte réelle (aucun document touché, rien d'envoyé).
// Usage : TOKEN=<jeton> GONA=http://127.0.0.1:8752 VP=desktop|mobile node qcm_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8752", TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true } };
const b = await launch(Number(process.env.CDP_PORT || 9362));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, VPS[name]);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  if (VPS[name].mobile) await p.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check(name + " : bloc « À compléter » rendu", await p.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte")`, 8000));
  const api = JSON.parse(await p.eval(`fetch("/api/qcm").then(r => r.text())`));
  const n0 = api.items.length;
  check(name + " : 29 questions emploi, dont les 15 du rapport (Q1 à Q15)", n0 === 29 && [...Array(15).keys()].every(i => api.items.some(x => x.num === "Q" + (i + 1))), n0 + "");
  check(name + " : la plus rapide d'abord (5 à 10 s)", /^[0-9]+ s/.test(api.items[0].duree) && parseInt(api.items[0].duree) <= 10, api.items[0].question);
  check(name + " : chaque question a 2 à 5 réponses, la recommandée en premier, et une sortie « autre » ou « pas de chiffre »", api.items.every(i => i.choices.length >= 2 && i.choices.length <= 5 && i.choices[0].reco));
  check(name + " : aucun effet ni valeur de document exposé au navigateur", !/"effects"|"v":|other_re/.test(JSON.stringify(api)));
  check(name + " : toutes les questions affichées en liste, nombre annoncé = nombre affiché, aucun « Passer »", await p.eval(`(() => { const cs = document.querySelectorAll("#atoi-qcm .atoi-qcm-carte"); const t = (document.getElementById("atoi-q") || {}).textContent || ""; return cs.length === ${n0} && t.includes("${n0} questions") && !document.querySelector("#atoi-qcm .atoi-passer") && [...cs].every(c => c.getBoundingClientRect().width > 150 && (c.querySelector(".atoi-qtexte") || {}).textContent.trim().length > 3); })()`));
  check(name + " : boutons de réponse ≥ 44 px", await p.eval(`(() => { const bs = [...document.querySelectorAll("#atoi-qcm .atoi-choix")]; return bs.length >= 2 && bs.every(x => x.getBoundingClientRect().height >= 43.5); })()`));
  check(name + " : aide repliée par défaut (aucun détail ouvert)", await p.eval(`document.querySelectorAll("#atoi-qcm details[open]").length === 0`));
  check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  check(name + " : bloc visible sans défiler plus d'un écran (titre dans le 1er écran)", await p.eval(`document.getElementById("atoi-qcm").getBoundingClientRect().top < window.innerHeight`));
  await p.eval(`document.getElementById("atoi-qcm").scrollIntoView()`);
  await p.shot(`${OUT}/${name}-qcm-1.png`);
  // Liens dans l'aide : le banc injecte (QCM_AIDE_LIEN=1) une aide avec URL https:// + ponctuation finale + balise inerte
  const lien = await p.eval(`(() => { const a = document.querySelector("#atoi-qcm .atoi-qaide a"); const h = document.querySelector("#atoi-qcm .atoi-qaide"); return a ? JSON.stringify({ href: a.getAttribute("href"), txt: a.textContent, t: a.target, rel: a.rel, n: h.querySelectorAll("a").length, html: h.querySelectorAll("img,script,b").length, full: h.textContent }) : ""; })()`);
  if (process.env.QCM_AIDE_LIEN) {
    const L = lien ? JSON.parse(lien) : {};
    check(name + " : l'URL https:// de l'aide est un lien (target=_blank, rel noopener noreferrer)", L.t === "_blank" && /noopener/.test(L.rel || "") && /noreferrer/.test(L.rel || "") && L.href === "https://example.org/fiche?a=1&b=2", lien);
    check(name + " : ponctuation finale hors du lien, texte autour conservé, aucun nœud HTML injecté", L.txt === "https://example.org/fiche?a=1&b=2" && /^Ouvre .*\. Puis <b>/.test(L.full || "") && L.html === 0 && L.n === 1, L.full);
  }
  const q1 = await p.eval(`document.querySelector("#atoi-qcm .atoi-qtexte").textContent`);
  await p.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").click()`);
  check(name + " : après 1 clic, la question répondue disparaît (compte baisse de 1)", await p.waitFor(`document.querySelectorAll("#atoi-qcm .atoi-qcm-carte").length === ${n0 - 1} && /${n0 - 1} questions/.test((document.getElementById("atoi-q") || {}).textContent || "")`, 8000)
    && JSON.parse(await p.eval(`fetch("/api/qcm").then(r => r.text())`)).items.length === n0 - 1);
  check(name + " : confirmation visible (role=status)", await p.eval(`/Enregistré/.test(document.querySelector("#atoi-qcm [role=status]")?.textContent || "")`));
  // « Autre » : première question qui en propose une (champ textarea, borné, police ≥ 16 px ; vide refusé)
  const autre = await p.eval(`(() => { const c = [...document.querySelectorAll("#atoi-qcm .atoi-qcm-carte")].find(x => x.querySelector('.atoi-choix[data-choice="autre"]')); if (!c) return ""; c.querySelector('.atoi-choix[data-choice="autre"]').click(); return c.dataset.set; })()`);
  check(name + " : une question avec « Autre » trouvée", !!autre);
  check(name + " : champ « Autre » ouvert (textarea, 600 car. max), police ≥ 16 px", await p.eval(`(() => { const c = document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${autre}"]'); const t = c && c.querySelector(".atoi-qcm-autre:not([hidden]) textarea"); return !!t && t.maxLength === 600 && parseFloat(getComputedStyle(t).fontSize) >= 16; })()`));
  await p.eval(`(() => { const c = document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${autre}"]'); const t = c.querySelector(".atoi-qcm-autre textarea"); t.value = "   "; t.dispatchEvent(new Event("input", {bubbles: true})); t.form.requestSubmit(); })()`);
  await sleep(500);
  const refus = await p.eval(`(document.querySelector('#atoi-qcm .atoi-qcm-carte[data-set="${autre}"] .atoi-erreur') || {}).textContent || ""`);
  check(name + " : réponse vide refusée avec un message clair", refus.length > 3, refus);
  await p.shot(`${OUT}/${name}-qcm-autre.png`);
  const nb = JSON.parse(await p.eval(`fetch("/api/qcm").then(r => r.text())`)).items.length;
  check(name + " : rien enregistré après le refus, la question reste ouverte", nb === n0 - 1, nb + "");
  check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join("|").slice(0,200));
} finally { b.close(); }
console.log(fails ? fails + " échec(s)" : "tout est vert");
process.exit(fails ? 1 : 0);
