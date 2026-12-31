// Jalons utiles dans le fil + fiche vivante (banc isolé sandbox_tasks.py, GONA_MC_GROUP_S=4).
// Usage : GONA=http://127.0.0.1:8745 CTL=http://127.0.0.1:8746 node tests/e2e/jalons_e2e.mjs <dossier_captures>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8745", CTL = process.env.CTL || "http://127.0.0.1:8746";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const H = { "X-MC-Token": "sandbox-token", "X-Gona": "1", "Content-Type": "application/json" };
const api = async (p, body) => (await fetch(BASE + p, body ? { method: "POST", headers: H, body: JSON.stringify(body) } : { headers: H })).json();
const send = (p, text) => p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify(text)};ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const b = await launch(9345);
try {
  await sleep(6500);
  const p = await newPage(b.port, { width: 1440, height: 940 });
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  check("appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  await send(p, "lance: Banc Mistral sur B70");
  let task = null;
  for (let i = 0; i < 80 && !task; i++) {
    await sleep(500);
    task = ((await api("/api/tasks")).tasks || []).find(t => t.title.includes("Banc Mistral"));
  }
  check("tâche liée au fil créée", !!task, task && task.task);
  const tid = task.task;
  // Carte au travail sans pid (cas réel du répartiteur) : la pastille dit « en cours », jamais « signal perdu ».
  await ctl({ op: "card", task: tid, status: "running", nopid: true });
  await ctl({ op: "plan", task: tid, steps: [["Contrôler les téléchargements", false], ["Lancer le banc", false], ["Comparer les temps de réponse", false]], next: "Contrôler les téléchargements" });
  check("pastille en cours sans pid, plan lisible",
    await p.waitFor(`[...document.querySelectorAll('#log .task-pill')].some(e=>e.dataset.task===${JSON.stringify(tid)} && /en cours/.test(e.textContent) && /Contrôler les téléchargements/.test(e.textContent) && !/signal perdu/.test(e.textContent))`, 20000));
  await sleep(7000);   // une passe de tick pose la référence (aucun rejeu de l'historique)
  check("aucun jalon avant le premier résultat", !(await p.eval(`[...document.querySelectorAll('#log .msg.notice')].some(e=>/Premier résultat/.test(e.textContent))`)));
  // Preuve vérifiée + étape cochée dans la même rafale : un seul message groupé.
  await ctl({ op: "proof", task: tid, step: 1, text: "Intégrité prouvée : les quatre fichiers sont conformes." });
  await ctl({ op: "plan", task: tid, steps: [["Contrôler les téléchargements", true], ["Lancer le banc", false], ["Comparer les temps de réponse", false]], next: "Lancer le banc" });
  check("un jalon groupé arrive dans le fil d'origine",
    await p.waitFor(`[...document.querySelectorAll('#log .msg.notice')].some(e=>/🟢/.test(e.textContent) && /Premier résultat : Intégrité prouvée/.test(e.textContent))`, 30000));
  const n1 = await p.eval(`(()=>{const n=[...document.querySelectorAll('#log .msg.notice')].filter(e=>/Premier résultat/.test(e.textContent));return {n:n.length,text:n[0]?.textContent||'',html:n[0]?.innerHTML||'',cls:n[0]?.className||''}})()`);
  check("un seul message pour la rafale", n1.n === 1, String(n1.n));
  check("titre court + suite connue", /Banc Mistral sur B70/.test(n1.text) && /Suite : Lancer le banc/.test(n1.text), n1.text.slice(0, 160));
  check("pas de doublon d'étape quand la preuve porte le constat", !/Étape 1 sur 3/.test(n1.text));
  check("aucune question dans le jalon", !/\?/.test(n1.text));
  check("bouton « Ouvrir la fiche » sur le jalon", n1.html.includes("Ouvrir la fiche") && n1.html.includes("Ouvrir la carte"));
  check("jamais hors écran (bureau)", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  await p.shot(OUT + "/jalons_notice_bureau.png");
  // La fiche : dernier résultat daté, action en cours, suite, dernière activité.
  await p.eval(`[...document.querySelectorAll('#log .msg.notice')].find(e=>/Premier résultat : Intégrité prouvée/.test(e.textContent)).querySelector('.notice-fiche').click()`);
  check("fiche ouverte depuis le jalon", await p.waitFor(`document.getElementById('task-dialog').open`, 8000));
  const live = await p.eval(`(()=>{const l=document.getElementById('task-live');return {hidden:l.hidden,text:l.textContent,lines:[...l.querySelectorAll('.live-k')].map(e=>e.textContent)}})()`);
  check("fiche : bloc vivant visible", !live.hidden && live.lines.join("|") === "Dernier résultat|Action en cours|Suite|Dernière activité", live.lines.join("|"));
  check("fiche : dernier résultat daté", /Intégrité prouvée : les quatre fichiers sont conformes\. · \d{2}:\d{2}/.test(live.text), live.text.slice(0, 200));
  check("fiche : action en cours et suite", /Action en coursLancer le banc/.test(live.text) && /SuiteComparer les temps de réponse/.test(live.text), live.text.slice(60, 260));
  check("fiche : dernière activité (signe de vie)", /(preuve déposée|plan mis à jour|signe de vie) à \d{2}:\d{2} \(/.test(live.text), live.text.slice(-120));
  check("fiche : état et étape courante", /en cours/.test(await p.eval(`document.getElementById('task-meta').textContent`)) && /étape 2 sur 3 : Lancer le banc/.test(await p.eval(`document.getElementById('task-question').textContent`)),
    await p.eval(`document.getElementById('task-question').textContent`));
  check("fiche : pas de débordement horizontal", await p.eval(`(()=>{const d=document.getElementById('task-dialog');return d.scrollWidth<=d.clientWidth+1})()`));
  await p.shot(OUT + "/jalons_fiche_bureau.png");
  await p.eval(`document.getElementById('task-dialog').close()`);
  // Clôture refusée : retour immédiat dans le fil, et la fiche dit le refus (plus d'« étape figée »).
  await ctl({ op: "plan", task: tid, steps: [["Contrôler les téléchargements", true], ["Lancer le banc", true], ["Comparer les temps de réponse", true]], next: "Clôture : résumé et preuves" });
  await sleep(400);
  await ctl({ op: "refuse", task: tid, code: "proof_missing", done: 3, total: 3 });
  check("clôture refusée dite tout de suite dans le fil",
    await p.waitFor(`[...document.querySelectorAll('#log .msg.notice')].some(e=>/⚠️/.test(e.textContent) && /Clôture refusée : une preuve manque, GONA la refait\./.test(e.textContent))`, 15000));
  check("une seule alerte de refus par événement",
    (await p.eval(`[...document.querySelectorAll('#log .msg.notice')].filter(e=>/Clôture refusée/.test(e.textContent)).length`)) === 1);
  // Blocage réel (décision dans « À toi ») : phrase neutre, la question reste dans À toi, le Feed ne double pas.
  await ctl({ op: "card", task: tid, status: "blocked", reason: "Quelle version garder ?" });
  check("blocage annoncé une fois, sans question",
    await p.waitFor(`[...document.querySelectorAll('#log .msg.notice')].some(e=>/👉/.test(e.textContent) && /En attente de ta réponse dans l’onglet À toi\./.test(e.textContent))`, 15000));
  await sleep(1200);
  const blockedNotices = await p.eval(`[...document.querySelectorAll('#log .msg.notice')].filter(e=>/bloquée|En pause|En attente/.test(e.textContent)).map(e=>e.textContent)`);
  check("aucune notice « Carte bloquée » en double", blockedNotices.length === 1 && !blockedNotices.some(t => /Quelle version/.test(t)), JSON.stringify(blockedNotices));
  check("pastille : attend ton geste", await p.waitFor(`[...document.querySelectorAll('#log .task-pill.waiting')].some(e=>e.dataset.task===${JSON.stringify(tid)})`, 12000));
  check("aucune erreur JS", (await p.consoleErrors()).length === 0, JSON.stringify((await p.consoleErrors()).slice(0, 2)));
  // Vue téléphone : le jalon et la fiche tiennent dans la largeur.
  const m = await newPage(b.port, { width: 390, height: 844, mobile: true });
  await m.goto(BASE + "/?t=sandbox-token", 2500);
  check("mobile : jalon visible", await m.waitFor(`[...document.querySelectorAll('#log .msg.notice')].some(e=>/Premier résultat : Intégrité prouvée/.test(e.textContent))`, 15000));
  check("mobile : pas de débordement du fil", await m.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  await m.shot(OUT + "/jalons_notice_mobile.png");
  await m.eval(`[...document.querySelectorAll('#log .msg.notice')].find(e=>/Premier résultat : Intégrité prouvée/.test(e.textContent)).querySelector('.notice-fiche').click()`);
  check("mobile : fiche ouverte", await m.waitFor(`document.getElementById('task-dialog').open && document.getElementById('task-live').textContent.length > 40`, 9000));
  check("mobile : fiche dans l'écran", await m.eval(`(()=>{const d=document.getElementById('task-dialog');return d.scrollWidth<=d.clientWidth+1 && d.getBoundingClientRect().right<=window.innerWidth+1})()`));
  await m.shot(OUT + "/jalons_fiche_mobile.png");
  p.close(); m.close();
} finally { await b.close(); }
console.log(fails ? `ECHEC ${fails}` : "OK");
process.exit(fails ? 1 : 0);
