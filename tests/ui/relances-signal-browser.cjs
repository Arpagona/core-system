// Recette navigateur : signal spontané des relances (dossiers FICTIFS, aucun courriel). Atlas (comptes jetables) ou banc local.
// Usage : node tests/ui/relances-signal-browser.cjs <dossier-captures> <port> <cookie-nom=valeur> [delai_s=45]
// Chrome CDP 9223, contexte isolé. Le test ne clique JAMAIS sur « Relances » ni sur « Envoyer » : le signal doit arriver
// dans la Conversation (onglet affiché pendant toute l'attente).
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=path.resolve(process.argv[2]),PORT=process.argv[3]||'8700',COOKIE=process.argv[4],DELAI=Number(process.argv[5]||45);
fs.mkdirSync(out,{recursive:true});
const BASE='http://127.0.0.1:'+PORT,PAGE='http://relances-signal.localhost:'+PORT;
let ws,session;const pending=new Map();let serial=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},20000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e,n=600){for(let i=0;i<n;i++){if(await js(e))return;await sleep(500);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
async function api(p,body){const r=await fetch(BASE+p,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Arpagona':'1',Cookie:COOKIE},body:body?JSON.stringify(body):undefined});return {status:r.status,body:await r.json().catch(()=>({}))};}
const log=()=>js(`document.getElementById('log').innerText`);
const signals=async(ref)=>((await log()).match(new RegExp('Relance à proposer — devis '+ref,'g'))||[]).length;
(async()=>{
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');await rpc('Network.enable');
 const sep=COOKIE.indexOf('=');await rpc('Network.setCookie',{name:COOKIE.slice(0,sep),value:COOKIE.slice(sep+1),url:PAGE,httpOnly:true,sameSite:'Strict'});
 await rpc('Emulation.setDeviceMetricsOverride',{width:1280,height:1300,deviceScaleFactor:1,mobile:false});
 await rpc('Page.navigate',{url:PAGE});await wait(`!document.getElementById('app-view').hidden`);
 await check('départ : onglet Conversation affiché, vue Relances jamais ouverte',async()=>{
  assert.equal(await js(`document.getElementById('view-chat').hidden`),false);
  assert.equal(await js(`document.getElementById('view-relances').hidden`),true);});
 const sid=Date.now().toString(36).toUpperCase();
 const now=Date.now()/1000, ancien=now-10*86400, echeance=now+DELAI;
 const A='SIG-A-'+sid,B='SIG-B-'+sid,C='SIG-C-'+sid;
 const dossier=(ref,client,contacts)=>api('/api/devis',{ref,client,objet:'20 pièces fictives',envoye_le:ancien,relance_le:echeance,contacts});
 assert.equal((await dossier(A,'Alpha Fictif',[{nom:'Zoé Lacroix',courriel:'zoe.lacroix@alpha-fictif.invalid'}])).status,201);
 assert.equal((await dossier(B,'Beta Fictif',[{nom:'Luc Bernard',courriel:'luc.bernard@beta-fictif.invalid'}])).status,201);
 assert.equal((await dossier(C,'Gamma Fictif',[{nom:'Jean Martin',courriel:'jmartin@gamma-un.invalid'},{nom:'Jean Martin',courriel:'j.martin@gamma-deux.invalid'}])).status,201);
 const dv=(await api('/api/devis')).body.devis;const id=r=>dv.find(d=>d.ref===r).id;
 // A : l'utilisateur atteste « aucune réponse » (sans flux de messagerie) ; C idem ; B : réponse reçue déclarée.
 assert.equal((await api('/api/devis/confirmer',{id:id(A)})).status,200);
 assert.equal((await api('/api/devis/confirmer',{id:id(C)})).status,200);
 assert.equal((await api('/api/devis/reponse',{id:id(B)})).status,200);
 const avant=JSON.stringify([(await api('/api/drafts')).body.drafts.length]);
 await check('avant l\'échéance : aucun signal',async()=>{assert.equal(await signals(A)+await signals(C)+await signals(B),0);});
 await check('P1 à l\'échéance, le signal arrive dans la conversation sans ouvrir Relances',async()=>{
  await wait(`document.getElementById('log').innerText.includes(${JSON.stringify('Relance à proposer — devis '+A)})`,(DELAI+120)*2);
  const t=await log();assert.ok(t.includes('zoe.lacroix@alpha-fictif.invalid'));
  assert.equal(await js(`document.getElementById('view-relances').hidden`),true);
  await shot('S1-signal-conversation.png');});
 await check('P3 homonymes : le signal demande de choisir, ne choisit pas',async()=>{
  await wait(`document.getElementById('log').innerText.includes(${JSON.stringify('Relance à proposer — devis '+C)})`,60);
  const t=await log();assert.ok(t.includes('choisir'));
  await shot('S2-signal-homonymes.png');});
 await check('P2 réponse reçue : aucun signal pour B',async()=>{assert.equal(await signals(B),0);});
 await check('anti-doublon : 65 s plus tard toujours un seul signal par devis',async()=>{
  await sleep(65000);await js('loadConversation()');await sleep(1500);
  assert.equal(await signals(A),1);assert.equal(await signals(C),1);assert.equal(await signals(B),0);});
 await check('aucun brouillon créé ni envoi par le signal',async()=>{
  assert.equal(JSON.stringify([(await api('/api/drafts')).body.drafts.length]),avant);});
 await check('report : le signal ne revient pas pendant le report',async()=>{
  const dv2=(await api('/api/devis')).body.devis;const fu=dv2.find(d=>d.ref===A).relance;
  assert.equal((await api('/api/relances/reporter',{id:fu.id,jours:3})).status,200);
  await sleep(65000);await js('loadConversation()');await sleep(1500);
  assert.equal(await signals(A),1);
  await shot('S3-apres-report.png');});
 console.log('refs',A,B,C);
 await rpc('Target.disposeBrowserContext',{browserContextId:ctx},null).catch(()=>{});
 process.exit(0);
})().catch(e=>{console.error('FAIL',e.message);process.exit(1);});
