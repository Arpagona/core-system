// Aperçu animé : images déterministes (animations Web mises en pause puis positionnées à t), état par état.
// Usage : node esprit_frames.mjs <dossier> ; env GONA. Produit <dossier>/<état>/f000.png … (PIL assemble les GIF).
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync, writeFileSync } from "node:fs";
const OUT = process.argv[2] || "."; const BASE = process.env.GONA || "http://127.0.0.1:8751";
const SCALE = Number(process.env.SCALE || 6); const MOBILE = process.env.VP === "mobile";
const b = await launch(Number(process.env.CDP_PORT || 9351));
const mk = (mode, o) => ({ presence: Object.assign({ mode, count: mode === "rest" ? 0 : o[mode], working: 0, waiting: 0, stale: 0, queued: 0, tasks: {} }, o), extra: [], tasks: [] });
// pas d'image : 80 ms ; périodes = cycles CSS (veille 5,8 s, réseau 3,8 s, attente 4,8 s). « thinking » = état posé par app.js quand un tour de chat est réellement en cours (banc réel : esprit_e2e.mjs).
const SETS = { rest: [mk("rest", {}), 5800], thinking: ["thinking", 3800], working1: [mk("working", { working: 1 }), 3800], working2: [mk("working", { working: 2 }), 3800], working3: [mk("working", { working: 3 }), 3800], waiting: [mk("waiting", { waiting: 1 }), 4800], queued: [mk("queued", { queued: 2 }), 400] };
try {
  const p = await newPage(b.port, MOBILE ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 });
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
  await p.eval(`(()=>{window.__pay=null; const of=window.fetch; window.fetch=async(u,o)=>{ if(String(u).includes("/api/tasks")&&!String(u).includes("/api/tasks/")&&window.__pay) return new Response(JSON.stringify(Object.assign({tasks:[],running:0,waiting:0,queued:0,paused:0,unconfirmed:0,partial:0,threshold:5,enabled:true},window.__pay)),{status:200,headers:{"Content-Type":"application/json"}}); return of(u,o)}; return 1})()`);
  await p.eval(`document.activeElement&&document.activeElement.blur(); 1`);
  for (const [name, [pay, period]] of Object.entries(SETS)) {
    mkdirSync(`${OUT}/${name}`, { recursive: true });
    if (pay === "thinking") { await p.eval(`window.__pay=null; (()=>{const e=document.getElementById("spirit"); const f=()=>{ if(e.dataset.state!=="thinking") e.dataset.state="thinking"; if(e.dataset.n!=="0") e.dataset.n="0" }; f(); new MutationObserver(f).observe(e,{attributes:true}); return 1})()`); } else await p.eval(`window.__pay=${JSON.stringify(pay)}; Tasks.refresh()`); await sleep(700);
    const r = await p.eval(`(()=>{const r=document.getElementById("spirit").getBoundingClientRect(); return {x:r.left-6,y:r.top-6,w:r.width+12,h:r.height+12}})()`);
    await p.cmd("Page.captureScreenshot", { format: "png", clip: { x: r.x, y: r.y, width: r.w, height: r.h, scale: SCALE } });   // la 1re capture clippée est vide : écartée
    const step = 80;
    for (let t = 0, i = 0; t < period; t += step, i++) {
      await p.eval(`document.getAnimations().forEach(a=>{a.pause(); a.currentTime=${t}}); 1`);
      const s = await p.cmd("Page.captureScreenshot", { format: "png", clip: { x: r.x, y: r.y, width: r.w, height: r.h, scale: SCALE } });
      writeFileSync(`${OUT}/${name}/f${String(i).padStart(3, "0")}.png`, Buffer.from(s.data, "base64"));
    }
    await p.eval(`document.getAnimations().forEach(a=>a.play()); 1`);
  }
} finally { b.close(); }
console.log("frames ok");
process.exit(0);
