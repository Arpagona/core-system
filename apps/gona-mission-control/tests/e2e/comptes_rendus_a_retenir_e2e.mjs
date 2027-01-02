// Comptes rendus — « À retenir » en tête, aération, détails repliés, gros bouton Répondre + contexte agent (banc isolé).
// Données 100 % synthétiques, inspirées des cas réels t_cd215037 / t_c178d302 (résumé tronqué, faits en tête).
// Usage : GONA=http://127.0.0.1:8769 CTL=http://127.0.0.1:8770 node comptes_rendus_a_retenir_e2e.mjs <dossier> ; VP=desktop|mobile
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA || "http://127.0.0.1:8769", CTL = process.env.CTL || "http://127.0.0.1:8770";
const name = process.env.VP || "desktop";
const mobile = name === "mobile", vp = mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const inputs = async () => (await fetch(CTL)).json();
const b = await launch(9381 + (mobile ? 1 : 0));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };

const CD_TITLE = "Révoquer les accès SSH et VPN (banc)";
const AT_TITLE = "Bilan Atlas (banc)";
const EX_TITLE = "Brouillons Ymail (banc)";
const NR_TITLE = "Compte rendu sans décision (banc)";
const CD_FULL = "RAPPORT COMPLET — Révoquer les accès SSH et VPN (banc)\n\n"
  + "Décision Thibaud : révoquer Maël, garder les données.\n\n"
  + "## Résultat\n\nMaël : accès SSH et VPN révoqués sur agentcore-dev, clé retirée, mot de passe verrouillé. Données conservées.\n\n"
  + "## Ce qui reste\n\nComptes web restés actifs : à traiter par décision séparée si la règle « GitHub exclusivement » doit couvrir le web.\n\n"
  + "## Décisions (oui/non)\n\n- Faut-il étendre la règle au web ? Oui/Non\n\n"
  + "## Détails\n\n- Pair WireGuard 10.68.100.2 supprimé\n- Clé SSH retirée\n- Aucune session active\n\nFIN-DETAILS-CD215";
const CD_SUMMARY = "Accès SSH/VPN de Maël révoqués sur agentcore-dev (pair WireGuard supprimé, clé SSH retirée, mot de passe verrouillé, shell nologin, sudo retiré, aucune session active), données conservées. Comptes web et GitHub non traités par cette révocation. Administrat";
const AT_SUMMARY = "Atlas hôte Proxmox sain (PVE 9.2.25, 118 paquets en retard dont 41 sécurité). Diagnostic seul : sauvegarde absente et redémarrage requis.";
const AT_FULL = "RAPPORT COMPLET — Bilan Proxmox Atlas (banc)\n\n"
  + "Atlas hôte Proxmox sain : 118 paquets en retard (41 sécurité), aucune perte de données.\n"
  + "Diagnostic seul ; sauvegarde absente et redémarrage requis.\n\n"
  + "## Action recommandée\n\n1. Sauvegarder la VM 100 avant toute mise à jour.\n2. Appliquer les mises à jour puis redémarrer.\n3. Décider du sort des résidus.\n\n"
  + "## Détails\n\n- PVE 9.2.25 → 9.3.1\n- noyau 7.0.14-28 → 7.0.14-36\n\nFIN-DETAILS-ATLAS";
const EX_RESULT = "## À retenir\n- Résultat : TROIS-BROUILLONS dans Ymail, aucun envoi.\n- Impact : Thibaud relit avant envoi.\n- Recommandation : vérifier les destinataires.\n\n"
  + "## Détails\n\nContenu technique complet des trois brouillons, expéditeur Ymail, originaux archivés. "
  + "Ligne de détail synthétique pour montrer que le compte rendu complet reste intégralement accessible. ".repeat(4) + " FIN-EXPLICIT-COMPLET";
const NR_RESULT = "Tout le travail est livré : trois fichiers sont rangés dans le dossier prévu. Aucune décision n'est demandée, rien d'autre à faire de ton côté.";

try {
  await sleep(6500);   // premier passage du lecteur : curseurs posés avant les événements du test
  await ctl({ op: "card", id: "t_cd215037", title: CD_TITLE, body: "Brief CD215 secondaire, jamais en tête.", summary: CD_SUMMARY, result: CD_FULL });
  await ctl({ op: "card", id: "t_c178d302", title: AT_TITLE, body: "Brief Atlas secondaire.", summary: AT_SUMMARY, result: AT_FULL });
  await ctl({ op: "card", id: "t_e0000001", title: EX_TITLE, body: "Brief Ymail secondaire.", summary: "Résumé de clôture séparé, moins utile que la section explicite.", result: EX_RESULT });
  await ctl({ op: "card", id: "t_e0000002", title: NR_TITLE, body: "Brief sans décision.", summary: "", result: NR_RESULT });
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  const open = async view => { if (mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(700); };
  await open("reports");
  check(name + " : les 4 comptes rendus synthétiques sont là", await p.waitFor(`["${CD_TITLE}","${AT_TITLE}","${EX_TITLE}","${NR_TITLE}"].every(t=>Array.from(document.querySelectorAll("#reports-list .report")).some(e=>e.textContent.includes(t)))`, 20000));
  const cardJs = t => `Array.from(document.querySelectorAll("#reports-list .report")).find(e=>e.textContent.includes(${JSON.stringify(t)}))`;

  // 1. « À retenir » en tête, faits réels, jamais le titre/date ; hiérarchie et aération
  const CD = await p.eval(`(()=>{const e=${cardJs(CD_TITLE)}; const pts=[...e.querySelectorAll(".report-a-retenir .report-point")].map(x=>({label:x.querySelector(".report-point-label")?.textContent||"",text:x.querySelector(".report-point-text").textContent})); const rep=e.querySelector(".report-reply"), cta=e.querySelector(".report-cta"); const rr=rep.getBoundingClientRect(); const cr=e.getBoundingClientRect(); const box=e.querySelector(".report-a-retenir").getBoundingClientRect(); const row=e.querySelector(".report-actions").getBoundingClientRect(); return {pts, title:e.querySelector(".report-title").textContent, reply:rep.textContent, replyH:rr.height, replyW:rr.width, cardW:cr.width, arW:box.width, arBeforeReply:box.bottom<=row.top+2, cta:!!cta, decide:!!e.querySelector(".report-decide"), note:!!e.querySelector(".report-note")}})()`);
  const cdText = CD.pts.map(p => p.text).join(" | ");
  check(name + " : CD215 « À retenir » porte les faits (pas titre ni date, pas le résumé coupé)", /Accès SSH\/VPN de Maël révoqués/.test(cdText) && /Comptes web/.test(cdText) && !/Administrat/.test(cdText) && !/23\/12|2026/.test(cdText), cdText.slice(0, 180));
  check(name + " : CD215 libellés lisibles et décision/recommandation calculée", CD.pts[0].label === "Résultat" && CD.pts.some(p => p.label === "Décision") && CD.pts.some(p => p.label === "Impact"), JSON.stringify(CD.pts.map(p => p.label)));
  check(name + " : « À retenir » au-dessus des boutons, gros bouton Répondre pleine largeur", CD.arBeforeReply && CD.reply.includes("Répondre") && CD.replyH >= 52 && CD.replyW > CD.cardW * 0.7, JSON.stringify({h: CD.replyH, w: CD.replyW, cw: CD.cardW}));
  check(name + " : décision existante conservée (pastille) et CTA complet présent", CD.decide && CD.cta);
  const AT = await p.eval(`(()=>{const e=${cardJs(AT_TITLE)}; return {pts:[...e.querySelectorAll(".report-point")].map(x=>({label:x.querySelector(".report-point-label")?.textContent||"",text:x.querySelector(".report-point-text").textContent})), reply:!!e.querySelector(".report-reply"), cta:!!e.querySelector(".report-cta")}})()`);
  check(name + " : Atlas = Résultat / Impact / Recommandation (sauvegarde VM d'abord), sans date", AT.pts.length === 3 && AT.pts[0].label === "Résultat" && AT.pts[1].label === "Impact" && AT.pts[2].label === "Recommandation" && /Sauvegarder la VM 100/.test(AT.pts[2].text) && !/2026/.test(AT.pts.map(p => p.text).join(" ")), JSON.stringify(AT.pts.map(p => p.label)));
  const EX = await p.eval(`(()=>{const e=${cardJs(EX_TITLE)}; return {pts:[...e.querySelectorAll(".report-a-retenir .report-point")].map(x=>({label:x.querySelector(".report-point-label")?.textContent||"",text:x.querySelector(".report-point-text").textContent})), cta:!!e.querySelector(".report-cta"), full:e.textContent.includes("FIN-EXPLICIT-COMPLET")}})()`);
  check(name + " : section « À retenir » explicite respectée telle quelle", EX.pts.length === 3 && EX.pts[0].label === "Résultat" && /TROIS-BROUILLONS/.test(EX.pts[0].text) && EX.pts[2].label === "Recommandation" && EX.cta && !EX.full);
  const NR = await p.eval(`(()=>{const e=${cardJs(NR_TITLE)}; return {labels:[...e.querySelectorAll(".report-point-label")].map(x=>x.textContent), reply:!!e.querySelector(".report-reply"), note:!!e.querySelector(".report-note")}})()`);
  check(name + " : bouton Répondre présent même sans décision", NR.reply && !NR.note && !NR.labels.some(l => /Décision|Recommandation/.test(l)));
  const VIS = await p.eval(`(()=>{const e=${cardJs(CD_TITLE)}; const s=getComputedStyle(e); const a=getComputedStyle(e.querySelector(".report-a-retenir")); const row=getComputedStyle(e.querySelector(".report-actions")); return {pad:s.padding, gap:getComputedStyle(document.getElementById("reports-list")).gap, arPad:a.padding, rowGap:row.gap}})()`);
  check(name + " : liste aérée (padding, entrecartons et boutons espacés)", parseFloat(VIS.pad) >= 16 && parseFloat(VIS.arPad) >= 12 && parseFloat(VIS.gap) >= 14 && parseFloat(VIS.rowGap) >= 8, JSON.stringify(VIS));
  await p.eval(`${cardJs(CD_TITLE)}.scrollIntoView({block:"start"})`); await sleep(400);
  await p.shot(`${OUT}/${name}-1-liste-a-retenir.png`);

  // 2. Fiche : À retenir en tête, détails repliés sans perte, gros bouton Répondre près du résumé
  await p.eval(`${cardJs(CD_TITLE)}.querySelector(".report-cta").click()`); await sleep(1400);
  const F = await p.eval(`(()=>{const main=document.getElementById("report-main"), d=document.getElementById("report-full-details"), full=main.querySelector(".report-full"), rep=main.querySelector(".report-reply"), ar=main.querySelector(".report-a-retenir"), tech=document.getElementById("report-tech"); const rb=rep.getBoundingClientRect(), db=d.getBoundingClientRect(), ab=ar.getBoundingClientRect(); const br=document.querySelector("#card-detail .report-brief"); return {open:document.getElementById("card-dialog").open, pts:main.querySelectorAll(".report-point").length, arBeforeDetails:ab.top<db.top, arText:ar.textContent.slice(0,80), detailsClosed:!!d&&!d.open, fullText:full.textContent, fullVisible:full.checkVisibility(), replyNear:!!rep&&rb.top<db.top+5, replyH:rb.height, briefInTech:!!tech.querySelector(".report-brief"), briefAny:!!br, briefOpen:!!br&&br.open, detailHidden:document.getElementById("detail-body").hidden, decisions:document.querySelectorAll("#report-decisions .rd-item").length, techClosed:!tech.open}})()`);
  check(name + " : fiche ouverte avec « À retenir » avant les détails", F.open && F.pts >= 2 && F.arBeforeDetails && F.arText.startsWith("À retenir"));
  check(name + " : détails techniques repliés et complets (rien perdu)", F.detailsClosed && F.fullText.includes("FIN-DETAILS-CD215") && F.fullText.includes("Pair WireGuard") && !F.fullVisible && F.detailHidden && F.techClosed);
  check(name + " : gros bouton Répondre près du résumé dans la fiche", F.replyNear && F.replyH >= 52);
  check(name + " : décisions conservées dans la fiche + brief replié dans les détails", F.decisions >= 1 && F.briefAny && !F.briefOpen);
  await p.shot(`${OUT}/${name}-2-fiche-a-retenir.png`);
  await p.eval(`document.querySelector("#report-full-details > summary").click()`); await sleep(350);
  const FD = await p.eval(`(()=>{const d=document.getElementById("report-full-details"), f=d.querySelector(".report-full"); return {open:d.open, h:f.getBoundingClientRect().height, txt:f.textContent}})()`);
  check(name + " : le compte rendu complet se déplie intégralement", FD.open && FD.h > 120 && FD.txt.includes("FIN-DETAILS-CD215") && FD.txt.includes("Comptes web restés actifs"));
  await p.eval(`document.getElementById("report-full-details").scrollIntoView({block:"start"})`); await sleep(300);
  await p.shot(`${OUT}/${name}-3-fiche-details-deplies.png`);
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);

  // 3. Répondre depuis la tuile : brouillon conservé, focus saisie, référence visible et annulable, aucun envoi
  await open("chat");
  await p.eval(`(()=>{const t=document.getElementById("text"); t.value="BROUILLON-A-GARDER"; t.dispatchEvent(new Event("input",{bubbles:true})); })()`); await sleep(200);
  const before = await p.eval(`document.querySelectorAll("#log .msg").length`);
  const in0 = (await inputs()).length;
  await open("reports");
  await p.eval(`${cardJs(CD_TITLE)}.querySelector(".report-reply").click()`); await sleep(500);
  const R = await p.eval(`(()=>{const chip=document.getElementById("report-reply-chip"), t=document.getElementById("text"); return {chat:!document.getElementById("view-chat").hidden, draft:t.value, focused:document.activeElement===t, chipHidden:chip.hidden, chipText:chip.textContent, msgs:document.querySelectorAll("#log .msg").length, alert:!!document.getElementById("report-a-retenir-title")}})()`);
  check(name + " : Répondre ouvre le chat, focus dans la saisie, brouillon intact", R.chat && R.draft === "BROUILLON-A-GARDER" && R.focused);
  check(name + " : référence au bon rapport visible près de la saisie (titre + date)", !R.chipHidden && R.chipText.includes(CD_TITLE) && /23\/12|déc|2026/.test(R.chipText), R.chipText);
  check(name + " : aucun envoi ni relance au clic", R.msgs === before && (await inputs()).length === in0);
  await p.shot(`${OUT}/${name}-4-repondre-brouillon.png`);
  await p.eval(`document.getElementById("report-reply-x").click()`); await sleep(300);
  const RX = await p.eval(`(()=>{const chip=document.getElementById("report-reply-chip"), t=document.getElementById("text"); return {hidden:chip.hidden, draft:t.value, focused:document.activeElement===t}})()`);
  check(name + " : référence annulable, brouillon toujours là", RX.hidden && RX.draft === "BROUILLON-A-GARDER" && RX.focused);

  // 4. Envoi de la réponse : GONA reçoit le contexte du bon rapport, sans fuite intercompte
  await open("reports");
  await p.eval(`${cardJs(AT_TITLE)}.querySelector(".report-reply").click()`); await sleep(400);
  await open("chat");
  await p.eval(`(()=>{const t=document.getElementById("text"); t.value="Peux-tu confirmer l'impact pour Atlas ?"; t.dispatchEvent(new Event("input",{bubbles:true})); document.getElementById("chat-form").requestSubmit(); })()`);
  check(name + " : réponse envoyée au chat et traitée par GONA", await p.waitFor(`/Réponse finale unique : Peux-tu confirmer/.test(document.getElementById("log").textContent)`, 20000));
  await sleep(900);
  const ins = await inputs();
  const last = ins[ins.length - 1] || "";
  check(name + " : GONA reçoit le contexte du compte rendu visé (référence, À retenir, extrait)", ins.length === in0 + 1 && last.includes("Bilan Atlas (banc)") && last.includes("Réponse de Thibaud au compte rendu") && last.includes("À retenir :") && last.includes("Sauvegarder la VM 100") && last.includes("Extrait du compte rendu :") && last.includes("FIN-DETAILS-ATLAS"));
  check(name + " : aucun contexte d'un autre compte rendu (pas de fuite)", !last.includes("CD215") && !last.includes("TROIS-BROUILLONS") && !last.includes("BROUILLON-A-GARDER"));
  const SENT = await p.eval(`(()=>{const chip=document.getElementById("report-reply-chip"); const notes=[...document.querySelectorAll("#log .msg-note")].map(x=>x.textContent); const users=[...document.querySelectorAll("#log .msg.user")]; const u=users[users.length-1]; const own=[...u.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join(""); return {chipHidden:chip.hidden, notes:notes.slice(-2), userText:own, ta:document.getElementById("text").value}})()`);
  check(name + " : référence consommée après envoi, bulle = texte de Thibaud seul", SENT.chipHidden && SENT.userText === "Peux-tu confirmer l'impact pour Atlas ?" && SENT.ta === "");
  check(name + " : le fil garde la trace « Réponse au compte rendu »", SENT.notes.some(t => /Réponse au compte rendu « Bilan Atlas/.test(t)), JSON.stringify(SENT.notes));
  await p.shot(`${OUT}/${name}-5-fil-reference-reponse.png`);

  // 5. Répondre depuis la fiche : ouvre le chat, brouillon conservé (autre rapport)
  await p.eval(`(()=>{const t=document.getElementById("text"); t.value="AUTRE-BROUILLON"; t.dispatchEvent(new Event("input",{bubbles:true})); })()`);
  await open("reports");
  await p.eval(`${cardJs(EX_TITLE)}.querySelector(".report-cta").click()`); await sleep(1300);
  await p.eval(`document.querySelector("#report-main .report-reply").click()`); await sleep(500);
  const RF = await p.eval(`(()=>{const dialog=document.getElementById("card-dialog"), chip=document.getElementById("report-reply-chip"), t=document.getElementById("text"); return {closed:!dialog.open, chat:!document.getElementById("view-chat").hidden, draft:t.value, focused:document.activeElement===t, chipHidden:chip.hidden, chip:chip.textContent}})()`);
  check(name + " : Répondre depuis la fiche ferme la fiche, ouvre le chat, garde le brouillon et cite le bon rapport", RF.closed && RF.chat && RF.draft === "AUTRE-BROUILLON" && RF.focused && !RF.chipHidden && RF.chip.includes(EX_TITLE));
  check(name + " : toujours aucun envoi automatique depuis la fiche", (await inputs()).length === in0 + 1);

  // 6. Pagination et décisions toujours en place
  const P = await p.eval(`(()=>({top:!!document.getElementById("reports-pager-top"), prev:!!document.getElementById("reports-prev"), next:!!document.getElementById("reports-next"), page:document.getElementById("reports-page")?.textContent||"", count:document.querySelectorAll("#reports-list .report").length, decide:!!${cardJs(CD_TITLE)}.querySelector(".report-decide")}))()`);
  check(name + " : pagination conservée (commandes en haut et en bas) et moins de 10 fiches par page", P.top && P.prev && P.next && P.count >= 4 && P.count <= 10, JSON.stringify(P));
  check(name + " : pastille de décision toujours liée au compte rendu", P.decide);
  await p.eval(`${cardJs(CD_TITLE)}.scrollIntoView({block:"start"})`); await sleep(300);
  await p.shot(`${OUT}/${name}-6-liste-finale.png`);
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
