// Recette navigateur : relances de devis au bon destinataire (dossiers FICTIFS, aucun courriel réel).
// Banc local : python3 dev/lancer.py --reset --port 8791 --data D --echeances 3 ; python3 dev/seed_relances.py --data D --port 8791 --delai 40
// puis : node tests/ui/relances-browser.cjs D <dossier-captures>   (Chrome CDP 9223, contexte isolé, Node >= 22)
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),cp=require('node:child_process');
const DATA=path.resolve(process.argv[2]||'.local/dev'),out=path.resolve(process.argv[3]||'.local/relances-proof');fs.mkdirSync(out,{recursive:true});
const PORT=8791,BASE='http://127.0.0.1:'+PORT,PAGE='http://relances-test.localhost:'+PORT;
let ws,session;const pending=new Map();let serial=0;const checks=[];
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},20000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e,n=300){for(let i=0;i<n;i++){if(await js(e))return;await sleep(200);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();checks.push(name);console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
const tab=v=>js(`document.querySelector('.tab[data-view="${v}"]').click()`);
const card=ref=>`document.querySelector('#relances-list article[data-devis="${ref}"]')`;
const cardText=ref=>js(`(${card(ref)}||{}).innerText||''`);
const cardHas=(ref,txt)=>wait(`((${card(ref)}||{}).innerText||'').includes(${JSON.stringify(txt)})`);
const click=(ref,label)=>js(`[...${card(ref)}.querySelectorAll('button')].find(b=>b.textContent.includes(${JSON.stringify(label)})).click()`);
const buttons=ref=>js(`[...${card(ref)}.querySelectorAll('button')].map(b=>b.textContent)`);
const reload=async()=>{await js('loadRelances()');await sleep(300);};
async function api(cookie,p,body){const r=await fetch(BASE+p,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Arpagona':'1',Cookie:cookie},body:body?JSON.stringify(body):undefined});return {status:r.status,body:await r.json().catch(()=>({}))};}
async function login(user,pwd){const r=await fetch(BASE+'/api/login',{method:'POST',headers:{'Content-Type':'application/json','X-Arpagona':'1'},body:JSON.stringify({login:user,password:pwd})});assert.equal(r.status,200);return r.headers.getSetCookie()[0].split(';')[0];}
async function open(cookie){
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');await rpc('Network.enable');
 const sep=cookie.indexOf('=');await rpc('Network.setCookie',{name:cookie.slice(0,sep),value:cookie.slice(sep+1),url:PAGE,httpOnly:true,sameSite:'Strict'});
 await rpc('Emulation.setDeviceMetricsOverride',{width:1280,height:1500,deviceScaleFactor:1,mobile:false});
 await rpc('Page.navigate',{url:PAGE});await wait(`!document.getElementById('app-view').hidden`);
 return {ctx,target};
}
async function nouveauDevis(ref,client,contacts){
 await js(`document.getElementById('devis-new').open=true`);
 const hier=new Date(Date.now()-86400000).toISOString().slice(0,10),ancien=new Date(Date.now()-10*86400000).toISOString().slice(0,10);
 await js(`(()=>{const s=(i,v)=>{document.getElementById(i).value=v};s('devis-ref',${JSON.stringify(ref)});s('devis-client',${JSON.stringify(client)});s('devis-objet','80 pièces fictives');s('devis-envoye',${JSON.stringify(ancien)});s('devis-relance',${JSON.stringify(hier)});s('devis-contacts',${JSON.stringify(contacts)});document.getElementById('devis-form').requestSubmit();})()`);
 await wait(`document.getElementById('devis-status').textContent.includes('enregistré')`);
}
(async()=>{
 const cookie=await login('demo','demo-arpagona-2026');
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctxs=[];
 try{
  ctxs.push(await open(cookie));
  await tab('relances');await wait(`!document.getElementById('view-relances').hidden`);
  await reload();

  // Parcours 1 : échéance sans réponse -> proposition -> brouillon au bon contact
  await check('P1 la détection périodique propose la relance de A (sans action de l\'utilisateur)',async()=>{
   await wait(`(async()=>{await loadRelances();return ((${card('D-DEMO-A')}||{}).innerText||'').includes('Relance proposée');})()`,400);
   const t=await cardText('D-DEMO-A');
   assert.ok(t.includes('claire.durand@atelier-fictif-a.invalid'),'adresse exacte du dossier affichée avant approbation');
   const b=await buttons('D-DEMO-A');assert.ok(b.some(x=>x.includes('Préparer'))&&b.some(x=>x.includes('Reporter')));
   await shot('01-proposition-A.png');});
  await check('P1 préparer -> brouillon vers l\'adresse du dossier, approuvable, jamais envoyé',async()=>{
   await click('D-DEMO-A','Préparer');await cardHas('D-DEMO-A','Brouillon prêt');
   await tab('drafts');await wait(`document.getElementById('drafts-list').innerText.includes('Pour : claire.durand@atelier-fictif-a.invalid')`);
   const t=await js(`document.getElementById('drafts-list').innerText`);
   assert.ok(t.includes('D-DEMO-A')&&t.includes('Relance du devis D-DEMO-A'));await shot('02-brouillon-A.png');
   await js(`[...document.querySelectorAll('#drafts-list button')].find(b=>b.textContent==='Approuver').click()`);
   await wait(`document.getElementById('drafts-list').innerText.includes('Approuvé')`);
   const after=await js(`[...document.querySelectorAll('#drafts-list button')].map(b=>b.textContent)`);
   assert.ok(!after.some(x=>x.includes('Envoyer')),'aucun bouton d\'envoi : envoi non configuré sur le banc');await shot('03-approuve-sans-envoi.png');});

  // Parcours 2 : réponse déjà reçue -> aucune relance
  await check('P2 réponse déjà reçue : aucune relance, aucun bouton Préparer',async()=>{
   await tab('relances');await reload();
   const t=await cardText('D-DEMO-B');assert.ok(t.includes('Le client a répondu : aucune relance'),t);
   const b=await buttons('D-DEMO-B');assert.ok(!b.some(x=>x.includes('Préparer')),'pas de relance');
   const n=(await api(cookie,'/api/drafts')).body.drafts.filter(d=>d.cible.includes('forge-fictive-b')).length;assert.equal(n,0);
   await shot('04-reponse-recue-B.png');});

  // Parcours 3 : homonymes -> choix obligatoire
  await check('P3 homonymes : sans choix, aucune préparation',async()=>{
   await cardHas('D-DEMO-C','Relance proposée');
   const t=await cardText('D-DEMO-C');assert.ok(t.includes('jean.martin@martin-sa.invalid')&&t.includes('jmartin@martin-industrie.invalid')&&t.includes('Plusieurs contacts'));
   const avant=(await api(cookie,'/api/drafts')).body.drafts.length;
   await click('D-DEMO-C','Préparer');await cardHas('D-DEMO-C','choix du destinataire obligatoire').catch(async()=>{await sleep(500);});
   await sleep(600);const msg=await js(`document.getElementById('relances-list').innerText`);assert.ok(msg.includes('choix du destinataire obligatoire'),msg.slice(0,200));
   assert.equal((await api(cookie,'/api/drafts')).body.drafts.length,avant);await shot('05-homonymes-choix-obligatoire.png');});
  await check('P3 le choix humain fixe le destinataire exact',async()=>{
   await js(`${card('D-DEMO-C')}.querySelectorAll('input[type=radio]')[1].click()`);
   await click('D-DEMO-C','Préparer');await cardHas('D-DEMO-C','Brouillon prêt');
   const d=(await api(cookie,'/api/drafts')).body.drafts.filter(x=>x.corps.includes('D-DEMO-C'));
   assert.equal(d.length,1);assert.equal(d[0].cible,'jmartin@martin-industrie.invalid');await shot('06-homonymes-apres-choix.png');});

  // Rejeu : deux passages (>= 2 cycles de 3 s) sans doublon
  await check('rejeu de deux passages : ni proposition ni brouillon en double',async()=>{
   const snap=async()=>{const q=(await api(cookie,'/api/devis')).body.devis;const d=(await api(cookie,'/api/drafts')).body.drafts;return JSON.stringify([q.map(x=>[x.ref,x.relance&&x.relance.id,x.relance&&x.relance.statut]),d.length]);};
   const avant=await snap();await sleep(8000);assert.equal(await snap(),avant);});

  // Report sans doublon
  await check('report : une seule relance, statut « Reportée », stable après passages',async()=>{
   await tab('relances');await nouveauDevis('D-DEMO-G','Atelier Report Fictif','Léa Moreau <lea.moreau@report-fictif.invalid>');
   await cardHas('D-DEMO-G','Relance proposée');const id=(await api(cookie,'/api/devis')).body.devis.find(x=>x.ref==='D-DEMO-G').relance.id;
   await click('D-DEMO-G','Reporter de 3 j');await cardHas('D-DEMO-G','Reportée');await sleep(7000);await reload();
   const q=(await api(cookie,'/api/devis')).body.devis.filter(x=>x.ref==='D-DEMO-G');
   assert.equal(q.length,1);assert.equal(q[0].relance.id,id);assert.equal(q[0].relance.statut,'reportee');await shot('07-reportee.png');});

  // Réponse tardive après brouillon
  await check('réponse tardive : le brouillon est annulé, l\'approbation devient impossible',async()=>{
   await nouveauDevis('D-DEMO-F','Atelier Tardif Fictif','Hugo Petit <hugo.petit@tardif-fictif.invalid>');
   await cardHas('D-DEMO-F','Relance proposée');await click('D-DEMO-F','Préparer');await cardHas('D-DEMO-F','Brouillon prêt');
   cp.execFileSync('python3',[path.resolve(__dirname,'../../dev/seed_relances.py'),'--data',DATA,'--port',String(PORT),'--reponse','D-DEMO-F']);
   await wait(`(async()=>{await loadRelances();return ((${card('D-DEMO-F')}||{}).innerText||'').includes('Le client a répondu');})()`,200);
   await tab('drafts');await wait(`document.getElementById('drafts-list').innerText.includes('annulé : le client a répondu')`);
   const b=await js(`[...document.querySelectorAll('#drafts-list article')].filter(a=>a.innerText.includes('hugo.petit@tardif-fictif.invalid')).flatMap(a=>[...a.querySelectorAll('button')].map(x=>x.textContent))`);
   assert.ok(!b.includes('Approuver'));await shot('08-reponse-tardive-brouillon-annule.png');});

  // Second compte : source non vérifiable + aucun accès croisé
  await check('compte distinct : réponse non vérifiable = pas de relance ; aucun accès croisé',async()=>{
   const cookie2=await login('demo2','demo2-arpagona-2026');
   ctxs.push(await open(cookie2));await tab('relances');await reload();
   assert.ok(!(await js(`document.getElementById('relances-list').innerText`)).includes('D-DEMO-A'),'demo2 ne voit pas les devis de demo');
   await nouveauDevis('D-DEMO-H','Atelier Inconnu Fictif','Eva Roux <eva.roux@inconnu-fictif.invalid>');
   await cardHas('D-DEMO-H','Réponse non vérifiable');
   const t=await cardText('D-DEMO-H');assert.ok(t.includes('Ce n’est pas une absence de réponse'));
   const b=await buttons('D-DEMO-H');assert.ok(!b.some(x=>x.includes('Préparer'))&&b.some(x=>x.includes('Confirmer')));
   const id=(await api(cookie2,'/api/devis')).body.devis[0].relance.id;
   assert.equal((await api(cookie2,'/api/relances/preparer',{id})).status,409);
   assert.equal((await api(cookie,'/api/relances/preparer',{id})).status,404,'demo ne peut pas agir sur la relance de demo2');
   assert.equal((await api(cookie2,'/api/drafts')).body.drafts.length,0);await shot('09-source-non-verifiable-demo2.png');});
  console.log('\nRÉSULTAT : '+checks.length+' contrôles navigateur verts');
 }finally{for(const c of ctxs){await rpc('Target.closeTarget',{targetId:c.target},null).catch(()=>{});await rpc('Target.disposeBrowserContext',{browserContextId:c.ctx},null).catch(()=>{});}ws.close();}
})().catch(e=>{console.error('ÉCHEC',e.message);process.exit(1);});
