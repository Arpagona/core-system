// Banc synthétique. Tous les messages sont émis localement vers le vrai code client.
import assert from 'node:assert/strict';
import {setTimeout as sleep} from 'node:timers/promises';
import {browser} from './sunset_pipe.mjs';

let cursor=10,zone='reception',age=0,finished;
const time=()=>new Date().toISOString();
const p=await browser((name,q)=>{
  if(name==='health')return {boards:['gona','default']};
  if(name==='b70')return {ok:true,disponible:true,age,at:time(),temperature:63};
  const board=q.get('board');
  return {ok:true,monde:'reel',board,temps:time(),lecteur:'demo',seuil:10,curseur:cursor,closes:zone==='termine'?1:0,
    taches:[{key:board+'/x',titre:'Fixture démo '+cursor,zone,journal:[],run:1,agent:'Qwen',
      statut:({production:'running',atoi:'blocked',termine:'done',reporte:'scheduled'})[zone]||'ready',
      bloque:zone==='atoi',categorie:zone==='atoi'?'decision':null,cloture:zone==='termine'?cursor:null,
      resultat:zone==='termine',fin:finished,
      outil:zone==='production'?'terminal':null,signal:time(),confirme:zone==='production'}]};
});
let checks=0;
async function check(expression){
  assert.ok(await p.evaluate(expression),expression);
  checks++;
}
async function event(id,kind,next,lag=0){
  cursor=id;zone=next;finished=zone==='termine'?time():null;
  await p.evaluate('emit('+JSON.stringify({id,monde:'reel',board:'gona',task_id:'x',run_id:1,kind,
    at:new Date(Date.now()+lag).toISOString()})+')');
  await p.wait('window.reads>0 && document.querySelector("#nombre").textContent==="'+(next==='production'?1:0)+'"');
  await sleep(120);
}
try{
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.reads=0;window.crossings=0;
    const fetchOld=window.fetch;
    window.fetch=(url,options)=>{
      if(url.includes('snapshot'))reads++;
      return fetchOld(url,options)
    };
    const animateOld=Element.prototype.animate;
    Element.prototype.animate=function(...args){
      if(this.classList.contains('dossier'))crossings++;
      return animateOld.apply(this,args);
    };
    window.EventSource=class extends EventTarget{
      constructor(){super();window.stream=this;setTimeout(()=>this.onopen?.(),5)}
      close(){this.closed=true}
    };
    window.emit=data=>stream.dispatchEvent(new MessageEvent('change',{lastEventId:String(data.id),data:JSON.stringify(data)}));
  `});
  await p.resize(1440,900);
  await p.goto('vue=sunset&b70_s=2');
  await p.wait('window.reads>=2');
  await sleep(180);
  await check("document.querySelector('[data-room=reception] b').textContent==='1'");
  await event(11,'claimed','production');
  await check("crossings===1 && document.querySelector('#outil').textContent==='>_'");
  await check("document.querySelector('#signal').textContent.includes('Activité confirmée')");
  await p.evaluate('emit({id:11});emit({id:8})');
  await sleep(120);
  await check('crossings===1');
  await event(15,'unblocked','reception');
  await check('crossings===1');
  await event(16,'claimed','production',-90000);
  await check("crossings===1 && document.querySelector('#titre').textContent.includes('16')");
  await event(17,'scheduled','reporte');
  await check('crossings===2');
  await p.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await event(18,'claimed','production');
  await check('crossings===2');
  await event(19,'blocked','atoi');
  await p.wait("document.querySelector('#attente').textContent.includes('1 décision')");
  await check("!document.querySelector('#parapheur').hidden && document.querySelector('#causes').textContent.includes('1 décision')");
  await p.click('[data-filtre=decision]');
  await check("document.querySelectorAll('#fiche button').length===1");
  await p.click('#fermer');await sleep(100);
  await event(20,'completed','termine');
  await p.wait("document.querySelector('[data-filtre=resultat] b').textContent==='1'");
  await check("document.querySelector('#parapheur').hidden && document.querySelector('[data-filtre=blocage] b').textContent==='0'");
  await p.click('[data-filtre=resultat]');
  await p.click('#fiche button');
  await check("document.querySelector('#fiche').textContent.includes('Texte enregistré sur gona/x') && document.querySelector('#fiche').textContent.includes('Aucun fichier joint')");
  await p.click('#fermer');await sleep(100);
  await p.click('[data-room=technique]');
  await p.wait("document.querySelector('#mesure').textContent.includes('Mesure à')");
  await check("document.querySelector('#fiche').textContent.includes('63 °C')");
  age=80;
  await p.wait("document.querySelector('#mesure').textContent.includes('état courant inconnu')");
  await check("!document.querySelector('#fiche').textContent.includes('Arrêté')");
  await p.click('#fermer');await sleep(100);
  await p.click('#menu');
  await p.evaluate("Array.from(document.querySelectorAll('#fiche button')).find(e=>e.textContent.includes('Figer')).click()");
  await check("document.querySelector('#scene').dataset.heure==='soir'");
  await p.click('#fermer');await sleep(100);
  await p.goto('vue=sunset');
  await p.wait("document.querySelector('#periode')?.textContent.includes('Résultats depuis')");
  await check("document.querySelector('[data-filtre=resultat] b').textContent==='0' && document.querySelector('[data-room=termine] b').textContent==='1'");
  assert.deepEqual(p.errors,[]);
  console.log(checks+' contrôles villa, 2 traversées confirmées sur 8 changements de zone');
}finally{p.close()}
