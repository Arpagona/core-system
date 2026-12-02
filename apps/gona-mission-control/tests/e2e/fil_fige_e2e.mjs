// Fil figé (banc isolé sandbox_feed.py) : un flux marqué « actif » mais mort ne doit plus geler le fil.
// Usage : node fil_fige_e2e.mjs <dossier> ; env GONA (8729).
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8729";
const RUN = Math.random().toString(36).slice(2, 7);
const b = await launch(9338);
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const send = (p, txt) => p.eval(`api("/api/chat",{id:session,text:${JSON.stringify(txt)},submission_id:"imac-mc-"+crypto.randomUUID()}).then(r=>JSON.stringify(r).slice(0,80))`);
const has = (p, txt) => p.eval(`document.getElementById("log").textContent.includes(${JSON.stringify(txt)})`);
try {
  const p = await newPage(b.port, { width: 1440, height: 900 });
  await p.goto(BASE + "/?t=sandbox-token", 2500);
  check("appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  // Cas 1 : le flux est mort (plus d'événements) mais resté « actif » ; un message arrive côté serveur.
  await p.eval(`(()=>{ if(stream&&stream.es) stream.es.close(); stream={es:{close(){}},active:true,bubble:null,raw:"",tool:null,queued:false}; lastStreamSign=Date.now()-60000; return 1})()`);
  await send(p, "fige un " + RUN);
  await sleep(6000);
  check("cas 1 : le reflet du serveur apparaît malgré le flux mort (garde-fou)", await p.waitFor(`document.getElementById("log").textContent.includes("Réponse finale unique : fige un ${RUN}")`, 16000));
  // Cas 2 : reconnexion du flux ; le tour s'est fini pendant la coupure ; le « snapshot » remet le fil en marche.
  await p.eval(`(()=>{ stream={es:{close(){}},active:true,bubble:null,raw:"",tool:null,queued:false}; lastStreamSign=Date.now(); return 1})()`);
  await send(p, "fige deux " + RUN);
  await p.eval(`handleStream({type:"snapshot",running:false,prompts:[]})`);
  check("cas 2 : le snapshot repart sur le fil à jour", await p.waitFor(`document.getElementById("log").textContent.includes("Réponse finale unique : fige deux ${RUN}")`, 8000));
  check("cas 2 : le flux n'est plus marqué actif", await p.eval(`!stream || !stream.active`));
  await p.shot(`${OUT}/fil-fige.png`);
} finally { b.close(); }
process.exit(fails ? 1 : 0);
