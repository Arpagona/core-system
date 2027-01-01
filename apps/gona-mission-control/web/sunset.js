'use strict';
(()=>{
const $=q=>document.querySelector(q);
const scene=salleProduction(), params=new URLSearchParams(location.search);
const mode=$('#mode'), board=$('#board'), aside=$('aside'), body=$('#fiche');
if(params.get('board')==='default')board.add(new Option('default','default',true,true));
const filters={reception:'Réception',reporte:'Archives · reports',termine:'Livrables · terminé',atoi:'À toi',decision:'À toi',blocage:'Blocages',resultat:'Résultats',active:'Production',all:'Tous les dossiers'};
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
  reception:t=>t.zone==='reception',reporte:t=>t.zone==='reporte',termine:t=>t.zone==='termine',
  atoi:t=>t.zone==='atoi',active,decision:t=>t.zone==='atoi',blocage:t=>t.bloque,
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
  if(t.confirme&&age>=0&&age<=source.snap.seuil)return (demo()?'Simulation':'Activité confirmée')+' il y a '+Math.floor(age)+' s';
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
  const n=s?Math.min(s.closes||0,3):0;
  const period=source.last?'Résultats depuis le '+date(source.last.at):'État au '+date(s?.temps);
  $('#periode').textContent=!s?'Lecture en cours':demo()?'Simulation locale':
    period+' · dossiers ouverts et '+n+' derniers terminés';
  const blocked=selectItems('blocage');
  const breakdown=[['decision','décision'],['technique','technique'],['arret','arrêt'],['echec','échec'],['autre','autre']];
  $('#causes').textContent=breakdown.map(([key,label],i)=>{
    const count=blocked.filter(t=>(t.categorie||'autre')===key).length;
    return count||i<2?count+' '+label+(count>1?'s':''):'';
  }).filter(Boolean).join(' · ');
  for(const button of document.querySelectorAll('[data-filtre]')){
    button.firstChild.textContent=s?selectItems(button.dataset.filtre).length:'–';
  }
}
function draw(){
  const t=source.main;
  $('#focus').hidden=!source.snap;
  $('#nombre').textContent=selectItems('active').length;
  $('#titre').textContent=t?.titre||'Aucune mission en production';
  const last=t?.journal.at(-1);
  const decisions=selectItems('decision').length;
  $('#agent').textContent=t?(t.agent||'Agent non renseigné')+' · '+(last?last.texte+' à '+clock(last.at):'Action inconnue'):'Voir les dossiers';
  $('#etape').textContent=t?.etapes?.length?'✓ '+t.etapes.at(-1):t?.extrait||'';
  $('#attente').textContent='À toi · '+(decisions?decisions+(decisions===1?' décision t’attend':' décisions t’attendent'):'rien ne t’attend');
  $('#suite').textContent=t?'Suite · '+(t.suite||'non annoncée'):'';
  $('#avance').textContent=t?progress(t)||'Avancement non renseigné':'';
  $('#signal').textContent=t?signal(t):'';
  $('#poste span').textContent=source.snap?(t?(t.agent||'Non attribué'):'Poste libre'):'…';
  scene.update(source.items,t,!!source.snap);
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
  if(t.zone==='atoi'&&!demo())p('Consulter la question dans « À toi » de Mission Control. Aucune validation depuis la villa.','bon');
  if(t.zone==='reception'){
    p('Priorité '+(t.priorite??'inconnue')+' · '+(t.origine||'Origine inconnue'));
    p('Arrivée le '+date(t.arrivee));
  }
  if(t.dependances)p('Dépendances ouvertes · '+t.dependances);
  if(t.zone==='reporte'&&!t.reprise)p('Reprise non renseignée.');
  if(active(t))p(t.outil?'Dernier outil · '+t.outil:'Aucun outil rattaché à cette exécution.','sub');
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
  else if(t.resultat)p((t.texte_present===false?'Référence · ':'Texte enregistré sur ')+t.key+(t.fin?' · '+date(t.fin):''));
  else if(t.etapes?.length)p('Étape cochée · '+t.etapes.at(-1));
  else p('Aucun résultat publié.');
  if(t.preuve)p('Preuve de carte #'+t.preuve.id+(t.preuve.etape?' · étape '+t.preuve.etape:'')+' · '+date(t.preuve.at),'bon');
  if(t.cloture)p('Clôture Kanban #'+t.cloture);
  if(t.zone==='termine'||t.resultat){
    if(!t.pieces?.length)p('Aucun fichier joint','sub');
    const missing=t.pieces?.filter(ref=>!ref).length;
    if(missing)p(missing===1?'Fichier annoncé absent ou accès refusé.':missing+' fichiers annoncés absents ou accès refusé.','alerte');
    for(const [index,ref] of (t.pieces||[]).entries()){
      if(!ref||demo())continue;
      const link=element('a','Télécharger la pièce '+(index+1));
      link.download='';link.href='/api/atelier/piece?'+new URLSearchParams({board:source.board,ref});
      root.append(link);
    }
  }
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
const categories={decision:'Décision',technique:'Technique',arret:'Arrêt',echec:'Échec',autre:'Cause à vérifier'};
function caption(t){
  if(t.zone==='reception')return ['Priorité '+(t.priorite??'—'),t.origine,date(t.arrivee),t.motif];
  if(t.zone==='termine')return [date(t.fin),t.resultat?'Résultat disponible':'Résultat absent',
    t.pieces?.length?(t.pieces.some(Boolean)?'Pièce vérifiée':'Fichier absent ou refusé'):'Aucun fichier joint'];
  if(t.zone==='reporte'||t.zone==='atoi')return [t.bloque?categories[t.categorie]||'Blocage':'Report',t.motif,t.reprise?date(t.reprise):''];
  return [t.agent,progress(t),t.journal.at(-1)?.texte];
}
function panel(){
  const root=document.createDocumentFragment(), t=source.items.find(i=>i.key===selected);
  let title=filters[selected]||'Mission';
  if(t)detail(root,t);
  else if(filters[selected]){
    const items=selectItems(selected);
    if(!source.snap)root.append(element('p','Instantané indisponible.'));
    else if(!items.length)root.append(element('p','Aucun dossier dans cette sélection.'));
    if(source.snap)root.append(element('p',items.length+' dossier'+(items.length>1?'s':'')+
      (selected==='termine'?' · trois derniers terminés au maximum':selected==='resultat'?' · '+$('#periode').textContent:''),'sub'));
    if(selected==='all'){
      root.append(action('Direction · GONA',()=>open('direction')),action('Technique · B70',()=>open('technique')));
    }
    for(const i of items){
      const b=action(i.titre,()=>open(i.key));
      b.append(element('span',[zone[i.zone],...caption(i)].filter(Boolean).join(' · ')));
      root.append(b);
    }
  }else if(selected==='direction'){
    title='Direction · GONA';
    root.append(element('h2','Synthèse du board'),element('p',source.items.length+' dossiers distincts affichés · '+
      selectItems('decision').length+' à toi · '+selectItems('blocage').length+' blocages'));
    root.append(element('h3','Objectifs du plan'));
    const plans=source.items.filter(t=>active(t)&&t.objectif);
    for(const t of plans)root.append(action(t.objectif,()=>open(t.key)));
    if(!plans.length)root.append(element('p','Aucun objectif documenté.'));
    if(!demo())root.append(action('Parler à GONA',chat,'primary'));
    else root.append(element('p','Simulation · conversation indisponible.'));
  }else if(selected==='technique'){
    title='Technique · RYZEN';
    root.append(element('h2','Intel Arc Pro B70'));
    const line=element('p','');line.id='mesure';root.append(line);
    const m=source.measure;
    if(m){
      const metric=(label,v,unit)=>root.append(element('p',label+' · '+(Number.isFinite(v)?v+' '+unit:'inconnu')));
      metric('Température',m.temperature,'°C');
      metric('Charge GPU',m.charge,'%');
      metric('VRAM utilisée',m.utilisee,'Mio');
      metric('Capacité',m.capacite,'Mio');
      root.append(element('p','Modèle local · '+(m.modele||'inconnu')),element('p','Relevé du '+date(m.at),'sub'));
    }
    if(demo())root.append(action('Simuler une mesure expirée',()=>{
      source.measure.age=source.ttl+1;freshness();
    }));
  }else if(selected==='menu'){
    title='L’Atelier';
    const old=$('#ancien').cloneNode(true);old.removeAttribute('id');
    root.append(old,action('Tous les dossiers',()=>open('all')),action('Connexion et signaux',()=>open('flux')));
    root.append(action(scene.ambiance()?'Suivre l’heure locale':'Figer le coucher du soleil',()=>{
      try{localStorage.setItem('atelier:soleil',scene.ambiance()?'auto':'fixe')}catch{return inform('Préférence indisponible.')}
      scene.ambiance();panel();
    }));
    if(!demo())root.append(action('Parler à GONA',chat));
    else if(source.main)root.append(action(source.silence?'Relancer la démo':'Simuler la perte du signal',()=>{
      if(source.silence){change();return}
      source.silence=true;draw();open(source.main.key);
    }));
    root.append(element('p','Lecture seule · menu et profil dans Mission Control.','sub'));
  }else if(selected==='flux'){
    title='Connexion et signaux';
    const s=source.snap;
    root.append(element('h2',demo()?'Simulation locale':'Board '+board.selectedOptions[0].textContent),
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
  body.scrollTop=scroll;freshness();
}
function open(key){
  if(!selected){
    returnFocus=document.activeElement;
    history.pushState({sunset:true},'');
    document.body.classList.add('panel');aside.hidden=false;
  }
  selected=key;
  const t=source.items.find(i=>i.key===key);
  scene.open(t?.zone||({decision:'atoi',active:'production',resultat:'termine'})[key]||key,!!t);
  if(key==='technique')measure(source);
  body.replaceChildren();panel();$('#fermer').focus({preventScroll:true});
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
scene.init(open);
$('#gona').onclick=()=>open('direction');
for(const key of ['menu','flux','liste'])$('#'+key).onclick=()=>open(key==='liste'?'all':key);
$('#bilan').onclick=()=>{
  $('#compteurs').hidden=!$('#compteurs').hidden;
  scene.frame();
  $('#bilan').setAttribute('aria-expanded',!$('#compteurs').hidden);
};
for(const b of document.querySelectorAll('[data-filtre]'))b.onclick=()=>open(b.dataset.filtre);

function freshness(){
  const el=$('#mesure');
  if(!el)return;
  const m=source.measure;
  const age=m?m.age+(Date.now()-m.received)/1000:Infinity;
  const fresh=m&&m.at&&m.age>=0&&age>=0&&age<=source.ttl&&!source.probeError;
  el.textContent=(demo()?'Simulation · ':'')+(fresh?'Mesure à '+clock(m.at)+' · il y a '+Math.floor(age)+' s':
    (m?'Dernière mesure à '+clock(m.at):'Sonde indisponible')+' · état courant inconnu');
  el.className=fresh?'bon':'sub';
}
async function measure(ctx){
  if(ctx.probing||document.hidden||selected!=='technique')return;
  if(demo()){
    ctx.measure??={temperature:63,at:new Date().toISOString(),received:Date.now(),age:0};
    return;
  }
  ctx.probing=true;
  try{
    const start=Date.now();
    const r=await fetch('/api/atelier/b70?vue=sunset',{cache:'no-store',signal:ctx.abort.signal});
    const m=await r.json();
    if(ctx!==source)return;
    if(!r.ok||!m.disponible||!m.at||!Number.isFinite(m.age))throw Error();
    ctx.measure={...m,received:start};ctx.probeError=false;
  }catch{ctx.probeError=true}
  finally{ctx.probing=false}
  if(ctx===source&&selected==='technique')panel();
}
setInterval(()=>measure(source),4000);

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
// Un seul événement contigu, reçu après le recalage, doit expliquer le changement.
function transition(ctx,s){
  const e=ctx.event;
  ctx.event=null;
  if(!e||!ctx.live||!ctx.synced||!ctx.snap||e.id!==s.curseur||e.id!==ctx.snap.curseur+1)return;
  const age=Date.parse(s.temps)-Date.parse(e.at);
  if(!(age>=0&&age<5000)||Date.parse(e.at)<Date.parse(ctx.snap.temps))return;
  const key=s.board+'/'+e.task_id;
  const from=ctx.items.find(t=>t.key===key), to=s.taches.find(t=>t.key===key);
  if(!from||!to||from.zone===to.zone)return;
  const target={claimed:['production'],completed:['termine'],blocked:['atoi','reporte'],
    unblocked:['reception'],scheduled:['reporte'],reopened:['reception'],promoted:['reception']}[e.kind];
  if(!Array.isArray(target)||!target.includes(to.zone))return;
  if(e.kind==='completed'&&to.cloture!==e.id)return;
  if(e.kind==='claimed'&&(!e.run_id||e.run_id!==to.run))return;
  scene.move(from.zone,to.zone);
}
function connect(ctx){
  if(ctx!==source||demo()||ctx.stream||document.hidden)return;
  const url='/api/atelier/events?monde=reel&board='+ctx.board+'&apres='+ctx.snap.curseur;
  const stream=ctx.stream=new EventSource(url);
  const current=()=>ctx===source&&ctx.stream===stream;
  stream.onopen=()=>{
    if(!current())return;
    ctx.live=true;ctx.synced=false;ctx.ping=Date.now();connection();refresh(ctx);
  };
  stream.addEventListener('ping',()=>{if(current())ctx.ping=Date.now()});
  stream.addEventListener('change',ev=>{
    if(!current())return;
    ctx.ping=Date.now();
    // L'événement invalide la lecture. Seul l'instantané cohérent avance le curseur.
    const id=Number(ev.lastEventId);
    if(id<=ctx.snap.curseur)return;
    try{
      const data=JSON.parse(ev.data);
      ctx.event=ctx.synced&&data.id===id&&id===ctx.snap.curseur+1&&data.board===ctx.board&&
        data.monde==='reel'?data:null;
    }catch{ctx.event=null}
    refresh(ctx);
  });
  stream.addEventListener('resync',()=>{if(current()){ctx.event=null;ctx.synced=false;refresh(ctx)}});
  stream.onerror=()=>{
    if(!current())return;
    stream.close();ctx.event=null;ctx.stream=null;ctx.live=false;connection();
    ctx.retry=setTimeout(()=>{ctx.retry=null;connect(ctx)},2000);
  };
}
async function refresh(ctx){
  if(ctx!==source||document.hidden)return;
  if(ctx.busy){ctx.pending=true;return}
  ctx.busy=true;
  const started=Date.now();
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
    if(!s.ok||!Array.isArray(s.taches)||(!demo()&&!Number.isSafeInteger(s.curseur))||s.monde!==ctx.mode||s.board!==(demo()?'demo':ctx.board))throw Error();
    if(ctx.snap&&s.curseur<ctx.snap.curseur)throw Error();
    transition(ctx,s);
    ctx.synced=ctx.live;
    ctx.received=started;ctx.snap=s;ctx.error=false;
    ctx.items=[...new Map(s.taches.map(t=>[t.key,t])).values()];
    // À confirmation égale, privilégier la mission dont on peut expliquer l'avancement.
    const rank=t=>(t.confirme?2:0)+(progress(t)?1:0);
    ctx.main=ctx.items.filter(active).sort((a,b)=>rank(b)-rank(a))[0];
    remember(s);connection();draw();
    if(!ctx.stream&&!ctx.retry)connect(ctx);
  }catch{
    if(ctx!==source)return;
    ctx.event=null;ctx.synced=false;ctx.error=true;connection();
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
  scene.cancel();
  const ttl=Number(params.get('b70_s'));
  source={ttl:ttl>=1&&ttl<=120?ttl:15,board:board.value,mode:mode.value,items:[],abort:new AbortController()};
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
  board.replaceChildren(...h.boards.map(b=>new Option(b==='gona'?'GONA':b,b)));
  if(h.boards.includes(preferred))board.value=preferred;
  if(source.board!==board.value)change();
}).catch(()=>{});
setInterval(()=>{
  if(document.hidden)return;
  freshness();
  if(source.live&&Date.now()-source.ping>25000)source.stream.onerror();
  if(source.main)$('#signal').textContent=signal(source.main);
  const t=source.items.find(i=>i.key===selected);
  if(t&&$('#activite'))$('#activite').textContent=signal(t);
},1000);
setInterval(()=>{if(!demo()||!source.snap)refresh(source)},2500);
document.addEventListener('visibilitychange',()=>{
  if(document.hidden){source.event=null;scene.cancel();source.stream?.close();source.stream=null;source.live=false;clearTimeout(source.retry);source.retry=null}
  else refresh(source);
});
})();
