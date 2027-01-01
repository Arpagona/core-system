'use strict';
(()=>{
const $=q=>document.querySelector(q);
const scene=salleProduction(), params=new URLSearchParams(location.search);
const mode=$('#mode'), board=$('#board'), aside=$('aside'), body=$('#fiche');
if(params.get('board')==='default')board.add(new Option('default','default',true,true));
const filters={reception:'Réception',reporte:'Archives · dossiers reportés',termine:'Livrables · terminé',atoi:'À toi',decision:'À toi',blocage:'Blocages',resultat:'Résultats',active:'Production',all:'Tous les dossiers'};
const zone={production:'Production',atoi:'À toi',termine:'Terminé',reporte:'Reporté',reception:'Réception',exception:'À contrôler'};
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
const FLUX_MS=25000;
function ageLabel(at,old){
  const age=now()-Date.parse(at);
  if(!Number.isFinite(age)||age<0)return 'heure incertaine';
  return age<=source.snap.seuil*1000?'récent':old;
}
function actionLabel(t){
  const last=t?.journal.at(-1);
  return t?(t.agent||'Agent non renseigné')+' · '+(last?last.texte+' à '+clock(last.at)+
    ' · '+ageLabel(last.at,'ancien'):'Action inconnue'):'Voir les dossiers';
}
function signal(t){
  if(!active(t))return '';
  const age=(now()-Date.parse(t.signal))/1000;
  if(t.confirme&&age>=0&&age<=source.snap.seuil)return (demo()?'Simulation':'Activité confirmée')+' il y a '+Math.floor(age)+' s · récent';
  return (t.signal?'Dernier signal à '+clock(t.signal)+' · '+ageLabel(t.signal,'expiré')+' · ':'')+'activité non confirmée';
}
function selectItems(filter){
  return source.items.filter(t=>matches[filter](t)&&
    (filter!=='resultat'||!source.last||source.last.items[t.key]!==stamp(t)));
}
function status(text,ok=false){
  $('#flux').textContent=text;
  $('#flux').setAttribute('aria-label',(demo()?'Mode ':'Flux réseau · ')+text);
  $('#flux').classList.toggle('muet',!ok);
}
function inform(text){
  clearTimeout(notice);
  $('#message').textContent=text;$('#message').hidden=false;
  notice=setTimeout(()=>$('#message').hidden=true,5500);
}
function connection(){
  $('#incident').hidden=!source.problem;
  $('#incident').textContent=source.problem||'';
  if(demo())status('Simulation',true);
  else if(source.error)status('À vérifier');
  else status(source.live?'Connecté':'Hors ligne',source.live);
  if(selected==='flux')panel();
}
function periodLabel(){
  const s=source.snap;
  const n=s?Math.min(s.closes||0,3):0;
  const period=source.last?'Résultats depuis le '+date(source.last.at):'État au '+date(s?.temps);
  $('#periode').textContent=!s?'Lecture en cours':demo()?'Simulation locale':
    period+(elapsed()<=FLUX_MS?' · à jour':' · ancien')+' · dossiers ouverts'+(n?' et '+n+(n===1?' dernier terminé':' derniers terminés'):'');
}
function summary(){
  periodLabel();
  const s=source.snap;
  const blocked=selectItems('blocage');
  const decisions=selectItems('decision').length;
  $('[data-filtre=blocage]').classList.toggle('urgent',!!decisions&&!!blocked.length);
  $('#perso').textContent=blocked.length&&!decisions?'À surveiller · aucun ne te concerne':'';
  $('[data-filtre=decision]').classList.toggle('attend',decisions>0);
  const breakdown=[['decision','décision'],['technique','technique'],['arret','arrêt'],['echec','échec'],['autre','autre']];
  $('#causes').textContent=!s?'':breakdown.map(([key,label],i)=>{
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
  const decisions=selectItems('decision').length;
  $('#agent').textContent=actionLabel(t);
  $('#etape').textContent=t?.etapes?.length?'✓ '+t.etapes.at(-1):t?.extrait||'';
  $('#attente').classList.toggle('prioritaire',decisions>0);
  $('#attente').textContent='Thibaud · '+(decisions?decisions+(decisions===1?' décision t’attend':' décisions t’attendent'):'rien ne t’attend');
  $('#suite').textContent=t?'Suite · '+(t.suite||'non annoncée'):'';
  $('#avance').textContent=t?progress(t)||'Avancement non renseigné':'';
  $('#signal').textContent=t?signal(t):'';
  $('#poste span').textContent=source.snap?(t?(t.agent||'Non attribué'):'Poste libre'):'…';
  summary();
  scene.update(source.items,t,!!source.snap);
  scene.frame();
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
// Le volet ne s'abonne à aucun flux. Une pause conserve uniquement les lignes
// de la tentative sélectionnée, les compteurs continuent de suivre le board.
let watch;
function controls(root,t){
  const row=element('div','','actions');
  if(t.run)row.append(action('Journal',()=>{
    watch={key:t.key,run:t.run};
    body.scrollTop=0;panel();$('#pause')?.focus({preventScroll:true});
  },'journal'));
  if(!demo())row.append(action('Parler à GONA',chat,'primary'));
  root.append(row);
}
function silence(){
  const el=$('#silence');
  if(!el||!watch)return;
  const t=source.items.find(i=>i.key===watch.key&&i.run===watch.run);
  if(!t)return;
  const last=t.journal.at(-1), age=last?Math.max(0,Math.floor((now()-Date.parse(last.at))/1000)):null;
  const label=t.fin_run?'Fin du run · '+date(t.fin_run):!last?'Aucune trace publiée':
    (age>source.snap.seuil?'Silence · ':'')+'Dernière trace à '+clock(last.at);
  el.textContent=(watch.frozen?'Défilement en pause · ':'')+label;
}
function journal(root,t){
  const back=action('Retour à la fiche',()=>{watch=null;panel()});
  if(!t||watch.run!==t.run||watch.key!==t.key){
    watch.frozen=null;
    root.append(element('p','Exécution hors de la lecture courante. Le suivi a été fermé.','notice'),back);
    return;
  }
  root.append(element('h2',t.titre),element('p',t.key+' · exécution '+t.run,'sub'),
    element('p',(t.agent||'Worker inconnu')+' · '+(t.modele_observe?'Modèle observé · '+t.modele_observe:
      (t.defaut?'Modèle par défaut · ':'Modèle configuré · ')+(t.modele||'inconnu')),'bon'));
  const line=element('p','');line.id='silence';root.append(line);
  const buttons=element('div','','actions');
  const pause=action(watch.frozen?'Reprendre':'Pause',()=>{
    watch.frozen=watch.frozen?null:t.journal;
    panel();
  });
  pause.id='pause';buttons.append(pause,back);root.append(buttons);
  const log=element('div','');log.id='traces';log.tabIndex=0;
  log.setAttribute('aria-label','Chronologie de cette exécution');
  for(const e of watch.frozen||t.journal){
    const row=element('p',e.texte+(e.info?' · '+e.info:''),e.texte.includes('erreur')||e.texte.startsWith('Erreur')?'alerte':'');
    row.prepend(element('time',date(e.at)+' · #'+e.id));
    log.append(row);
  }
  if(!log.childElementCount)log.append(element('p','Aucun événement rattaché à ce run.'));
  root.append(log,element('p','60 dernières traces au maximum. Les commandes et sorties brutes restent privées.','sub'));
  if(!demo())root.append(action('Parler à GONA',chat));
}
async function download(t,ref){
  const ctx=source;
  function refuse(){
    ctx.refus.add(ref);
    const current=ctx.items.find(item=>item.key===t.key);
    if(current?.texte_present===false&&!current.pieces?.some(id=>id&&!ctx.refus.has(id)))current.resultat=false;
    summary();panel();refresh(ctx);
  }
  const url='/api/atelier/piece?'+new URLSearchParams({board:ctx.board,ref});
  try{
    const r=await fetch(url,{cache:'no-store',signal:ctx.abort.signal,redirect:'error'});
    if(ctx!==source||selected!==t.key)return;
    if(!r.ok||!r.headers.get('Content-Type')?.startsWith('application/octet-stream')){
      refuse();return;
    }
    const blob=await r.blob();
    if(ctx!==source||selected!==t.key)return;
    if(ctx.refus.delete(ref))refresh(ctx);
    const link=element('a','');
    link.href=URL.createObjectURL(blob);
    link.download=r.headers.get('Content-Disposition')?.match(/livrable[.][a-z0-9]+/i)?.[0]||'livrable';
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }catch{
    if(ctx===source&&selected===t.key)refuse()
  }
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
  if(t===source.main)p('Les coins blancs marquent le poste sélectionné. Seul le signal renseigne sur l’activité.','sub');
  controls(root,t);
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
  if(t.zone==='termine'||t.resultat||t.pieces?.length){
    if(!t.pieces?.length)p('Aucun fichier joint','sub');
    const missing=t.pieces?.filter(ref=>!ref).length;
    if(missing)p(missing===1?'Fichier annoncé absent ou accès refusé.':missing+' fichiers annoncés absents ou accès refusé.','alerte');
    for(const [index,ref] of (t.pieces||[]).entries()){
      if(!ref||demo())continue;
      if(source.refus.has(ref))p('Pièce indisponible ou accès refusé.','alerte');
      root.append(action('Télécharger la pièce '+(index+1),()=>download(t,ref)));
    }
  }
  if(t.suite){title('Suite annoncée');p(t.suite)}
  if(t.objectif){title('Dernière étape du plan');p(t.objectif)}
  root.append(action('Tous les dossiers',()=>open('all')));
}
const categories={decision:'Décision',technique:'Technique',arret:'Arrêt',echec:'Échec',autre:'Cause à vérifier'};
function caption(t){
  if(t.zone==='reception')return ['Priorité '+(t.priorite??'—'),t.origine,date(t.arrivee),t.motif];
  if(t.zone==='termine')return [date(t.fin),t.resultat?'Résultat disponible':'Résultat absent',
    t.pieces?.length?(t.pieces.some(Boolean)?'Pièce vérifiée':'Fichier absent ou refusé'):'Aucun fichier joint'];
  if(t.zone==='reporte'||t.zone==='atoi')return [t.bloque?categories[t.categorie]||'Blocage':'Reporté',t.motif,t.reprise?date(t.reprise):''];
  return [t.agent,progress(t),t.journal.at(-1)?.texte];
}
function panel(){
  const root=document.createDocumentFragment(), t=source.items.find(i=>i.key===selected);
  let title=filters[selected]||'Mission';
  if(watch){
    title='Journal · '+watch.run;
    journal(root,t);
  }else if(t)detail(root,t);
  else if(filters[selected]){
    const items=selectItems(selected);
    if(source.snap&&selected==='reception')root.append(element('p','Dossiers en attente d’affectation ou de prise en charge.','sub'));
    if(source.snap&&['termine','resultat'].includes(selected))root.append(element('p','Livrables regroupe les trois derniers dossiers terminés. Résultats compte les preuves nouvelles, y compris sur les missions ouvertes.','sub'));
    if(source.snap&&selected==='reporte')root.append(element('p','Dossiers reportés et motifs de reprise.','sub'));
    if(!source.snap)root.append(element('p','Instantané indisponible.'));
    else if(!items.length)root.append(element('p','Aucun dossier dans cette sélection.'));
    if(source.snap)root.append(element('p',items.length+' dossier'+(items.length>1?'s':'')+
      (selected==='termine'?' · trois derniers terminés au maximum':selected==='resultat'?' · '+$('#periode').textContent:''),'sub'));
    if(selected==='all'){
      root.append(action('Direction · GONA',()=>open('direction')),action('Technique · B70',()=>open('technique')));
    }
    const list=element('ul','','dossiers');
    list.setAttribute('aria-label',title);
    for(const i of items){
      const b=action(i.titre,()=>open(i.key));
      b.append(element('span',[zone[i.zone],...caption(i)].filter(Boolean).join(' · ')));
      b.dataset.key=i.key;
      const li=element('li','');li.append(b);list.append(li);
    }
    if(items.length)root.append(list);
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
      metric('Ventilateur',m.ventilateur,'tr/min');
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
    root.append(element('p','Ambiance · '+({matin:'Matin',soir:'Crépuscule',nuit:'Nuit'})[$('#scene').dataset.heure],'sub'));
    root.append(element('p','Lecture seule · menu et profil dans Mission Control.','sub'));
  }else if(selected==='flux'){
    title='Connexion et signaux';
    const s=source.snap;
    root.append(element('h2',demo()?'Simulation locale':'Board '+board.selectedOptions[0].textContent),
      element('p','Flux · '+$('#flux').textContent),
      element('p','Dernier instantané · '+date(s?.temps)),
      element('p','Curseur · '+(s?.curseur??'inconnu')),
      element('p','La connexion au board ne confirme pas l’activité. Un signal de plus de '+(s?.seuil??'…')+' s, un processus non vérifiable ou une action absente rendent l’activité incertaine.'),
      element('p','Les dates du plan et du signal sont comparées au seuil du worker. L’état du board est ancien après '+FLUX_MS/1000+' s sans lecture.'),
      element('p','Les compteurs À toi, Blocages et Production indiquent l’état actuel. Les résultats signalent les changements dans les dossiers affichés depuis la dernière visite.'));
  }else root.append(element('p','Dossier hors de l’instantané courant.'));
  $('#rubrique').textContent=title;
  const scroll=body.scrollTop, position=$('#traces')?.scrollTop||0;
  const current=document.activeElement;
  const focus=[...body.querySelectorAll('button,summary')].indexOf(current);
  body.replaceChildren(root);
  const log=$('#traces');
  if(log)log.scrollTop=watch.frozen?position:log.scrollHeight;
  silence();
  if(current.id==='traces')log?.focus({preventScroll:true});
  if(focus>=0){
    const choices=[...body.querySelectorAll('button,summary')];
    const next=current.dataset.key?choices.find(n=>n.dataset.key===current.dataset.key):choices[focus];
    (next||$('#fermer')).focus({preventScroll:true});
  }
  body.scrollTop=scroll;freshness();
}
function open(key){
  if(!selected){
    returnFocus=document.activeElement;
    history.pushState({sunset:true},'');
    document.body.classList.add('panel');aside.hidden=false;
  }
  watch=null;selected=key;
  const t=source.items.find(i=>i.key===key);
  scene.open(t?.zone||({decision:'atoi',active:'production',resultat:'termine'})[key]||key,!!t);
  if(key==='technique')measure(source);
  body.replaceChildren();panel();$('#fermer').focus({preventScroll:true});
}
function close(back=true){
  if(!selected)return;
  watch=null;selected=null;aside.hidden=true;body.replaceChildren();document.body.classList.remove('panel');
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
  const controller=new AbortController(),cancel=()=>controller.abort();
  ctx.abort.signal.addEventListener('abort',cancel,{once:true});
  const timer=setTimeout(cancel,6500);
  try{
    const start=Date.now();
    const r=await fetch('/api/atelier/b70?vue=sunset',{cache:'no-store',signal:controller.signal});
    const m=await r.json();
    if(ctx!==source)return;
    if(!r.ok||!m.disponible||!m.at||!Number.isFinite(m.age))throw Error();
    if(ctx.measure&&Date.parse(m.at)<Date.parse(ctx.measure.at))throw Error();
    ctx.measure={...m,received:start};ctx.probeError=false;
  }catch{ctx.probeError=true}
  finally{clearTimeout(timer);ctx.abort.signal.removeEventListener('abort',cancel);ctx.probing=false}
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
    if(!Number.isSafeInteger(id)||id<=ctx.snap.curseur)return;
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
    if(!r.ok)throw Object.assign(Error(),{status:r.status});
    const s=await r.json();
    if(ctx!==source||document.hidden)return;
    if(!s.ok||!Array.isArray(s.taches)||(!demo()&&!Number.isSafeInteger(s.curseur))||s.monde!==ctx.mode||s.board!==(demo()?'demo':ctx.board))throw Error();
    if(ctx.snap&&s.curseur<ctx.snap.curseur)throw Error();
    if(!Number.isFinite(Date.parse(s.temps))||s.taches.some(t=>!t?.key||!Array.isArray(t.journal)))throw Error();
    const items=[...new Map(s.taches.map(t=>[t.key,t])).values()];
    for(const t of items){
      if(t.pieces?.length&&t.texte_present===false&&!t.pieces.some(ref=>ref&&!ctx.refus.has(ref)))t.resultat=false;
      t.journal=[...new Map(t.journal.map(e=>[e.id,e])).values()]
        .sort((a,b)=>Date.parse(a.at)-Date.parse(b.at)||a.id-b.id);
    }
    transition(ctx,s);
    ctx.synced=ctx.live;
    ctx.received=started;ctx.snap=s;ctx.error=false;ctx.problem=null;ctx.items=items;
    // À confirmation égale, privilégier la mission dont on peut expliquer l'avancement.
    const rank=t=>(t.confirme?2:0)+(progress(t)?1:0);
    ctx.main=ctx.items.filter(active).sort((a,b)=>rank(b)-rank(a))[0];
    remember(s);connection();draw();
    if(!ctx.stream&&!ctx.retry)connect(ctx);
  }catch(err){
    if(ctx!==source||document.hidden)return;
    ctx.event=null;ctx.synced=false;ctx.error=true;
    const denied=[401,403].includes(err.status);
    if(denied||[404,409,503].includes(err.status)){
      ctx.stream?.close();ctx.stream=null;ctx.live=false;
      clearTimeout(ctx.retry);ctx.retry=null;
      ctx.snap=null;ctx.items=[];ctx.main=null;ctx.measure=null;
      close();scene.cancel();draw();
    }
    ctx.problem=denied?'Accès refusé. Vérifie la session Mission Control.':
      ctx.snap?'Lecture interrompue · dernière synchronisation le '+date(ctx.snap.temps):
        'Board illisible ou source absente. Nouvelle tentative automatique.';
    connection();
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
  source={refus:new Set(),ttl:ttl>=1&&ttl<=120?ttl:15,board:board.value,mode:mode.value,items:[],abort:new AbortController()};
  document.body.classList.toggle('demo',demo());board.disabled=demo();
  $('#ancien').href='/atelier?monde='+source.mode+'&board='+source.board;
  $('#incident').hidden=true;$('#incident').textContent='';
  $('#message').hidden=true;$('#message').textContent='';
  status('Lecture');scene.reset();draw();refresh(source);
}
mode.value=params.get('monde')==='demo'?'demo':'reel';
document.body.classList.toggle('demo',demo());
mode.onchange=board.onchange=change;
change();
fetch('/api/atelier/health',{cache:'no-store'}).then(r=>r.json()).then(h=>{
  if(!h.boards?.length)return;
  const preferred=board.value;
  board.replaceChildren(...h.boards.map(b=>new Option(b==='gona'?'GONA':b,b)));
  if(!h.boards.includes(preferred))board.add(new Option(preferred==='gona'?'GONA':preferred,preferred));
  board.value=preferred;
  if(source.board!==board.value)change();
}).catch(()=>{});
setInterval(()=>{
  if(document.hidden)return;
  freshness();
  silence();
  if(source.live&&Date.now()-source.ping>FLUX_MS)source.stream.onerror();
  if(source.snap)periodLabel();
  if(source.main){
    $('#signal').textContent=signal(source.main);
    $('#agent').textContent=actionLabel(source.main);
  }
  const t=source.items.find(i=>i.key===selected);
  if(t&&$('#activite'))$('#activite').textContent=signal(t);
},1000);
setInterval(()=>{if(!demo()||!source.snap)refresh(source)},2500);
document.addEventListener('visibilitychange',()=>{
  if(document.hidden){source.event=null;scene.cancel();source.stream?.close();source.stream=null;source.live=false;clearTimeout(source.retry);source.retry=null}
  else {connection();refresh(source)}
});
})();
