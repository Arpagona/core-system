// Comptes rendus au premier plan (banc isolé sandbox_feed.py, données SYNTHÉTIQUES) : onglet + fiche, bureau ET mobile.
// Usage : node comptes_rendus_premier_plan_e2e.mjs <dossier> ; env GONA (8739) et CTL (8740) ; VP=desktop|mobile.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8739", CTL = process.env.CTL || "http://127.0.0.1:8740";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9371); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const LONG = "# Titre H1 du fichier\n\n**Conclusion.** On garde la configuration actuelle. Rien n'est signé et rien n'est envoyé.\n\nLégende : [M] = mail, voir https://exemple.invalid/doc.\n\n---\n\n## 1. Premier point\n\n**Ce qui a été demandé**\n- 02/12 : « pourriez-vous me faire parvenir le SIRET ? »\n- 04/12 : « les pièces de la liste »\n\n| Pièce | Statut | Action |\n|---|---|---|\n| CV | prête | aucune |\n| RC pro | à confirmer | demander |\n\n## 2. Second point\n\nTexte final du rapport : FIN-DU-RAPPORT-SYNTHETIQUE.\n" + "Ligne de remplissage pour dépasser l'aperçu. ".repeat(60);
try {
  await sleep(6500);
  await ctl({ op: "card", id: "t_a0000001", title: "Rapport long synthétique", body: "BRIEF-SECONDAIRE-A-NE-PAS-AFFICHER-EN-PREMIER", result: LONG });
  await ctl({ op: "card", id: "t_a0000002", title: "Rapport court synthétique", body: "Brief court.", result: "Conclusion : tout est fait." });
  await ctl({ op: "card", id: "t_a0000003", title: "Carte avec résumé seulement", body: "Brief résumé.", result: "", summary: "Résumé de clôture seul." });
  await ctl({ op: "card", id: "t_a0000004", title: "Carte sans compte rendu", body: "Brief vide.", result: "", summary: "" });
  await sleep(1500);
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  const open = async view => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(900); };
  await open("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  const card = t => `Array.from(document.querySelectorAll("#reports-list .report")).find(e=>e.querySelector(".report-source").textContent.includes("${t}"))`;
  check(name + " : carte longue présente", await p.waitFor(`!!(${card("Rapport long")})`, 8000));
  const L = await p.eval(`(()=>{const e=${card("Rapport long")}; e.scrollIntoView({block:"start"}); const cta=e.querySelector(".report-cta"); const r=cta&&cta.getBoundingClientRect(); const cc=getComputedStyle(cta||e); return {kicker:e.querySelector(".report-kicker").textContent, title:e.querySelector(".report-title").textContent, concl:e.querySelector(".report-conclusion-text").textContent, label:e.querySelector(".report-label").textContent, cta:cta&&cta.textContent, ctaH:r&&r.height, ctaW:r&&r.width, cardW:e.getBoundingClientRect().width, brief:!!e.querySelector(".report-brief"), briefOpen:e.querySelector(".report-brief")&&e.querySelector(".report-brief").open, briefVisibleText:/BRIEF-SECONDAIRE/.test(e.querySelector(".report-conclusion-text").textContent), clamp:!!e.querySelector(".clamped"), tablesInCard:e.querySelectorAll("table").length, cardH:e.getBoundingClientRect().height}})()`);
  console.log(JSON.stringify(L));
  check(name + " : étiquette « Compte rendu » et titre explicite", L.kicker === "Compte rendu" && L.title.includes("Rapport long synthétique"));
  check(name + " : conclusion lisible d'emblée (sans le mot « Conclusion. » dupliqué)", /^On garde la configuration actuelle/.test(L.concl) && L.label === "Conclusion");
  check(name + " : bouton « Lire le compte rendu complet » évident (≥ 48 px, pleine largeur)", /Lire le compte rendu complet/.test(L.cta) && L.ctaH >= 48 && L.ctaW > L.cardW * 0.7);
  check(name + " : brief replié, pas dans l'aperçu", L.brief && !L.briefOpen && !L.briefVisibleText);
  check(name + " : carte de liste de taille raisonnable (pas de texte intégral)", L.cardH < (vp.mobile ? 1000 : 520) && !L.tablesInCard, String(Math.round(L.cardH)));
  await p.shot(`${OUT}/${name}-1-carte-liste.png`);
  const S = await p.eval(`(()=>{const e=${card("Rapport court")}; return {cta:!!e.querySelector(".report-cta"), txt:e.querySelector(".report-conclusion-text").textContent}})()`);
  check(name + " : rapport court = lu en entier, sans bouton inutile", !S.cta && /tout est fait/.test(S.txt));
  const R = await p.eval(`(()=>{const e=${card("Carte avec résumé")}; return {note:e.querySelector(".report-note").textContent, cta:!!e.querySelector(".report-cta")}})()`);
  check(name + " : résumé seul = annoncé comme tel", /Seul un résumé de clôture/.test(R.note) && !R.cta);
  const V = await p.eval(`(()=>{const e=${card("Carte sans compte rendu")}; return {note:e.querySelector(".report-note").textContent, concl:!!e.querySelector(".report-conclusion")}})()`);
  check(name + " : carte sans résultat = absence affichée, rien d'inventé", /Aucun compte rendu/.test(V.note) && !V.concl);
  // bouton -> fiche
  await p.eval(`${card("Rapport long")}.querySelector(".report-cta").click()`); await sleep(1800);
  const F = await p.eval(`(()=>{const d=document.getElementById("card-dialog"); const m=document.getElementById("report-main"); const full=m.querySelector(".report-full"); const dr=d.getBoundingClientRect(); const mr=m.getBoundingClientRect(); const br=document.querySelector("#card-detail .report-brief:not(.report-tech)"); const tech=document.getElementById("report-tech");
    return {open:d.open, scrollTop:d.scrollTop, mainTop:mr.top-dr.top, h2:full.querySelectorAll("h2").length, tables:full.querySelectorAll("table").length, th:full.querySelector("th")&&full.querySelector("th").textContent, link:!!full.querySelector('a[href^="https://exemple.invalid"]'), fin:/FIN-DU-RAPPORT-SYNTHETIQUE/.test(full.textContent), size:full.textContent.length, concl:m.querySelector(".report-conclusion-text").textContent.slice(0,60), brief:!!br&&!br.open, tech:!!tech&&!tech.open, bodyHidden:document.getElementById("detail-body").hidden, h1:/Titre H1 du fichier/.test(m.textContent), kicker:m.querySelector(".report-kicker").textContent, tableOverflowOk:Array.from(full.querySelectorAll(".md-table")).every(x=>x.scrollWidth>=x.clientWidth) , pageOverflow:document.documentElement.scrollWidth>innerWidth, dlgOverflow:d.scrollWidth>d.clientWidth+1, dossierInTech:!!tech.querySelector("#pilotage-dossier"), dossierVisible:document.getElementById("pilotage-dossier").checkVisibility({contentVisibilityAuto:true,visibilityProperty:true})}})()`);
  console.log(JSON.stringify(F));
  check(name + " : fiche ouverte sur le compte rendu (haut de fiche)", F.open && F.scrollTop === 0 && F.mainTop < 140 && F.kicker === "Compte rendu" && /^On garde/.test(F.concl));
  check(name + " : texte complet rendu (titres, tableau, lien) jusqu'à la fin", F.h2 >= 2 && F.tables === 1 && F.th === "Pièce" && F.link && F.fin && F.size > 2500, String(F.size));
  check(name + " : brief et suivi technique repliés, secondaires", F.brief && F.tech && F.bodyHidden && F.dossierInTech && !F.dossierVisible);
  check(name + " : pas de débordement horizontal", !F.pageOverflow && !F.dlgOverflow);
  await p.shot(`${OUT}/${name}-2-fiche-haut.png`);
  await p.eval(`document.getElementById("report-main").querySelector(".md-table").scrollIntoView({block:"center"})`); await sleep(400);
  await p.shot(`${OUT}/${name}-3-fiche-tableau.png`);
  // fiche d'une carte non terminée / réouverture : retour à la disposition normale
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  // fiche de la tâche (task-dialog) : bouton unique vers le compte rendu complet
  // le banc n'a pas de registre de tâches de fond : la réponse de /api/task est simulée au niveau navigateur (fiche seulement)
  await p.eval(`(()=>{const f=window.fetch; window.fetch=(u,o)=>String(u).includes("/api/task?id=")?Promise.resolve(new Response(JSON.stringify({task:"t_a0000001",title:"Rapport long synthétique",state:"done",result:"Conclusion : On garde la configuration actuelle.",steps:[],comments:[],cost:0,threshold:0}),{status:200,headers:{"Content-Type":"application/json"}})):f(u,o)})()`);
  await p.eval(`window.Tasks.openFiche("t_a0000001")`); await sleep(1500);
  const T = await p.eval(`({btn:!document.getElementById("task-read-report").hidden, txt:document.getElementById("task-result").textContent.slice(0,12)})`);
  check(name + " : fiche de la tâche -> bouton « Lire le compte rendu complet »", T.btn && /^Aperçu/.test(T.txt));
  await p.shot(`${OUT}/${name}-4-fiche-tache.png`);
  await p.eval(`document.getElementById("task-read-report").click()`); await sleep(1500);
  check(name + " : le bouton ouvre le compte rendu complet", await p.eval(`document.getElementById("card-dialog").open && !!document.querySelector("#report-main .report-full")`));
  // carte absente : fiche
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`${card("Carte sans compte rendu")}.querySelector(".report-secondary .btn").click()`); await sleep(1200);
  await p.eval(`document.getElementById("task-open-card").click()`); await sleep(1500);
  check(name + " : fiche sans résultat = absence affichée", await p.eval(`/Aucun compte rendu/.test(document.getElementById("report-main").textContent)`));
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
