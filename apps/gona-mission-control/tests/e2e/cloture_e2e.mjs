// Clôture à plan incomplet (banc isolé sandbox_tasks.py) : une carte clôturée à 4/6 n'est jamais « terminée » à l'écran.
// Usage : node cloture_e2e.mjs <dossier> ; env GONA (8731), CTL (8732). Captures bureau + mobile.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8731", CTL = process.env.CTL || "http://127.0.0.1:8732";
const ctl = body => fetch(CTL, { method: "POST", body: JSON.stringify(body) });
const H = { "X-MC-Token": "sandbox-token", "X-Gona": "1", "Content-Type": "application/json" };
const api = async (p, body) => (await fetch(BASE + p, body ? { method: "POST", headers: H, body: JSON.stringify(body) } : { headers: H })).json();
const b = await launch(9343);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const plan = n => ({ steps: Array.from({ length: 6 }, (_, i) => ({ label: "Étape " + (i + 1), done: i < n })), next: "" });
try {
  await sleep(6500);
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
    const tag = name === "desktop" ? "D" : "M";
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify("lance: Audit " + tag)};ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();})()`);
    await sleep(4000);
    const snap = await api("/api/tasks");
    const t = (snap.tasks || []).find(x => (x.title || "").includes("Audit " + tag));
    check(name + " : carte lancée", !!t, JSON.stringify(Object.keys(snap)));
    if (!t) continue;
    await ctl({ op: "event", board: "gona", task: t.task, kind: "heartbeat", payload: { note: "MC_PLAN_V1 " + JSON.stringify(plan(4)) } });
    await ctl({ op: "card", task: t.task, status: "done", result: "Contrôle visuel NON FAIT" });
    await sleep(11000);
    const after = (await api("/api/tasks")).tasks.find(x => x.task === t.task);
    check(name + " : état « partial », jamais « done »", after.state === "partial", after.state + " · " + after.label);
    check(name + " : reste nommé", /4\/6/.test(after.closure?.text || "") && /Étape 6/.test(after.closure?.text || ""), after.closure?.text);
    const shown = await p.eval(`document.body.innerText`);
    check(name + " : l'écran dit « plan incomplet »", /plan incomplet/.test(shown));
    check(name + " : aucune pastille verte « terminé » pour cette carte", !(await p.eval(`[...document.querySelectorAll('.task-pill.done')].some(e=>e.textContent.includes('Audit ${tag}'))`)));
    await p.shot(`${OUT}/cloture-${name}.png`);
    // clôture complète : la carte redevient « terminé »
    await ctl({ op: "event", board: "gona", task: t.task, kind: "heartbeat", payload: { note: "MC_PLAN_V1 " + JSON.stringify(plan(6)) } });
    await sleep(11000);
    const ok = (await api("/api/tasks")).tasks.find(x => x.task === t.task);
    check(name + " : plan complet → « done »", ok.state === "done" && !ok.closure, ok.state);
  }
} finally { b.close(); }
console.log(fails ? "ÉCHEC " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
