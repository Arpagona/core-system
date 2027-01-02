// Sillage, suite : continuité entre rubriques, cartes dépliables, progression réelle, transitions de groupes,
// arrivée des réponses, présence « réfléchit ». Bureau 1440×900 et mobile 390×844, mouvement normal puis réduit.
// Banc : python3 sandbox_tasks.py 8731 8732 (faux moteur + faux Kanban jetables, aucun envoi réel).
// Usage : node sillage_suite_e2e.mjs <dossier captures> ; env GONA (8731), VP=desktop|mobile.
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.GONA || "http://127.0.0.1:8731";
const b = await launch(Number(process.env.CDP_PORT || 9352));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const task = (id, state, title, extra = {}) => Object.assign({ task: id, board: "gona", state, label: state, status: state, title, origin: "", done_when: "", progress: null, decision: null, closure: null, result: "" }, extra);
const plan = (done, n = 3) => ({ steps: Array.from({ length: n }, (_, i) => ({ label: "Étape " + (i + 1), done: i < done })), next: "Étape " + (done + 1) });
const pay = (tasks, mode = "working") => ({ tasks, running: tasks.filter(t => t.state === "running").length, waiting: tasks.filter(t => t.state === "waiting").length, queued: 0, paused: 0, unconfirmed: 0, partial: 0, threshold: 5, enabled: true,
  presence: { mode, count: tasks.length, working: tasks.filter(t => t.state === "running").length, waiting: tasks.filter(t => t.state === "waiting").length, queued: 0, stale: 0, tasks: {} }, extra: [] });
const MOCK = `(()=>{ if(window.__mockT) return 1; window.__mockT=1; window.__pay=null; const of=window.fetch;
  window.fetch=async(u,o)=>{ const url=String(u); if(url.includes("/api/tasks") && !url.includes("/api/tasks/") && window.__pay){
    return new Response(JSON.stringify(window.__pay),{status:200,headers:{"Content-Type":"application/json"}}); }
    return of(u,o); }; return 1; })()`;
const SET = async (p, o) => { await p.eval(`window.__pay=${JSON.stringify(o)}; Tasks.refresh()`); await sleep(260); await p.eval(`Tasks.refresh()`); await sleep(260); };
const openTab = async (p, mobile, view) => { if (mobile) await p.eval(`document.getElementById("nav-toggle")?.click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); };
try {
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]].filter(x => !process.env.VP || x[0] === process.env.VP)) {
    const mobile = !!vp.mobile;
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    // Contrat de la vue historique ; la nouvelle vue est testée dans suivi_sillage.mjs.
    await p.eval(`localStorage.setItem('mc.classique','1')`);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    await p.eval(MOCK);
    check(name + " : aucun message en .msg-arrive au chargement (historique non animé)", await p.eval(`!document.querySelector(".msg-arrive")`));

    // 1. continuité spatiale : la rubrique entre du côté de son onglet
    await p.eval(`window.__v=[]; new MutationObserver(ms=>{for(const m of ms){const e=m.target; if(e.id&&e.id.startsWith("view-")&&e.classList.contains("vue-entre"))window.__v.push([e.id,e.style.getPropertyValue("--vue-dir"),getComputedStyle(e).animationName])}}).observe(document.getElementById("app-view"),{subtree:true,attributes:true,attributeFilter:["class"]})`);
    await openTab(p, mobile, "tasks"); await sleep(120);
    await openTab(p, mobile, "chat"); await sleep(120);
    const v = await p.eval(`JSON.stringify(window.__v)`);
    check(name + " : Conversation → Tâches entre vers l'avant (dir +1), animation vue-entre", /view-tasks","1","vue-entre/.test(v), v);
    check(name + " : Tâches → Conversation entre vers l'arrière (dir −1)", /view-chat","-1"/.test(v), v);
    check(name + " : classes d'entrée nettoyées après 500 ms", (await sleep(550), await p.eval(`!document.querySelector(".vue-entre,.vue-entre-calme")`)));
    const t0 = Date.now(); await openTab(p, mobile, "tasks");
    check(name + " : la rubrique est affichée et cliquable immédiatement (aucun blocage)", await p.eval(`!document.getElementById("view-tasks").hidden && getComputedStyle(document.getElementById("view-tasks")).pointerEvents!=="none"`) && Date.now() - t0 < 600);

    // 2. cartes dépliables + progression réelle + transitions de groupes (données simulées dans la page : aucune carte réelle)
    await SET(p, pay([task("t_00000001", "running", "Étude A", { progress: plan(1) }), task("t_00000002", "running", "Étude B", { progress: null })]));
    check(name + " : carte avec plan → bouton « Voir les étapes » ; sans plan → aucun bouton", await p.eval(`!!document.querySelector('[data-tracking-toggle="t_00000001"]') && !document.querySelector('[data-tracking-toggle="t_00000002"]')`));
    check(name + " : « Progression non renseignée » conservée quand le plan manque (rien d'inventé)", await p.eval(`document.querySelector('[data-card="t_00000002"]').textContent.includes("Progression non renseignée")`));
    const ratio = () => p.eval(`(()=>{const f=document.querySelector('[data-card="t_00000001"] .tracking-bar i'); return f?+(new DOMMatrix(getComputedStyle(f).transform).a.toFixed(3)):null})()`);
    check(name + " : barre = 1 étape sur 3 (0,333)", Math.abs((await ratio()) - 1 / 3) < 0.01, String(await ratio()));
    await p.eval(`document.querySelector('[data-tracking-toggle="t_00000001"]').focus()`);
    await p.cmd("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
    await p.cmd("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
    await sleep(150);
    check(name + " : Entrée au clavier déplie (aria-expanded=true, panneau visible, étapes listées)", await p.eval(`(()=>{const t=document.querySelector('[data-tracking-toggle="t_00000001"]'),m=document.getElementById(t.getAttribute("aria-controls"));return t.getAttribute("aria-expanded")==="true"&&!m.hidden&&m.textContent.includes("Étape 1")&&m.textContent.includes("Étape 3")})()`));
    await p.shot(`${OUT}/${name}-carte-depliee.png`);
    // progression réelle : 1 → 2 étapes ; la barre part de 0,333 et atteint 0,667 ; la valeur native suit
    await p.eval(`window.__r=[]; (function f(){const e=document.querySelector('[data-card="t_00000001"] .tracking-bar i'); if(e)window.__r.push(+(new DOMMatrix(getComputedStyle(e).transform).a.toFixed(3))); if(window.__r.length<60)requestAnimationFrame(f)})()`);
    await SET(p, pay([task("t_00000001", "running", "Étude A", { progress: plan(2) }), task("t_00000002", "running", "Étude B")]));
    await sleep(900);
    const rs = JSON.parse(await p.eval(`JSON.stringify(window.__r)`)); const fin = await ratio();
    check(name + " : la barre glisse de 0,333 à 0,667 (valeurs intermédiaires observées)", Math.abs(fin - 2 / 3) < 0.01 && rs.some(x => x > 0.34 && x < 0.66), JSON.stringify(rs.filter((x, i) => i % 6 === 0)));
    check(name + " : la valeur native <progress> = 2 (lecteurs d'écran)", await p.eval(`document.querySelector('[data-card="t_00000001"] progress').value===2`));
    check(name + " : le panneau déplié reste ouvert après l'actualisation", await p.eval(`document.querySelector('[data-tracking-toggle="t_00000001"]').getAttribute("aria-expanded")==="true"`));
    // transition entre groupes : B passe en « À confirmer » (décision réelle simulée) → glisse (FLIP) au lieu de sauter
    await p.eval(`window.__f=0; new MutationObserver(ms=>{for(const m of ms){if(m.target.classList?.contains("tracking-card")&&/translate3d/.test(m.target.style.transform))window.__f++}}).observe(document.getElementById("tracking-list"),{subtree:true,attributes:true,attributeFilter:["style"]})`);
    await SET(p, pay([task("t_00000001", "running", "Étude A", { progress: plan(2) }), task("t_00000002", "waiting", "Étude B", { decision: { id: "d1", question: "A ou B ?" } })], "waiting"));
    await sleep(500);
    check(name + " : une carte qui change de groupe (En cours → À confirmer) est animée par transform", await p.eval(`window.__f>0`), await p.eval(`String(window.__f)`));
    check(name + " : groupes affichés dans l'ordre Attend ton geste puis En cours (ce qui attend Thibaud d'abord)", await p.eval(`[...document.querySelectorAll("#tracking-list h3")].map(h=>h.textContent).join("|")==="Attend ton geste|En cours"`));
    await SET(p, pay([task("t_00000001", "done", "Étude A", { progress: plan(3) }), task("t_00000002", "waiting", "Étude B", { decision: { id: "d1", question: "A ou B ?" } })], "waiting"));
    await sleep(500);
    check(name + " : En cours → Terminé : carte passée dans « Terminées (24 h) »", await p.eval(`!!document.querySelector('#tracking-list section:last-child h3')&&document.querySelector('#tracking-list section:last-child h3').textContent==="Terminées (24 h)"&&!!document.querySelector('#tracking-list section:last-child [data-card="t_00000001"]')`));
    check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth<=innerWidth`));
    await p.shot(`${OUT}/${name}-groupes.png`);
    await p.eval(`window.__pay=null; Tasks.refresh()`);

    // 3. présence : « réfléchit » seulement quand un tour de chat est réellement en cours
    await openTab(p, mobile, "chat"); await sleep(300);
    await SET(p, pay([], "rest"));
    const st = () => p.eval(`(()=>{const e=document.getElementById("spirit"); const n=e.querySelector(".sp-network path"); return {s:e.dataset.state,l:e.getAttribute("aria-label"),a:getComputedStyle(n).animationName,p:getComputedStyle(n).animationPlayState}})()`);
    const s0 = await st(); check(name + " : repos sans tour en cours", s0.s === "rest", JSON.stringify(s0));
    await p.eval(`setBusy(true,"GONA travaille…")`); await sleep(100);
    const s1 = await st(); check(name + " : tour en cours → « thinking », libellé accessible « GONA réfléchit à ta demande », halo animé", s1.s === "thinking" && /réfléchit/.test(s1.l) && s1.a === "sp-run" && s1.p === "running", JSON.stringify(s1));
    await p.shot(`${OUT}/${name}-gona-reflechit.png`);
    await SET(p, pay([task("t_00000001", "running", "Étude A")], "working"));
    const s2 = await st(); check(name + " : une tâche réellement en cours l'emporte sur « thinking »", s2.s === "working", JSON.stringify(s2));
    await SET(p, pay([task("t_00000003", "waiting", "Choix", { decision: { id: "d3", question: "Oui ?" } })], "waiting"));
    const s3 = await st(); check(name + " : décision attendue → « waiting »", s3.s === "waiting", JSON.stringify(s3));
    await p.eval(`setBusy(false,"")`); await SET(p, pay([], "rest")); await sleep(100);
    check(name + " : fin du tour → retour au repos", (await st()).s === "rest");
    await p.eval(`window.__pay=null`);

    // 4. arrivée d'une réponse : message neuf animé 180 ms, jamais l'historique
    await p.eval(`window.__m=[]; new MutationObserver(ms=>{for(const m of ms)for(const n of m.addedNodes||[]){} for(const m of ms){const e=m.target; if(m.attributeName==="class"&&e.classList?.contains("msg-arrive"))window.__m.push([e.className,getComputedStyle(e).animationName,getComputedStyle(e).animationDuration])}}).observe(document.getElementById("log"),{subtree:true,attributes:true,attributeFilter:["class"]})`);
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="bonjour sillage ${name}";ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
    check(name + " : réponse reçue (chemin flux : déjà écrite progressivement, pas ré-animée)", await p.waitFor(`[...document.querySelectorAll("#log .msg.assistant")].some(e=>/bonjour sillage ${name}/.test(e.textContent))`, 30000));
    await sleep(500);
    check(name + " : réponse déjà vue en flux → aucun fondu parasite", (JSON.parse(await p.eval(`JSON.stringify(window.__m)`))).length === 0);
    // chemin « sondage » (Telegram/api) : un message assistant vraiment neuf apparaît dans le fil rechargé
    await p.eval(`(()=>{ lastStreamSign=0; const of=window.fetch; window.fetch=async(u,o)=>{ const r=await of(u,o); if(String(u).includes("/api/channel/messages")&&window.__xm){ const d=await r.clone().json(); d.messages=(d.messages||[]).concat([{role:"assistant",text:"Réponse neuve du banc, lisible tout de suite.",ts:Date.now()/1000}]); return new Response(JSON.stringify(d),{status:200,headers:{"Content-Type":"application/json"}}); } return r; }; window.__xm=true; return loadConversation(true); })()`);
    await sleep(500);
    const mm = JSON.parse(await p.eval(`JSON.stringify(window.__m)`));
    check(name + " : la réponse neuve (chemin sondage) porte .msg-arrive (animation msg-arrive 0,18 s)", mm.some(x => x[1] === "msg-arrive" && x[2] === "0.18s"), JSON.stringify(mm.slice(0, 2)));
    await p.eval(`window.__xm=false`);
    check(name + " : texte visible en entier immédiatement (pas de machine à écrire, pas de clip)", await p.eval(`(()=>{const e=[...document.querySelectorAll("#log .msg.assistant")].pop(); const cs=getComputedStyle(e); return cs.clipPath==="none"&&cs.visibility==="visible"})()`));
    check(name + " : classe nettoyée", await p.eval(`!document.querySelector(".msg-arrive")`));
    await p.shot(`${OUT}/${name}-reponse.png`);
    check(name + " : aucune erreur console", p.consoleErrors().length === 0, JSON.stringify(p.consoleErrors().slice(0, 2)));

    // 5. mouvement réduit : pas de translation ni d'animation de barre, fondu seul
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    await p.eval(`window.__v=[]`);
    await openTab(p, mobile, "tasks"); await sleep(60);
    const vr = await p.eval(`(()=>{const e=document.getElementById("view-tasks");return {c:e.className,a:getComputedStyle(e).animationName,d:getComputedStyle(e).animationDuration}})()`);
    check(name + " : mouvement réduit → rubrique en fondu seul (vue-calme 150 ms, aucune translation)", /vue-entre-calme/.test(vr.c) && vr.a === "vue-calme" && vr.d === "0.15s", JSON.stringify(vr));
    await SET(p, pay([task("t_00000001", "running", "Étude A", { progress: plan(1) })]));
    await SET(p, pay([task("t_00000001", "running", "Étude A", { progress: plan(2) })]));
    check(name + " : mouvement réduit → barre posée à sa valeur finale sans transition", Math.abs((await p.eval(`(()=>{const f=document.querySelector('[data-card="t_00000001"] .tracking-bar i');return new DOMMatrix(getComputedStyle(f).transform).a})()`)) - 2 / 3) < 0.01
      && await p.eval(`getComputedStyle(document.querySelector('[data-card="t_00000001"] .tracking-bar i')).transitionDuration==="0s"`));
    await openTab(p, mobile, "chat"); await sleep(200);
    await p.eval(`setBusy(true,"")`); await sleep(100);
    check(name + " : mouvement réduit → « thinking » statique (aucune animation)", await p.eval(`getComputedStyle(document.querySelector("#spirit .sp-network path")).animationName==="none"`));
    await p.eval(`setBusy(false,"")`);
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
    await p.close();
  }
} catch (e) { console.log("FAIL exception " + e.stack); fails++; }
b.close();
console.log(fails ? `ÉCHECS: ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
