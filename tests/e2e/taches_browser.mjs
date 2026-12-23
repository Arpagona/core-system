// Tâches de fond (banc isolé taches_banc.py) : lancement depuis le chat, pastilles sous le message d'origine, ligne d'état,
// fiche, reply ciblé, redémarrage, Stop, cloisonnement entre deux comptes. Desktop + mobile.
// Usage : node tests/e2e/taches_browser.mjs <dossier-captures> ; env API (18831), CTL (18832)
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || ".";
mkdirSync(OUT, { recursive: true });
const BASE = process.env.API || "http://127.0.0.1:18831", CTL = process.env.CTL || "http://127.0.0.1:18832";
const ctl = async body => (await fetch(CTL, { method: "POST", body: JSON.stringify(body) })).json();
const b = await launch(9351);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const send = (p, text) => p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify(text)};document.getElementById("chat-form").requestSubmit();return 1})()`);
const login = async (p, who, pw) => {
  await p.cmd("Network.clearBrowserCookies");  // une session par compte : pas de cookie hérité du compte précédent
  await p.goto(BASE + "/", 1500);
  await p.eval(`(()=>{document.getElementById("login").value=${JSON.stringify(who)};document.getElementById("password").value=${JSON.stringify(pw)};document.getElementById("login-form").requestSubmit();return 1})()`);
  return p.waitFor(`!document.getElementById("app-view").hidden`, 8000);
};
const api = (p, path) => p.eval(`fetch(${JSON.stringify(path)}).then(async r=>({s:r.status,b:await r.json()}))`);
const pills = p => p.eval(`[...document.querySelectorAll('#log .task-pill')].map(e=>e.textContent).join(" | ")`);
try {
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const tag = name === "desktop" ? "D" : "M";
    const p = await newPage(b.port, vp);
    check(name + " : connexion alice", await login(p, "alice", "mot-de-passe-alice-1"));
    // 1. deux tâches lancées par l'agent depuis le chat
    await send(p, `lance: Étude ${tag}1`);
    check(name + " : pastille « en cours » sous le message d'origine (tâche 1)",
      await p.waitFor(`[...document.querySelectorAll('#log .msg.user .task-pills .task-pill.running')].some(e=>/Étude ${tag}1/.test(e.textContent))`, 20000));
    await sleep(800);
    await send(p, `lance: Étude ${tag}2`);
    check(name + " : ligne « 2 tâches en cours »", await p.waitFor(`/2 tâches en cours/.test(document.getElementById("tasks-line").textContent)`, 20000),
      await p.eval(`document.getElementById("tasks-line").textContent`));
    const withPill = await p.eval(`[...document.querySelectorAll('#log .msg.user')].filter(m=>m.querySelector('.task-pill') && new RegExp("Étude ${tag}").test(m.textContent)).length`);
    check(name + " : chaque pastille sous SON message d'origine", withPill === 2 && await p.eval(`[...document.querySelectorAll('#log .msg.user[data-mid]')].length>=2`), "messages avec pastille : " + withPill);
    // 2. la conversation reste libre
    await send(p, `bonjour pendant les tâches ${name}`);
    check(name + " : chat libre pendant que 2 tâches tournent",
      await p.waitFor(`[...document.querySelectorAll("#log .msg.assistant")].some(e=>/Réponse finale unique : bonjour pendant les tâches ${name}/.test(e.textContent))`, 30000));
    const list = (await api(p, "/api/tasks")).b;
    const [t1, t2] = [list.tasks.find(t => t.titre.endsWith(tag + "1")), list.tasks.find(t => t.titre.endsWith(tag + "2"))];
    check(name + " : les 2 tâches sont toujours en cours", t1.statut === "en_cours" && t2.statut === "en_cours");
    await p.shot(`${OUT}/${name}-1-deux-taches.png`);
    await p.eval(`document.querySelector('[data-view="tasks"]').click()`);
    check(name + " : menu Tâches + ancien plan non renseigné", await p.waitFor(`!document.getElementById('view-tasks').hidden && document.getElementById('tracking-list').textContent.includes('Progression non renseignée')`, 8000));
    const plan = {steps:[{label:'Lire la source',done:false},{label:'Relire le livrable',done:false}],next:'Lire la source'};
    await ctl({op:'progress',task:t1.id,plan});
    await p.waitFor(`!!document.querySelector('[data-tracking-task="${t1.id}"] progress')`, 8000);
    await p.eval(`document.querySelector('[data-tracking-task="${t1.id}"]').click()`);
    check(name + " : fiche ouverte par la liste", await p.waitFor(`document.querySelector('#task-dialog[open] #task-plan progress')?.value===0`, 8000));
    plan.steps[0].done = true; plan.next = 'Relire le livrable';
    await ctl({op:'progress',task:t1.id,plan});
    check(name + " : plan passe à 1 sur 2 sans recharger", await p.waitFor(`document.querySelector('#task-plan progress')?.value===1`, 9000));
    await p.shot(`${OUT}/${name}-5-plan.png`);
    await p.eval(`document.getElementById('task-dialog').close();document.querySelector('[data-view="chat"]').click()`);
    // 3. la tâche 1 pose une question
    await ctl({ op: "ask", task: t1.id, question: `Option A ou B (${name}) ?`, consequences:"B déclenche la relecture." });
    check(name + " : pastille « t'attend » + ligne « 1 tâche en cours · 1 t'attend »",
      await p.waitFor(`/1 tâche en cours · 1 t'attend/.test(document.getElementById("tasks-line").textContent) && !!document.querySelector('#log .task-pill.waiting')`, 20000),
      await p.eval(`document.getElementById("tasks-line").textContent`));
    check(name + " : question postée dans le fil avec « ↪ Répondre »", await p.waitFor(`[...document.querySelectorAll('#log .msg.task-msg')].some(e=>/Option A ou B/.test(e.textContent) && e.querySelector('.task-reply-chip'))`, 20000));
    await p.shot(`${OUT}/${name}-2-question.png`);
    // 4. reply ciblé depuis la fiche
    await p.eval(`document.querySelector('#log .task-pill.waiting').click()`);
    check(name + " : fiche ouverte (condition, coût, question, réponse, Stop)", await p.waitFor(`document.getElementById("task-dialog").open && !document.getElementById("task-reply-form").hidden && !document.getElementById("task-stop").hidden && /Option A ou B/.test(document.getElementById("task-question").textContent) && document.getElementById("task-done-when").textContent.length>3`, 8000));
    check(name + " : conséquences visibles", await p.eval(`document.getElementById('task-consequences').textContent.includes('B déclenche la relecture')`));
    await p.shot(`${OUT}/${name}-3-fiche.png`);
    const before = (await ctl({ op: "state" })).log.length;
    await p.eval(`(()=>{document.getElementById("task-reply-text").value="option B";document.getElementById("task-reply-form").requestSubmit();return 1})()`);
    check(name + " : la fiche reste ouverte, accusé et reprise", await p.waitFor(`document.getElementById("task-dialog").open && document.getElementById('task-error').textContent.includes('Réponse transmise') && !document.querySelector('#log .task-pill.waiting')`, 15000));
    check(name + " : réponse persistée côté source", (await api(p, '/api/conversation')).b.messages.filter(m=>m.task===t1.id && m.role==='user' && m.text==='option B').length===1);
    await p.eval(`document.getElementById('task-dialog').close()`);
    const log = (await ctl({ op: "state" })).log;
    check(name + " : le reply a repris la MÊME session Hermès, sans tour de chat",
      log.length === before + 1 && log.at(-1)[0] === `arpagona-task-${t1.id}` && log.at(-1)[1] === "option B", JSON.stringify(log.at(-1)));
    check(name + " : la tâche 2 n'a pas été touchée", (await api(p, "/api/tasks")).b.tasks.find(t => t.id === t2.id).statut === "en_cours");
    // 5. redémarrage du service : pastilles identiques
    await ctl({ op: "ask", task: t2.id, question: "Faut-il continuer ?" });
    await p.waitFor(`!!document.querySelector('#log .task-pill.waiting')`, 15000);
    const snap = await pills(p);
    await ctl({ op: "restart" });
    await sleep(1500);
    await p.goto(BASE + "/", 2500);
    check(name + " : après redémarrage, session conservée et mêmes pastilles", await p.waitFor(`!document.getElementById("app-view").hidden && document.querySelectorAll('#log .task-pill').length>=2`, 10000) && (await pills(p)) === snap, snap);
    // 6. fins : résultat dans le fil
    await ctl({ op: "finish", task: t1.id, output: `Rapport ${name} prêt.` });
    await p.waitFor(`/Rapport ${name} prêt/.test(document.getElementById("log").textContent)`, 20000);
    check(name + " : résultat posté dans le fil, attaché à la tâche + pastille « terminée »",
      await p.eval(`[...document.querySelectorAll('#log .msg.task-msg')].some(e=>/Rapport ${name} prêt/.test(e.textContent)) && !![...document.querySelectorAll('#log .task-pill.done')].find(e=>/Étude ${tag}1/.test(e.textContent))`));
    await p.eval(`document.querySelector('[data-view="reports"]').click()`);
    check(name + " : Comptes rendus reste séparé", await p.waitFor(`!document.getElementById('view-reports').hidden && document.getElementById('reports-list').textContent.includes('Rapport ${name} prêt')`, 9000));
    await p.shot(`${OUT}/${name}-6-reports.png`);
    await p.eval(`document.querySelector('[data-view="chat"]').click()`);
    // 7. Stop d'une tâche en attente (t2) depuis la fiche
    await p.eval(`document.querySelector('#log .task-pill.waiting').click()`);
    await p.waitFor(`document.getElementById("task-dialog").open`, 8000);
    await p.eval(`document.getElementById("task-stop").click()`);
    check(name + " : Stop depuis la fiche → pastille « arrêtée »", await p.waitFor(`!document.getElementById("task-dialog").open && !![...document.querySelectorAll('#log .task-pill.stopped')].find(e=>/Étude ${tag}2/.test(e.textContent))`, 15000));
    check(name + " : plus aucune tâche ouverte, ligne d'état masquée", await p.waitFor(`document.getElementById("tasks-line").hidden`, 15000));
    await p.shot(`${OUT}/${name}-4-fin.png`);
    const errs = p.consoleErrors().filter(e => !/favicon/.test(e));
    check(name + " : aucune erreur console", errs.length === 0, errs.join(" ; ").slice(0, 200));
    // 8. cloisonnement : bruno ne voit rien d'alice
    const q = await newPage(b.port, vp);
    check(name + " : connexion bruno", await login(q, "bruno", "mot-de-passe-bruno-1"));
    check(name + " : bruno ne voit aucune pastille ni ligne d'état d'alice", (await pills(q)) === "" && await q.eval(`document.getElementById("tasks-line").hidden`));
    const foreign = await api(q, `/api/tasks/show?id=${t1.id}`);
    const stopForeign = await q.eval(`fetch("/api/tasks/stop",{method:"POST",headers:{"Content-Type":"application/json","X-Arpagona":"1"},body:JSON.stringify({id:${t2.id}})}).then(r=>r.status)`);
    check(name + " : bruno : fiche et Stop d'une tâche d'alice → 404", foreign.s === 404 && stopForeign === 404, `${foreign.s}/${stopForeign}`);
    const lst = (await api(q, "/api/tasks")).b;
    check(name + " : bruno : liste vide", lst.tasks.length === 0 || lst.tasks.every(t => !/Étude/.test(t.titre)));
  }
} finally { b.close(); }
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
