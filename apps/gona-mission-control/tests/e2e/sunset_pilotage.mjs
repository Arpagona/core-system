import {browser,sizes} from './sunset_pipe.mjs';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

const [real,demo,probe]=JSON.parse(readFileSync(0,'utf8'));
const [dir,format]=process.argv.slice(2);
const [,w,h]=sizes.find(s=>s[0]===format);
const started=Date.now();
let bench=false,version=100,run=701,refusal=0;
const time=delta=>new Date(Date.now()+1000*delta).toISOString();
function snapshot(name,q){
  if(name==='health')return {boards:['gona','default']};
  if(name==='b70')return {...probe,age:probe.age+(Date.now()-started)/1000};
  if(q.get('monde')==='demo')return demo;
  if(!bench)return real;
  const board=q.get('board'),other=board==='default';
  const base={monde:'reel',board,ok:true,curseur:other?5:version,seuil:15,temps:time(0),closes:0};
  const item={key:board+'/test',titre:other?'Démo · Classer les brochures':'Démo · Relire la présentation',
    zone:'production',statut:'running',run:other?902:run,agent:other?'Qwen':'Astra',modele:other?'Qwen':'Astra',
    faites:other?1:version>100?3:2,total:4,unite:'pages',suite:'Relire la page suivante',
    confirme:false,signal:time(-90),journal:[{id:98,at:time(-95),texte:'Document ouvert'}]};
  if(!other&&version>100)item.journal.unshift({id:version,at:time(-30),texte:'Page vérifiée'},
    {id:version,at:time(-30),texte:'Page vérifiée'},{id:99,at:time(-80),texte:'<b>texte de test</b>'});
  if(!other&&version===105&&run===702)Object.assign(item,{pieces:['opaque'],texte_present:false,resultat:true});
  return {...base,taches:[item,item]};
}

// Le vrai gestionnaire du parent est exécuté sur une vue vide et sans composeur.
const app=readFileSync('web/app.js','utf8');
const handler=app.slice(app.indexOf('const AtelierChat ='),app.indexOf('$("atelier-chat-x").onclick'));
assert.ok(handler.includes('ev.source === $("atelier-frame").contentWindow'));
function fixture(u){
  if(u.pathname==='/api/atelier/snapshot'&&refusal)return {type:'application/json',status:refusal,data:'{}'};
  if(u.pathname==='/api/atelier/piece')return {type:'application/json',status:404,data:'{}'};
  if(u.searchParams.has('parent'))return {type:'text/html',data:
    '<!doctype html><meta charset="utf-8"><body id="app-view" data-view="atelier"><iframe title="Atelier" id="atelier-frame" src="/atelier?vue=sunset"></iframe>'+
    '<section id="view-chat" hidden><h2>Conversation GONA</h2>Démo du parent · fil vide, aucun envoi<div id="text" tabindex="-1"></div></section><div></div>'+
    '<aside id="atelier-chat" hidden><div id="atelier-chat-slot"></div></aside><script src="/parent.js"></script>'};
  if(u.pathname==='/parent.js')return {type:'text/javascript',data:
    'const $=id=>document.getElementById(id),chatLog=$("view-chat");'+
    '$("atelier-frame").style.cssText="position:fixed;inset:0;width:100%;height:100%;border:0";'+
    '$("atelier-chat").style.cssText="position:fixed;bottom:15%;left:5%;right:5%;padding:24px;color:#fff3de;background:#0b1224;font:16px system-ui;border:2px solid #48daf2;border-radius:20px";'+handler};
}
const p=await browser(snapshot,fixture);
let checks=0;
async function check(expression){
  assert.ok(await p.evaluate(expression),expression);checks++;
}
const shot=async label=>{
  await check('document.body.scrollWidth<=innerWidth && document.querySelector("header").scrollWidth<=innerWidth');
  await p.shot(dir+'/'+format+'-'+label+'.png');
};
const close=async()=>{await p.click('#fermer');await sleep(130)};
const change=(key,value)=>p.evaluate("(()=>{const n=document.querySelector('#"+key+"');n.value='"+value+"';n.dispatchEvent(new Event('change'))})()");
try{
  await p.resize(w,h);
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:"localStorage.setItem('atelier:soleil','fixe')"});
  await p.goto('vue=sunset');
  await p.wait('document.querySelector("#titre")?.textContent.includes("Sunset")');
  await p.evaluate("document.querySelector('#decor').decode()");
  await p.click('[data-room=technique]');
  if(probe.disponible)await p.wait("document.querySelector('#mesure').textContent.includes('Mesure à')");
  await shot('b70');await close();
  await check("document.querySelector('#perso').textContent.includes('aucun ne te concerne')");
  await shot('ensemble');
  await p.click('[data-filtre=blocage]');
  await check("document.querySelectorAll('#fiche button').length===Number(document.querySelector('[data-filtre=blocage] b').textContent)");
  await close();await p.click('#poste');await p.click('.journal');
  const main=real.taches.find(t=>t.titre.includes('Sunset'));
  await check("document.querySelector('#rubrique').textContent==='Journal · "+main.run+"'");
  await check("document.querySelectorAll('#traces p').length==="+main.journal.length);
  await shot('journal');await close();
  await change('mode','demo');await p.wait('document.querySelector("#titre").textContent.includes("Charente")');
  await p.click('[data-room=technique]');await p.click('#fiche button');
  await check("document.querySelector('#mesure').textContent.includes('état courant inconnu')");
  await shot('demo-expiree');

  bench=true;
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.auto=true; window.streams=[];
    window.EventSource=class extends EventTarget{
      constructor(url){super();this.url=url;streams.push(this);window.stream=this;if(auto)setTimeout(()=>this.onopen?.(),10)}
      close(){this.closed=true}
    };
    window.emit=id=>stream.dispatchEvent(new MessageEvent('change',{lastEventId:String(id)}));
    addEventListener('DOMContentLoaded',()=>{
      const note=document.createElement('div');note.textContent='DÉMO · Banc de flux simulé';
      note.style.cssText='padding:3px;text-align:center;background:#ffb449;color:#0b1224;font:bold 13px system-ui';
      document.body.prepend(note);
    });
  `});
  await p.goto('vue=sunset');
  await p.wait("document.querySelector('#flux')?.textContent==='Connecté'");
  await p.evaluate('window.first=stream;auto=false;stream.onerror()');
  await check("first.closed && document.querySelector('#flux').textContent==='Hors ligne'");
  await shot('demo-coupure');
  await p.wait("stream!==first");
  await check("stream.url.endsWith('apres=100')");
  version=103;await p.evaluate('stream.onopen();emit(103);emit(103);emit(99)');
  await p.wait("document.querySelector('#avance').textContent.includes('3 / 4')");
  await check("document.querySelector('#flux').textContent==='Connecté' && document.querySelector('#signal').textContent.includes('non confirmée')");
  await shot('demo-reprise');
  await p.click('#poste');await p.click('.journal');
  await check("!document.querySelector('#traces b') && document.querySelectorAll('#traces p').length===3");
  await p.click('#pause');version=104;await p.evaluate('emit(104)');
  await sleep(220);
  await check("document.querySelector('#traces').textContent.includes('#103') && !document.querySelector('#traces').textContent.includes('#104')");
  await p.click('#pause');await check("document.querySelector('#traces').textContent.includes('#104')");
  run=702;version=105;await p.evaluate('emit(105)');
  await p.wait("document.querySelector('#fiche').textContent.includes('fermé')");
  await check("!document.querySelector('#traces')");
  await close();await p.click('#poste');
  await p.evaluate("Array.from(document.querySelectorAll('#fiche button')).find(e=>e.textContent.includes('Télécharger')).click()");
  await p.wait("document.querySelector('#fiche').textContent.includes('accès refusé')");
  await p.wait("document.querySelector('[data-filtre=resultat] b').textContent==='0'");
  await close();
  await p.evaluate('auto=true;window.previousStream=stream');
  await change('board','default');await p.wait("document.querySelector('#titre').textContent.includes('brochures')");
  await p.wait("document.querySelector('#flux').textContent==='Connecté'");
  await check("previousStream.closed && streams.filter(s=>!s.closed).length===1 && stream.url.includes('board=default&apres=5') && !document.body.innerText.includes('Astra')");
  await shot('demo-board');
  refusal=403;await p.evaluate('emit(6)');
  await p.wait("document.querySelector('#incident').textContent.includes('Accès refusé')");
  await check("stream.closed && !document.body.textContent.includes('brochures') && document.querySelector('[data-filtre=active] b').textContent==='–'");
  refusal=503;await change('board','gona');
  await p.wait("document.querySelector('#incident').textContent.includes('Board illisible')");
  await shot('demo-indisponible');
  refusal=0;version=103;run=701;
  await p.goto('parent=1');
  await p.wait('document.querySelector("#atelier-frame")?.contentDocument?.querySelector("#titre")?.textContent.includes("présentation")');
  await p.evaluate('window.frameDoc=document.querySelector("#atelier-frame").contentDocument;window.postMessage({source:"gona-atelier",type:"conversation:ouvrir"},location.origin)');
  await sleep(100);
  await check('AtelierChat.refuses===1 && !AtelierChat.estOuvert()');
  await p.evaluate('frameDoc.querySelector("#gona").click();frameDoc.querySelector(".primary").click()');
  await p.wait('AtelierChat.estOuvert()');
  await check('AtelierChat.messages().at(-1).accepte');
  await p.evaluate('AtelierChat.fermer({focus:false});frameDoc.querySelector("#fermer").click()');
  await sleep(220);
  await p.evaluate('frameDoc.querySelector("#poste").click();frameDoc.querySelector(".primary").click()');
  await p.wait('AtelierChat.estOuvert()');
  await check('AtelierChat.messages().filter(m=>m.accepte).length===2');
  await p.shot(dir+'/'+format+'-demo-gona.png');
  assert.ok(p.requests.every(r=>r.startsWith('GET ')&&!r.includes('/terminal')));
  assert.deepEqual(p.errors,[]);
  console.log(format,checks,'contrôles · curseur 100 → 103 · default 5 · 2 ouvertures GONA · 1 refus · 0 envoi');
}finally{p.close()}
