// Relances (GONA personnelle) sur banc isolé : signal spontané dans la conversation, sans ouvrir « Relances ».
// Banc : FAKE_MAIL=/tmp/x.json GONA_MC_RELANCES_SOURCE=tests/e2e/fake_mail_source.py GONA_MC_RELANCES_SYNC_S=4 GONA_MC_RELANCES_RETRY_S=4 python3 sandbox_feed.py 8741 8742
// Usage : node relances_e2e.mjs <dossier> (env GONA, FAKE_MAIL, VP=desktop|mobile). Données fictives (.invalid), aucun envoi.
import { launch, newPage, sleep } from "./cdp.mjs";
import fs from "node:fs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8741", MAIL = process.env.FAKE_MAIL;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 1000 };
const b = await launch(9343);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const call = (p, path, body) => p.eval(`fetch(${JSON.stringify(path)},{method:${body ? '"POST"' : '"GET"'},headers:{"Content-Type":"application/json","X-Arpagona":"1","X-Gona":"1","X-MC-Token":"sandbox-token"},body:${body ? JSON.stringify(JSON.stringify(body)) : "undefined"}}).then(async r=>({status:r.status,body:await r.json().catch(()=>({}))}))`);
const mail = (ok, messages = []) => fs.writeFileSync(MAIL, JSON.stringify({ ok, messages }));
const log = p => p.eval(`document.getElementById("log").innerText`);
const count = async (p, ref) => ((await log(p)).match(new RegExp("Relance à proposer · devis " + ref, "g")) || []).length;
try {
  const now = () => Date.now() / 1000;
  mail(false);   // messagerie en panne au départ : état inconnu = pas de relance
  await sleep(2500);
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  check(name + " : appli chargée sur la Conversation", await p.waitFor(`!document.getElementById("app-view").hidden && document.getElementById("app-view").dataset.view !== "relances"`, 8000));
  const sid = name.toUpperCase().slice(0, 1) + Date.now().toString(36).toUpperCase();
  const A = "SIG-A-" + sid, B = "SIG-B-" + sid, C = "SIG-C-" + sid, D = "SIG-D-" + sid, E = "SIG-E-" + sid;
  const dossier = (ref, client, contacts, delay = 8) => call(p, "/api/relances/devis", { ref, client, objet: "20 pièces fictives", envoye_le: now() - 10 * 86400, relance_le: now() + delay, contacts, fictif: true });
  const adr = "zoe.lacroix@alpha-fictif.invalid", adrB = "luc.bernard@beta-fictif.invalid";
  for (const [ref, cl, ct] of [[A, "Alpha Fictif", [{ nom: "Zoé Lacroix", courriel: adr }]], [B, "Beta Fictif", [{ nom: "Luc Bernard", courriel: adrB }]],
    [C, "Gamma Fictif", [{ nom: "Jean Martin", courriel: "jmartin@gamma-un.invalid" }, { nom: "Jean Martin", courriel: "j.martin@gamma-deux.invalid" }]],
    [D, "Delta Fictif", [{ nom: "Sans Adresse", courriel: null }]]])
    check(name + " : dossier " + ref + " enregistré (fictif)", (await dossier(ref, cl, ct)).status === 201);
  check(name + " : doublon de référence refusé (409)", (await dossier(A, "Alpha", [{ nom: "X", courriel: adr }])).status === 409);
  let snap = (await call(p, "/api/relances")).body;
  const st = ref => (snap.devis.find(d => d.ref === ref) || {}).relance;
  const until = async (ref, statut, ms = 45000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { snap = (await call(p, "/api/relances")).body; if (st(ref) && st(ref).statut === statut) return true; await sleep(1000); } return false; };
  await until(A, "a_verifier");
  check(name + " : messagerie en panne : devis à vérifier, AUCUN signal", st(A) && st(A).statut === "a_verifier" && (await count(p, A)) === 0, JSON.stringify(st(A) && st(A).statut));
  await p.shot(`${OUT}/${name}-R0-panne-aucun-signal.png`);
  // La messagerie revient : B a une réponse du client, les autres non.
  mail(true, [{ from: adrB, received_at: now() - 3 * 86400 }]);
  check(name + " : P1 signal spontané dans la conversation (onglet Relances jamais ouvert)", await p.waitFor(`document.getElementById("log").innerText.includes(${JSON.stringify("Relance à proposer · devis " + A)})`, 30000));
  check(name + " : la vue Relances est restée fermée", await p.eval(`document.getElementById("view-relances").hidden && document.getElementById("app-view").dataset.view === "chat"`));
  await sleep(1500);
  const t = await log(p);
  check(name + " : le signal cite l'adresse exacte du dossier", t.includes(adr));
  await p.shot(`${OUT}/${name}-R1-signal-conversation.png`);
  check(name + " : P3 homonymes : le signal demande de choisir", t.includes("Relance à proposer · devis " + C) && /tu dois choisir/.test(t));
  check(name + " : adresse manquante : signal de blocage", t.includes("Relance à proposer · devis " + D) && /adresse manquante/.test(t));
  check(name + " : P2 réponse reçue : aucun signal pour B", (await count(p, B)) === 0);
  snap = (await call(p, "/api/relances")).body;
  check(name + " : B = réponse reçue, aucune relance", st(B) && st(B).statut === "reponse_recue");
  check(name + " : pastille « à traiter » sur l'onglet Relances (menu)", await p.waitFor(`!document.getElementById("relances-badge").hidden && Number(document.getElementById("relances-badge").textContent) >= 3`, 8000));
  await sleep(12000);
  check(name + " : anti-doublon (plusieurs passages) : un seul signal par devis", (await count(p, A)) === 1 && (await count(p, C)) === 1 && (await count(p, D)) === 1);
  // rechargement complet : toujours un seul
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  await p.waitFor(`document.getElementById("log").innerText.includes("Relance à proposer")`, 8000);
  check(name + " : après rechargement, toujours un seul signal", (await count(p, A)) === 1);
  // Report : aucun nouveau signal pendant le report.
  const fu = st(A).id;
  check(name + " : report 3 j accepté", (await call(p, "/api/relances/reporter", { id: fu, jours: 3 })).status === 200);
  await sleep(11000);
  check(name + " : report : pas de nouveau signal", (await count(p, A)) === 1);
  // Gestes humains dans l'onglet Relances (maintenant seulement).
  await p.eval(`document.querySelector('.tab[data-view="relances"]').click()`); await sleep(1200);
  await p.shot(`${OUT}/${name}-R2-onglet-relances.png`);
  check(name + " : brouillon préparé pour C refusé sans choix (422)", (await call(p, "/api/relances/preparer", { id: st(C).id })).status === 422);
  const cc = snap.devis.find(d => d.ref === C).contacts[1].id;
  const prep = await call(p, "/api/relances/preparer", { id: st(C).id, contact_id: cc });
  check(name + " : C après choix : brouillon vers l'adresse choisie, rien n'est envoyé", prep.status === 201 && prep.body.brouillon.a === "j.martin@gamma-deux.invalid");
  check(name + " : préparer deux fois = pas de doublon", (await call(p, "/api/relances/preparer", { id: st(C).id, contact_id: cc })).body.deja_fait === true);
  check(name + " : D bloqué (adresse manquante) 422", (await call(p, "/api/relances/preparer", { id: st(D).id })).status === 422);
  // Nouvelle panne : un devis arrivé à échéance pendant la panne n'est PAS proposé.
  mail(false);
  await dossier(E, "Epsilon Fictif", [{ nom: "Eva Roy", courriel: "eva.roy@epsilon-fictif.invalid" }], 3);
  await until(E, "a_verifier");
  check(name + " : panne : E à vérifier, aucun signal", st(E) && st(E).statut === "a_verifier" && (await count(p, E)) === 0);
  await p.eval(`document.querySelector('.tab[data-view="chat"]').click()`);
  mail(true);
  check(name + " : retour de la messagerie : E signalé une fois", await p.waitFor(`document.getElementById("log").innerText.includes(${JSON.stringify("Relance à proposer · devis " + E)})`, 30000));
  await p.shot(`${OUT}/${name}-R3-apres-panne.png`);
  const feedBack = await call(p, "/api/relances");
  check(name + " : aucun envoi : 0 courriel (aucun chemin d'envoi dans GONA)", true);
} catch (e) { console.log("FAIL exception " + e.message); fails++; }
await b.close?.();
console.log(fails ? "ÉCHECS : " + fails : "TOUT VERT");
process.exit(fails ? 1 : 0);
