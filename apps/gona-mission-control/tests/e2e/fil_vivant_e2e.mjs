// Fil vivant (banc isolé sandbox_feed.py) : comptes rendus de fond, une seule bulle par tour, desktop + mobile.
// Usage : node fil_vivant_e2e.mjs <dossier> ; env GONA (8729) et CTL (8730).
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8729", CTL = process.env.CTL || "http://127.0.0.1:8730";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const b = await launch(9337);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  await sleep(6500); // premier passage du lecteur : curseurs posés avant les événements du test
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
    const nNotice = () => p.eval(`document.querySelectorAll("#log .msg.notice").length`);
    const n0 = await nNotice();
    // (a) carte terminée (→ onglet Comptes rendus) puis bloquée en attente de décision (→ reste dans le fil)
    const t0 = Date.now();
    await ctl({ op: "event", task: "t_0badc0de", kind: "completed", result: "Livrable vérifié (" + name + ")." });
    await ctl({ op: "event", task: "t_0badc0de", kind: "blocked", payload: { reason: "Il me faut ta décision sur le prix (" + name + ").", kind: "needs_input" } });
    const ok2 = await p.waitFor(`document.querySelectorAll("#log .msg.notice").length>=${n0 + 1}`, 30000);
    const dt = (Date.now() - t0) / 1000;
    check(name + " : la question en attente reste dans le fil en moins de 30 s", ok2 && dt < 30, dt.toFixed(1) + " s");
    const texts = await p.eval(`[...document.querySelectorAll("#log .msg.notice")].slice(${n0}).map(e=>e.textContent)`);
    check(name + " : seule la question est dans le fil (pas la carte terminée)", texts.length === 1 && /attente de ta décision/.test(texts[0]) && /prix/.test(texts[0]), texts.join("|"));
    check(name + " : classe d'état waiting", await p.eval(`document.querySelectorAll("#log .msg.notice")[${n0}].classList.contains("waiting")`));
    await p.shot(`${OUT}/${name}-10-fil-question.png`);
    await p.eval(`document.querySelectorAll("#log .msg.notice")[${n0}].querySelector(".notice-open").click()`);
    check(name + " : « Ouvrir la carte » affiche la carte", await p.waitFor(`document.getElementById("card-dialog").open && /Carte de test du banc/.test(document.getElementById("card-title").textContent)`, 5000));
    await p.eval(`document.getElementById("card-dialog").close()`);
    // (b) délégation et tâche planifiée en échec : comptes rendus avec cause, rangés dans l'onglet (jamais dans le fil)
    await ctl({ op: "deleg_fail", goal: "Analyse en échec " + name }); if (name === "desktop") await ctl({ op: "cron_fail" });
    const inTab = await p.eval(`fetch("/api/reports?limit=50",{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json()).then(d=>JSON.stringify(d.items.map(i=>i.text)))`).catch(() => "[]");
    await p.waitFor(`fetch("/api/reports?limit=50",{headers:{"X-MC-Token":"sandbox-token"}}).then(r=>r.json()).then(d=>d.items.some(i=>/Analyse en échec ${name}/.test(i.text)&&/Cause : Modèle gpt-6\\.2-terra refusé/.test(i.text)))`, 30000)
      .then(ok => check(name + " : délégation en échec avec sa cause dans les comptes rendus", ok));
    check(name + " : aucune délégation ni alerte dans le fil", await p.eval(`!/Délégation en échec|Tâche planifiée en échec|Carte terminée/.test(document.getElementById("log").textContent)`));
    // (c) un tour avec 5 appels d'outils : une seule bulle de réponse, jamais une bulle de texte intermédiaire
    await p.eval(`(()=>{window.__max=0;window.__seen=new Set();const log=document.getElementById("log");
      new MutationObserver(()=>{const a=[...log.querySelectorAll(".msg.assistant")];window.__max=Math.max(window.__max,a.length);a.forEach(e=>window.__seen.add(e.textContent.slice(0,40)))}).observe(log,{childList:true,subtree:true,characterData:true});return 1})()`);
    const before = await p.eval(`document.querySelectorAll("#log .msg.assistant").length`);
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="cinq outils ${name}";ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
    check(name + " : réponse finale reçue", await p.waitFor(`[...document.querySelectorAll("#log .msg.assistant")].some(e=>/Réponse finale unique : cinq outils ${name}/.test(e.textContent))`, 30000));
    await sleep(1500);
    const after = await p.eval(`document.querySelectorAll("#log .msg.assistant").length`);
    const maxSim = await p.eval(`window.__max`);
    const interimBubbles = await p.eval(`[...document.querySelectorAll("#log .msg.assistant")].filter(e=>/Je vérifie l'étape/.test(e.textContent)).length`);
    check(name + " : 5 appels d'outils → une seule bulle de réponse ajoutée", after - before === 1, `avant ${before}, après ${after}`);
    check(name + " : jamais plus d'une bulle de réponse affichée en même temps pendant le tour", maxSim - before <= 1, `max ${maxSim}, avant ${before}`);
    check(name + " : aucun texte intermédiaire en bulle", interimBubbles === 0);
    await p.shot(`${OUT}/${name}-11-tour-cinq-outils.png`);
    // le tour suivant a reçu les comptes rendus
    const inputs = await (await fetch(CTL)).json();
    const first = inputs.find(x => x.includes("cinq outils " + name)) || "";
    check(name + " : l'agent a reçu les comptes rendus avec son tour suivant (contexte continu)", /Comptes rendus de travaux de fond/.test(first) && /Carte de test du banc/.test(first) && /Cause : Modèle gpt-6/.test(first), first.slice(0, 120));
    // mise en page
    check(name + " : aucun débordement horizontal", (await p.eval(`document.documentElement.scrollWidth-innerWidth`)) <= 0);
    if (vp.mobile) check(name + " : bouton « Ouvrir la carte » ≥ 40 px", await p.eval(`[...document.querySelectorAll(".notice-open")].every(x=>x.getBoundingClientRect().height>=40)`));
  }
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
