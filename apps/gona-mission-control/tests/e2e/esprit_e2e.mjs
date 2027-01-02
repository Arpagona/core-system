// Esprit de GONA (puce de présence dans l'en-tête du chat) : bureau 1440×900 et mobile 390×844, aucun message réel.
// Banc : python3 sandbox_tasks.py 8731 8732 (faux Kanban jetable). /api/tasks est simulé dans la page pour chaque état ;
// un contrôle sépare aussi le vrai serveur du banc (présence « repos »).
// Usage : node esprit_e2e.mjs <dossier captures> ; env GONA (8731).
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.GONA || "http://127.0.0.1:8731";
const b = await launch(Number(process.env.CDP_PORT || 9347));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const P = (mode, o = {}) => {
  const n = Object.assign({ working: 0, waiting: 0, stale: 0, queued: 0 }, o);
  const count = mode === "rest" ? 0 : n[mode];
  return { presence: Object.assign({ mode, count, tasks: {} }, n), extra: o.extra || [] };
};
const task = (id, state, title, extra = {}) => Object.assign({ task: id, board: "gona", state, label: state, status: state, title, origin: "", done_when: "", progress: null, decision: null, closure: null, result: "" }, extra);
const STATES = [
  ["rest", P("rest"), []],
  ["working1", P("working", { working: 1 }), [task("t_00000001", "running", "Étude A")]],
  ["working2", P("working", { working: 2 }), [task("t_00000001", "running", "Étude A"), task("t_00000002", "running", "Étude B")]],
  ["working3", P("working", { working: 3 }), ["A", "B", "C"].map((x, i) => task("t_0000000" + (i + 1), "running", "Étude " + x))],
  ["working5", P("working", { working: 5 }), [1, 2, 3, 4, 5].map(i => task("t_0000000" + i, "running", "Étude " + i))],
  ["working_waiting", P("working", { working: 2, waiting: 1 }), [task("t_00000001", "running", "Étude A"), task("t_00000002", "running", "Étude B"), task("t_00000003", "waiting", "Choix du devis")]],
  ["waiting", P("waiting", { waiting: 1 }), [task("t_00000003", "waiting", "Choix du devis")]],
  ["queued", P("queued", { queued: 2 }), [task("t_00000004", "queued", "Plus tard A"), task("t_00000005", "queued", "Plus tard B")]],
  ["stale", P("stale", { stale: 1 }), [task("t_00000006", "unconfirmed", "Signal perdu")]],
];
const MOCK = `(()=>{ if(window.__mockT) return 1; window.__mockT=1; window.__pay=null; const of=window.fetch;
  window.fetch=async(u,o)=>{ const url=String(u); if(url.includes("/api/tasks") && !url.includes("/api/tasks/") && window.__pay){
    if(window.__pay==="fail") throw new Error("hors ligne");
    return new Response(JSON.stringify(Object.assign({tasks:[],running:0,waiting:0,queued:0,paused:0,unconfirmed:0,partial:0,threshold:5,enabled:true},window.__pay)),{status:200,headers:{"Content-Type":"application/json"}}); }
    return of(u,o); }; return 1; })()`;
const SET = async (p, pay) => { await p.eval(`window.__pay=${JSON.stringify(pay)}; Tasks.refresh()`); await sleep(350); };
const SPIRIT = `(()=>{const e=document.getElementById("spirit"); const op=s=>+getComputedStyle(document.querySelector(s)).opacity;
  const chains=[...document.querySelectorAll(".sp-network .sp-chain")].filter(x=>+getComputedStyle(x).opacity>0).length;
  const queue=[...document.querySelectorAll(".sp-queue use")].filter(x=>+getComputedStyle(x).opacity>0).length;
  const cs=s=>getComputedStyle(document.querySelector(s));
  return {state:e.dataset.state, n:document.getElementById("spirit-n").hidden?"":document.getElementById("spirit-n").textContent, also:e.dataset.also||"",
    label:e.getAttribute("aria-label"), title:e.title, sparks:chains, queue, halo:op(".sp-halo"), amber:op(".sp-amber"), logoOp:op(".sp-logo"),
    breathAnim:cs(".sp-halo .sp-breath").animationName, breathPlay:cs(".sp-halo .sp-breath").animationPlayState, pathAnim:cs(".sp-tc path").animationName, pathPlay:cs(".sp-tc path").animationPlayState,
    amberAnim:cs(".sp-amber ellipse").animationName, amberPlay:cs(".sp-amber ellipse").animationPlayState,
    expanded:e.getAttribute("aria-expanded"), live:document.getElementById("spirit-live").textContent}})()`;
const HEAD = `(()=>{const h=document.querySelector("#view-chat .section-head"), e=document.getElementById("spirit").getBoundingClientRect(), r=h.getBoundingClientRect();
  return {headH:Math.round(r.height), chip:[Math.round(e.left),Math.round(e.top),Math.round(e.width),Math.round(e.height)], right:Math.round(e.right), vw:innerWidth,
    overflow:document.documentElement.scrollWidth>innerWidth, inHead:h.contains(document.getElementById("spirit")),
    eyebrow:Math.round(document.querySelector("#view-chat .eyebrow").getBoundingClientRect().top)-Math.round(e.top)}})()`;
const clip = async (p, name, scale) => {
  const r = await p.eval(`(()=>{const r=document.querySelector("#view-chat .section-head").getBoundingClientRect(); return {x:r.left,y:r.top,w:r.width,h:r.height}})()`);
  const s = await p.cmd("Page.captureScreenshot", { format: "png", clip: { x: r.x, y: r.y, width: Math.min(r.w, 460), height: Math.max(r.h, 40), scale } });
  (await import("node:fs")).writeFileSync(name, Buffer.from(s.data, "base64"));
};
try {
  for (const [vname, vp] of [["bureau", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    check(vname + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    // vrai serveur du banc : rien d'ouvert → repos, structure de présence complète
    const real = await p.eval(`fetch("/api/tasks",{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json()).then(d=>JSON.stringify(d.presence))`);
    const rp = JSON.parse(real);
    check(vname + " : serveur → présence « repos » (0/0/0/0)", rp.mode === "rest" && rp.count === 0 && rp.working + rp.waiting + rp.queued + rp.stale === 0, real);
    await p.eval(MOCK);
    const base = await p.eval(HEAD);
    check(vname + " : puce dans l'en-tête existant (aucune rangée ajoutée), alignée avec « Votre copilote »", base.inHead && base.headH <= 44 && Math.abs(base.eyebrow) <= 14, JSON.stringify(base));
    check(vname + " : puce ≥ 36 px de haut, dans l'écran, sans débordement horizontal", base.chip[3] >= 36 && base.right <= base.vw && !base.overflow, JSON.stringify(base));
    for (const [name, pay, tasks] of STATES) {
      await SET(p, Object.assign({}, pay, { tasks }));
      const s = await p.eval(SPIRIT), h = await p.eval(HEAD);
      const mode = name.replace(/\d+$/, "").replace("working_waiting", "working");
      check(vname + " · " + name + " : état « " + mode + " »", s.state === mode, JSON.stringify(s));
      const want = { rest: "", working1: "1", working2: "2", working3: "3", working5: "5", working_waiting: "2", waiting: "1", queued: "2", stale: "1" }[name];
      check(vname + " · " + name + " : nombre exact lisible « " + (want || "—") + " »", s.n === want, s.n);
      const sparksWant = mode === "working" ? Math.min(Number(want), 3) : 0;
      // chaînes d'impulsions visibles : 1 (T→C→R), 2 (+ L→C), 3 (+ T→R) ; la liaison T–L ne s'ajoute qu'en réflexion (4 groupes)
      const chainsWant = mode === "working" ? ({ 1: 1, 2: 2, 3: 3 })[Math.min(Number(want), 3)] : 0;
      check(vname + " · " + name + " : " + chainsWant + " groupe(s) d'impulsions visibles", s.sparks === chainsWant, String(s.sparks));
      const run = s.pathPlay === "running" && s.pathAnim === "sp-run", breath = s.breathPlay === "running" && s.breathAnim === "sp-breathe";
      check(vname + " · " + name + " : animation " + (mode === "working" ? "réseau" : mode === "rest" ? "respiration" : mode === "waiting" ? "halo ambre lent" : "aucune"),
        mode === "working" ? run && s.halo === 0 : mode === "rest" ? breath && s.halo === 1 && !run && s.sparks === 0 : mode === "waiting" ? s.amber === 1 && s.amberPlay === "running" && !run : !run && s.halo === 0 && s.amber === 0, JSON.stringify([s.pathPlay, s.breathPlay, s.halo, s.amber]));
      if (name === "queued") check(vname + " : file = " + want + " point(s) allumé(s), logo tamisé", s.queue === Number(want) && s.logoOp < 0.6, s.queue + "/" + s.logoOp);
      check(vname + " · " + name + " : nom accessible complet", s.label.includes(s.title) && /Afficher les tâches/.test(s.label) && s.live === s.title, s.label);
      check(vname + " · " + name + " : en-tête inchangé (hauteur, puce dans l'écran)", h.headH === base.headH && h.right <= h.vw && !h.overflow, JSON.stringify(h));
      if (name === "working_waiting") check(vname + " : attente signalée à part (point ambre) sans masquer le travail", s.also === "waiting");
      if (name === "rest") check(vname + " : le texte de repos dit « au repos »", /au repos/.test(s.label));
      if (name === "stale") check(vname + " : signal périmé jamais « travail »", /signal perdu/.test(s.label) && s.sparks === 0);
      if (name === "queued") check(vname + " : file jamais « travail »", /rien ne tourne/.test(s.label) && s.sparks === 0);
      await clip(p, `${OUT}/${vname}-${name}.png`, vname === "mobile" ? 3 : 4);
    }
    // cycle RÉEL : un vrai message au chat du banc (faux moteur, 5 appels d'outils ≈ 3 s) → réflexion réelle → retour fluide au repos
    await p.eval(`window.__pay=null; 1`); await SET(p, Object.assign({}, STATES[0][1], { tasks: [] })); await p.eval(`window.__pay=null; Tasks.refresh()`); await sleep(500);
    await p.eval(`(()=>{const t=document.getElementById("text"); t.value="cinq étapes pour le test visuel"; t.dispatchEvent(new Event("input",{bubbles:true})); document.getElementById("chat-form").requestSubmit(); return 1})()`);
    const seq = []; let shots = 0;
    for (let i = 0; i < 70; i++) {
      const s = await p.eval(SPIRIT); seq.push([i * 150, s.state, s.sparks, +s.halo.toFixed(2)]);
      if (s.state === "thinking" && shots < 6 && i % 4 === 0) await clip(p, `${OUT}/${vname}-reel-reflexion-${shots++}.png`, vname === "mobile" ? 3 : 4);
      await sleep(150);
    }
    const think = seq.filter(x => x[1] === "thinking"), last = seq[seq.length - 1];
    check(vname + " : réflexion RÉELLE (tour de chat en cours) → état « thinking » observé", think.length >= 5, think.length + " échantillons");
    check(vname + " : pendant la réflexion, 4 groupes d'impulsions, halo de veille éteint", think.some(x => x[2] === 4 && x[3] === 0), JSON.stringify(think.slice(-3)));
    check(vname + " : retour au repos après la réponse, halo de veille revenu", last[1] === "rest" && last[2] === 0 && last[3] > 0, JSON.stringify(last));
    const back = seq.slice(seq.findIndex(x => x[1] === "rest" && think.length && x[0] > think[0][0]));
    check(vname + " : retour fluide (halo passe par des valeurs intermédiaires, pas de saut)", back.some(x => x[3] > 0 && x[3] < 1), JSON.stringify(back.slice(0, 5)));
    await p.eval(`document.getElementById("spirit").dataset.paused="1"; delete document.getElementById("spirit").dataset.paused; 1`);
    // aucune ligne permanente sous le chat ; la puce la révèle
    await SET(p, Object.assign({}, STATES[2][1], { tasks: STATES[2][2] }));
    check(vname + " : rien sous le chat tant que la puce est fermée", await p.eval(`document.getElementById("tasks-line").hidden`));
    await p.eval(`document.getElementById("spirit").focus(); 1`);
    await p.cmd("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
    await p.cmd("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
    await sleep(300);
    const open = await p.eval(`({line:!document.getElementById("tasks-line").hidden, panel:!document.getElementById("tasks-panel").hidden, exp:document.getElementById("spirit").getAttribute("aria-expanded"),
      pills:[...document.querySelectorAll("#tasks-panel .task-pill")].map(e=>e.textContent), txt:document.getElementById("tasks-toggle").textContent})`);
    check(vname + " : Entrée révèle l'état et les tâches (vue existante)", open.line && open.panel && open.exp === "true" && open.pills.length === 2 && /2 tâches en cours/.test(open.txt), JSON.stringify(open));
    await p.shot(`${OUT}/${vname}-revele.png`);
    const pillOpens = await p.eval(`(()=>{document.querySelector("#tasks-panel .task-pill").click(); return 1})()`);
    await sleep(500);
    await p.eval(`document.getElementById("task-dialog").open && document.getElementById("task-dialog").close(); 1`);
    await p.cmd("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
    await p.cmd("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
    await sleep(300);
    check(vname + " : Échap referme et rend le focus à la puce", await p.eval(`document.getElementById("tasks-line").hidden && document.activeElement.id==="spirit"`));
    await p.eval(`document.getElementById("spirit").click(); 1`); await sleep(200);
    check(vname + " : clic/toucher révèle", await p.eval(`!document.getElementById("tasks-line").hidden`));
    await p.eval(`document.getElementById("spirit").click(); 1`); await sleep(200);
    // repos : la vue révélée le dit, sans liste vide trompeuse
    await SET(p, Object.assign({}, STATES[0][1], { tasks: [] }));
    await p.eval(`document.getElementById("spirit").click(); 1`); await sleep(200);
    check(vname + " : au repos, la vue dit « Aucune tâche ouverte »", await p.eval(`!document.getElementById("tasks-line").hidden && /Aucune tâche ouverte/.test(document.getElementById("tasks-rest").textContent) && !document.getElementById("tasks-rest").hidden`));
    await p.eval(`document.getElementById("spirit").click(); 1`);
    // archivée / terminée : n'apparaît jamais sous le chat
    await SET(p, Object.assign({}, STATES[0][1], { tasks: [task("t_c33e6d63", "stopped", "Volomax — archivée", { status: "archived" })] }));
    check(vname + " : carte archivée → repos, rien sous le chat", await p.eval(`document.getElementById("spirit").dataset.state==="rest" && document.getElementById("tasks-line").hidden && document.getElementById("tasks-panel").children.length===0`));
    // actualisation impossible : état inconnu, jamais « repos » ni « travail »
    await p.eval(`window.__pay="fail"; Tasks.refresh()`); await sleep(400);
    const u = await p.eval(SPIRIT);
    check(vname + " : échec d'actualisation → « état inconnu » (ni repos ni travail)", u.state === "unknown" && u.sparks === 0 && u.logoOp < 0.5 && /inconnu/.test(u.label), JSON.stringify(u));
    await clip(p, `${OUT}/${vname}-inconnu.png`, vname === "mobile" ? 3 : 4);
    // mouvement réduit : tout est statique mais lisible
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    for (const [name, pay, tasks] of [STATES[0], STATES[2], STATES[6]]) {
      await SET(p, Object.assign({}, pay, { tasks }));
      const r = await p.eval(`(()=>{const g=s=>getComputedStyle(document.querySelector(s)); return {breath:g(".sp-halo .sp-breath").animationName, path:g(".sp-tc path").animationName, use:g(".sp-tc use").animationName, amber:g(".sp-amber ellipse").animationName, bo:g(".sp-halo .sp-breath").opacity, po:g(".sp-tc path").opacity, n:document.getElementById("spirit-n").textContent, st:document.getElementById("spirit").dataset.state}})()`);
      check(vname + " · mouvement réduit · " + name + " : aucune animation, état lisible", r.breath === "none" && r.path === "none" && r.use === "none" && r.amber === "none" && r.st === name.replace(/\d+$/, ""), JSON.stringify(r));
      if (name === "working2") check(vname + " · mouvement réduit : arêtes et points allumés fixes, nombre présent", +r.po > 0.5 && r.n === "2", r.po);
      if (name === "rest") check(vname + " · mouvement réduit : halo de veille fixe, visible", +r.bo >= 0.25 && +r.bo < 0.7, r.bo);
      await clip(p, `${OUT}/${vname}-reduit-${name}.png`, vname === "mobile" ? 3 : 4);
    }
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
    // pleine page, travail à deux
    await SET(p, Object.assign({}, STATES[2][1], { tasks: STATES[2][2] }));
    await p.shot(`${OUT}/${vname}-page-travail.png`);
    const errs = p.consoleErrors().filter(e => !/favicon|Failed to load resource/.test(e));
    check(vname + " : aucune erreur console", errs.length === 0, errs.join(" | "));
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
