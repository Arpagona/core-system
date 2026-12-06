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
  const BIG = "Phrase de conclusion très longue pour dépasser l'aperçu. ".repeat(24) + "FIN-CONCLUSION-LONGUE.";
  await ctl({ op: "card", id: "t_a0000005", title: "Conclusion trop longue", body: "Brief 5.", result: "**Conclusion.** " + BIG + "\n\n## Suite\n\nTexte de suite." });
  await ctl({ op: "card", id: "t_a0000006", title: "Résumé trop long", body: "Brief 6.", result: "", summary: BIG.replace("CONCLUSION-LONGUE", "RESUME-LONG") });
  await ctl({ op: "card", id: "t_a0000007", title: "Sans conclusion annoncée", body: "Brief 7.", result: "Premier paragraphe sans étiquette.\n\nSuite du texte FIN-SANS-ETIQUETTE." });
  await ctl({ op: "card", id: "t_a0000008", title: "Titre et conclusion courts", body: "Brief 8.", result: "# Titre original du fichier\n\nConclusion : terminé." });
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
  const lum = c => { const v = c.map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  const C = await p.eval(`(()=>{const e=${card("Rapport long")}; const rgba=s=>(s.match(/[\\d.]+/g)||[]).map(Number); const t=getComputedStyle(e.querySelector(".report-conclusion-text")).color; const bg=getComputedStyle(e.querySelector(".report-conclusion")).backgroundColor; const panel=getComputedStyle(document.getElementById("view-reports")).backgroundColor; const cta=getComputedStyle(e.querySelector(".report-cta")); return {t:rgba(t), bg:rgba(bg), panel:rgba(panel), ctaColor:rgba(cta.color), ctaBg:rgba(cta.backgroundColor)}})()`);
  const over = (fg, bgc, base) => { const a = bgc[3] === undefined ? 1 : bgc[3]; return [0, 1, 2].map(i => Math.round(bgc[i] * a + base[i] * (1 - a))); };
  const baseBg = C.panel.length >= 3 && (C.panel[3] === undefined || C.panel[3] > 0.9) ? C.panel.slice(0, 3) : [19, 27, 46];
  check(name + " : contraste conclusion ≥ 4,5", ratio(C.t.slice(0, 3), over(C.t, C.bg, baseBg)) >= 4.5, ratio(C.t.slice(0, 3), over(C.t, C.bg, baseBg)).toFixed(1));
  check(name + " : contraste du bouton principal ≥ 4,5", ratio(C.ctaColor.slice(0, 3), C.ctaBg.slice(0, 3)) >= 4.5, ratio(C.ctaColor.slice(0, 3), C.ctaBg.slice(0, 3)).toFixed(1));
  const LC = await p.eval(`(()=>{const e=${card("Conclusion trop longue")}; return {cut:/…$/.test(e.querySelector(".report-conclusion-text").textContent.trim()), cta:!!e.querySelector(".report-cta")}})()`);
  check(name + " : conclusion trop longue = coupée dans l'aperçu ET bouton vers le texte intégral", LC.cut && LC.cta);
  const RL = await p.eval(`(()=>{const e=${card("Résumé trop long")}; return {cta:!!e.querySelector(".report-cta"), note:!!e.querySelector(".report-note")}})()`);
  check(name + " : résumé trop long = bouton vers le texte intégral", RL.cta && RL.note);
  const compact = await p.eval(`(()=>{const e=${card("Conclusion trop longue")}; e.scrollIntoView({block:"start"}); const c=e.querySelector(".report-cta").getBoundingClientRect(); return {length:e.querySelector(".report-conclusion-text").textContent.length,bottom:c.bottom,viewport:innerHeight}})()`);
  check(name + " : conclusion longue compacte et bouton visible sans défilement dans la carte", compact.length <= 302 && compact.bottom <= compact.viewport, JSON.stringify(compact));
  const SE = await p.eval(`(()=>{const e=${card("Sans conclusion annoncée")}; return {label:e.querySelector(".report-label").textContent, cta:!!e.querySelector(".report-cta")}})()`);
  check(name + " : sans conclusion annoncée = « Début du compte rendu » + bouton", SE.label === "Début du compte rendu" && SE.cta);
  // les fiches des cas limites montrent le texte INTÉGRAL
  const full = async t => { await p.eval(`${card(t)}.querySelector(".report-cta").click()`); await sleep(1300); const r = await p.eval(`document.querySelector("#report-main .report-full").textContent`); await p.eval(`document.getElementById("close-card").click()`); await sleep(250); return r; };
  check(name + " : fiche conclusion longue = fin de la conclusion + début d'origine", /FIN-CONCLUSION-LONGUE/.test(await full("Conclusion trop longue")));
  check(name + " : fiche résumé long = fin du résumé", /FIN-RESUME-LONG/.test(await full("Résumé trop long")));
  check(name + " : fiche sans étiquette = premier paragraphe + fin", /^Premier paragraphe sans étiquette[\s\S]*FIN-SANS-ETIQUETTE/.test(await full("Sans conclusion annoncée")));
  await p.eval(`${card("Titre et conclusion courts")}.querySelector(".notice-open").click()`); await sleep(1300);
  check(name + " : rapport court avec H1 = la fiche garde le titre et la conclusion d'origine", await p.eval(`/Titre original du fichier[\\s\\S]*Conclusion : terminé\\./.test(document.querySelector("#report-main .report-full").textContent)`));
  await p.eval(`document.getElementById("close-card").click()`); await sleep(250);
  // bouton -> fiche
  await p.eval(`${card("Rapport long")}.querySelector(".report-cta").click()`); await sleep(1800);
  const F = await p.eval(`(()=>{const d=document.getElementById("card-dialog"); const m=document.getElementById("report-main"); const full=m.querySelector(".report-full"); const dr=d.getBoundingClientRect(); const mr=m.getBoundingClientRect(); const br=document.querySelector("#card-detail .report-brief:not(.report-tech)"); const tech=document.getElementById("report-tech");
    return {open:d.open, scrollTop:d.scrollTop, mainTop:mr.top-dr.top, h2:full.querySelectorAll("h2").length, tables:full.querySelectorAll("table").length, th:full.querySelector("th")&&full.querySelector("th").textContent, link:!!full.querySelector('a[href^="https://exemple.invalid"]'), fin:/FIN-DU-RAPPORT-SYNTHETIQUE/.test(full.textContent), size:full.textContent.length, concl:m.querySelector(".report-conclusion-text").textContent.slice(0,60), brief:!!br&&!br.open, tech:!!tech&&!tech.open, bodyHidden:document.getElementById("detail-body").hidden, h1:/Titre H1 du fichier/.test(full.textContent), debut:/Conclusion\\. On garde/.test(full.textContent), finPleine:/FIN-DU-RAPPORT-SYNTHETIQUE/.test(full.textContent), overflowX:getComputedStyle(full.querySelector(".md-table")).overflowX, kicker:m.querySelector(".report-kicker").textContent, tableOverflowOk:Array.from(full.querySelectorAll(".md-table")).every(x=>x.scrollWidth>=x.clientWidth) , pageOverflow:document.documentElement.scrollWidth>innerWidth, dlgOverflow:d.scrollWidth>d.clientWidth+1, dossierInTech:!!tech.querySelector("#pilotage-dossier"), dossierVisible:document.getElementById("pilotage-dossier").checkVisibility({contentVisibilityAuto:true,visibilityProperty:true})}})()`);
  console.log(JSON.stringify(F));
  check(name + " : fiche ouverte sur le compte rendu (haut de fiche)", F.open && F.scrollTop === 0 && F.mainTop < 140 && F.kicker === "Compte rendu" && /^On garde/.test(F.concl));
  check(name + " : texte complet rendu (titres, tableau, lien) jusqu'à la fin", F.h2 >= 2 && F.tables === 1 && F.th === "Pièce" && F.link && F.fin && F.size > 2500, String(F.size));
  check(name + " : le texte intégral garde son titre H1 et sa conclusion d'origine ; tableau défilable", F.h1 && F.debut && F.finPleine && F.overflowX === "auto");
  check(name + " : brief et suivi technique repliés, secondaires", F.brief && F.tech && F.bodyHidden && F.dossierInTech && !F.dossierVisible);
  check(name + " : pas de débordement horizontal", !F.pageOverflow && !F.dlgOverflow);
  await p.shot(`${OUT}/${name}-2-fiche-haut.png`);
  await p.eval(`document.getElementById("report-main").querySelector(".md-table").scrollIntoView({block:"center"})`); await sleep(400);
  await p.shot(`${OUT}/${name}-3-fiche-tableau.png`);
  // disposition : carte terminée -> carte en cours (disposition d'origine) -> carte terminée
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`openCard("t_0badc0de")`); await sleep(1300);
  const N = await p.eval(`(()=>{const body=document.getElementById("detail-body"); const prev=[body.previousElementSibling&&body.previousElementSibling.id, body.previousElementSibling&&body.previousElementSibling.previousElementSibling&&body.previousElementSibling.previousElementSibling.id]; return {main:!!document.getElementById("report-main"), tech:!!document.getElementById("report-tech"), bodyShown:!body.hidden&&/Corps de la carte de test/.test(body.textContent), cls:document.getElementById("card-dialog").classList.contains("has-report"), prev, dossierVisible:document.getElementById("pilotage-dossier").checkVisibility()}})()`);
  check(name + " : carte en cours = disposition d'origine (brief affiché, pas de bloc compte rendu)", !N.main && !N.tech && N.bodyShown && !N.cls && N.dossierVisible && N.prev.includes("pilotage-dossier") && N.prev.includes("project-log"), JSON.stringify(N));
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`openCard("t_a0000001")`); await sleep(1300);
  check(name + " : réouverture d'une carte terminée = compte rendu de nouveau au premier plan", await p.eval(`!!document.querySelector("#report-main .report-full") && !!document.getElementById("report-tech").querySelector("#project-log") && document.getElementById("detail-body").hidden`));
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
