// Décisions d'un compte rendu : répondre DANS la fiche (Oui / Non / texte libre), carte terminée jamais relancée.
// Banc : python3 sandbox_decisions.py 8731 → GONA=http://127.0.0.1:8731 WD=<dossier affiché> node comptes_rendus_decisions_e2e.mjs <sortie>
// VP=desktop|mobile (un banc neuf par viewport). Aucune donnée réelle : faux `hermes`, faux Kanban, lot À toi jetable.
import { launch, newPage, sleep } from "./cdp.mjs";
import fs from "node:fs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, WD = process.env.WD, TOKEN = process.env.TOKEN || "sandbox-token";
const CTL = new URL(BASE).port * 1 + 1;
const FIX = JSON.parse(fs.readFileSync(new URL("./fixtures_decisions.json", import.meta.url), "utf8"));
const name = process.env.VP || "desktop", mobile = name === "mobile";
const vp = mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9361 + (mobile ? 1 : 0)); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const ctl = (o) => fetch("http://127.0.0.1:" + CTL + "/", { method: "POST", body: JSON.stringify(o) });
const H = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1", "X-MC-Token": TOKEN };
const post = async (body) => { const r = await fetch(BASE + "/api/report/answer", { method: "POST", headers: H, body: JSON.stringify(body) }); return { s: r.status, d: await r.json() }; };
const show = async (id) => (await (await fetch(BASE + "/api/kanban/show?id=" + id, { headers: H })).json()).task;
const comments = () => fs.existsSync(WD + "/fake.log") ? fs.readFileSync(WD + "/fake.log", "utf8").trim().split("\n").filter(Boolean).map(l => JSON.parse(l)).filter(a => a[0] === "comment" || a.includes("comment")) : [];
const journal = () => fs.existsSync(WD + "/decisions.jsonl") ? fs.readFileSync(WD + "/decisions.jsonl", "utf8").trim().split("\n").filter(Boolean).map(l => JSON.parse(l)) : [];
try {
  for (const [id, t, k] of [["t_aaaa0001", "Devis pub (banc)", "A"], ["t_bbbb0002", "Audit sans décision (banc)", "B"], ["t_cccc0003", "TikTok (banc, oui acquis)", "C"]])
    await ctl({ op: "card", id, title: t, result: FIX[k], summary: "Résumé " + t });
  await sleep(7000);   // le fil lit les événements
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  const openView = async view => { if (mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(800); };
  await openView("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  check(name + " : tuile A présente", await p.waitFor(`!!document.querySelector('#reports-list [data-task="t_aaaa0001"]')`, 12000));
  const chipA = await p.eval(`(document.querySelector('#reports-list [data-task="t_aaaa0001"] .report-decide')||{}).textContent`);
  check(name + " : tuile A annonce « 4 décisions à prendre »", /4 décisions à prendre/.test(chipA || ""), chipA);
  check(name + " : rapport sans décision (B) sans bouton de réponse", await p.eval(`!!document.querySelector('#reports-list [data-task="t_bbbb0002"]') && !document.querySelector('#reports-list [data-task="t_bbbb0002"] .report-decide')`));
  const chipC = await p.eval(`(document.querySelector('#reports-list [data-task="t_cccc0003"] .report-decide')||{}).textContent`);
  check(name + " : tuile C = décisions prises", /Décisions prises/.test(chipC || ""), chipC);
  // ouvrir la fiche depuis la pastille : on arrive sur les décisions
  await p.eval(`document.querySelector('#reports-list [data-task="t_aaaa0001"] .report-decide').click()`); await sleep(1500);
  check(name + " : fiche ouverte sur le bloc de décisions", await p.eval(`(()=>{const r=document.getElementById("report-decisions"); if(!r) return false; const x=r.getBoundingClientRect(); return x.top < innerHeight && x.bottom > 0})()`));
  check(name + " : 4 décisions, titre « 4 décisions à prendre »", await p.eval(`document.querySelectorAll("#report-decisions .rd-item").length===4 && /4 décisions à prendre/.test(document.querySelector("#report-decisions .rd-title").textContent)`));
  const geo = await p.eval(`(()=>{const out=[];for(const e of document.querySelectorAll("#report-decisions .rd-btn")){const r=e.getBoundingClientRect();out.push({t:e.textContent.slice(0,12),r:Math.round(r.right),l:Math.round(r.left),h:Math.round(r.height)})}return {w:innerWidth,out}})()`);
  check(name + " : boutons dans l'écran et ≥ 44 px", geo.out.length >= 8 && geo.out.every(x => x.r <= geo.w && x.l >= 0 && x.h >= 44), JSON.stringify(geo.out.slice(0, 3)));
  check(name + " : question ouverte sans Oui/Non", await p.eval(`(()=>{const it=document.querySelectorAll("#report-decisions .rd-item")[2]; return !it.querySelector(".gate-yes") && /Répondre/.test(it.textContent)})()`));
  check(name + " : recommandation affichée sur le bon bouton", await p.eval(`!!document.querySelector('#report-decisions .rd-item .gate-yes.reco') && !!document.querySelectorAll('#report-decisions .rd-item')[1].querySelector('.gate-no.reco')`));
  await p.shot(`${OUT}/${name}-decisions-ouvertes.png`);
  const before = comments().length;
  // 1) Oui
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[0].querySelector(".gate-yes").click()`);
  check(name + " : Oui → réponse affichée", await p.waitFor(`/✔ Oui/.test(document.querySelectorAll("#report-decisions .rd-item")[0].textContent) && /Transmis/.test(document.querySelectorAll("#report-decisions .rd-item")[0].textContent)`, 8000));
  // 2) Non
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[1].querySelector(".gate-no").click()`);
  check(name + " : Non → réponse affichée", await p.waitFor(`/✖ Non/.test(document.querySelectorAll("#report-decisions .rd-item")[1].textContent)`, 8000));
  // 3) texte libre sur la question ouverte
  await p.eval(`(()=>{const it=document.querySelectorAll("#report-decisions .rd-item")[2]; it.querySelector(".rd-actions .btn").click()})()`);
  await sleep(300);
  check(name + " : « Répondre… » ouvre la zone de texte", await p.eval(`!document.querySelectorAll("#report-decisions .rd-item")[2].querySelector(".rd-free").hidden`));
  await p.eval(`(()=>{const it=document.querySelectorAll("#report-decisions .rd-item")[2]; const t=it.querySelector("textarea"); t.value="« L'IA en 30 secondes » après les publications en cours"; t.dispatchEvent(new Event("input",{bubbles:true})); it.querySelector(".rd-free").requestSubmit()})()`);
  check(name + " : réponse libre enregistrée", await p.waitFor(`/✎/.test(document.querySelectorAll("#report-decisions .rd-item")[2].textContent)`, 8000));
  // 4) question déjà ouverte dans À toi : routée vers le lot (une seule réponse)
  check(name + " : la question du lot À toi est signalée", await p.eval(`/aussi dans « À toi »/.test(document.querySelectorAll("#report-decisions .rd-item")[3].textContent)`));
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[3].querySelector(".gate-yes").click()`);
  check(name + " : réponse routée vers À toi", await p.waitFor(`/✔ Oui/.test(document.querySelectorAll("#report-decisions .rd-item")[3].textContent)`, 8000));
  check(name + " : titre « Décisions prises ✔ »", await p.eval(`/Décisions prises/.test(document.querySelector("#report-decisions .rd-title").textContent)`));
  await p.shot(`${OUT}/${name}-decisions-repondues.png`);
  // effets serveur
  const cm = comments().filter(a => JSON.stringify(a).includes("t_aaaa0001"));
  check(name + " : 3 commentaires posés sur la carte (le lot À toi a posé le sien à part)", cm.length - before >= 3 && JSON.stringify(cm).includes("OUI") && JSON.stringify(cm).includes("NON") && JSON.stringify(cm).includes("L'IA en 30 secondes"), String(cm.length));
  check(name + " : journal des décisions (3 fiche + 1 À toi)", journal().filter(j => j.card === "t_aaaa0001").length === 4, JSON.stringify(journal().map(j => j.type)));
  const t = await show("t_aaaa0001");
  check(name + " : la carte reste terminée", t.status === "done" && t.report.decisions.open === 0);
  const ev = (await (await fetch(BASE + "/api/kanban/list", { headers: H })).json()).tasks.find(x => x.id === "t_aaaa0001");
  check(name + " : aucun nouvel essai ni reprise", ev && ev.status === "done");
  // doublon : même réponse rejouée
  const k0 = t.report.decisions.items[0].key;
  const again = await post({ task: "t_aaaa0001", key: k0, choice: "oui" });
  check(name + " : réponse rejouée = doublon sans nouveau commentaire", again.d.duplicate === true && comments().filter(a => JSON.stringify(a).includes("t_aaaa0001")).length === cm.length);
  const bad = await post({ task: "t_aaaa0001", key: "0123456789", choice: "oui" });
  check(name + " : décision inconnue refusée", bad.s === 400);
  const bad2 = await post({ task: "t_bbbb0002", key: k0, choice: "oui" });
  check(name + " : rapport sans décision refuse toute réponse", bad2.s === 400);
  // persistance : rechargement complet, autre page
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  await p.eval(`openCard("t_aaaa0001")`); await sleep(1500);
  check(name + " : après rechargement, 4 réponses toujours là", await p.eval(`document.querySelectorAll("#report-decisions .rd-chip").length===4 && /Décisions prises/.test(document.querySelector("#report-decisions .rd-title").textContent)`));
  // modification
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[0].querySelector(".rd-mod").click()`); await sleep(200);
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[0].querySelector(".gate-no").click()`);
  check(name + " : modification Oui → Non", await p.waitFor(`/✖ Non/.test(document.querySelectorAll("#report-decisions .rd-item")[0].textContent)`, 8000));
  check(name + " : commentaire de remplacement", JSON.stringify(comments()).includes("remplace"));
  // note libre
  await p.eval(`(()=>{const d=document.querySelector("#report-decisions .rd-more"); d.open=true; const t=d.querySelector("textarea"); t.value="Ajoute aussi un sujet philosophie."; d.querySelector("form").requestSubmit()})()`);
  check(name + " : précision libre enregistrée", await p.waitFor(`/Ajoute aussi un sujet philosophie/.test(document.querySelector("#report-decisions .rd-more").textContent)`, 8000));
  await p.shot(`${OUT}/${name}-decisions-modifiees.png`);
  // carte C : trois oui acquis, rien à redemander
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`openCard("t_cccc0003")`); await sleep(1500);
  const c = await p.eval(`({n:document.querySelectorAll("#report-decisions .rd-chip-oui").length, title:document.querySelector("#report-decisions .rd-title").textContent, acquis:/acquis/.test(document.querySelector("#report-decisions").textContent), actions:[...document.querySelectorAll("#report-decisions .rd-actions")].every(a=>a.hidden)})`);
  check(name + " : carte TikTok = trois oui acquis, rien à redemander", c.n === 3 && /Décisions prises/.test(c.title) && c.acquis && c.actions, JSON.stringify(c));
  await p.shot(`${OUT}/${name}-tiktok-acquis.png`);
  // rapport sans décision : aucune zone de réponse
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await p.eval(`openCard("t_bbbb0002")`); await sleep(1200);
  check(name + " : rapport texte sans décision = rapport texte (pas de bloc)", await p.eval(`!document.getElementById("report-decisions") && /Pourquoi le ressort/.test(document.getElementById("report-main").textContent)`));
  // fil : accusés, sans doublon
  await p.eval(`document.getElementById("close-card").click()`); await sleep(300);
  await openView("chat"); await sleep(1500);
  const acc = await p.eval(`(document.body.innerText.match(/Décision transmise/g)||[]).length`);
  check(name + " : accusés dans le fil (un par réponse, sans doublon)", acc === 6, String(acc));
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
