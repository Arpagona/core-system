// Recette navigateur GONA (bac à sable tests/e2e/sandbox.py 8719, Chrome CDP 9223).
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const PAGE=process.env.BASE||'http://127.0.0.1:8719';const out=path.resolve(process.argv[2]||'nav-proof');fs.mkdirSync(out,{recursive:true});
let ws,session;const pending=new Map();let serial=0;const checks=[];const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function rpc(method,params={},sid=session){return new Promise((resolve,reject)=>{const id=++serial;const t=setTimeout(()=>{pending.delete(id);reject(Error('CDP timeout '+method));},20000);pending.set(id,{resolve,reject,t});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});}
async function js(e){const r=await rpc('Runtime.evaluate',{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.result?.description||r.exceptionDetails.text);return r.result?.value;}
async function wait(e){for(let n=0;n<100;n++){if(await js(e))return;await sleep(100);}throw Error('UI timeout: '+e);}
async function check(name,fn){await fn();checks.push(name);console.log('PASS '+name);}
async function shot(name){const r=await rpc('Page.captureScreenshot',{format:'png'});fs.writeFileSync(path.join(out,name),Buffer.from(r.data,'base64'));}
const visible=`[...document.querySelectorAll('.workspace > section')].filter(s=>getComputedStyle(s).display!=='none').map(s=>s.id)`;
const tab=v=>["kanban","pilotage"].includes(v)?`openView("${v}")`:`document.querySelector('.tab[data-view="${v}"]').click()`;
(async()=>{
 const ver=await fetch('http://127.0.0.1:9223/json/version').then(r=>r.json());
 ws=new WebSocket(ver.webSocketDebuggerUrl);await new Promise((a,b)=>{ws.onopen=a;ws.onerror=b;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);const p=m.id&&pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.t);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);};
 const ctx=(await rpc('Target.createBrowserContext',{},null)).browserContextId;
 const target=(await rpc('Target.createTarget',{url:'about:blank',browserContextId:ctx},null)).targetId;
 session=(await rpc('Target.attachToTarget',{targetId:target,flatten:true},null)).sessionId;
 await rpc('Page.enable');
 try{
  await rpc('Emulation.setDeviceMetricsOverride',{width:1920,height:1080,deviceScaleFactor:1,mobile:false});
  await rpc('Page.navigate',{url:PAGE+'/?t=sandbox-token'});await wait(`document.getElementById('app-view')?.hidden===false`);await sleep(800);
  await check('accueil : une seule page, la conversation',async()=>{assert.deepEqual(await js(visible),['view-chat']);});
  await check('rail à gauche, sans bouton Menu',async()=>{const r=await js(`(()=>{const b=document.getElementById('nav').getBoundingClientRect();const c=document.getElementById('view-chat').getBoundingClientRect();return [b.width>150,b.right<=c.left,getComputedStyle(document.getElementById('nav-toggle')).display]})()`);assert.deepEqual(r,[true,true,'none']);});
  await check('menu : vues internes absentes, icônes décoratives',async()=>{
    assert.ok(await js(`!document.querySelector('#nav [data-view=kanban], #nav [data-view=pilotage]') &&
      [...document.querySelectorAll('#nav .tab')].every(t=>t.querySelectorAll('svg[aria-hidden="true"][width="16"][height="16"]').length===1)`));
  });
  await shot('1-chat-imac.png');
  await check('Travail : compteur replié puis badge au retour',async()=>{
    assert.ok(await js(`(()=>{
      const group=document.querySelector('#nav .px-gt[data-pxg=travail]');
      const badge=document.getElementById('reports-badge');
      const tasks=document.getElementById('tasks-badge');
      const saved=[badge.textContent,badge.hidden,tasks.hidden];
      tasks.hidden=true; badge.textContent='12'; badge.hidden=false;
      group.click();
      const folded=group.querySelector('.px-gt-n').innerText==='12' && !badge.offsetWidth;
      group.click();
      const ok=folded && badge.offsetWidth && badge.getBoundingClientRect().left >=
        badge.parentElement.querySelector('.px-label').getBoundingClientRect().right;
      [badge.textContent,badge.hidden,tasks.hidden]=saved;
      return ok;
    })()`));
  });
  for(const v of ['kanban','pilotage','tasks','settings']) await check('rubrique '+v+' seule',async()=>{await js(tab(v));await sleep(300);assert.deepEqual(await js(visible),['view-'+v]);});
  await js(tab('kanban'));await sleep(1200);
  await check('Kanban pleine largeur',async()=>{assert.ok(await js(`document.getElementById('view-kanban').getBoundingClientRect().width>1350`));});
  await shot('2-kanban-imac.png');
  await check('dernière page retrouvée',async()=>{await rpc('Page.reload');await wait(`document.getElementById('app-view')?.hidden===false`);await sleep(800);assert.deepEqual(await js(visible),['view-kanban']);});
  await check('chat fonctionne toujours',async()=>{await js(tab('chat'));await js(`(()=>{document.getElementById('text').value='bonjour nav';document.getElementById('chat-form').requestSubmit();})()`);await wait(`document.getElementById('log').textContent.includes('Réponse à : bonjour nav')`);});
  await check('paramètres : densité mémorisée',async()=>{await js(tab('settings'));await js(`(()=>{const d=document.getElementById('density');d.value='compact';d.dispatchEvent(new Event('change'));})()`);await rpc('Page.reload');await wait(`document.getElementById('app-view')?.hidden===false`);assert.ok(await js(`document.body.classList.contains('densite-compact')`));await js(`(()=>{const d=document.getElementById('density');d.value='confort';d.dispatchEvent(new Event('change'));})()`);});
  await rpc('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:2,mobile:true});await js(tab('chat'));await sleep(300);
  await check('téléphone : menu replié',async()=>{assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'none');assert.deepEqual(await js(visible),['view-chat']);});
  await check('téléphone : menu ouvre Tâches',async()=>{await js(`document.getElementById('nav-toggle').click()`);assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'grid');await sleep(450);await shot('3-menu-telephone.png');await js(tab('tasks'));await sleep(300);assert.equal(await js(`getComputedStyle(document.getElementById('nav')).display`),'none');assert.deepEqual(await js(visible),['view-tasks']);});
  await check('pas de débordement horizontal',async()=>{assert.ok(await js(`document.documentElement.scrollWidth<=window.innerWidth+1`));});
  console.log('OK '+checks.length+' contrôles');
 } finally { await rpc('Target.disposeBrowserContext',{browserContextId:ctx},null).catch(()=>{}); ws.close(); }
})().catch(e=>{console.error(e);process.exit(1);});
