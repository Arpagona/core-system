// Onglet Candidatures : parcours réel dans Chrome (import, filtres, fiche, brouillon enregistré/rouvert, CV remplacé, relance, état confirmé).
// Banc : sandbox_candidatures.py (boîte .eml de banc, dossiers FICTIFS). Aucune émission possible.
// Usage : TOKEN=sandbox-token GONA=http://127.0.0.1:8741 BOITE=<dossier boîte du banc> VP=desktop|mobile node candidatures_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { readdirSync } from "node:fs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8741", TOKEN = process.env.TOKEN || "sandbox-token", BOITE = process.env.BOITE;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9371 + (name === "mobile" ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const emlCount = () => { try { return readdirSync(BOITE + "/perso").filter((f) => f.endsWith(".eml")).length; } catch { return 0; } };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet Candidatures visible (propriétaire)", await p.eval(`!document.querySelector('.tab[data-view="candidatures"]').hidden`));
  const click = (txt, sel = "button, a", root = "document") => p.eval(`(() => { const e = [...${root}.querySelectorAll(${JSON.stringify(sel)})].filter(x => x.offsetParent !== null).find(x => x.textContent.trim().startsWith(${JSON.stringify(txt)})); if (!e) return false; e.click(); return true; })()`);
  const setv = (sel, v) => p.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); e.value = ${JSON.stringify(v)}; e.dispatchEvent(new Event("input", {bubbles: true})); e.dispatchEvent(new Event("change", {bubbles: true})); return true; })()`);
  const shot = async (n, h) => { await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: h || (vp.mobile ? 2400 : 1300), deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile }); await sleep(400); await p.shot(`${OUT}/${name}-cand-${n}.png`); };
  const dlg = (js) => p.eval(`(() => { const d = document.getElementById("cand-dialog"); return ${js}; })()`);
  const shotDlg = async (n) => { // la boîte de dialogue est dans la page : on agrandit le viewport pour la voir en entier
    await shot(n, vp.mobile ? 3600 : 2200); };
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="candidatures"]').click()`);
  check(name + " : vue rendue, vide avant import", await p.waitFor(`document.querySelector("#cand-root .cp-kpi") && !document.querySelector("#cand-root .cand-card")`, 8000));
  await shot("1-vide");
  await click("Importer les dossiers");
  check(name + " : import → 3 dossiers", await p.waitFor(`document.querySelectorAll("#cand-root .cand-card").length === 3`, 8000));
  check(name + " : message d'import", (await p.eval(`document.getElementById("cand-msg").textContent`)).includes("3 nouveau"));
  await click("Importer les dossiers"); await sleep(800);
  check(name + " : réimport idempotent (toujours 3, 0 nouveau)", await p.eval(`document.querySelectorAll("#cand-root .cand-card").length === 3 && document.getElementById("cand-msg").textContent.includes("0 nouveau")`));
  await shot("2-liste");
  // filtres
  await click("Prêts, non envoyés", ".chip");
  check(name + " : filtre statut Prêts", await p.eval(`document.querySelectorAll("#cand-root .cand-card").length === 2 && !document.querySelector("#cand-list").textContent.includes("Beta")`));
  await click("Tous", ".chip");
  await setv("#cand-q", "beta");
  check(name + " : recherche entreprise", await p.eval(`document.querySelectorAll("#cand-root .cand-card").length === 1`));
  await setv("#cand-q", "");
  check(name + " : tout revient", await p.eval(`document.querySelectorAll("#cand-root .cand-card").length === 3`));
  // fiche Alpha
  await p.eval(`[...document.querySelectorAll(".cand-card")].find(c => c.textContent.includes("Alpha")).querySelector(".cand-poste").click()`);
  check(name + " : fiche ouverte", await p.waitFor(`document.getElementById("cand-dialog").open && document.getElementById("cand-dialog").textContent.includes("Brouillon de candidature")`, 6000));
  check(name + " : CV rattaché affiché", await dlg(`d.querySelector("select[aria-label=CV]").selectedOptions[0].textContent.includes("X1-Alpha")`));
  check(name + " : sans contact, pas d'adresse inventée", await dlg(`d.textContent.includes("rien n'est inventé")`) && await dlg(`d.querySelector('input[type=email]').value === ""`));
  check(name + " : Relancer désactivé (rien d'envoyé)", await dlg(`[...d.querySelectorAll("button")].find(x => x.textContent === "Relancer").disabled`));
  await shotDlg("3-fiche-sans-contact");
  // contact + enregistrement fiche
  await p.eval(`(() => { const d = document.getElementById("cand-dialog"); const i = d.querySelector('input[type=email]'); i.value = "rh@alpha-fictive.invalid"; })()`);
  await click("Enregistrer la fiche", "button", `document.getElementById("cand-dialog")`);
  check(name + " : fiche enregistrée", await p.waitFor(`document.getElementById("cand-fmsg") && document.getElementById("cand-fmsg").textContent.includes("Fiche enregistrée")`, 6000));
  // brouillon
  check(name + " : bouton préparer le brouillon", await click("Préparer le brouillon dans la boîte", "button", `document.getElementById("cand-dialog")`));
  check(name + " : formulaire prérempli (lettre source)", await p.waitFor(`document.querySelector("#cand-bro textarea") && document.querySelector("#cand-bro textarea").value.includes("Texte de lettre fictif")`, 6000));
  const avant = emlCount();
  await setv("#cand-bro input[type=text]", "Candidature — Chef de projet IA (test E2E)");
  await click("Enregistrer dans la boîte", "button", `document.getElementById("cand-bro")`);
  check(name + " : brouillon enregistré et relu", await p.waitFor(`[...document.querySelectorAll("#cand-bro .cp-ok")].some(x => x.textContent.includes("relu dans la boîte"))`, 8000));
  check(name + " : 1 vrai message dans la boîte de banc", emlCount() === avant + 1, `avant ${avant}, après ${emlCount()}`);
  check(name + " : pièce jointe CV réelle listée", await dlg(`[...d.querySelectorAll(".cand-pj a")].some(a => a.textContent.includes("X1-Alpha.pdf"))`));
  check(name + " : statut Brouillon mail, pas envoyé", await dlg(`d.textContent.includes("Brouillon mail (non envoyé)") && d.textContent.includes("Envoyé : —")`));
  const pj = await p.eval(`fetch(document.querySelector("#cand-dialog .cand-pj a").href).then(async r => [r.status, r.headers.get("content-type"), (await r.arrayBuffer()).byteLength])`);
  check(name + " : pièce jointe téléchargeable (PDF)", pj[0] === 200 && pj[1] === "application/pdf" && pj[2] > 300, JSON.stringify(pj));
  await shotDlg("4-brouillon");
  // modification puis fermeture/réouverture
  await setv("#cand-bro textarea", "Texte modifié dans l'interface.\n\nCordialement");
  await click("Enregistrer dans la boîte", "button", `document.getElementById("cand-bro")`);
  await sleep(1200);
  check(name + " : toujours 1 message (remplacé, pas dupliqué)", emlCount() === avant + 1);
  await click("Fermer", "button", `document.getElementById("cand-dialog")`);
  await sleep(300);
  await p.eval(`document.location.reload()`); await sleep(2500);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="candidatures"]').click()`);
  await p.waitFor(`document.querySelectorAll("#cand-root .cand-card").length === 3`, 8000);
  await p.eval(`[...document.querySelectorAll(".cand-card")].find(c => c.textContent.includes("Alpha")).querySelector(".cand-poste").click()`);
  check(name + " : après rechargement, brouillon relu depuis la boîte", await p.waitFor(`document.querySelector("#cand-bro textarea") && document.querySelector("#cand-bro textarea").value.includes("Texte modifié dans l'interface")`, 8000));
  // remplacer le CV
  await p.eval(`(() => { const s = document.getElementById("cand-dialog").querySelector("select[aria-label=CV]"); const o = [...s.options].find(o => o.textContent.includes("X2-Beta")); s.value = o.value; })()`);
  await click("Utiliser ce CV", "button", `document.getElementById("cand-dialog")`);
  await p.waitFor(`document.getElementById("cand-fmsg") && document.getElementById("cand-fmsg").textContent.includes("CV choisi")`, 6000);
  await p.waitFor(`document.querySelector("#cand-bro textarea")`, 6000);
  await click("Enregistrer dans la boîte", "button", `document.getElementById("cand-bro")`);
  check(name + " : CV remplacé → pièce jointe réelle X2-Beta", await p.waitFor(`[...document.querySelectorAll("#cand-dialog .cand-pj a")].some(a => a.textContent.includes("X2-Beta.pdf")) && ![...document.querySelectorAll("#cand-dialog .cand-pj a")].some(a => a.textContent.includes("X1-Alpha"))`, 8000));
  check(name + " : toujours 1 message", emlCount() === avant + 1);
  // relance : refusée tant que rien n'est envoyé ; puis envoi confirmé par l'humain
  check(name + " : Relancer toujours désactivé", await dlg(`[...d.querySelectorAll("button")].find(x => x.textContent === "Relancer").disabled`));
  p.on(() => {});
  await p.eval(`window.confirm = () => true`);
  await click("J'ai envoyé le mail", "button", `document.getElementById("cand-dialog")`);
  check(name + " : envoi attesté par l'humain → Mail envoyé (confirmé)", await p.waitFor(`document.getElementById("cand-dialog").textContent.includes("Mail envoyé (confirmé)")`, 6000));
  check(name + " : Relancer actif", await dlg(`!([...d.querySelectorAll("button")].find(x => x.textContent === "Relancer").disabled)`));
  const avantR = emlCount();
  await click("Relancer", "button", `document.getElementById("cand-dialog")`);
  check(name + " : relance préparée en un clic", await p.waitFor(`document.querySelector("#cand-bro-relance textarea") && document.querySelector("#cand-bro-relance textarea").value.includes("Chef de projet IA")`, 8000));
  check(name + " : relance = 2e message de brouillon, sans pièce jointe", emlCount() === avantR + 1);
  await shotDlg("5-relance");
  await click("Relancer", "button", `document.getElementById("cand-dialog")`);
  check(name + " : 2e clic = aucun doublon", await p.waitFor(`document.getElementById("cand-fmsg").textContent.includes("sans doublon")`, 8000) && emlCount() === avantR + 1);
  check(name + " : relance éditable", await p.eval(`!document.querySelector("#cand-bro-relance textarea").disabled`));
  // clôture
  await click("Fermer", "button", `document.getElementById("cand-dialog")`); await sleep(400);
  await shot("6-liste-apres");
  const errs = p.consoleErrors();
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 300));
} finally { b.close(); }
console.log(fails ? `ÉCHECS: ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
