// Recette navigateur de la navigation latérale (une page par rubrique).
// Banc local uniquement (dev/lancer.py sur 18800, compte fictif demo), Chrome CDP 9223, Node >= 22.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const port=process.env.MC_PORT||18800, BASE=`http://127.0.0.1:${port}`, PAGE=`http://nav-test.localhost:${port}`;
const out=path.resolve(process.argv[2]||'.local/navigation-proof');fs.mkdirSync(out,{recursive:true});
let ws,session;const pending=new Map();let serial=0;const checks=[];
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},20000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e){for(let n=0;n<100;n++){try{if(await js(e))return;}catch(_){}await sleep(100);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();checks.push(name);console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
const visible=`[...document.querySelectorAll('.workspace > section')].filter(s=>!s.hidden).map(s=>s.id)`;
const tab=v=>`document.querySelector('.tab[data-view="${v}"]').click()`;
(async()=>{
 const login=await fetch(BASE+'/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-Arpagona':'1'},body:JSON.stringify({login:'demo',password:'demo-arpagona-2026'})});
 assert.equal(login.status,200);const cookie=login.headers.getSetCookie()[0].split(';')[0];
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');await rpc('Network.enable');
 const sep=cookie.indexOf('=');await rpc('Network.setCookie',{name:cookie.slice(0,sep),value:cookie.slice(sep+1),url:PAGE,httpOnly:true,sameSite:'Strict'});
 try{
  await rpc('Emulation.setDeviceMetricsOverride',{width:1920,height:1080,deviceScaleFactor:1,mobile:false});
  await rpc('Page.navigate',{url:PAGE});await wait(`!document.getElementById('app-view').hidden`);
  await check('accueil : une seule page, la conversation',async()=>{assert.deepEqual(await js(visible),['view-chat']);});
  await check('rail visible à gauche sur iMac',async()=>{const r=await js(`(()=>{const b=document.getElementById('nav').getBoundingClientRect();const c=document.getElementById('view-chat').getBoundingClientRect();return [b.width>150,b.right<=c.left,getComputedStyle(document.getElementById('nav-toggle')).display]})()`);assert.deepEqual(r,[true,true,'none']);});
  await shot('1-chat-imac.png');
  for(const v of ['kanban','missions','drafts','engagements','audit','settings'])
   await check('rubrique '+v+' seule à l’écran',async()=>{await js(tab(v));assert.deepEqual(await js(visible),['view-'+v]);assert.equal(await js(`document.querySelector('.tab.on').dataset.view`),v);assert.equal(await js(`document.querySelectorAll('[aria-current=page]').length`),1);});
  await js(tab('kanban'));await wait(`document.querySelectorAll('.task').length>0`);
  await check('le Kanban prend toute la largeur utile',async()=>{assert.ok(await js(`(()=>{const k=document.getElementById('view-kanban').getBoundingClientRect(), b=document.querySelector('.bar').getBoundingClientRect();return k.width>1300 && k.right<=b.left})()`));});
  await shot('2-kanban-imac.png');
  await check('dernière page retrouvée après rechargement',async()=>{await rpc('Page.reload');await wait(`!document.getElementById('app-view').hidden && !document.getElementById('view-kanban').hidden`);assert.deepEqual(await js(visible),['view-kanban']);});
  await check('dossier → chat ouvre la page Conversation, brouillon préservé',async()=>{
   await js(tab('chat'));await js(`(()=>{const t=document.getElementById('text');t.value='brouillon en cours';})()`);await js(tab('kanban'));await wait(`document.querySelectorAll('.task').length>0`);
   await js(`document.querySelector('.task').click()`);await wait(`document.getElementById('card-dialog').open && document.querySelector('#pilotage-dossier button')`);
   await js(`document.querySelector('#pilotage-dossier button').click()`);
   assert.deepEqual(await js(visible),['view-chat']);assert.ok(await js(`/^\\[Dossier t_/.test(document.getElementById('text').value) && document.getElementById('text').value.endsWith('brouillon en cours')`));});
  await check('paramètres : compte affiché et densité mémorisée',async()=>{await js(tab('settings'));assert.ok(await js(`document.getElementById('settings-account').textContent.includes('demo')`));
   await js(`(()=>{const d=document.getElementById('density');d.value='compact';d.dispatchEvent(new Event('change'));})()`);assert.ok(await js(`document.body.classList.contains('densite-compact')`));
   await rpc('Page.reload');await wait(`!document.getElementById('app-view').hidden`);assert.ok(await js(`document.body.classList.contains('densite-compact') && document.getElementById('density').value==='compact'`));
   await js(`(()=>{const d=document.getElementById('density');d.value='confort';d.dispatchEvent(new Event('change'));})()`);});
  await shot('3-parametres-imac.png');
  await rpc('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:2,mobile:true});
  await js(tab('chat'));
  await check('téléphone : menu replié, page pleine largeur',async()=>{assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'none');assert.ok(await js(`document.getElementById('view-chat').getBoundingClientRect().width>340`));});
  await check('téléphone : le menu s’ouvre puis se referme au choix',async()=>{await js(`document.getElementById('nav-toggle').click()`);assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'flex');assert.equal(await js(`document.getElementById('nav-toggle').getAttribute('aria-expanded')`),'true');
   await shot('4-menu-telephone.png');await js(tab('drafts'));assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'none');assert.deepEqual(await js(visible),['view-drafts']);});
  await check('aucun débordement horizontal sur téléphone',async()=>{assert.ok(await js(`document.documentElement.scrollWidth<=window.innerWidth+1`));});
  fs.writeFileSync(path.join(out,'resultats.json'),JSON.stringify({checks,passed:checks.length},null,1));
  console.log('OK '+checks.length+' contrôles');
 } finally { await rpc('Target.disposeBrowserContext',{browserContextId:ctx},null).catch(()=>{}); ws.close(); }
})().catch(e=>{console.error(e);process.exit(1);});
