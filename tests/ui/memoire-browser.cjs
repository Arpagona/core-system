// Recette navigateur : « Ce que l'agent retient » (souvenirs FICTIFS, banques memtest-*, jamais de banque réelle).
// Banc : API + portier jetables devant le vrai moteur Hindsight (voir reports/ : banc memtest).
// Usage : MEM_PORT=18880 node tests/ui/memoire-browser.cjs <dossier-captures>   (Chrome CDP 9223, contextes isolés, Node >= 22)
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=path.resolve(process.argv[2]||'.local/memoire-proof');fs.mkdirSync(out,{recursive:true});
const PORT=process.env.MEM_PORT||'18880',BASE='http://127.0.0.1:'+PORT,PAGE='http://memoire-test.localhost:'+PORT;
const PW={alice:'mot-de-passe-alice-1',bruno:'mot-de-passe-bruno-1',carla:'mot-de-passe-carla-1'};
let ws,session;const pending=new Map();let serial=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},30000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e,n=400){for(let i=0;i<n;i++){if(await js(e))return;await sleep(200);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
async function login(user){const r=await fetch(BASE+'/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-Arpagona':'1'},body:JSON.stringify({login:user,password:PW[user]})});assert.equal(r.status,200);return r.headers.getSetCookie()[0].split(';')[0];}
async function open(user,width=1280,height=1500){
 const cookie=await login(user);
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');await rpc('Network.enable');
 const sep=cookie.indexOf('=');await rpc('Network.setCookie',{name:cookie.slice(0,sep),value:cookie.slice(sep+1),url:PAGE,httpOnly:true,sameSite:'Strict'});
 await rpc('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<600});
 await rpc('Page.navigate',{url:PAGE});await wait(`!document.getElementById('app-view').hidden`);
 await js(`document.querySelector('.tab[data-view="memoire"]').click()`);
 await wait(`!document.getElementById('view-memoire').hidden && document.querySelectorAll('#memoire-list article').length>0`);
 return {ctx,target};
}
const factOf=txt=>`[...document.querySelectorAll('#memoire-list article')].find(a=>a.innerText.includes(${JSON.stringify(txt)}))`;
const factText=txt=>js(`(${factOf(txt)}||{}).innerText||''`);
const factBtn=(txt,label)=>js(`(()=>{const a=${factOf(txt)};const b=a&&[...a.querySelectorAll('button')].find(x=>x.textContent===${JSON.stringify(label)});return b?{disabled:b.disabled,title:b.title}:null})()`);
const clickFact=(txt,label)=>js(`${factOf(txt)}.querySelector('button.${label==='Oublier'?'danger':'ghost'}:not([disabled])') ? [...${factOf(txt)}.querySelectorAll('button')].find(x=>x.textContent===${JSON.stringify(label)}).click() : (()=>{throw Error('bouton absent ou désactivé')})()`);
const pageText=()=>js(`document.getElementById('view-memoire').innerText`);
const proof=()=>js(`document.getElementById('memoire-result').innerText`);
const confirmAndGo=async()=>{await js(`document.getElementById('memoire-confirm').click()`);await wait(`!document.getElementById('memoire-go').disabled`);await js(`document.getElementById('memoire-form').requestSubmit()`);};
(async()=>{
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctxs=[];
 try{
  // --- Alice, propriétaire -------------------------------------------------------------
  ctxs.push(await open('alice'));
  await check('A1 Alice voit ses souvenirs privés ET ceux de l\'équipe, avec la portée',async()=>{
   const t=await pageText();
   assert.ok(t.includes('Orvane')&&t.includes('ZZ-91'),'ses souvenirs privés');
   assert.ok(t.includes('Cobaltine-T1')&&t.includes('jeudi'),'les souvenirs d\'équipe');
   assert.ok(!t.includes('Opaline-B1'),'jamais le privé de Bruno');
   assert.match(await factText('ZZ-91'),/🔒 privé/);assert.match(await factText('Cobaltine-T1'),/👥 équipe/);
   await shot('01-alice-liste.png');});
  await check('A2 source : privé = échange d\'origine consultable, équipe = jamais le message d\'origine',async()=>{
   const t=await factText('Cobaltine-T1');assert.match(t,/Message d'origine reste privé|message d'origine reste privé/i);assert.ok(!t.includes('Voir la source'));
   await js(`[...${factOf('ZZ-91')}.querySelectorAll('button')].find(b=>b.textContent==='Voir la source').click()`);
   await wait(`!!${factOf('ZZ-91')}.querySelector('blockquote')`);
   assert.match(await factText('ZZ-91'),/casier ZZ-91/);});
  await check('A3 droits : Alice modifie son fait d\'équipe, pas celui de Bruno (bouton désactivé + raison)',async()=>{
   const mine=await factBtn('Cobaltine-T1','Oublier');assert.equal(mine.disabled,false);
   const other=await factBtn('jeudi','Oublier');assert.equal(other.disabled,true);assert.match(other.title,/bruno/);
   assert.match(await factText('jeudi'),/Seuls l'auteur \(bruno\)/);});
  await check('A4 confirmation obligatoire : « Oublier » ne s\'active qu\'après la case cochée',async()=>{
   await clickFact('ZZ-91','Oublier');await wait(`document.getElementById('memoire-dialog').open`);
   assert.equal(await js(`document.getElementById('memoire-go').disabled`),true);
   assert.match(await js(`document.getElementById('memoire-warning').innerText`),/privé : vous seul/);
   await shot('02-confirmation-oubli.png');
   await js(`document.getElementById('memoire-close').click()`);});
  await check('A5 correction : 45 jours -> 60 jours, preuve lue dans le moteur',async()=>{
   await clickFact('45 jours','Corriger');await wait(`document.getElementById('memoire-dialog').open`);
   await js(`(()=>{const t=document.getElementById('memoire-new');t.value=t.value.replace('45 jours','60 jours');})()`);
   await confirmAndGo();await wait(`document.getElementById('memoire-result').innerText.includes('Vérifié')||document.getElementById('memoire-error').innerText.length>0||document.getElementById('memoire-result').innerText.includes('Non prouvé')`);
   const p=await proof();assert.ok(p.includes('Vérifié dans le moteur'),p);await shot('03-correction-preuve.png');
   await js(`document.getElementById('memoire-close').click()`);
   const t=await pageText();assert.ok(t.includes('60 jours')&&!t.includes('45 jours'),'la liste montre la nouvelle valeur');});
  await check('A6 oubli : ZZ-91 disparaît de la liste, preuve moteur, échange d\'origine effacé',async()=>{
   await clickFact('ZZ-91','Oublier');await wait(`document.getElementById('memoire-dialog').open`);
   await confirmAndGo();await wait(`document.getElementById('memoire-result').innerText.includes('Vérifié')||document.getElementById('memoire-error').innerText.length>0||document.getElementById('memoire-result').innerText.includes('Non prouvé')`);
   const p=await proof();assert.ok(p.includes('Vérifié dans le moteur')&&p.includes('Échange d\'origine effacé'),p);await shot('04-oubli-preuve.png');
   await js(`document.getElementById('memoire-close').click()`);
   await wait(`!document.getElementById('view-memoire').innerText.includes('ZZ-91')`);});
  await check('A7 oubli de son fait d\'équipe : disparaît pour tous (vérifié chez Bruno ensuite)',async()=>{
   await clickFact('Cobaltine-T1','Oublier');await wait(`document.getElementById('memoire-dialog').open`);
   assert.match(await js(`document.getElementById('memoire-warning').innerText`),/partagé avec l'équipe/);
   await confirmAndGo();await wait(`document.getElementById('memoire-result').innerText.includes('Vérifié')||document.getElementById('memoire-error').innerText.length>0||document.getElementById('memoire-result').innerText.includes('Non prouvé')`);
   assert.ok((await proof()).includes('Vérifié dans le moteur'),await proof());await js(`document.getElementById('memoire-close').click()`);});

  // --- Bruno, autre compte ---------------------------------------------------------------
  ctxs.push(await open('bruno'));
  await check('B1 Bruno : ne voit ni le privé d\'Alice ni le fait d\'équipe oublié ; voit le sien et l\'équipe',async()=>{
   const t=await pageText();
   assert.ok(!t.includes('Orvane')&&!t.includes('60 jours')&&!t.includes('Cobaltine')&&!t.includes('ZZ-91'));
   assert.ok(t.includes('Opaline-B1')&&t.includes('jeudi'));await shot('05-bruno-liste.png');});
  await check('B2 refus croisé côté serveur, même en contournant l\'écran (identifiants et zone de l\'autre)',async()=>{
   const r=await js(`(async()=>{const l=await (await fetch('/api/memoire')).json();const mine=l.faits.find(f=>f.texte.includes('jeudi'));
     const h={'Content-Type':'application/json','X-Arpagona':'1'};
     const forged=await fetch('/api/memoire/oublier',{method:'POST',headers:h,body:JSON.stringify({zone:'perso',id:'00000000-0000-4000-8000-000000000000',empreinte:'x',confirme:true})});
     const bank=await fetch('/api/memoire/oublier',{method:'POST',headers:h,body:JSON.stringify({zone:'perso',bank:'memtest-alice',id:mine.id,empreinte:mine.empreinte,confirme:true})});
     const noconf=await fetch('/api/memoire/oublier',{method:'POST',headers:h,body:JSON.stringify({zone:'equipe',id:mine.id,empreinte:mine.empreinte})});
     return [forged.status,bank.status,noconf.status];})()`);
   assert.deepEqual(r,[404,404,400],JSON.stringify(r));});

  // --- Carla, administratrice ---------------------------------------------------------------
  ctxs.push(await open('carla'));
  await check('C1 administratrice : ne lit pas le privé des autres, modifie l\'équipe',async()=>{
   const t=await pageText();assert.ok(!t.includes('Opaline-B1')&&!t.includes('Orvane'));
   assert.equal((await factBtn('jeudi','Oublier')).disabled,false);await shot('06-admin-liste.png');
   await clickFact('jeudi','Oublier');await wait(`document.getElementById('memoire-dialog').open`);await confirmAndGo();
   await wait(`document.getElementById('memoire-result').innerText.includes('Vérifié')||document.getElementById('memoire-error').innerText.length>0||document.getElementById('memoire-result').innerText.includes('Non prouvé')`);
   assert.ok((await proof()).includes('Vérifié dans le moteur'),await proof());});

  // --- mobile ------------------------------------------------------------------------------
  ctxs.push(await open('bruno',390,844));
  await check('M1 mobile 390 px : pas de défilement horizontal, boutons de 44 px',async()=>{
   const m=await js(`({w:document.documentElement.scrollWidth,vw:innerWidth,btn:Math.min(...[...document.querySelectorAll('#memoire-list .btn')].map(b=>b.getBoundingClientRect().height))})`);
   assert.ok(m.w<=m.vw+1,JSON.stringify(m));assert.ok(m.btn>=43,JSON.stringify(m));await shot('07-mobile.png');});
  console.log('TOUT PASSE');
 }finally{for(const c of ctxs){try{await rpc('Target.disposeBrowserContext',{browserContextId:c.ctx},null);}catch{}}ws.close();}
})().catch(e=>{console.error('ECHEC',e.stack||e.message||e);process.exit(1);});
