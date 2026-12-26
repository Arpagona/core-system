// Onglet PDCA par projet : une ligne compacte par projet, tous domaines ; la tâche suivante en grand avec son urgence
// (couleur + mot), bouton vers la carte, détail P/D/C/A replié, filtre par domaine ; bureau + mobile (+ Fold ouvert).
// Lecture seule : aucun message, aucune écriture.
// Usage : TOKEN=<jeton> node pdca_e2e.mjs <dossier captures> ; env GONA (défaut http://127.0.0.1:8751),
//   VP=desktop|mobile|fold (défaut desktop), CDP_INSECURE=1 (HTTPS à certificat local), BANC=1 (banc sans Telegram)
//   DOMAINES="lab3d,arpagona" : domaines attendus (défaut : au moins 2 domaines, déduits de l'API)
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8751", TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const VPS = { desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844, mobile: true }, fold: { width: 841, height: 700, mobile: true } };
const vp = VPS[name];
const b = await launch(Number(process.env.CDP_PORT || 9361));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet « À toi » visible", await p.eval(`!document.querySelector('.tab[data-view="pdca"]').hidden`));
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle") && document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check(name + " : lignes rendues", await p.waitFor(`document.querySelectorAll("#pdca-root .pdca-ligne").length >= 1`, 8000));
  const api = JSON.parse(await p.eval(`fetch("/api/pdca").then(r => r.text())`));
  const doms = Object.keys(api.domaines);
  const attendus = process.env.DOMAINES ? process.env.DOMAINES.split(",") : doms;
  check(name + " : domaines de l'API = domaines attendus", JSON.stringify(doms) === JSON.stringify(attendus), doms.join("|"));
  const nbProjets = doms.reduce((n, k) => n + api.domaines[k].projets.length, 0);
  check(name + " : une ligne par projet (" + nbProjets + ")", await p.eval(`document.querySelectorAll("#pdca-root .pdca-ligne").length === ${nbProjets}`));
  const puces = await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-tab")].map(t => t.dataset.domaine)`);
  check(name + " : puces Tous + un filtre par domaine", puces.join("|") === ["tous", ...doms].join("|"), puces.join("|"));
  check(name + " : chaque ligne a nom, domaine, tâche en grand, urgence en mot", await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-ligne")].every(r => r.querySelector(".pdca-nom").textContent && r.querySelector(".pdca-dom").textContent && r.querySelector(".pdca-action").textContent.length > 3 && (r.dataset.urgence === "aucune" || /●/.test(r.querySelector(".pdca-badge").textContent)))`));
  check(name + " : urgence rouge, orange, vert ou aucune", await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-ligne")].every(r => ["rouge","orange","vert","aucune"].includes(r.dataset.urgence))`));
  check(name + " : tâche suivante = plus grand texte de la ligne", await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-ligne")].every(r => { const f = (s) => parseFloat(getComputedStyle(r.querySelector(s)).fontSize); return f(".pdca-action") > f(".pdca-nom") && f(".pdca-action") >= 20; })`));
  // « À toi » : gestes en tête, groupés par contexte, durée + lien vers la carte (08/12/2026)
  const ges = api.gestes || { total: 0, groupes: [] };
  check(name + " : bloc « À toi » rendu au-dessus des projets", await p.eval(`(() => { const a = document.getElementById("atoi"), l = document.querySelector("#pdca-root .pdca-lignes"); return !!a && !!l && !!(a.compareDocumentPosition(l) & Node.DOCUMENT_POSITION_FOLLOWING); })()`));
  check(name + " : " + ges.total + " geste(s) affiché(s), un lien carte + une durée chacun", await p.eval(`(() => { const g = [...document.querySelectorAll("#atoi .atoi-geste")]; return g.length === ${ges.total} && g.every(x => x.querySelector(".atoi-lien").textContent.length > 2 && /⏱/.test(x.querySelector(".atoi-duree").textContent)); })()`));
  // « Argent en attente » (26/12/2026) : une ligne en tête d'À toi, nombres réels des onglets privés, lien vers l'onglet.
  const arg = JSON.parse(await p.eval(`fetch("/api/argent").then(r => r.text())`));
  const argOn = !!(arg && arg.enabled && ((arg.relances || 0) + (arg.dossiers || 0)));
  const ids = await p.eval(`[...document.querySelectorAll("#pdca-root .atoi-haut > section")].map(x => x.id)`);
  const attendu = [...(argOn ? ["atoi-argent"] : []), "atoi", ...(ids.includes("atoi-qcm") ? ["atoi-qcm"] : []), "atoi-decider", "atoi-avance"];
  check(name + " : blocs du haut dans l'ordre" + (argOn ? " (Argent en attente en tête)" : ""), JSON.stringify(ids) === JSON.stringify(attendu), ids.join("|"));
  if (argOn) {
    check(name + " : ligne « Argent en attente » exacte (" + arg.relances + " relances, " + arg.dossiers + " dossiers), en tête d'À toi",
      await p.eval(`(() => { const a = document.getElementById("atoi-argent"); if (!a) return false; const t = a.textContent.replace(/\\s+/g, " "); return t.includes("Argent en attente :") && t.includes(${JSON.stringify(arg.relances + " relances en retard")}) && t.includes(${JSON.stringify(arg.dossiers + " dossiers prêts à envoyer")}) && a.querySelectorAll(".atoi-argent-lien").length === ${(arg.sources || []).length} && [...document.querySelectorAll("#pdca-root .atoi-haut > section")][0].id === "atoi-argent"; })()`));
    await p.shot(`${OUT}/${name}-atoi-argent.png`);
    const src = (arg.sources || [])[0];
    if (src) {
      await p.eval(`document.querySelector("#atoi-argent .atoi-argent-lien").click()`);
      check(name + " : clic sur le lien → onglet " + src.libelle + " ouvert", await p.waitFor(`!document.getElementById("view-${src.cle}").hidden`, 8000));
      await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
      check(name + " : retour à À toi", await p.waitFor(`document.querySelectorAll("#pdca-root .pdca-ligne").length >= 1`, 8000));
    }
  } else {
    check(name + " : pas de ligne « Argent en attente » quand le serveur ne la donne pas", await p.eval(`!document.getElementById("atoi-argent")`));
  }
  const dec = (ges.decisions || []).length;
  check(name + " : " + dec + " décision(s) en attente, cliquables", await p.eval(`document.querySelectorAll("#atoi-decider .atoi-decision .atoi-lien").length === ${dec}`));
  // Questions GONA (ask.py) remontées dans « À décider » : une ligne par question, mêmes actions que l'ancien onglet Décisions
  const nq = (JSON.parse(await p.eval(`fetch("/api/decisions").then(r => r.text())`)).text.match(/^\d+\. /gm) || []).length;
  check(name + " : " + nq + " question(s) GONA dans « À décider », 4 actions chacune (Accepter, Refuser, Plus tard, Vu)", await p.eval(`(() => { const q = [...document.querySelectorAll("#atoi-decider .atoi-question")]; return q.length === ${nq} && q.every(x => [...x.querySelectorAll("button.atoi-act")].map(b => b.dataset.action).join() === "accept,refuse,defer,seen"); })()`));
  check(name + " : compte du bloc = questions + cartes", await p.eval(`(() => { const t = document.querySelector("#atoi-decider .atoi-compte").textContent; const n = ${nq} + ${dec}; return n ? t.startsWith(String(n)) : /rien/.test(t); })()`));
  check(name + " : au plus " + (vp.mobile ? 2 : 4) + " lignes visibles, « Voir tout » si plus", await p.eval(`(() => { const L = ${vp.mobile ? 2 : 4}, l = [...document.querySelectorAll("#atoi-decider .atoi-liste > li")]; const vis = l.filter(x => !x.hidden).length; const b = document.querySelector("#atoi-decider .atoi-voirtout"); return vis <= L && (l.length > L ? !!b && vis === L : !b); })()`));
  check(name + " : plus d'onglet ni de vue Décisions", await p.eval(`!document.querySelector('.tab[data-view="drafts"]') && !document.getElementById("view-drafts")`));
  check(name + " : un état (bougé/bloqué/calme) par projet", await p.eval(`(() => { const l = [...document.querySelectorAll("#atoi-avance .atoi-projet")]; return l.length === ${nbProjets} && l.every(x => ["bloque","bouge","calme"].includes(x.dataset.etat) && /Bloqué|Bougé|Calme/.test(x.querySelector(".atoi-etat").textContent)); })()`));
  check(name + " : test des 10 secondes — les 3 premiers blocs du haut (" + (argOn ? "Argent en attente, " : "") + "À toi, À compléter) tiennent dans le premier écran" + (vp.mobile ? " (390×844 : titres visibles)" : ""), await p.eval(`(() => { const s = [...document.querySelectorAll("#pdca-root .atoi-haut > section")].slice(0, 3); const r = s.map(x => x.getBoundingClientRect()); return r.every(x => x.height > 0) && r.every(x => x.top + 60 < window.innerHeight); })()`));
  const ctxAff = await p.eval(`[...document.querySelectorAll("#atoi .atoi-groupe")].map(x => x.dataset.contexte)`);
  const ctxAtt = ges.groupes.filter((g) => g.gestes.length).map((g) => g.contexte);
  check(name + " : groupes par contexte dans l'ordre @maison/@ordi/@téléphone/@atelier", JSON.stringify(ctxAff) === JSON.stringify(ctxAtt), ctxAff.join("|"));
  if (ges.total) {
    await p.eval(`document.querySelector("#atoi .atoi-lien").click()`);
    check(name + " : clic sur un geste → ouvre sa carte", await p.waitFor(`document.getElementById("card-dialog").open && document.getElementById("card-title").textContent.length > 3`, 8000));
    await p.shot(`${OUT}/${name}-atoi-carte.png`);
    await p.eval(`document.getElementById("card-dialog").close()`);
  }
  check(name + " : détails P/D/C/A repliés", await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-detail")].every(d => !d.open)`));
  check(name + " : lignes triées par urgence", await p.eval(`(() => { const r = {rouge:0,orange:1,vert:2,aucune:3}; const u = [...document.querySelectorAll("#pdca-root .pdca-ligne")].map(x => r[x.dataset.urgence]); return u.every((v,i) => i === 0 || u[i-1] <= v); })()`));
  check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`), await p.eval(`document.documentElement.scrollWidth + "/" + window.innerWidth`));
  await p.shot(`${OUT}/${name}-pdca-tous.png`);
  // filtre par domaine
  for (const dom of doms) {
    await p.eval(`document.querySelector('#pdca-root .pdca-tab[data-domaine="${dom}"]').click()`);
    await sleep(250);
    const n = api.domaines[dom].projets.length;
    check(name + " " + dom + " : filtre = " + n + " ligne(s) de ce domaine seulement", await p.eval(`(() => { const l = [...document.querySelectorAll("#pdca-root .pdca-ligne")]; return l.length === ${n} && l.every(x => x.dataset.domaine === "${dom}"); })()`));
  }
  await p.eval(`document.querySelector('#pdca-root .pdca-tab[data-domaine="tous"]').click()`);
  await sleep(250);
  // détail d'une ligne : P, D, C, A
  await p.eval(`document.querySelector("#pdca-root .pdca-ligne .pdca-detail summary").click()`);
  const txt = await p.eval(`document.querySelector("#pdca-root .pdca-ligne .pdca-detail").textContent`);
  for (const k of ["Plan", "Do", "Check", "Act"]) check(name + " : détail contient " + k, txt.includes(k));
  await p.shot(`${OUT}/${name}-pdca-detail.png`);
  await p.eval(`document.querySelector("#pdca-root .pdca-ligne .pdca-detail summary").click()`);
  // bouton carte
  const hasCard = await p.eval(`!!document.querySelector("#pdca-root .pdca-open")`);
  check(name + " : au moins un bouton « Ouvrir la carte »", hasCard);
  if (hasCard) {
    await p.eval(`document.querySelector("#pdca-root .pdca-open").click()`);
    check(name + " : clic → ouvre la carte", await p.waitFor(`document.getElementById("card-dialog").open && document.getElementById("card-title").textContent.length > 3`, 8000));
    await p.shot(`${OUT}/${name}-pdca-carte.png`);
    await p.eval(`document.getElementById("card-dialog").close()`);
  }
  const errs = p.consoleErrors().filter((e) => !(process.env.BANC && /Requête invalide/.test(e)));   // BANC=1 : banc sans pont Telegram (/api/channels refusé), sans rapport avec PDCA
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
