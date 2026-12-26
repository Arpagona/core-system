// Recette navigateur GONA : « Ce que l'agent retient » sur le VRAI serveur Mission Control et le VRAI moteur Hindsight.
// Banques FICTIVES memtest-gona-alice / memtest-gona-bruno (aucune banque réelle). Identités : pont Atlas simulé (cookie signé).
// Usage : MEM_PORT=18795 node tests/e2e/memoire_browser.cjs <dossier-captures>   (Chrome CDP 9223, contextes isolés, Node >= 22)
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const out=path.resolve(process.argv[2]||'.local/memoire-gona-proof');fs.mkdirSync(out,{recursive:true});
const PORT=process.env.MEM_PORT||'18795',PAGE='http://127.0.0.1:'+PORT,KEY=Buffer.from(process.env.MEM_BRIDGE_KEY||'k'.repeat(40));
const b64=b=>Buffer.from(b).toString('base64url');
const bridge=login=>{const p=Buffer.from(login+'|'+(Math.floor(Date.now()/1000)+900));return b64(p)+'.'+crypto.createHmac('sha256',KEY).update(p).digest('hex');};
let ws,session,alice;const pending=new Map();let serial=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},30000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e,n=500){for(let i=0;i<n;i++){if(await js(e))return;await sleep(200);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
async function open(user,width=1280,height=1500){
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');await rpc('Network.enable');await rpc('Runtime.enable');
 if(user)await rpc('Network.setCookie',{name:'gona_bridge',value:bridge(user),url:PAGE,httpOnly:true,sameSite:'Strict'});
 await rpc('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<600});
 await rpc('Page.navigate',{url:PAGE});
 return {ctx,target};
}
async function openMemoire(){
 await wait(`!document.getElementById('app-view').hidden`);
 await wait(`!document.querySelector('.tab[data-view="memoire"]').hidden`);
 await js(`document.querySelector('.tab[data-view="memoire"]').click()`);
 await wait(`!document.getElementById('view-memoire').hidden && document.querySelectorAll('#memoire-list article').length>0`);
}
const factOf=txt=>`[...document.querySelectorAll('#memoire-list article')].find(a=>a.innerText.includes(${JSON.stringify(txt)}))`;
const factText=txt=>js(`(${factOf(txt)}||{}).innerText||''`);
const clickFact=(txt,label)=>js(`(()=>{const a=${factOf(txt)};const b=[...a.querySelectorAll('button')].find(x=>x.textContent===${JSON.stringify(label)});if(!b||b.disabled)throw Error('bouton absent ou désactivé');b.click();})()`);
const pageText=()=>js(`document.getElementById('view-memoire').innerText`);
const proof=()=>js(`document.getElementById('memoire-result').innerText`);
const done=`document.getElementById('memoire-result').innerText.includes('Vérifié')||document.getElementById('memoire-error').innerText.length>0||document.getElementById('memoire-result').innerText.includes('Non prouvé')`;
const confirmAndGo=async()=>{await js(`document.getElementById('memoire-confirm').click()`);await wait(`!document.getElementById('memoire-go').disabled`);await js(`document.getElementById('memoire-form').requestSubmit()`);};
(async()=>{
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.method==='Runtime.exceptionThrown')console.log('ERREUR JS',JSON.stringify(m.params.exceptionDetails).slice(0,400));const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctxs=[];
 try{
  ctxs.push(await open('alice'));await openMemoire();
  await check('A1 Alice voit ses souvenirs privés avec la portée ; pas de zone équipe ; jamais ceux de Bruno',async()=>{
   const t=await pageText();assert.ok(t.includes('ZZ-91')&&t.includes('Orvane'),t);assert.ok(!t.includes('Opaline'));
   assert.match(await factText('ZZ-91'),/🔒 privé/);
   assert.equal(await js(`document.getElementById('memoire-zone-equipe').hidden`),true);
   await shot('01-alice-liste.png');});
  await check('A2 source : extrait de l\'échange d\'origine, visible du propriétaire',async()=>{
   await js(`[...${factOf('ZZ-91')}.querySelectorAll('button')].find(b=>b.textContent==='Voir la source').click()`);
   await wait(`!!${factOf('ZZ-91')}.querySelector('blockquote')`);assert.match(await factText('ZZ-91'),/ZZ-91/);});
  await check('A3 confirmation obligatoire : le bouton ne s\'active qu\'après la case cochée',async()=>{
   await clickFact('ZZ-91','Oublier');await wait(`document.getElementById('memoire-dialog').open`);
   assert.equal(await js(`document.getElementById('memoire-go').disabled`),true);
   assert.match(await js(`document.getElementById('memoire-warning').innerText`),/privé : vous seul/);
   await shot('02-confirmation-oubli.png');await js(`document.getElementById('memoire-close').click()`);});
  await check('A4 correction : 45 jours -> 60 jours, preuve lue dans le moteur',async()=>{
   await clickFact('45 jours','Corriger');await wait(`document.getElementById('memoire-dialog').open`);
   await js(`(()=>{const t=document.getElementById('memoire-new');t.value=t.value.replace('45 jours','60 jours');})()`);
   await confirmAndGo();await wait(done,900);
   const p=await proof();assert.ok(p.includes('Vérifié dans le moteur'),p);await shot('03-correction-preuve.png');
   await js(`document.getElementById('memoire-close').click()`);
   await wait(`document.getElementById('view-memoire').innerText.includes('60 jours')`);
   const t=await pageText();assert.ok(!t.includes('45 jours'),'la liste ne montre plus l\'ancienne valeur');});
  await check('A5 oubli : ZZ-91 disparaît, preuve moteur, échange d\'origine effacé',async()=>{
   await clickFact('ZZ-91','Oublier');await wait(`document.getElementById('memoire-dialog').open`);
   await confirmAndGo();await wait(done,900);
   const p=await proof();assert.ok(p.includes('Vérifié dans le moteur')&&p.includes('Échange d\'origine effacé'),p);await shot('04-oubli-preuve.png');
   await js(`document.getElementById('memoire-close').click()`);
   await wait(`!document.getElementById('view-memoire').innerText.includes('ZZ-91')`);
   alice=await js(`fetch('/api/memoire').then(r=>r.json()).then(d=>d.faits.find(f=>f.texte.includes('Orvane')))`);assert.ok(alice&&alice.id);});
  ctxs.push(await open('bruno'));await openMemoire();
  await check('B1 Bruno : ne voit rien d\'Alice, voit le sien',async()=>{
   const t=await pageText();assert.ok(!t.includes('Orvane')&&!t.includes('60 jours')&&!t.includes('ZZ-91'));assert.ok(t.includes('Opaline-B1'));await shot('05-bruno-liste.png');});
  await check('B2 refus croisé côté serveur : identifiant d\'Alice (avec ou sans banque forgée), zone équipe, sans confirmation',async()=>{
   const r=await js(`(async()=>{const l=await (await fetch('/api/memoire')).json();const mine=l.faits[0];
     const A=${JSON.stringify(alice)};const h={'Content-Type':'application/json','X-Gona':'1'};const post=b=>fetch('/api/memoire/oublier',{method:'POST',headers:h,body:JSON.stringify(b)}).then(x=>x.status);
     return [await post({zone:'perso',id:'00000000-0000-4000-8000-000000000000',empreinte:'x',confirme:true}),
             await post({zone:'perso',bank:'memtest-gona-alice',id:A.id,empreinte:A.empreinte,confirme:true}),
             await post({zone:'perso',id:A.id,empreinte:A.empreinte,confirme:true}),
             await post({zone:'equipe',id:mine.id,empreinte:mine.empreinte,confirme:true}),
             await post({zone:'perso',id:mine.id,empreinte:mine.empreinte})];})()`);
   assert.deepEqual(r,[404,404,404,404,400],JSON.stringify(r));});
  ctxs.push(await open(null));
  await check('X1 sans session : pas d\'accès à la mémoire',async()=>{
   const r=await js(`fetch('/api/memoire').then(x=>x.status)`);assert.equal(r,401);});
  ctxs.push(await open('bruno',390,844));await openMemoire();
  await check('M1 mobile 390 px : pas de défilement horizontal, boutons de 44 px',async()=>{
   const m=await js(`({w:document.documentElement.scrollWidth,vw:innerWidth,btn:Math.min(...[...document.querySelectorAll('#memoire-list .btn')].map(b=>b.getBoundingClientRect().height))})`);
   assert.ok(m.w<=m.vw+1,JSON.stringify(m));assert.ok(m.btn>=43,JSON.stringify(m));await shot('06-mobile.png');});
  console.log('TOUT PASSE');
 }finally{for(const c of ctxs){try{await rpc('Target.disposeBrowserContext',{browserContextId:c.ctx},null);}catch{}}ws.close();}
})().catch(e=>{console.error('ECHEC',e.stack||e.message||e);process.exit(1);});
