// Encarts /status et /model éphémères (16/12) : bureau 1440×900 et mobile 390×844.
// Usage : BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node cmd_ephemeres_e2e.mjs <dossier captures> [prefixe]
// Banc : `python3 sandbox.py 8745`. Le sélecteur /model est simulé dans la page (fetch intercepté) ; /status passe par le vrai serveur.
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "cmd";
const BASE = process.env.BASE || "http://127.0.0.1:8745", TOKEN = process.env.TOKEN || "sandbox-token";
const b = await launch(Number(process.env.CDP_PORT || 9394));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const CMDS = `[...document.querySelectorAll("#log .msg.cmd")].map(e=>(e.querySelector("small")||{}).textContent)`;
const MOCK = `(()=>{ if(window.__mock) return 1; window.__mock=1; const of=window.fetch; window.__calls=[]; window.__confirm=false;
  window.fetch=async(u,o)=>{ const url=String(u); if(url.includes("/api/command")&&o&&o.body){ const c=JSON.parse(o.body).command; window.__calls.push(c);
    const J=x=>new Response(JSON.stringify(x),{status:200,headers:{"Content-Type":"application/json"}});
    if(c==="/model") return J({ok:true,kind:"models",agent:"GONA",model:"m-a",provider:"p1",reasoning:"medium",shortcuts:[{alias:"alpha",model:"m-a",provider:"p1"}],providers:[{slug:"p1",name:"Fournisseur 1",models:["m-a","m-b"]},{slug:"p2",name:"Fournisseur 2",models:["m-c"]}]});
    if(c.startsWith("/model ")&&c.includes("m-c")&&!c.includes("--confirm")) return J({ok:true,kind:"confirm",text:"Confirmer m-c ?",confirm_command:"/model m-c --provider p2 --confirm"});
    if(c.startsWith("/model ")){ await new Promise(r=>setTimeout(r,800)); return J({ok:true,kind:"info",text:"Modèle changé : "+c}); } }
    return of(u,o); }; return 1; })()`;
const LEGACY = JSON.stringify([
  '<small>/status</small><p>Conversation old · inactive</p>', '<small>/model</small><p>GONA · ancien</p>',
  '<small>/help</small><pre>Commandes</pre>', '<small>/status</small><pre>Conversation 2</pre>']);
try {
  for (const [w, h, mobile, name] of [[1440, 900, false, "bureau"], [390, 844, true, "mobile"]]) {
    const p = await newPage(b.port, { width: w, height: h, mobile });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    // 1. anciens encarts : masqués au chargement, /help conservé, stockage nettoyé
    await p.eval(`sessionStorage.setItem("mc_cmd_bubbles", ${JSON.stringify(LEGACY)}); 1`);
    await p.goto(BASE + "/?t=" + TOKEN, 3000); await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    await p.eval(MOCK); await sleep(500);
    let c = await p.eval(CMDS);
    check(name + " : anciens /status et /model absents au chargement, /help conservé", JSON.stringify(c) === '["/help"]', JSON.stringify(c));
    check(name + " : stockage nettoyé", (await p.eval(`sessionStorage.getItem("mc_cmd_bubbles")`)).includes("/help") && !(await p.eval(`sessionStorage.getItem("mc_cmd_bubbles")`)).includes("/status"));
    await p.eval(`sessionStorage.removeItem("mc_cmd_bubbles"); document.querySelectorAll("#log .msg.cmd").forEach(e=>e.remove()); cmdBubbles.length=0; 1`);
    // message ordinaire qui cite les commandes : jamais touché
    await p.eval(`const t=document.getElementById("text"); t.value="parle-moi de /status et /model"; t.dispatchEvent(new Event("input",{bubbles:true})); document.getElementById("send").disabled=false; document.getElementById("send").click(); 1`);
    check(name + " : message ordinaire envoyé et réponse reçue", await p.waitFor(`document.querySelectorAll("#log .msg.user").length>=1 && document.querySelectorAll("#log .msg:not(.cmd):not(.user)").length>=1`, 20000)); await sleep(3000);
    // 2. /status : visible, puis retiré à ~8 s, sans trou
    const n0 = await p.eval(`document.querySelectorAll("#log .msg").length`);
    await p.eval(`runCommand("/status"); 1`); await sleep(600);
    check(name + " : /status visible juste après la réponse", (await p.eval(CMDS)).includes("/status"));
    await p.shot(`${OUT}/${PRE}-${name}-visible.png`);
    const hBefore = await p.eval(`document.getElementById("log").scrollHeight`);
    await sleep(6500);   // ≈ 7,1 s
    check(name + " : toujours visible à ~7 s", (await p.eval(CMDS)).includes("/status"));
    await sleep(2200);   // ≈ 9,3 s (repli 0,18 s inclus)
    check(name + " : retiré après ~8 s", !(await p.eval(CMDS)).includes("/status"));
    const g = await p.eval(`(()=>{const l=document.getElementById("log"); return {sh:l.scrollHeight, bottom:l.scrollHeight-l.scrollTop-l.clientHeight, n:document.querySelectorAll("#log .msg").length}})()`);
    check(name + " : plus de trou (fil contigu, collé en bas)", g.n === n0 && g.bottom < 4, JSON.stringify(g) + " avant=" + hBefore);
    check(name + " : message ordinaire cité intact", await p.eval(`[...document.querySelectorAll("#log .msg.user")].some(e=>e.textContent.includes("/status et /model"))`));
    check(name + " : rien d'enregistré", !((await p.eval(`sessionStorage.getItem("mc_cmd_bubbles")`)) || "").includes("/status"));
    await p.shot(`${OUT}/${PRE}-${name}-apres.png`);
    // pas de retour : rechargement + polling
    await p.goto(BASE + "/?t=" + TOKEN, 3000); await p.waitFor(`!document.getElementById("app-view").hidden`, 10000); await sleep(4000);
    check(name + " : pas de retour après rechargement ni polling", !(await p.eval(CMDS)).some(x => /^\/(status|model)/.test(x)), JSON.stringify(await p.eval(CMDS)));
    await p.eval(MOCK);
    // 3. survol : suspend ; départ : nouveau délai de 8 s
    await p.eval(`runCommand("/status"); 1`); await sleep(800);
    const r = await p.eval(`(()=>{const e=document.querySelector("#log .msg.cmd"); e.scrollIntoView({block:"center"}); const r=e.getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height/2}})()`);
    await p.cmd("Input.dispatchMouseEvent", { type: "mouseMoved", x: r.x, y: r.y });
    await sleep(10000);
    check(name + " : survol → encart conservé > 10 s", (await p.eval(CMDS)).includes("/status"));
    await p.cmd("Input.dispatchMouseEvent", { type: "mouseMoved", x: 5, y: 5 }); await sleep(6000);
    check(name + " : après le survol, encore là à 6 s (nouveau délai)", (await p.eval(CMDS)).includes("/status"));
    await sleep(3000);
    check(name + " : puis retiré", !(await p.eval(CMDS)).includes("/status"));
    // 4. /model : sélecteur actif → suspendu ; changement de modèle préservé
    await p.eval(`runCommand("/model"); 1`); await sleep(800);
    check(name + " : /model affiché avec sélecteur", await p.eval(`!!document.querySelector("#log .msg.cmd .picker-list")`));
    await p.shot(`${OUT}/${PRE}-${name}-model.png`);
    await p.eval(`[...document.querySelectorAll("#log .msg.cmd .picker-list button")].find(x=>x.textContent.startsWith("Fournisseur 2")).click(); 1`);
    await sleep(10000);
    check(name + " : sous-menu fournisseur ouvert → conservé > 10 s", (await p.eval(CMDS)).includes("/model"));
    await p.shot(`${OUT}/${PRE}-${name}-sousmenu.png`);
    await p.eval(`[...document.querySelectorAll("#log .msg.cmd .picker-list button")].find(x=>x.textContent==="m-c").click(); 1`);
    await sleep(1500);
    check(name + " : confirmation demandée, encart conservé", await p.eval(`[...document.querySelectorAll("#log .msg.cmd button")].some(x=>x.textContent.startsWith("Confirmer m-c"))`));
    await sleep(9000);
    check(name + " : confirmation en attente → encart conservé > 9 s", (await p.eval(CMDS)).includes("/model"));
    await p.eval(`[...document.querySelectorAll("#log .msg.cmd button")].find(x=>x.textContent.startsWith("Confirmer m-c")).click(); 1`);
    await sleep(2500);
    const calls = await p.eval(`window.__calls`);
    check(name + " : changement de modèle réellement envoyé (--confirm)", calls.some(x => x.includes("m-c") && x.includes("--confirm")), JSON.stringify(calls));
    check(name + " : l'encart de confirmation lui-même est éphémère mais présent pour la nouvelle réponse", (await p.eval(CMDS)).filter(x => x.startsWith("/model")).length >= 1);
    await sleep(10500);
    check(name + " : tous les encarts /model retirés ~8 s après la dernière réponse", !(await p.eval(CMDS)).some(x => /^\/model/.test(x)), JSON.stringify(await p.eval(CMDS)));
    // 5. défilement : retrait d'un encart situé au-dessus de la zone lue ne décale pas la lecture
    await p.eval(`for(let i=0;i<14;i++) addMessage("assistant","ligne de remplissage "+i+" ".repeat(1)+"texte long ".repeat(8)); 1`);
    await p.eval(`runCommand("/status"); 1`); await sleep(500);
    await p.eval(`for(let i=0;i<14;i++) addMessage("assistant","après "+i+" "+"texte long ".repeat(8)); 1`);
    const before = await p.eval(`(()=>{const l=document.getElementById("log"); const cmd=document.querySelector("#log .msg.cmd"); l.scrollTop=cmd.offsetTop+cmd.offsetHeight+200; const t=[...l.querySelectorAll(".msg")].find(e=>e.getBoundingClientRect().top>l.getBoundingClientRect().top+20); const y=t.getBoundingClientRect().top; window.__t=t; return {y, cmdAbove:cmd.getBoundingClientRect().bottom<=l.getBoundingClientRect().top};})()`);
    await sleep(9000);
    const after = await p.eval(`({y:window.__t.getBoundingClientRect().top, gone:!document.querySelector("#log .msg.cmd")})`);
    check(name + " : lecture stable quand l'encart est au-dessus de la zone lue", before.cmdAbove && after.gone && Math.abs(after.y - before.y) < 2, JSON.stringify({ before, after }));
    const errs = p.consoleErrors(); check(name + " : aucune erreur console", errs.length === 0, errs.join(" | "));
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
