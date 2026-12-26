// Tâches de fond (banc isolé sandbox_tasks.py) : lancement depuis le chat, pastilles, ligne d'état, fiche, reply ciblé,
// point d'étape de coût, conversation libre en parallèle. Usage : node taches_e2e.mjs <dossier> ; env GONA (8731), CTL (8732).
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8731", CTL = process.env.CTL || "http://127.0.0.1:8732";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const H = { "X-MC-Token": "sandbox-token", "X-Gona": "1", "Content-Type": "application/json" };
const api = async (p, body) => (await fetch(BASE + p, body ? { method: "POST", headers: H, body: JSON.stringify(body) } : { headers: H })).json();
const b = await launch(9341);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const send = (p, text) => p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify(text)};ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
try {
  await sleep(6500);
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]].filter(x => !process.env.VP || x[0] === process.env.VP)) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    // Contrat de la vue historique ; la nouvelle vue est testée dans suivi_sillage.mjs.
    await p.eval(`localStorage.setItem('mc.classique','1')`);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
    const tag = name === "desktop" ? "D" : "M";
    // 1. deux tâches lancées depuis le chat (l'agent appelle l'outil)
    await send(p, `lance: Étude ${tag}1`);
    check(name + " : pastille « en file » sous le message d'origine (tâche 1)",
      await p.waitFor(`[...document.querySelectorAll('#log .msg.user .task-pill.queued')].some(e=>e.textContent.includes('Étude ${tag}1'))`, 20000));
    await p.waitFor(`!document.getElementById("stop").hidden === false`, 20000);
    await sleep(1500);
    await send(p, `lance: Étude ${tag}2`);
    check(name + " : deux tâches en file, aucune en cours", await p.waitFor(`/2 attendent son tour/.test(document.getElementById("tasks-line").textContent) && !document.getElementById("tasks-line").textContent.includes('en cours')`, 20000));
    const pillsOk = await p.eval(`[1,2].every(n=>{const title='Étude ${tag}'+n;const msg=[...document.querySelectorAll('#log .msg.user')].find(m=>m.textContent.includes('lance: '+title));return msg && msg.querySelector('.task-pill')?.textContent.includes(title)})`);
    check(name + " : chaque pastille est sous SON message d'origine", pillsOk);
    // 2. la conversation reste libre pendant que les tâches tournent
    const tasks = (await api("/api/tasks")).tasks.filter(t => t.title.includes(tag));
    const [queued1, queued2] = [tasks.find(t => t.title.endsWith("1")), tasks.find(t => t.title.endsWith("2"))];
    await ctl({op:"card", task:queued1.task, status:"triage"});
    await ctl({op:"card", task:queued2.task, status:"running", lost:true});
    check(name + " : triage et signal perdu ne comptent pas comme actifs", await p.waitFor(`document.querySelector('.task-pill.blocked[data-task="${queued1.task}"]') && document.querySelector('.task-pill.unconfirmed[data-task="${queued2.task}"]') && !document.getElementById('tasks-line').textContent.includes('en cours')`, 12000));
    await p.shot(`${OUT}/${name}-19-activite-non-confirmee.png`);
    for (const t of tasks) await ctl({ op: "card", task: t.task, status: "running" });
    check(name + " : 2 vrais signaux, ligne « 2 tâches en cours »", await p.waitFor(`/2 tâches en cours/.test(document.getElementById("tasks-line").textContent)`, 20000));
    await send(p, `bonjour pendant les tâches ${name}`);
    check(name + " : chat libre : réponse reçue pendant que 2 tâches tournent", await p.waitFor(`[...document.querySelectorAll("#log .msg.assistant")].some(e=>/Réponse finale unique : bonjour pendant les tâches ${name}/.test(e.textContent))`, 30000));
    check(name + " : les 2 tâches sont toujours en cours", (await api("/api/tasks")).tasks.filter(t => t.title.includes(tag) && t.state === "running").length === 2);
    await p.shot(`${OUT}/${name}-20-deux-taches.png`);
    const [t1, t2] = [tasks.find(t => t.title.endsWith("1")), tasks.find(t => t.title.endsWith("2"))];
    // Onglet, ancienne tâche et jauge alimentée sans recharger.
    await p.eval(`document.querySelector('[data-view="tasks"]').click()`);
    check(name + " : menu Tâches + ancienne tâche sans plan", await p.waitFor(`!document.getElementById('view-tasks').hidden && document.getElementById('tracking-list').textContent.includes('Progression non renseignée')`, 8000));
    const plan = {steps:[{label:'Lire la source',done:false},{label:'Relire le livrable',done:false}],next:'Lire la source'};
    await ctl({op:'event',board:'gona',task:t1.task,kind:'heartbeat',payload:{note:'MC_PLAN_V1 '+JSON.stringify(plan)}});
    await p.waitFor(`!!document.querySelector('[data-tracking-task="${t1.task}"] progress')`, 8000);
    await p.eval(`document.querySelector('[data-tracking-task="${t1.task}"]').click()`);
    check(name + " : fiche ouverte par la liste", await p.waitFor(`document.querySelector('#task-dialog[open] #task-plan progress')?.value===0`, 8000));
    plan.steps[0].done = true; plan.next = 'Relire le livrable';
    await ctl({op:'event',board:'gona',task:t1.task,kind:'heartbeat',payload:{note:'MC_PLAN_V1 '+JSON.stringify(plan)}});
    check(name + " : plan passe à 1 sur 2 sans recharger", await p.waitFor(`document.querySelector('#task-plan progress')?.value===1 && document.getElementById('task-plan').textContent.includes('Prochaine action')`, 9000));
    await p.shot(`${OUT}/${name}-24-plan.png`);
    await p.eval(`document.getElementById('task-dialog').close();document.querySelector('[data-view="chat"]').click()`);
    // 3. la tâche 1 pose une décision : pastille « décision dans À toi », ligne, compte rendu neutre avec lien
    await ctl({ op: "card", task: t1.task, status: "blocked", reason: `Option A ou B pour ${name} ?` });
    check(name + " : pastille « attend ton geste » + ligne « 1 tâche en cours · 1 attend ton geste »",
      await p.waitFor(`/1 tâche en cours · 1 attend ton geste/.test(document.getElementById("tasks-line").textContent) && !!document.querySelector('#log .task-pill.waiting')`, 20000), await p.eval(`document.getElementById("tasks-line").textContent`));
    check(name + " : le compte rendu neutre de la décision arrive dans le fil (texte de la question jamais recopié)",
      await p.waitFor(`[...document.querySelectorAll("#log .msg.notice")].some(e=>e.textContent.includes("Décision ouverte dans « À toi »") && !e.textContent.includes("Option A ou B"))`, 30000));
    await p.shot(`${OUT}/${name}-21-attend.png`);
    // 4. reply ciblé : Répondre → puce → envoi → bonne carte débloquée, l'autre intacte, aucun tour d'agent
    const nRuns = (await (await fetch(CTL)).json()).length;
    await p.eval(`[...document.querySelectorAll("#log .msg.notice")].find(e=>e.textContent.includes("Décision ouverte dans « À toi »")).querySelector(".notice-reply").click()`);
    check(name + " : puce « Réponse à la tâche » affichée", await p.eval(`!document.getElementById("reply-chip").hidden && /Étude ${tag}1/.test(document.getElementById("reply-chip-text").textContent)`));
    await send(p, `Option B pour ${name}`);
    check(name + " : « transmis à la tâche » affiché sous le message", await p.waitFor(`[...document.querySelectorAll("#log .msg.user")].some(e=>e.textContent.includes('Option B pour ${name}') && e.querySelector('.msg-note')?.textContent.includes('↪'))`, 15000));
    const after = (await api("/api/tasks")).tasks;
    const s1 = after.find(t => t.task === t1.task), s2 = after.find(t => t.task === t2.task);
    check(name + " : la bonne carte est débloquée (status ready), plus « t'attend »", s1.status === "ready" && s1.state === "queued", JSON.stringify([s1.status, s1.state]));
    check(name + " : l'autre carte n'est pas touchée", s2.state === "running" && s2.status === "running");
    check(name + " : aucun tour d'agent lancé par le reply", (await (await fetch(CTL)).json()).length === nRuns);
    check(name + " : puce effacée après envoi", await p.eval(`document.getElementById("reply-chip").hidden`));
    check(name + " : le chat n'est pas resté bloqué (bouton Stop caché)", await p.eval(`document.getElementById("stop").hidden`));
    await ctl({op:"card",task:t1.task,status:"blocked",reason:"Relancer ?\nConséquences : Oui relance la recette."});
    await p.waitFor(`!!document.querySelector('#log .task-pill.waiting[data-task="${t1.task}"]')`, 9000);
    await p.eval(`document.querySelector('#log .task-pill[data-task="${t1.task}"]').click()`);
    check(name + " : confirmation et conséquences via la pastille", await p.waitFor(`document.querySelector('#task-dialog[open]') && document.getElementById('task-consequences').textContent.includes('relance la recette')`, 9000));
    await p.shot(`${OUT}/${name}-25-confirmation.png`);
    const decision = (await api('/api/task?id='+t1.task)).decision.id;
    await p.eval(`document.getElementById('task-reply-text').value='Oui, relancer';document.getElementById('task-reply-form').requestSubmit()`);
    check(name + " : réponse depuis la fiche, accusé visible", await p.waitFor(`document.querySelector('#task-dialog[open]') && document.getElementById('task-error').textContent.includes('Réponse transmise')`, 9000));
    check(name + " : réponse canonique et doublon refusé", (await api('/api/task?id='+t1.task)).comments.some(c=>c.text.includes('Oui, relancer')) && !(await api('/api/task/reply',{task:t1.task,text:'Doublon',decision_id:decision})).ok);
    await p.eval(`document.getElementById('task-dialog').close()`);
    // 5. fiche : étapes + Stop
    await p.eval(`document.querySelector('.task-pill[data-task="${t2.task}"]').click()`);
    check(name + " : fiche ouverte (titre, étapes, Stop, Répondre)", await p.waitFor(`document.getElementById("task-dialog").open && document.getElementById("task-title").textContent==="Étude ${tag}2" && document.querySelectorAll("#task-steps li").length>=1 && !document.getElementById("task-stop").hidden && !!document.getElementById("task-reply-form")`, 8000));
    await p.shot(`${OUT}/${name}-22-fiche.png`);
    await p.eval(`window.confirm=()=>false;document.getElementById("task-stop").click()`);
    check(name + " : arrêt annulable", await p.eval(`!document.getElementById("task-stop").disabled`));
    await p.eval(`window.confirm=()=>true;document.getElementById("task-stop").click()`);
    check(name + " : Stop → pastille « arrêtée », ligne mise à jour", await p.waitFor(`!!document.querySelector('.task-pill.stopped') && !/Étude ${tag}2/.test(document.getElementById("tasks-panel").textContent)`, 15000));
    await p.eval(`document.getElementById("task-dialog").close()`);
    // 6. point d'étape de coût
    await ctl({ op: "card", task: t1.task, status: "running" });
    await ctl({ op: "cost", task: t1.task, usd: 5.4 });
    check(name + " : point d'étape à 5 $ avec Stop et Continuer", await p.waitFor(`[...document.querySelectorAll("#log .msg.notice")].some(e=>/Point d’étape/.test(e.textContent) && /5\\.40 \\$/.test(e.textContent) && e.querySelector(".btn.danger"))`, 30000));
    await p.shot(`${OUT}/${name}-23-point-etape.png`);
    // 7. fin de tâche : pastille « terminé »
    await ctl({ op: "card", task: t1.task, status: "done", result: "Livrable prêt " + name });
    check(name + " : pastille « terminé » au passage de la carte à done", await p.waitFor(`[...document.querySelectorAll('.task-pill.done')].some(e=>/Étude ${tag}1/.test(e.textContent))`, 20000));
    await p.eval(`document.querySelector('[data-view="reports"]').click()`);
    check(name + " : Comptes rendus reste séparé", await p.waitFor(`!document.getElementById('view-reports').hidden && document.getElementById('reports-list').textContent.includes('Livrable prêt ${name}')`, 9000));
    await p.shot(`${OUT}/${name}-26-reports.png`);
    await p.eval(`document.querySelector('[data-view="chat"]').click()`);
    // 8. rechargement de page : pastilles identiques (état relu dans le Kanban)
    const before = await p.eval(`[...document.querySelectorAll('#log .task-pill')].map(e=>e.className+"|"+e.textContent).sort().join("§")`);
    await p.goto(BASE + "/", 3500);
    check(name + " : pastilles identiques après rechargement", await p.waitFor(`[...document.querySelectorAll('#log .task-pill')].map(e=>e.className+"|"+e.textContent).sort().join("§")===${JSON.stringify(before)}`, 15000));
    check(name + " : aucun débordement horizontal", (await p.eval(`document.documentElement.scrollWidth-innerWidth`)) <= 0);
    if (vp.mobile) check(name + " : cibles tactiles ≥ 32 px (pastilles) et ≥ 40 px (boutons de compte rendu)", await p.eval(`[...document.querySelectorAll(".task-pill")].every(x=>x.getBoundingClientRect().height>=32) && [...document.querySelectorAll(".notice-actions .btn")].every(x=>x.getBoundingClientRect().height>=40)`));
    check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().slice(0, 2).join(" | "));
  }
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
