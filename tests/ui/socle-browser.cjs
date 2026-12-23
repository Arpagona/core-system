// Recette navigateur du socle d'interface : bandeau, mobile, composeur, Markdown, image MEDIA par compte, thèmes.
// Banc : python3 dev/lancer.py --port 18800 --media-root <dossier agent> ; l'image doit être dans ce dossier.
// Banc local uniquement (dev/lancer.py sur 18800, compte fictif demo), Chrome CDP 9223, Node >= 22.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const MEDIA=process.argv[3];if(!MEDIA){console.error('usage: socle-browser.cjs <preuves> <image.png dans le dossier agent du compte demo>');process.exit(2);}
const port=process.env.MC_PORT||18800, BASE=`http://127.0.0.1:${port}`, PAGE=`http://socle-test.localhost:${port}`;
const out=path.resolve(process.argv[2]||'.local/socle-proof');fs.mkdirSync(out,{recursive:true});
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
  // ---------- bureau ----------
  await rpc('Emulation.setDeviceMetricsOverride',{width:1920,height:1080,deviceScaleFactor:1,mobile:false});
  await rpc('Page.navigate',{url:PAGE});await wait(`!document.getElementById('app-view').hidden`);
  await check('bureau : bandeau en colonne à droite, menu à gauche, horloge à deux lignes',async()=>{
   const r=await js(`(()=>{const b=document.querySelector('.bar').getBoundingClientRect(),n=document.getElementById('nav').getBoundingClientRect(),c=document.getElementById('view-chat').getBoundingClientRect();
    return {barLeft:b.left,barW:b.width,barH:b.height,vw:innerWidth,vh:innerHeight,railRight:n.right,chatRight:c.right,time:document.querySelector('#clock .clock-time').textContent,date:document.querySelector('#clock .clock-date').textContent.length,who:!document.getElementById('who').hidden,userToggle:getComputedStyle(document.getElementById('user-toggle')).display}})()`);
   assert.ok(r.barLeft>=r.vw-200&&r.barW<=200,JSON.stringify(r));assert.ok(r.barH>=r.vh-2,'bandeau pleine hauteur');assert.ok(r.railRight<=r.chatRight);
   assert.match(r.time,/^\d{2}:\d{2}$/);assert.ok(r.date>5);assert.ok(r.who);assert.equal(r.userToggle,'none');});
  await check('thème par défaut = rendu actuel d’Atlas (aucun data-theme, bandeau blanc, texte sombre)',async()=>{
   const r=await js(`(()=>{const cs=getComputedStyle(document.querySelector('.bar'));return [document.documentElement.hasAttribute('data-theme'),cs.backgroundColor,cs.color,getComputedStyle(document.body).fontFamily.startsWith('Inter')]})()`);
   assert.deepEqual(r,[false,'rgb(255, 255, 255)','rgb(15, 23, 42)',true]);});
  await check('composeur : trois commandes (＋, Dicter si disponible, Envoyer rond)',async()=>{
   const r=await js(`(()=>{const v=[...document.querySelectorAll('#chat-form button')].filter(b=>b.offsetParent!==null).map(b=>b.id);const s=document.getElementById('send').getBoundingClientRect();return {v,w:s.width,h:s.height,radius:getComputedStyle(document.getElementById('send')).borderRadius}})()`);
   assert.deepEqual(r.v,await js(`document.getElementById('mic').hidden`) ? ['morebtn','send'] : ['morebtn','mic','send'],JSON.stringify(r));assert.equal(r.w,56);assert.equal(r.h,56);});
  await check('menu ＋ : ouvre, Échap ferme et rend le focus',async()=>{
   const has=await js(`!document.getElementById('speak').hidden`);if(!has)return;
   await js(`document.getElementById('morebtn').click()`);assert.ok(await js(`!document.getElementById('composer-menu').hidden && document.getElementById('morebtn').getAttribute('aria-expanded')==='true'`));
   await shot('1b-menu-plus.png');
   await rpc('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
   assert.ok(await js(`document.getElementById('composer-menu').hidden && document.activeElement.id==='morebtn'`));});
  // ---------- Markdown et image par compte ----------
  const md='ÉCHO-MD # Titre\n\nTexte **gras** et `code`.\n\n- un\n- deux\n\n<script>window.__xss=1</script> <img src=x onerror="window.__xss=2">\n\nMEDIA:'+MEDIA+'\n\nMEDIA:/etc/passwd.png';
  await js(`(()=>{const t=document.getElementById('text');t.value=${JSON.stringify(md)};document.getElementById('chat-form').requestSubmit();})()`);
  await wait(`document.querySelectorAll('.msg.assistant h1').length>0 && document.querySelectorAll('.msg.assistant img.msg-media').length>=1`);
  await sleep(1500);
  await check('Markdown rendu (titre, gras, code, liste) et HTML du texte échappé',async()=>{
   const r=await js(`(()=>{const m=[...document.querySelectorAll('.msg.assistant')].pop();return {h1:m.querySelector('h1')?.textContent,strong:m.querySelector('strong')?.textContent,code:m.querySelector('code')?.textContent,li:m.querySelectorAll('li').length,scripts:m.querySelectorAll('script').length,imgOnerror:[...m.querySelectorAll('img')].filter(i=>i.hasAttribute('onerror')).length,xss:window.__xss||0,txt:m.textContent.includes('<script>')}})()`);
   assert.deepEqual(r,{h1:'Titre',strong:'gras',code:'code',li:2,scripts:0,imgOnerror:0,xss:0,txt:true});});
  await check('image MEDIA: affichée en vignette depuis la route du compte',async()=>{
   await wait(`[...document.querySelectorAll('.msg.assistant img.msg-media')].some(i=>i.complete&&i.naturalWidth>0)`);
   const r=await js(`(()=>{const i=[...document.querySelectorAll('.msg.assistant img.msg-media')].find(i=>i.naturalWidth>0);return [i.naturalWidth,i.getBoundingClientRect().height<=420,i.getAttribute('src').startsWith('/api/media?path=')]})()`);
   assert.deepEqual(r,[480,true,true]);});
  await shot('2-markdown-image-bureau.png');
  await check('cloisonnement : la route média refuse un chemin hors du dossier du compte',async()=>{
   const st=p=>js(`fetch('/api/media?path='+encodeURIComponent(${JSON.stringify(p)}),{headers:{'X-Arpagona':'1'}}).then(r=>r.status)`);
   assert.equal(await st(MEDIA),200);assert.equal(await st('/etc/passwd'),404);assert.equal(await st('/etc/hostname.png'),404);
   assert.equal(await st(MEDIA.replace(/\/[^/]+$/,'/../../etc/passwd.png')),404);assert.equal(await st('relatif.png'),404);
   assert.equal(await js(`fetch('/api/media?path='+encodeURIComponent(${JSON.stringify(MEDIA)})).then(r=>r.status)`),200);
   const anon=await fetch(BASE+'/api/media?path='+encodeURIComponent(MEDIA));assert.equal(anon.status,401);});
  await check('image refusée : pastille « indisponible », pas d’icône cassée',async()=>{
   assert.ok(await js(`[...document.querySelectorAll('.msg.assistant .msg-file')].some(e=>e.textContent.includes('indisponible'))`));});
  await check('clic sur l’image : plein écran, fermeture',async()=>{
   await js(`document.querySelector('.msg.assistant img.msg-media[src*="path"]').click()`);assert.ok(await js(`document.querySelector('dialog.media-lightbox')?.open===true`));
   await js(`document.querySelector('dialog.media-lightbox').close()`);});
  // ---------- thèmes ----------
  await js(tab('settings'));
  await check('thème Sobre : data-theme sur <html>, variables appliquées, mémorisé après rechargement',async()=>{
   await js(`(()=>{const s=document.getElementById('theme');s.value='sobre';s.dispatchEvent(new Event('change'));})()`);
   assert.equal(await js(`document.documentElement.getAttribute('data-theme')`),'sobre');
   assert.notEqual(await js(`getComputedStyle(document.querySelector('.bar')).backgroundColor`),'rgb(255, 255, 255)');
   await shot('3-theme-sobre-bureau.png');
   await rpc('Page.reload');await wait(`!document.getElementById('app-view').hidden`);
   assert.equal(await js(`document.documentElement.getAttribute('data-theme')`),'sobre');});
  await check('thème Atlas rétabli : attribut retiré, bandeau blanc',async()=>{
   await js(tab('settings'));await js(`(()=>{const s=document.getElementById('theme');s.value='atlas';s.dispatchEvent(new Event('change'));})()`);
   assert.equal(await js(`document.documentElement.hasAttribute('data-theme')`),false);
   assert.equal(await js(`getComputedStyle(document.querySelector('.bar')).backgroundColor`),'rgb(255, 255, 255)');});
  await check('valeur de thème inconnue en stockage : retombe sur Atlas',async()=>{
   await js(`localStorage.setItem('arpagona.theme','"><script>')`);await rpc('Page.reload');await wait(`!document.getElementById('app-view').hidden`);
   assert.equal(await js(`document.documentElement.hasAttribute('data-theme')`),false);await js(`localStorage.removeItem('arpagona.theme')`);});
  // ---------- téléphone 390 px ----------
  await rpc('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:2,mobile:true});
  await js(tab('chat'));await sleep(300);
  await check('téléphone : bandeau mince collé en haut, Menu et 👤 ≥ 44 px',async()=>{
   const r=await js(`(()=>{const b=document.querySelector('.bar'),cs=getComputedStyle(b),m=document.getElementById('nav-toggle').getBoundingClientRect(),u=document.getElementById('user-toggle').getBoundingClientRect();return {pos:cs.position,top:b.getBoundingClientRect().top,h:b.getBoundingClientRect().height,m:m.height,u:u.height,uw:u.width,body:parseFloat(getComputedStyle(document.body).paddingTop)}})()`);
   assert.equal(r.pos,'fixed');assert.equal(r.top,0);assert.ok(r.h<=56,JSON.stringify(r));assert.ok(r.m>=44&&r.u>=44&&r.uw>=44,JSON.stringify(r));assert.ok(await js(`document.getElementById('user-toggle').getBoundingClientRect().right<=innerWidth`));assert.ok(r.body>=r.h-1);});
  await check('téléphone : le bandeau reste en haut quand le fil défile',async()=>{
   await js(`window.scrollTo(0,400)`);assert.equal(await js(`document.querySelector('.bar').getBoundingClientRect().top`),0);});
  await check('téléphone : 👤 ouvre compte, heure et Quitter ; Échap referme',async()=>{
   await js(`document.getElementById('user-toggle').click()`);
   const r=await js(`(()=>{const p=document.getElementById('bar-right');const q=p.getBoundingClientRect();return [getComputedStyle(p).display,!document.getElementById('who').hidden,document.getElementById('who-name').offsetParent!==null,document.getElementById('logout').offsetParent!==null,document.querySelector('#clock .clock-time').offsetParent!==null,q.right<=innerWidth]})()`);
   assert.deepEqual(r,['flex',true,true,true,true,true]);await shot('4-bandeau-compte-telephone.png');
   await rpc('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});assert.equal(await js(`document.body.classList.contains('user-open')`),false);});
  await check('téléphone : composeur et menu ＋ dans l’écran',async()=>{
   const r=await js(`(()=>{const v=[...document.querySelectorAll('#chat-form button')].filter(b=>b.offsetParent!==null).map(b=>b.id);return {v,over:document.documentElement.scrollWidth<=innerWidth+1}})()`);
   assert.deepEqual(r.v,await js(`document.getElementById('mic').hidden`) ? ['morebtn','send'] : ['morebtn','mic','send']);assert.ok(r.over);
   const has=await js(`!document.getElementById('speak').hidden`);
   if(has){await js(`document.getElementById('morebtn').click()`);assert.ok(await js(`(()=>{const q=document.getElementById('composer-menu').getBoundingClientRect();return q.left>=0&&q.right<=innerWidth})()`));await shot('5-menu-plus-telephone.png');await js(`document.getElementById('morebtn').click()`);}});
  await check('téléphone : Markdown et image tiennent dans la largeur',async()=>{
   await js(`document.getElementById('log').scrollTop=document.getElementById('log').scrollHeight`);
   assert.ok(await js(`(()=>{const l=document.getElementById('log').getBoundingClientRect();return [...document.querySelectorAll('.msg.assistant img.msg-media')].every(i=>i.getBoundingClientRect().right<=l.right+1)})()`));
   await shot('6-chat-telephone.png');});
  await check('téléphone : menu en tiroir sous le bandeau, groupes lisibles',async()=>{
   await js(`document.getElementById('nav-toggle').click()`);
   const r=await js(`(()=>{const n=document.getElementById('nav').getBoundingClientRect(),b=document.querySelector('.bar').getBoundingClientRect();return [n.top>=b.bottom-1,n.left>=0,n.right<=innerWidth,document.querySelectorAll('#nav .rail-title').length]})()`);
   assert.equal(r[0],true);assert.equal(r[1],true);assert.equal(r[2],true);assert.ok(r[3]>=3);await shot('7-menu-telephone.png');await js(`document.getElementById('nav-toggle').click()`);});
  await js(`localStorage.setItem('arpagona.theme','sobre')`);await rpc('Page.reload');await wait(`!document.getElementById('app-view').hidden`);await sleep(300);
  await check('téléphone, thème Sobre : bandeau sombre, aucun débordement',async()=>{
   assert.notEqual(await js(`getComputedStyle(document.querySelector('.bar')).backgroundColor`),'rgb(255, 255, 255)');assert.ok(await js(`document.documentElement.scrollWidth<=innerWidth+1`));await shot('8-sobre-telephone.png');});
  await js(`localStorage.removeItem('arpagona.theme')`);
  fs.writeFileSync(path.join(out,'resultats.json'),JSON.stringify({checks,passed:checks.length},null,1));
  console.log('OK '+checks.length+' contrôles');
 } finally { await rpc('Target.disposeBrowserContext',{browserContextId:ctx},null).catch(()=>{}); ws.close(); }
})().catch(e=>{console.error(e);process.exit(1);});
