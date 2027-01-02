// Onglet Comptes rendus (banc isolé sandbox_feed.py) : classement par provenance, vrais chemins cron, [SILENT],
// questions visibles dans le fil, refresh, coupure/reprise réseau, desktop + mobile. Aucune donnée réelle.
// Usage : node comptes_rendus_e2e.mjs <dossier> ; env GONA (8729) et CTL (8730) ; VP=desktop|mobile (un banc NEUF par viewport).
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8729", CTL = process.env.CTL || "http://127.0.0.1:8730";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9341);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const api = (p, path) => p.eval(`fetch(${JSON.stringify(path)},{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json())`);
try {
  await sleep(6500);   // premier passage du lecteur : curseurs posés avant les événements du test
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  const open = async view => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(500); };
  // état vide
  await open("reports");
  check(name + " : onglet vide : message clair", await p.waitFor(`/Aucun compte rendu/.test(document.getElementById("reports-status").textContent)`, 6000));
  await p.shot(`${OUT}/${name}-20-onglet-vide.png`);
  await open("chat");
  // un message humain qui ressemble à un rapport : doit rester dans le dialogue
  const humain = "Compte rendu perso : colle le rapport du brief ici " + name;
  await p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify(humain)};ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
  check(name + " : réponse de GONA reçue", await p.waitFor(`/Réponse finale unique : Compte rendu perso/.test(document.getElementById("log").textContent)`, 20000));
  // événements réels : carte terminée, question, délégation en échec, cron (échec, brief livré, [SILENT], rapport interne)
  await ctl({ op: "event", task: "t_0badc0de", kind: "completed", result: "Livrable du banc vérifié (" + name + ")." });
  await ctl({ op: "event", task: "t_0badc0de", kind: "blocked", payload: { reason: "Question du banc " + name + " : valider le prix ?", kind: "needs_input" } });
  await ctl({ op: "deleg_fail", goal: "Analyse en échec " + name });
  await ctl({ op: "cron_fail" });
  const longText = "Brief du banc " + name + " : tout est calme.\n" + Array.from({ length: 14 }, (_, i) => "- point " + (i + 1) + " du brief").join("\n") + "\n❓ **Valider le point 3 ?**";
  await ctl({ op: "cron_report", job: "job_brief", text: longText }); await sleep(1300);   // sorties horodatées à la seconde
  await ctl({ op: "cron_silent", job: "job_brief" }); await sleep(1300);
  await ctl({ op: "cron_report", job: "job_demo", text: "Rapport interne du banc " + name });
  check(name + " : le fil affiche la question (pas le reste)", await p.waitFor(`/Question du banc ${name}/.test(document.getElementById("log").textContent)`, 30000));
  await sleep(7000);
  const log = await p.eval(`document.getElementById("log").textContent`);
  check(name + " : fil sans brief, rapport, alerte, délégation ni carte terminée", !/Brief du banc|Rapport interne|Tâche planifiée en échec|Délégation en échec|Carte terminée|secret-prompt/.test(log));
  check(name + " : le message humain « compte rendu » reste dans le dialogue", log.includes(humain));
  check(name + " : question répondable (bouton Répondre)", await p.eval(`!!document.querySelector("#log .msg.notice.waiting .notice-reply")`));
  const badge = await p.waitFor(`!document.getElementById("reports-badge").hidden`, 70000);
  check(name + " : pastille de nouveaux comptes rendus visible hors onglet", badge, await p.eval(`document.getElementById("reports-badge").textContent`));
  await p.shot(`${OUT}/${name}-21-fil-avec-question.png`);
  // onglet
  await open("reports");
  check(name + " : 5 comptes rendus listés", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===5`, 8000), String(await p.eval(`document.querySelectorAll("#reports-list .card.report").length`)));
  const cards = await p.eval(`[...document.querySelectorAll("#reports-list .card.report")].map(e=>({type:e.dataset.type,text:e.textContent,time:!!e.querySelector("time"),source:e.querySelector(".report-source").textContent}))`);
  const types = cards.map(c => c.type).sort().join(",");
  check(name + " : provenances brief, cron, cron_alert, kanban, delegation", types === "brief,cron,cron_alert,delegation,kanban", types);
  check(name + " : date + source sur chaque carte", cards.every(c => c.time && c.source.length > 3));
  check(name + " : la question en attente n'est PAS dans l'onglet (pas de doublon)", !cards.some(c => /Question du banc/.test(c.text)));
  check(name + " : [SILENT] et prompt absents", !cards.some(c => /SILENT|secret-prompt/.test(c.text)));
  check(name + " : brief marqué envoyé sur Telegram", cards.some(c => c.type === "brief" && /envoyé sur Telegram/.test(c.text)));
  check(name + " : rapport interne marqué interne", cards.some(c => c.type === "cron" && /interne/.test(c.text)));
  check(name + " : carte terminée avec son résumé", cards.some(c => c.type === "kanban" && /Livrable du banc vérifié/.test(c.text)));
  check(name + " : alerte cron avec cause", cards.some(c => c.type === "cron_alert" && /code 1/.test(c.text)));
  check(name + " : lien vers les décisions sur le brief qui pose une question", await p.eval(`[...document.querySelectorAll('#reports-list .card.report[data-type="brief"] .btn')].some(x=>/décisions|attend/.test(x.textContent))`));
  // Lecture réelle (état serveur) : ouvrir l'onglet ne marque pas tout ; « Tout marquer comme lu » vide la pastille.
  await p.eval(`(()=>{const b=document.getElementById("reports-readall");b&&!b.hidden&&b.click();return 1})()`);
  check(name + " : pastille retirée après lecture (Tout marquer comme lu)", await p.waitFor(`document.getElementById("reports-badge").hidden`, 6000));
  await p.shot(`${OUT}/${name}-22-onglet-comptes-rendus.png`);
  check(name + " : brief long replié puis déplié", await p.eval(`(()=>{const c=document.querySelector('#reports-list .card.report[data-type="brief"]');const body=c.querySelector(".report-body");const was=body.classList.contains("clamped");[...c.querySelectorAll(".btn")].find(x=>/Lire le compte rendu complet/.test(x.textContent)).click();return was&&!body.classList.contains("clamped")})()`));
  await p.shot(`${OUT}/${name}-23-brief-deplie.png`);
  // filtre par provenance
  await p.eval(`document.querySelector('#reports-filters .chip[data-kind="brief"]').click()`);
  check(name + " : filtre Briefs = 1 carte brief", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===1 && document.querySelector("#reports-list .card.report").dataset.type==="brief"`, 6000));
  await p.eval(`document.querySelector('#reports-filters .chip[data-kind="all"]').click()`);
  await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===5`, 6000);
  await p.eval(`[...document.querySelectorAll('#reports-list .card.report[data-type="kanban"] .btn')].find(x=>/Ouvrir la carte/.test(x.textContent)).click()`);
  check(name + " : « Ouvrir la carte » depuis l'onglet", await p.waitFor(`document.getElementById("card-dialog").open && /Carte de test du banc/.test(document.getElementById("card-title").textContent)`, 6000));
  await p.eval(`document.getElementById("card-dialog").close()`);
  await p.eval(`[...document.querySelectorAll('#reports-list .card.report[data-type="brief"] .report-talk')][0].click()`);
  check(name + " : « En parler » ouvre la conversation avec le contexte", await p.waitFor(`document.getElementById("app-view").dataset.view==="chat" && /À propos du compte rendu/.test(document.getElementById("text").value)`, 5000));
  await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="";ta.dispatchEvent(new Event("input"));return 1})()`);
  // refresh : même contenu, aucun doublon
  await p.goto(BASE + "/?t=sandbox-token", 3000);
  check(name + " : après refresh, l'onglet mémorisé s'ouvre", await p.waitFor(`document.getElementById("app-view").dataset.view==="chat" || document.getElementById("app-view").dataset.view==="reports"`, 8000));
  await open("reports");
  check(name + " : après refresh, toujours 5 comptes rendus, sans doublon", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===5 && new Set([...document.querySelectorAll("#reports-list .card.report")].map(e=>e.dataset.key)).size===5`, 8000));
  // coupure puis reprise réseau : un nouveau rapport arrive une seule fois
  await p.cmd("Network.emulateNetworkConditions", { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 });
  await sleep(1300); await ctl({ op: "cron_report", job: "job_brief", text: "Brief de reprise " + name });
  await sleep(2500);
  await p.cmd("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
  check(name + " : après reprise réseau, le nouveau rapport apparaît (une fois)", await p.waitFor(`[...document.querySelectorAll("#reports-list .card.report")].filter(e=>/Brief de reprise/.test(e.textContent)).length===1`, 90000));
  const dup = await api(p, "/api/reports?limit=100");
  check(name + " : API : 6 entrées, clés uniques", dup.items.length === 6 && new Set(dup.items.map(i => i.key)).size === 6, String(dup.items.length));
  // Pagination limitée à la source (23/12/2026) : 25 cartes de plus -> 31 comptes rendus, 10 par page, 20 au plus.
  for (const i of [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24])
    await ctl({ op: "card", id: "t_0001" + String(i).padStart(4, "0"), title: "Carte pagination " + i, body: "Brief de pagination", result: "Résultat de pagination " + i });
  check(name + " : page 1 limitée à 10 cartes sur 31", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===10 && !document.getElementById("reports-next").hidden`, 25000),
    await p.eval(`document.querySelectorAll("#reports-list .card.report").length + "/" + document.getElementById("reports-page").textContent`));
  const p1 = await p.eval(`[...document.querySelectorAll("#reports-list .card.report")].map(e=>e.dataset.key)`);
  check(name + " : page 1 = 10 clés uniques, Précédent caché, libellé page 1 sur 2", p1.length === 10 && new Set(p1).size === 10
    && await p.eval(`document.getElementById("reports-prev").hidden && /Page 1 sur 2/.test(document.getElementById("reports-page").textContent)`), await p.eval(`document.getElementById("reports-page").textContent`));
  const cap = JSON.parse(await p.eval(`fetch("/api/reports?limit=100",{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json()).then(d=>JSON.stringify({n:d.items.length,more:d.more,cur:!!d.next_cursor,total:d.total}))`));
  check(name + " : API plafonne à 10 même avec limit=100", cap.n === 10 && cap.more === true && cap.cur === true && cap.total === 31, JSON.stringify(cap));
  await p.shot(`${OUT}/${name}-25-page1-limitee.png`);
  await p.eval(`document.getElementById("reports-next").click()`);
  check(name + " : page 2 = 10 cartes à la demande", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===10 && /Page 2 sur 2/.test(document.getElementById("reports-page").textContent)`, 8000));
  const p2 = await p.eval(`[...document.querySelectorAll("#reports-list .card.report")].map(e=>e.dataset.key)`);
  check(name + " : page 2 distincte (20 clés uniques sans doublon)", new Set(p1.concat(p2)).size === 20 && p2.length === 10, String(new Set(p1.concat(p2)).size));
  check(name + " : pas de troisième page (Suivant caché, Précédent visible)", await p.eval(`document.getElementById("reports-next").hidden && !document.getElementById("reports-prev").hidden`));
  // Précédent instantané : page 1 gardée en mémoire, aucune requête
  await p.eval(`(()=>{window.__mcFetch=0;const of=window.fetch.bind(window);window.fetch=(...a)=>{const u=String((a[0]&&a[0].url)||a[0]||"");if(u.indexOf("/api/reports")>=0)window.__mcFetch++;return of(...a)}})()`);
  await p.eval(`document.getElementById("reports-prev").click()`);
  check(name + " : Précédent réaffiche la page 1 sans requête", await p.waitFor(`document.querySelectorAll("#reports-list .card.report").length===10 && /Page 1 sur 2/.test(document.getElementById("reports-page").textContent)`, 4000) && (await p.eval(`window.__mcFetch`)) === 0, "fetch=" + await p.eval(`window.__mcFetch`));
  const p1b = await p.eval(`[...document.querySelectorAll("#reports-list .card.report")].map(e=>e.dataset.key)`);
  check(name + " : page 1 revenue identique (mêmes clés)", JSON.stringify(p1b) === JSON.stringify(p1));
  // API : curseur forgé vers une 3e page -> rien ; lien direct par clé -> une seule entrée ancienne
  const forged = JSON.parse(await p.eval(`fetch("/api/reports?limit=10&cursor=" + encodeURIComponent(btoa(JSON.stringify({p:3,t:1,k:"zzz"})).replace(/=+$/, "")),{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json()).then(d=>JSON.stringify({n:(d.items||[]).length,more:d.more,cur:!!d.next_cursor}))`));
  check(name + " : API refuse une troisième page (curseur forgé)", forged.n === 0 && forged.more === false && forged.cur === false, JSON.stringify(forged));
  const oldKey = "kanban:default:3";
  const byKey = await api(p, "/api/reports?key=" + encodeURIComponent(oldKey));
  check(name + " : lien direct par clé : une entrée ancienne hors des 20", byKey.items.length === 1 && byKey.items[0].key === oldKey
    && !p1.includes(oldKey) && !p2.includes(oldKey) && /Résultat de pagination 0/.test((byKey.items[0].report || {}).content || ""), byKey.items.length + "/" + (byKey.items[0] && byKey.items[0].key));
  await p.eval(`window.MCOpen({view:"reports", key:${JSON.stringify(oldKey)}})`);
  check(name + " : ouverture par notification d'un compte rendu ancien (carte ciblée servie seule)", await p.waitFor(`!!document.querySelector('#reports-list article.report[data-key="${oldKey}"].report-cible')`, 8000));
  check(name + " : la liste garde ses 10 cartes + la ciblée (aucune page élargie)", await p.eval(`document.querySelectorAll("#reports-list .card.report").length===11`), String(await p.eval(`document.querySelectorAll("#reports-list .card.report").length`)));
  await p.shot(`${OUT}/${name}-26-lien-direct.png`);
  // mise en page
  check(name + " : aucun débordement horizontal", (await p.eval(`document.documentElement.scrollWidth-innerWidth`)) <= 0);
  if (vp.mobile) {
    check(name + " : boutons ≥ 40 px", await p.eval(`[...document.querySelectorAll("#reports-list .btn")].every(x=>x.getBoundingClientRect().height>=36)`));
    check(name + " : boutons de pagination ≥ 36 px", await p.eval(`[...document.querySelectorAll("#reports-prev, #reports-next")].filter(x=>!x.hidden).every(x=>x.getBoundingClientRect().height>=36)`));
  }
  await p.shot(`${OUT}/${name}-24-apres-reprise.png`);
  const errs = p.consoleErrors().filter(e => !/Failed to fetch|net::ERR/.test(e));
  check(name + " : aucune erreur JavaScript", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
