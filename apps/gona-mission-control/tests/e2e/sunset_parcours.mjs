// Démo synthétique exclusivement. Pas de socket, d'accès à Hermès, ni de capture en mode réel.
import assert from 'node:assert/strict';
import {setTimeout as sleep} from 'node:timers/promises';
import {browser} from './sunset_pipe.mjs';

const iso=delta=>new Date(Date.now()+delta*1000).toISOString();
let version=50, total=21, blocked=true;
function simulate(board){
  const taches=[];
  for(const [zone,n] of Object.entries({reception:7,production:1,reporte:27,termine:3})){
    for(let i=0;i<n;i++)taches.push({
      key:board+'/'+zone+i,zone,agent:i?'Beta':'Alpha',modele:'Modèle de démo',
      titre:'Démo '+board+' '+zone+i,journal:[],statut:zone==='production'?'running':zone,
      resultat:zone==='termine',bloque:zone==='reporte'&&i===0&&blocked
    });
  }
  if(blocked)Object.assign(taches[8],{motif:'Dépendance de test',categorie:'technique'});
  Object.assign(taches[7],{run:8,signal:iso(-181),confirme:true,faites:14,total,unite:'fiches examinées'});
  return {ok:true,board,monde:'reel',lecteur:'demo',temps:iso(0),seuil:180,curseur:version,closes:3,taches:[...taches,{...taches[0],agent:'Beta'}]};
}
const p=await browser((name,q)=>{
  if(name==='health')return {boards:['gona','default']};
  if(q.get('monde')==='demo')return {ok:true,board:'demo',monde:'demo',temps:iso(0),seuil:180,
    taches:[{key:'demo/a',zone:'production',titre:'Simulation Charente',agent:'Démo',journal:[],signal:iso(-4),confirme:true}]};
  return simulate(q.get('board'));
});
let checks=0;
async function check(expression){
  assert.ok(await p.evaluate(expression),expression);
  checks++;
}
const change=(id,value)=>p.evaluate(`(()=>{const n=document.querySelector('#${id}');n.value='${value}';n.dispatchEvent(new Event('change'))})()`);
const close=async()=>{await p.click('#fermer');await sleep(100)};
try{
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.EventSource=class extends EventTarget{
      constructor(url){super();window.stream=this;this.url=url;setTimeout(()=>this.onopen?.(),10)}
      close(){this.closed=true}
    };
    window.emit=id=>stream.dispatchEvent(new MessageEvent('change',{lastEventId:String(id)}));
  `});
  await p.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await p.resize(1440,900);
  await p.goto('vue=sunset');
  await p.wait('document.querySelector("#flux")?.textContent==="Connecté"');
  await check(`[...document.querySelectorAll('#compteurs b')].map(e=>e.textContent).join()==='0,1,3,1'`);
  await check(`document.querySelector('#signal').textContent.includes('activité non confirmée')`);
  await check(`!document.querySelector('#decor').hidden`);
  await p.click('[data-filtre=blocage]');await p.click('#fiche button');
  await check("document.querySelector('#fiche').textContent.includes('Dépendance de test') && document.querySelector('#fiche').textContent.includes('Alpha')");
  await close();
  await p.click('#liste');
  await check(`document.querySelectorAll('#fiche button span').length===38`);
  await close();
  await p.click('#plus');
  await p.evaluate("window.cadrage=document.querySelector('#villa').style.cssText");
  await p.click('[data-filtre="active"]');
  await p.click('#fiche button');
  await check(`document.querySelector('aside').textContent.includes('67 %')`);
  await p.resize(390,844);
  await check(`document.querySelector('aside').textContent.includes('Alpha') && document.querySelector('aside').clientWidth===390`);
  await p.resize(760,780);
  await check(`document.querySelector('aside').textContent.includes('Alpha') && document.querySelector('aside').clientWidth===760`);
  await p.resize(1440,900);
  await close();
  await check("document.querySelector('#villa').style.cssText===cadrage");
  total=null;blocked=false;version++;
  await p.evaluate('emit(51);emit(51);emit(47)');
  await p.wait(`document.querySelector('[data-filtre=blocage] b').textContent==='0'`);
  await p.click('#poste');
  await check(`!document.querySelector('progress')&&document.querySelector('aside').textContent.includes('14 fiches')`);
  await p.evaluate("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))");
  await sleep(100);
  await check("document.querySelector('aside').hidden");
  await p.evaluate("window.oldStream=stream;stream.onerror()");
  await check("document.querySelector('#flux').textContent==='Hors ligne'");
  await p.wait("window.stream!==oldStream && stream.url.includes('apres=51')");
  await change('mode','demo');
  await p.wait(`document.querySelector('#titre').textContent.includes('Charente')`);
  await check("document.body.classList.contains('demo') && stream.closed");
  await change('mode','reel');
  await p.wait(`document.querySelector('#titre').textContent.includes('gona')`);
  await change('board','default');
  await p.wait(`document.querySelector('#titre').textContent.includes('default')`);
  await check("!document.body.innerText.includes('Charente') && !document.body.classList.contains('demo')");
  await p.click('#ancien');
  await p.wait("document.querySelector('#canvas') && window.__atelier?.etat.board==='default'");
  await check("!document.querySelector('#villa')");
  assert.deepEqual(p.errors,[]);
  console.log(checks,'contrôles validés,',p.requests.length,'GET, aucune écriture');
}finally{p.close()}
