'use strict';
(()=>{
const $=q=>document.querySelector(q);
const scene=salleProduction(), params=new URLSearchParams(location.search);
const mode=$('#mode'), board=$('#board'), aside=$('aside'), body=$('#fiche');
if(params.get('board')==='default')board.add(new Option('default','default',true,true));
const filters={decision:'À toi',blocage:'Blocages',resultat:'Résultats',active:'En production',all:'Tous les dossiers'};
const zone={production:'En production',atoi:'À toi',termine:'Terminé',reporte:'Reporté',reception:'Réception',exception:'À contrôler'};
const clock=t=>t?new Date(t).toLocaleTimeString('fr-FR'):'heure inconnue';
const date=t=>t?new Date(t).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'medium'}):'date inconnue';
let source, selected, returnFocus, notice;
const demo=()=>mode.value==='demo';
const elapsed=()=>Math.max(0,Date.now()-source.received);
const now=()=>Date.parse(source.snap.temps)+elapsed()+(source.silence?source.snap.seuil*1000:0);
const stamp=t=>[t.cloture,t.fin,t.resultat].join('/');
const active=t=>t.zone==='production';
const matches={
  active,decision:t=>t.zone==='atoi',blocage:t=>t.bloque,
  resultat:t=>t.resultat,all:()=>true
};
function progress(t){
  if(!Number.isInteger(t.faites)||t.faites<0)return '';
  const count=Number.isInteger(t.total)&&t.total>=t.faites&&t.total>0?t.faites+' / '+t.total:t.faites;
  return count+' '+t.unite;
}
function signal(t){
  if(!active(t))return '';
  const age=(now()-Date.parse(t.signal))/1000;
  if(t.confirme&&age>=0&&age<=source.snap.seuil)return 'Activité confirmée il y a '+Math.floor(age)+' s';
  return (t.signal?'Dernier signal à '+clock(t.signal)+' · ':'')+'activité non confirmée';
}
function selectItems(filter){
  return source.items.filter(t=>matches[filter](t)&&
    (filter!=='resultat'||!source.last||source.last.items[t.key]!==stamp(t)));
}
function status(text,ok=false){
  $('#flux').textContent=text;
  $('#flux').classList.toggle('muet',!ok);
}
function inform(text){
  clearTimeout(notice);
  $('#message').textContent=text;$('#message').hidden=false;
  notice=setTimeout(()=>$('#message').hidden=true,5500);
}
function connection(){
  if(demo())status('Simulation',true);
  else if(source.error)status('À vérifier');
  else status(source.live?'Connecté':'Hors ligne',source.live);
  if(selected==='flux')panel();
}
function summary(){
  const s=source.snap;
  $('#periode').textContent=!s?'Lecture en cours':demo()?'Simulation locale':
    (source.last?'Depuis le '+date(source.last.at):'État au '+date(s.temps))+' · '+Math.min(s.closes,3)+' clôtures affichées';
  for(const button of document.querySelectorAll('[data-filtre]')){
    button.firstChild.textContent=s?selectItems(button.dataset.filtre).length:'–';
  }
}
function draw(){
  const t=source.main;
  $('#focus').hidden=!source.snap;
  $('#nombre').textContent=selectItems('active').length;
  $('#titre').textContent=t?.titre||'Aucune mission en production';
  $('#agent').textContent=t?(t.agent||'Agent non renseigné')+' · '+(t.journal.at(-1)?.texte||'Action inconnue'):'Voir les dossiers';
  $('#avance').textContent=t?progress(t):'';
  $('#signal').textContent=t?signal(t):'';
  $('#poste span').textContent=source.snap?(t?(t.agent||'Non attribué'):'Poste libre'):'…';
  summary();scene.frame();
  if(selected)panel();
}
function element(tag,text,cls){
  const node=document.createElement(tag);node.textContent=text;
  if(cls)node.className=cls;
  return node;
}
function action(text,fn,cls){
  const b=element('button',text,cls);b.onclick=fn;return b;
}
function chat(){
  if(window.parent===window)return inform('Ouvre l’onglet Atelier de Mission Control pour parler à GONA.');
  if(demo())return inform('Conversation réelle indisponible en démo.');
  window.parent.postMessage({source:'gona-atelier',type:'conversation:ouvrir'},location.origin);
}
function detail(root,t){
  const p=(s,cls)=>root.append(element('p',s,cls));
  const title=s=>root.append(element('h3',s));
  root.append(element('h2',t.titre));
  p([zone[t.zone],t.agent||'Agent inconnu',t.modele?(t.defaut?'Modèle par défaut · ':'Modèle configuré · ')+t.modele:''].filter(Boolean).join(' · '),'sub');
  if(active(t)){
    const line=element('p',signal(t));line.id='activite';root.append(line);
  }
  if(t.debut&&active(t)){
    const minutes=Math.floor((now()-Date.parse(t.debut))/60000);
    p('Exécution '+t.run+' · lancée à '+clock(t.debut)+(minutes>=0?' · '+minutes+' min écoulées':''),'sub');
  }
  if(t.bloque)p('⚠ Blocage · '+(t.motif||'Cause inconnue'),'alerte');
  else if(t.motif&&!active(t))p(t.motif);
  if(t.reprise)p('Reprise prévue le '+date(t.reprise));
  if(progress(t)){
    title('Avancement déclaré');
    const total=t.total, valid=Number.isInteger(total)&&total>0&&total>=t.faites;
    p(progress(t)+(valid?' · '+Math.round(100*t.faites/total)+' %':''),'bon');
    if(valid){
      const bar=element('progress','');bar.max=total;bar.value=t.faites;
      bar.setAttribute('aria-label',t.unite);root.append(bar);
    }
  }
  const last=t.journal.at(-1);
  title('Dernière action');
  p(last?last.texte+' · '+date(last.at):'Aucune action horodatée pour cette exécution.');
  title(t.resultat?'Résultat':'Résultat intermédiaire');
  if(t.extrait)p(t.extrait,'bon');
  else if(t.resultat)p('Texte enregistré sur '+t.key+(t.fin?' · '+date(t.fin):''));
  else if(t.etapes?.length)p('Étape cochée · '+t.etapes.at(-1));
  else p('Aucun résultat publié.');
  if(t.preuve)p('Preuve de carte #'+t.preuve.id+(t.preuve.etape?' · étape '+t.preuve.etape:'')+' · '+date(t.preuve.at),'bon');
  if(t.cloture)p('Clôture Kanban #'+t.cloture);
  if(t.resultat&&!t.extrait)p('Contenu non exporté · aucun fichier vérifié.','sub');
  if(t.suite){title('Suite annoncée');p(t.suite)}
  if(t.objectif){title('Dernière étape du plan');p(t.objectif)}
  const journal=element('details','');
  journal.append(element('summary','Journal · '+(t.run?'exécution '+t.run:'aucune exécution liée')));
  journal.append(element('p',t.key+' · '+t.statut));
  if(t.debut)journal.append(element('p','Début · '+date(t.debut)));
  if(t.signal)journal.append(element('p','Dernier signal · '+date(t.signal)));
  for(const e of t.journal)journal.append(element('p',date(e.at)+' · '+e.texte+' #'+e.id));
  if(!t.journal.length)journal.append(element('p','Aucun événement rattaché.'));
  root.append(journal);
  if(!demo())root.append(action('Parler à GONA',chat,'primary'));
  root.append(action('Tous les dossiers',()=>open('all')));
}
function panel(){
  const root=document.createDocumentFragment(), t=source.items.find(i=>i.key===selected);
  let title=filters[selected]||'Mission';
  if(t)detail(root,t);
  else if(filters[selected]){
    const items=selectItems(selected);
    if(!source.snap)root.append(element('p','Instantané indisponible.'));
    else if(!items.length)root.append(element('p','Aucun dossier dans cette sélection.'));
    if(selected==='resultat')root.append(element('p','Textes enregistrés parmi les trois dernières clôtures et les missions ouvertes.','sub'));
    for(const i of items){
      const b=action(i.titre,()=>open(i.key));
      b.append(element('span',[zone[i.zone],i.agent,i.bloque?'⚠ Blocage':'',progress(i)].filter(Boolean).join(' · ')));
      root.append(b);
    }
  }else if(selected==='menu'){
    title='L’Atelier';
    const old=$('#ancien').cloneNode(true);old.removeAttribute('id');
    root.append(old,action('Tous les dossiers',()=>open('all')),action('Connexion et signaux',()=>open('flux')));
    if(!demo())root.append(action('Parler à GONA',chat));
    else if(source.main)root.append(action(source.silence?'Relancer la démo':'Simuler la perte du signal',()=>{
      if(source.silence){change();return}
      source.silence=true;draw();open(source.main.key);
    }));
    root.append(element('p','Lecture seule · menu et profil dans Mission Control.','sub'));
  }else if(selected==='flux'){
    title='Connexion et signaux';
    const s=source.snap;
    root.append(element('h2',demo()?'Simulation locale':'Board '+board.value),
      element('p','Flux · '+$('#flux').textContent),
      element('p','Dernier instantané · '+date(s?.temps)),
      element('p','Curseur · '+(s?.curseur??'inconnu')),
      element('p','La connexion au board ne confirme pas l’activité. Un signal de plus de '+(s?.seuil??'…')+' s, un processus non vérifiable ou une action absente rendent l’activité incertaine.'),
      element('p','Les compteurs À toi, Blocages et En production indiquent l’état actuel. Les résultats signalent les changements dans les dossiers affichés depuis la dernière visite.'));
  }else root.append(element('p','Dossier hors de l’instantané courant.'));
  $('#rubrique').textContent=title;
  const scroll=body.scrollTop, expanded=body.querySelector('details')?.open;
  const focus=[...body.querySelectorAll('button,summary')].indexOf(document.activeElement);
  body.replaceChildren(root);
  if(expanded&&body.querySelector('details'))body.querySelector('details').open=true;
  if(focus>=0)body.querySelectorAll('button,summary')[focus]?.focus({preventScroll:true});
  body.scrollTop=scroll;
}
function open(key){
  if(!selected){
    returnFocus=document.activeElement;
    history.pushState({sunset:true},'');
    document.body.classList.add('panel');aside.hidden=false;
    scene.open();
  }
  selected=key;body.replaceChildren();panel();$('#fermer').focus({preventScroll:true});
}
function close(back=true){
  if(!selected)return;
  selected=null;aside.hidden=true;body.replaceChildren();document.body.classList.remove('panel');
  scene.close();returnFocus?.focus({preventScroll:true});
  if(back&&history.state?.sunset)history.back();
}
addEventListener('popstate',()=>close(false));
addEventListener('keydown',e=>{if(e.key==='Escape')close()});
$('#fermer').onclick=()=>close();
$('#focus').onclick=$('#poste').onclick=()=>open(source.main?.key||'all');
$('#gona').onclick=chat;
for(const key of ['menu','flux','liste'])$('#'+key).onclick=()=>open(key==='liste'?'all':key);
$('#bilan').onclick=()=>{
  $('#compteurs').hidden=!$('#compteurs').hidden;
  $('#bilan').setAttribute('aria-expanded',!$('#compteurs').hidden);
};
for(const b of document.querySelectorAll('[data-filtre]'))b.onclick=()=>open(b.dataset.filtre);

function remember(s){
  if(!s.lecteur||s.monde!=='reel')return;
  const key='atelier:visite:'+s.lecteur+':'+s.board;
  try{
    if(source.last===undefined){
      const prior=JSON.parse(localStorage.getItem(key));
      source.last=prior?.items&&prior.at?prior:null;
    }
    const items=Object.fromEntries(source.items.map(t=>[t.key,stamp(t)]));
    localStorage.setItem(key,JSON.stringify({items,at:s.temps}));
  }catch{source.last=null}
}
function connect(ctx){
  if(ctx!==source||demo()||ctx.stream||document.hidden)return;
  const url='/api/atelier/events?monde=reel&board='+ctx.board+'&apres='+ctx.snap.curseur;
  const stream=ctx.stream=new EventSource(url);
  const current=()=>ctx===source&&ctx.stream===stream;
  stream.onopen=()=>{
    if(!current())return;
    ctx.live=true;ctx.ping=Date.now();connection();refresh(ctx);
  };
  stream.addEventListener('ping',()=>{if(current())ctx.ping=Date.now()});
  stream.addEventListener('change',ev=>{
    if(!current())return;
    ctx.ping=Date.now();
    // L'événement invalide la lecture. Seul l'instantané cohérent avance le curseur.
    if(Number(ev.lastEventId)>ctx.snap.curseur)refresh(ctx);
  });
  stream.addEventListener('resync',()=>{if(current())refresh(ctx)});
  stream.onerror=()=>{
    if(!current())return;
    stream.close();ctx.stream=null;ctx.live=false;connection();
    ctx.retry=setTimeout(()=>{ctx.retry=null;connect(ctx)},2000);
  };
}
async function refresh(ctx){
  if(ctx!==source||document.hidden)return;
  if(ctx.busy){ctx.pending=true;return}
  ctx.busy=true;
  const controller=new AbortController();
  const cancel=()=>controller.abort();
  const timeout=setTimeout(cancel,10000);
  ctx.abort.signal.addEventListener('abort',cancel,{once:true});
  try{
    const r=await fetch('/api/atelier/snapshot?vue=sunset&monde='+ctx.mode+'&board='+ctx.board,
      {cache:'no-store',signal:controller.signal});
    if(!r.ok)throw Error();
    const s=await r.json();
    if(ctx!==source||document.hidden)return;
    if(!s.ok||s.monde!==ctx.mode||s.board!==(demo()?'demo':ctx.board))throw Error();
    ctx.received=Date.now();ctx.snap=s;ctx.error=false;
    ctx.items=[...new Map(s.taches.map(t=>[t.key,t])).values()];
    ctx.main=ctx.items.find(t=>active(t)&&t.confirme)||ctx.items.find(active);
    remember(s);connection();draw();
    if(!ctx.stream&&!ctx.retry)connect(ctx);
  }catch{
    if(ctx!==source)return;
    ctx.error=true;connection();
    if(!ctx.snap)inform('Lecture indisponible. Nouvelle tentative automatique.');
  }finally{
    clearTimeout(timeout);
    ctx.abort.signal.removeEventListener('abort',cancel);
    ctx.busy=false;
    if(ctx.pending){ctx.pending=false;refresh(ctx)}
  }
}
function change(){
  close();
  source?.abort.abort();source?.stream?.close();clearTimeout(source?.retry);
  source={board:board.value,mode:mode.value,items:[],abort:new AbortController()};
  document.body.classList.toggle('demo',demo());board.disabled=demo();
  $('#ancien').href='/atelier?monde='+source.mode+'&board='+source.board;
  $('#message').hidden=true;status('Lecture');scene.reset();draw();refresh(source);
}
mode.value=params.get('monde')==='demo'?'demo':'reel';
document.body.classList.toggle('demo',demo());
mode.onchange=board.onchange=change;
change();
fetch('/api/atelier/health',{cache:'no-store'}).then(r=>r.json()).then(h=>{
  if(!h.boards?.length)return;
  const preferred=board.value;
  board.replaceChildren(...h.boards.map(b=>new Option(b,b)));
  if(h.boards.includes(preferred))board.value=preferred;
  if(source.board!==board.value)change();
}).catch(()=>{});
setInterval(()=>{
  if(document.hidden)return;
  if(source.live&&Date.now()-source.ping>25000)source.stream.onerror();
  if(source.main)$('#signal').textContent=signal(source.main);
  const t=source.items.find(i=>i.key===selected);
  if(t&&$('#activite'))$('#activite').textContent=signal(t);
},1000);
setInterval(()=>{if(!demo()||!source.snap)refresh(source)},2500);
document.addEventListener('visibilitychange',()=>{
  if(document.hidden){source.stream?.close();source.stream=null;source.live=false;clearTimeout(source.retry);source.retry=null}
  else refresh(source);
});
})();
