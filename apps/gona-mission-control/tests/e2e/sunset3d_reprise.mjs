// Reprise Sunset 3D (REVUE-02 §2) : « Depuis ma dernière visite » dans le bandeau, action unique
// désignée par sa référence stable, et « un clic, un lieu, une mission » (approche courte,
// interrompable, fiche avec cause, dernière preuve datée et prochaine étape).
// Banc autonome, base et profil Chrome jetables, données synthétiques uniquement.
// Lancer depuis apps/gona-mission-control : node tests/e2e/sunset3d_reprise.mjs <captures> [préfixe]
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const dossier=process.argv[2] || '.';
mkdirSync(dossier,{recursive:true});
const prefixe=process.argv[3] || 'reprise';
const tmp=mkdtempSync(join(tmpdir(),'sunset3d-reprise-'));
const db=join(tmp,'boards/gona/kanban.db');
const env={...process.env,HOME:tmp,TMPDIR:tmp,HERMES_KANBAN_DB:db,ATELIER_GONA_DB:db,
  ATELIER_QCM_DIR:join(tmp,'qcm'),GONA_MC_ATELIER:'1',GONA_MC_BRIDGE_KEY_FILE:''};
const base='http://127.0.0.1:18752';
const api=base+'/api/atelier/sunset3d/reel?board=gona';
const url=base+'/atelier?vue=sunset3d&monde=reel';
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE={ref:null,titre:'Aucune mission dans cette zone',responsable:'Non renseigné',
  etat:'Libre',etat_code:'libre',maj:null,blocage:null,resultat:null,avancement:null,echange:[],
  prochaine_etape:null,preuve:null};
const jour='2027-01-02T';
function mission(o) {
  return Object.assign({ref:null,titre:'',responsable:'GONA',etat:'En cours',etat_code:'en_cours',
    maj:jour+'09:00:00+01:00',blocage:null,resultat:null,avancement:null,echange:[],
    prochaine_etape:null,preuve:null},o);
}
// Dossier en attente de la décision de Thibaud.
const DEC=mission({ref:'gona/t_dec',titre:'Valider le devis du hall',etat:'À toi',etat_code:'a_toi',
  maj:jour+'09:12:00+01:00',preuve:{at:jour+'09:10:00+01:00',etape:null},
  prochaine_etape:'Relire le devis puis trancher',
  echange:[{auteur:'GONA',at:jour+'09:12:00+01:00',texte:'Devis prêt pour ta décision.'}]});
// Dossier bloqué sur lequel Thibaud peut agir ; historique assez long pour défiler la fiche.
const BLO=mission({ref:'gona/t_blo',titre:'Rattacher la pièce du dossier',etat:'Bloqué',etat_code:'bloque',
  maj:jour+'09:05:00+01:00',preuve:{at:jour+'09:04:00+01:00',etape:2},
  prochaine_etape:'Rattacher la pièce puis relancer',
  blocage:{categorie:'technique',cause:'Pièce jointe absente',
    detail:'La preuve demandée manque.',action:'Rattacher la pièce puis relancer'},
  echange:Array.from({length:12},(_,i)=>({auteur:i%2?'Thibaud':'GONA',
    at:jour+'08:'+String(10+i).padStart(2,'0')+':00+01:00',
    texte:'Échange de suivi n° '+(i+1)+' : le dossier attend la pièce jointe pour reprendre son contrôle.'}))});
// Dossier livré : le dernier résultat vérifiable.
const RES=mission({ref:'gona/t_res',titre:'Classer les plans du patio',etat:'Terminé',etat_code:'termine',
  maj:jour+'09:02:00+01:00',preuve:{at:jour+'09:01:30+01:00',etape:null},
  resultat:'Résultat disponible',
  echange:[{auteur:'GONA',at:jour+'09:01:30+01:00',texte:'Classement terminé.'}]});
// Dossier en production suivi, hors de la décision et du résultat.
const ENC=mission({ref:'gona/t_enc',titre:'Poursuivre la vérification',etat:'En cours',etat_code:'en_cours',
  maj:jour+'09:15:00+01:00',preuve:{at:jour+'09:14:00+01:00',etape:5},
  prochaine_etape:'Poursuivre la vérification',
  echange:[{auteur:'GONA',at:jour+'09:15:00+01:00',texte:'Vérification en cours.'}]});

function recompter(p) {
  const toutes=[...p.postes.map(x=>x.mission), ...p.hors_scene];
  const n=code=>toutes.filter(m=>m.etat_code===code).length;
  p.compteurs={atoi:n('a_toi'),blocages:n('bloque'),resultats:n('termine'),production:n('en_cours')};
  return p;
}
function postesLibres(p) {
  for (const poste of p.postes) { poste.zone='libre'; poste.mission=structuredClone(LIBRE); }
  p.hors_scene=[];
  return p;
}
// Remplacer une interception par une autre : 'passe' relaie, sinon le corps fourni.
async function brancher(page) {
  const reponse={mode:'passe',corps:null};
  await page.cmd('Fetch.enable',{patterns:[{urlPattern:base+'/api/atelier/sunset3d/reel*'}]});
  page.on(({method,params})=>{
    if (method!=='Fetch.requestPaused') return;
    const envoi = reponse.mode==='passe'
      ? page.cmd('Fetch.continueRequest',{requestId:params.requestId})
      : page.cmd('Fetch.fulfillRequest',{requestId:params.requestId,responseCode:200,
          body:Buffer.from(JSON.stringify(reponse.corps)).toString('base64')});
    envoi.catch(()=>{});
  });
  return reponse;
}

async function banc(port,cookie,width,height,nom) {
  const mobile=width<800;
  const page=await newPage(port,{width,height,mobile});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const apres=expr=>page.eval(`new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(${expr}))))`);
  // Lignes visibles du bandeau de reprise : chaque ligne est un fait, aucun ne doit manquer.
  const lignes=()=>page.eval("['reprise-tete','reprise-decision','reprise-blocage','reprise-resultat','reprise-absente']"+
    ".map(id=>{const e=document.getElementById(id);return e.hidden?null:e.innerText})");
  const bouton=()=>page.eval("(()=>{const b=document.getElementById('reprise-action');"+
    "return b.hidden?null:{ref:b.dataset.ref,texte:b.innerText};})()");
  const approche=()=>page.eval('window.__sunset3d.etat().approche');
  const arriver=()=>page.waitFor("window.__sunset3d && window.__sunset3d.etat().approche === null",4000);
  const souris=(type,p,boutons=0)=>page.cmd('Input.dispatchMouseEvent',
    {type,...p,buttons:boutons,button:'left',clickCount:1});
  async function clouer(p) { // clic simple, sans attendre la fin de l'approche
    for (const type of ['mousePressed','mouseReleased']) await souris(type,p);
    await apres('true');
  }
  async function toucher(p) { // taper sur mobile
    await page.cmd('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[p]});
    await page.cmd('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await apres('true');
  }
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    if (mobile) await toucher(pos); else await clouer(pos);
    await arriver();
  }
  async function glisser(p,fin) {
    if (mobile) {
      await page.cmd('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[p]});
      await page.cmd('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[fin]});
      await page.cmd('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    } else {
      await souris('mousePressed',p,1);
      await souris('mouseMoved',fin,1);
      await souris('mouseReleased',fin,1);
    }
    await apres('true');
  }
  const touche=async(key,code)=>{
    for (const type of ['keyDown','keyUp']) await page.cmd('Input.dispatchKeyEvent',
      {type,key,code,windowsVirtualKeyCode:code==='Escape'?27:13});
    await apres('true');
  };
  const frapper=async id=>{
    assert(await page.eval(`window.__sunset3d.visible('${id}')`),'poste visible à l’écran : '+id);
    const p=await page.eval(`window.__sunset3d.ecran('${id}')`);
    assert(p && p.x>0 && p.y>0 && p.x<width && p.y<height, 'point à l’écran : '+id);
    if (mobile) await toucher(p); else await clouer(p);
    return p;
  };
  try {
    const reponse=await brancher(page);
    // Visite vierge : aucun point de comparaison.
    const init=await page.cmd('Page.addScriptToEvaluateOnNewDocument',
      {source:"try{localStorage.removeItem('atelier:visite:sunset3d:gona')}catch(e){}"});
    reponse.mode='corps';
    reponse.corps=V1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await page.cmd('Page.removeScriptToEvaluateOnNewDocument',{identifier:init.identifier});

    // 1 · « État actuel » : aucune comparaison connue, on ne prétend aucun progrès.
    assert.equal((await etat()).visitePrecedente,null);
    assert.deepEqual(await lignes(),['État actuel',
      '1 décision t’attend · Valider le devis du hall',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Dernier résultat · Classer les plans du patio · 02/01 09:01',null]);
    assert.deepEqual(await bouton(),{ref:'gona/t_dec',texte:'Examiner · Valider le devis du hall'});
    assert.equal(await page.eval("document.querySelectorAll('#reprise button').length"),1,'une seule action');
    assert(await page.eval("!document.querySelector('#reprise').hidden && document.querySelector('#suivi').hidden===false"));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'),'pas de débordement horizontal');
    assert(await page.eval(`(()=>{const r=document.getElementById('reprise-action').getBoundingClientRect();
      return r.right<=innerWidth && r.bottom<=innerHeight && r.height>=42})()`),'action principale lisible et cliquable');
    await page.shot(join(dossier,prefixe+'-'+nom+'-etat-actuel.png'));

    // 2 · Un clic sur un terminal : approche courte, interrompable ; la fiche s'ouvre à l'arrivée.
    const depart=await etat();
    assert.equal(depart.panneau,'');
    await frapper('poste-1');
    let s=await etat();
    assert(s.approche && s.approche.id==='poste-1','approche engagée');
    assert.equal(s.mode,'approche');
    assert.equal(s.panneau,'','fiche pas encore ouverte');
    await sleep(160);
    s=await etat();
    assert.notDeepEqual(s.camera,depart.camera,'la caméra bouge pendant l’approche');
    assert.equal(s.panneau,'');
    // Interruption par un glissement sur la scène : on reste maître de la caméra, rien ne s'ouvre.
    const centre=await page.eval("(()=>{const r=document.querySelector('#scene3d').getBoundingClientRect();"+
      "return {x:r.x+r.width/2,y:r.y+r.height/2}})()");
    await glisser(centre,{x:centre.x+Math.round(width*0.06),y:centre.y});
    s=await etat();
    assert.equal(s.approche,null,'approche interrompue');
    assert.equal(s.mode,'manuel');
    assert.equal(s.panneau,'','aucune fiche ouverte après interruption');
    const arrete=s.camera;
    await sleep(700);
    s=await etat();
    assert.deepEqual(s.camera,arrete,'la caméra ne repart pas vers le terminal');
    assert.equal(s.panneau,'');
    // Échap pendant une nouvelle approche : annulée, sans fiche, et cadrage d'avant rendu.
    await clic('#ensemble');
    const avantEchap=await etat();
    await frapper('poste-3');
    assert((await etat()).approche,'approche vers poste 3');
    await sleep(140);
    await touche('Escape','Escape');
    s=await etat();
    assert.equal(s.approche,null,'approche annulée par Échap');
    assert.equal(s.mode,'manuel');
    assert.equal(s.panneau,'','Échap pendant l’approche : aucune fiche');
    assert.equal(await page.eval("document.querySelector('#fiche').hidden"),true);
    assert.deepEqual(s.camera,avantEchap.camera,'Échap rend le cadrage d’avant l’approche');
    assert.deepEqual(s.cible,avantEchap.cible);
    // Clic mené à son terme : la fiche donne cause, preuve datée et prochaine étape.
    await clic('#ensemble');
    await frapper('poste-1');
    await sleep(90);
    await page.shot(join(dossier,prefixe+'-'+nom+'-approche.png'));
    assert(await arriver(),'approche terminée');
    s=await etat();
    assert.equal(s.panneau,'fiche');
    assert.equal(s.selection,'poste-1');
    assert.equal(s.suivi,'gona/t_blo');
    assert.equal(s.mode,'manuel');
    const ficheBlo=await texte('#fiche');
    for (const attendu of ['Rattacher la pièce du dossier','Responsable · GONA','État · Bloqué',
      'Dernière preuve · 02/01 09:04:00 · étape 2','Dernière mise à jour · 09:05:00',
      '⚠ Blocage · Pièce jointe absente','Cause métier · La preuve demandée manque.',
      'Action utile · Rattacher la pièce puis relancer','Prochaine étape · Rattacher la pièce puis relancer'])
      assert(ficheBlo.includes(attendu),'fiche bloquée : '+attendu);
    await page.shot(join(dossier,prefixe+'-'+nom+'-fiche-blocage.png'));
    await touche('Escape','Escape');
    assert.equal((await etat()).panneau,'','la fiche se referme par Échap');

    // 4 · Mouvement réduit : saut direct, aucune approche animée.
    await page.cmd('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    const avantReduit=await etat();
    await frapper('poste-4');
    s=await etat();
    assert.equal(s.approche,null,'aucune approche animée en mouvement réduit');
    assert.equal(s.panneau,'fiche','fiche ouverte immédiatement');
    assert.equal(s.selection,'poste-4');
    assert.notDeepEqual(s.camera,avantReduit.camera);
    assert.match(await texte('#fiche'),/Dernière preuve · 02\/01 09:14:00 · étape 5/);
    assert.match(await texte('#fiche'),/Prochaine étape · Poursuivre la vérification/);
    await page.cmd('Emulation.setEmulatedMedia',{features:[]});
    await clic('#fermer');

    // 5 · Action principale du bandeau : un geste, un lieu, la bonne fiche.
    await clic('#reprise-action');
    s=await etat();
    assert.equal(s.panneau,'fiche');
    assert.equal(s.selection,'poste-2','l’action a mené au poste du dossier annoncé');
    assert.equal(s.suivi,'gona/t_dec');
    const ficheDec=await texte('#fiche');
    for (const attendu of ['Valider le devis du hall','Dernière preuve · 02/01 09:10:00',
      'Prochaine étape · Relire le devis puis trancher','Aucun blocage','Devis prêt pour ta décision.'])
      assert(ficheDec.includes(attendu),'fiche décision : '+attendu);
    await page.shot(join(dossier,prefixe+'-'+nom+'-fiche-decision.png'));

    // 6 · Consulter GONA puis revenir : référence, cadrage et position de lecture rendus.
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000));
    reponse.mode='corps';
    reponse.corps=V1;
    await clic('#liste');
    await clic('[data-poste=poste-1]');
    assert.equal((await etat()).panneau,'fiche');
    const defilable=await page.eval("(()=>{const f=document.querySelector('#fiche');"+
      "f.scrollTop=Math.min(260,f.scrollHeight-f.clientHeight);return f.scrollTop})()");
    assert(defilable>0,'la fiche du blocage défile : '+defilable);
    const avantGona=await etat();
    await clic('#liste');
    await clic('[data-personnage=gona]');
    s=await etat();
    assert.equal(s.panneau,'fil');
    assert.equal(s.selection,'gona');
    await clic('#retour');
    s=await etat();
    assert.equal(s.panneau,'fiche','retour : la fiche est rendue');
    assert.equal(s.selection,'poste-1');
    assert.equal(s.suivi,'gona/t_blo','retour : la référence est rendue');
    assert.deepEqual(s.camera,avantGona.camera,'retour : le cadrage est rendu');
    assert.equal(await page.eval("document.querySelector('#fiche').scrollTop"),defilable,'position de lecture rendue');
    assert.match(await texte('#fiche'),/Rattacher la pièce du dossier/);

    // 7 · Menus, compteurs, vue légère et accès direct par liste restent en place.
    assert.deepEqual(await page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>e.textContent)"),
      ['1','1','1','1']);
    assert.equal(await page.eval("document.querySelector('header a').innerText"),'Vue légère');
    assert.equal(await page.eval("document.querySelector('header a').getAttribute('href')"),'/atelier?vue=sunset&monde=reel&board=gona');
    assert(await page.eval("[...document.querySelectorAll('[data-filtre]')].every(b=>b.offsetHeight>=42)"));
    await clic('#fermer');
    await clic('#liste');
    assert.equal(await page.eval("document.querySelectorAll('#contenu button[data-poste]').length"),6);
    assert(await page.eval("!document.querySelector('#reprise').hidden"),'bandeau gardé avec la liste ouverte');
    await clic('#fermer');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('bandeau, approche, fiche, GONA '+nom+' OK');
  } finally { page.close(); }
}

// « Depuis ma dernière visite » : comparaison par référence avec la visite précédente (localStorage),
// nouveau résultat signalé, et aucune prétention quand rien n'a changé.
async function comparaison(port,cookie) {
  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const lignes=()=>page.eval("['reprise-tete','reprise-decision','reprise-blocage','reprise-resultat','reprise-absente']"+
    ".map(id=>{const e=document.getElementById(id);return e.hidden?null:e.innerText})");
  try {
    const reponse=await brancher(page);
    const veille={refs:{'gona/t_dec':'a_toi','gona/t_blo':'bloque','gona/t_res':'en_cours','gona/t_enc':'en_cours'},
      at:'2027-01-02T08:00:00+01:00'};
    const amorce=await page.cmd('Page.addScriptToEvaluateOnNewDocument',
      {source:'try{localStorage.setItem("atelier:visite:sunset3d:gona",'+JSON.stringify(JSON.stringify(veille))+')}catch(e){}'});
    reponse.mode='corps';
    reponse.corps=V1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await page.cmd('Page.removeScriptToEvaluateOnNewDocument',{identifier:amorce.identifier});
    assert.deepEqual(await etat().then(s=>s.visitePrecedente),{at:veille.at,refs:4});
    assert.deepEqual(await lignes(),['Depuis ma dernière visite · 02/01 08:00',
      '1 décision t’attend · Valider le devis du hall',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Dernier résultat · Classer les plans du patio · 02/01 09:01 · nouveau depuis ta dernière visite',null]);
    // La visite en cours est écrite pour la suivante, avec toutes ses références.
    const memoire=await page.eval("JSON.parse(localStorage.getItem('atelier:visite:sunset3d:gona'))");
    assert.equal(memoire.at,V1.temps);
    assert.deepEqual(memoire.refs,{'gona/t_dec':'a_toi','gona/t_blo':'bloque','gona/t_res':'termine','gona/t_enc':'en_cours'});
    await page.shot(join(dossier,prefixe+'-bureau-depuis-visite.png'));
    // Rechargement : la visite précédente est désormais celle qui vient d'être écrite, rien n'est « nouveau ».
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000));
    assert.deepEqual(await lignes(),['Depuis ma dernière visite · 02/01 09:50',
      '1 décision t’attend · Valider le devis du hall',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Dernier résultat · Classer les plans du patio · 02/01 09:01',null],
      'aucun progrès inventé quand rien n’a changé');
    // Nouvel instantané sans résultat (décision conservée) : la ligne dit clairement qu'il n'y en a pas.
    reponse.corps=V6R;
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.deepEqual(await lignes(),['Depuis ma dernière visite · 02/01 09:50',
      '1 décision t’attend · Valider le devis du hall',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Aucun résultat',null]);
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('comparaison depuis la dernière visite OK');
  } finally { page.close(); }
}

// Deux décisions au même titre, dont une hors scène : l'action reste la même référence
// malgré l'inversion de l'ordre des dossiers, et un seul geste ouvre la bonne fiche.
async function homonyme(port,cookie) {
  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const bouton=()=>page.eval("(()=>{const b=document.getElementById('reprise-action');"+
    "return b.hidden?null:{ref:b.dataset.ref,texte:b.innerText};})()");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    await page.waitFor("window.__sunset3d && window.__sunset3d.etat().approche === null",4000);
  }
  try {
    const reponse=await brancher(page);
    const init=await page.cmd('Page.addScriptToEvaluateOnNewDocument',
      {source:"try{localStorage.removeItem('atelier:visite:sunset3d:gona')}catch(e){}"});
    reponse.mode='corps';
    reponse.corps=H1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await page.cmd('Page.removeScriptToEvaluateOnNewDocument',{identifier:init.identifier});
    assert.deepEqual(await bouton(),{ref:'gona/t_hdevis',texte:'Examiner · Valider le devis du hall'});
    assert.equal(await page.eval("document.getElementById('reprise-decision').innerText"),
      '2 décisions t’attendent · la plus récente : Valider le devis du hall');
    // Inversion de l'ordre des dossiers (postes et hors scène) : la référence annoncée ne change pas.
    reponse.corps=H2;
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.deepEqual(await bouton(),{ref:'gona/t_hdevis',texte:'Examiner · Valider le devis du hall'},
      'référence stable malgré l’inversion de l’ordre');
    // Un geste : la fiche du dossier hors scène s'ouvre, sans trajet de caméra.
    const avant=await etat();
    await clic('#reprise-action');
    const s=await etat();
    assert.equal(s.panneau,'fiche');
    assert.equal(s.selection,'','hors scène : aucun poste');
    assert.equal(s.suivi,'gona/t_hdevis');
    assert.deepEqual(s.camera,avant.camera,'hors scène : pas de trajet dans le vide');
    const fiche=await page.eval("document.querySelector('#fiche').innerText");
    for (const attendu of ['Hors scène · gona/t_hdevis','Valider le devis du hall',
      'Dernière preuve · 02/01 10:20:00 · étape 4','Prochaine étape · Signer le devis du hall'])
      assert(fiche.includes(attendu),'fiche hors scène : '+attendu);
    assert(!fiche.includes('Relire le devis du hall'),'jamais le dossier homonyme du poste');
    await page.shot(join(dossier,prefixe+'-bureau-homonyme-hors-scene.png'));
    // Égalité parfaite des dates : départage par référence, pas par ordre de liste.
    reponse.corps=H3;
    await clic('#fermer');
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.equal((await bouton()).ref,'gona/t_adevis','égalité : la référence la plus petite est annoncée');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('homonyme hors scène OK');
  } finally { page.close(); }
}

// Référence annoncée disparue, absence de décision, instantané vide : le bandeau le dit.
async function disparition(port,cookie) {
  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const lignes=()=>page.eval("['reprise-tete','reprise-decision','reprise-blocage','reprise-resultat','reprise-absente']"+
    ".map(id=>{const e=document.getElementById(id);return e.hidden?null:e.innerText})");
  const bouton=()=>page.eval("(()=>{const b=document.getElementById('reprise-action');"+
    "return b.hidden?null:{ref:b.dataset.ref,texte:b.innerText};})()");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    await page.waitFor("window.__sunset3d && window.__sunset3d.etat().approche === null",4000);
  }
  try {
    const reponse=await brancher(page);
    const init=await page.cmd('Page.addScriptToEvaluateOnNewDocument',
      {source:"try{localStorage.removeItem('atelier:visite:sunset3d:gona')}catch(e){}"});
    reponse.mode='corps';
    reponse.corps=V1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await page.cmd('Page.removeScriptToEvaluateOnNewDocument',{identifier:init.identifier});
    assert.equal((await bouton()).ref,'gona/t_dec');
    // Le dossier annoncé disparaît de l'instantané : son absence est signalée, sans substitution silencieuse.
    reponse.corps=V8;
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.equal((await etat()).refAbsente,'gona/t_dec');
    assert.deepEqual(await lignes(),['État actuel',
      '1 décision t’attend · Trancher le budget',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Dernier résultat · Classer les plans du patio · 02/01 09:01',
      'Référence absente de l’instantané · gona/t_dec']);
    assert.deepEqual(await bouton(),{ref:'gona/t_dec2',texte:'Examiner · Trancher le budget'});
    await page.shot(join(dossier,prefixe+'-bureau-reference-absente.png'));
    // Agir solde l'absence signalée.
    await clic('#reprise-action');
    const s=await etat();
    assert.equal(s.refAbsente,'');
    assert.equal(s.selection,'poste-4');
    assert.match(await page.eval("document.querySelector('#fiche').innerText"),/Trancher le budget/);
    await clic('#fermer');
    // Aucune décision : le dire clairement, et proposer le blocage actionnable.
    reponse.corps=V6;
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.deepEqual((await lignes()).slice(0,4),['État actuel','Aucune décision en attente',
      'Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer',
      'Aucun résultat']);
    assert.equal((await lignes())[4],'Référence absente de l’instantané · gona/t_dec2','la décision annoncée disparue est signalée');
    assert.deepEqual(await bouton(),{ref:'gona/t_blo',texte:'Voir le blocage · Rattacher la pièce du dossier'});
    await page.shot(join(dossier,prefixe+'-bureau-sans-decision.png'));
    // Instantané vide : aucun fait, aucune action, aucun progrès.
    reponse.corps=V7;
    assert(await page.eval('window.__sunset3d.actualiser()'));
    assert.deepEqual((await lignes()).slice(0,4),['État actuel','Aucune décision en attente','Aucun blocage','Aucun résultat']);
    assert.equal((await lignes())[4],'Référence absente de l’instantané · gona/t_blo');
    assert.equal(await bouton(),null,'aucune action inventée');
    assert.equal(await page.eval("document.querySelectorAll('#reprise button').length"),1);
    await page.shot(join(dossier,prefixe+'-bureau-vide.png'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('disparition, sans décision, vide OK');
  } finally { page.close(); }
}

let serveur,chrome,V1,V6,V6R,V7,V8,H1,H2,H3;
try {
  execFileSync('python3',['-c',`
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='a', title='Dossier accueil', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='b', title='Dossier bloqué', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=2),
    dict(id='c', title='Dossier en cours A', status='running', assignee='gpt5', tenant='arpagona', created_at=3),
    dict(id='d', title='Dossier livré', status='done', completed_at=980, result='Rapport privé', assignee='gpt5', tenant='arpagona', created_at=4),
    dict(id='e', title='Dossier reporté', status='scheduled', scheduled_until=2000000000, assignee='gpt5', tenant='arpagona', created_at=5),
    dict(id='f', title='Dossier parallèle', status='running', assignee='gpt5', tenant='arpagona', created_at=6),
    dict(id='g', title='Dossier hors scène 1', status='ready', assignee='gpt5', tenant='arpagona', created_at=7),
    dict(id='h', title='Dossier hors scène 2', status='running', assignee='gpt5', tenant='arpagona', created_at=8),
], events=[('d', None, 'completed', None, 980)])
`],{env});
  serveur=spawn('python3',['tests/e2e/sandbox.py',new URL(base).port],{env,stdio:['ignore','pipe','inherit']});
  const [sortie]=await once(serveur.stdout,'data',{signal:AbortSignal.timeout(10000)});
  assert.match(String(sortie),/sandbox prêt/);
  const login=await fetch(base+'/?t=sandbox-token',{redirect:'manual'});
  assert.equal(login.status,303);
  const cookie=login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  const payload=await (await fetch(api,{headers:{cookie:'gona_mc='+cookie}})).json();
  assert.equal(payload.postes?.length,6,JSON.stringify(payload).slice(0,600));
  // V1 : décision au poste 2, blocage au poste 1, résultat au poste 3, production au poste 4.
  V1=postesLibres(structuredClone(payload));
  for (const [id,m] of [['poste-1',BLO],['poste-2',DEC],['poste-3',RES],['poste-4',ENC]]) {
    const poste=V1.postes.find(p=>p.id===id);
    poste.zone='production'; poste.mission=structuredClone(m);
  }
  V1.temps='2027-01-02T09:50:00+01:00';
  recompter(V1);
  assert.deepEqual(V1.compteurs,{atoi:1,blocages:1,resultats:1,production:1});
  // V6 : plus aucune décision, plus aucun résultat.
  V6=postesLibres(structuredClone(payload));
  V6.postes.find(p=>p.id==='poste-1').zone='production';
  V6.postes.find(p=>p.id==='poste-1').mission=structuredClone(BLO);
  V6.postes.find(p=>p.id==='poste-4').zone='production';
  V6.postes.find(p=>p.id==='poste-4').mission=structuredClone(ENC);
  V6.temps='2027-01-02T10:05:00+01:00';
  recompter(V6);
  assert.deepEqual(V6.compteurs,{atoi:0,blocages:1,resultats:0,production:1});
  // V6R : décision et blocage conservés, plus aucun résultat.
  V6R=postesLibres(structuredClone(payload));
  for (const [id,m] of [['poste-1',BLO],['poste-2',DEC],['poste-4',ENC]]) {
    const poste=V6R.postes.find(p=>p.id===id);
    poste.zone='production'; poste.mission=structuredClone(m);
  }
  V6R.temps='2027-01-02T10:06:00+01:00';
  recompter(V6R);
  assert.deepEqual(V6R.compteurs,{atoi:1,blocages:1,resultats:0,production:1});
  // V7 : instantané vide (postes libres, aucun hors scène).
  V7=postesLibres(structuredClone(payload));
  V7.temps='2027-01-02T10:10:00+01:00';
  recompter(V7);
  // V8 : le dossier annoncé a disparu, une autre décision existe.
  V8=postesLibres(structuredClone(payload));
  for (const [id,m] of [['poste-1',BLO],['poste-3',RES],
    ['poste-4',mission({ref:'gona/t_dec2',titre:'Trancher le budget',etat:'À toi',etat_code:'a_toi',
      maj:jour+'10:15:00+01:00',preuve:{at:jour+'10:14:00+01:00',etape:3},
      prochaine_etape:'Choisir le plafond du lot',
      echange:[{auteur:'GONA',at:jour+'10:15:00+01:00',texte:'Deux options chiffrées.'}]})]]) {
    const poste=V8.postes.find(p=>p.id===id);
    poste.zone='production'; poste.mission=structuredClone(m);
  }
  V8.temps='2027-01-02T10:20:00+01:00';
  recompter(V8);
  assert.deepEqual(V8.compteurs,{atoi:1,blocages:1,resultats:1,production:0});
  // H1 / H2 / H3 : deux décisions au même titre, l'une au poste, l'autre hors scène.
  const MEME_TITRE='Valider le devis du hall';
  const H_POSTE=mission({ref:'gona/t_pdevis',titre:MEME_TITRE,etat:'À toi',etat_code:'a_toi',
    maj:jour+'10:00:00+01:00',preuve:{at:jour+'10:00:00+01:00',etape:1},
    prochaine_etape:'Relire le devis du hall',
    echange:[{auteur:'GONA',at:jour+'10:00:00+01:00',texte:'Version du poste.'}]});
  const H_HORS=mission({ref:'gona/t_hdevis',titre:MEME_TITRE,etat:'À toi',etat_code:'a_toi',
    maj:jour+'10:20:00+01:00',preuve:{at:jour+'10:20:00+01:00',etape:4},
    prochaine_etape:'Signer le devis du hall',
    echange:[{auteur:'GONA',at:jour+'10:20:00+01:00',texte:'Version hors scène.'}]});
  const H_AUTRE=mission({ref:'gona/t_autre',titre:'Suivre le lot technique',etat:'En cours',etat_code:'en_cours',
    maj:jour+'10:21:00+01:00',preuve:{at:jour+'10:21:00+01:00',etape:2},
    prochaine_etape:'Attendre la pièce',echange:[]});
  H1=postesLibres(structuredClone(payload));
  H1.postes.find(p=>p.id==='poste-2').zone='production';
  H1.postes.find(p=>p.id==='poste-2').mission=structuredClone(H_POSTE);
  H1.hors_scene=[structuredClone(H_HORS),structuredClone(H_AUTRE)];
  H1.temps='2027-01-02T10:30:00+01:00';
  recompter(H1);
  assert.deepEqual(H1.compteurs,{atoi:2,blocages:0,resultats:0,production:1});
  H2=structuredClone(H1);
  H2.postes.find(p=>p.id==='poste-2').mission=structuredClone(LIBRE);
  H2.postes.find(p=>p.id==='poste-2').zone='libre';
  H2.postes.find(p=>p.id==='poste-3').zone='production';
  H2.postes.find(p=>p.id==='poste-3').mission=structuredClone(H_POSTE);
  H2.hors_scene=[structuredClone(H_AUTRE),structuredClone(H_HORS)];
  H2.temps='2027-01-02T10:31:00+01:00';
  recompter(H2);
  // H3 : dates identiques, références différentes → départage par référence (la plus petite).
  H3=structuredClone(H1);
  H3.postes.find(p=>p.id==='poste-2').mission=Object.assign(structuredClone(H_POSTE),
    {ref:'gona/t_adevis',maj:jour+'10:20:00+01:00',preuve:{at:jour+'10:20:00+01:00',etape:1}});
  H3.hors_scene=[Object.assign(structuredClone(H_HORS),
    {ref:'gona/t_bdevis',maj:jour+'10:20:00+01:00',preuve:{at:jour+'10:20:00+01:00',etape:4}}),
    structuredClone(H_AUTRE)];
  H3.temps='2027-01-02T10:32:00+01:00';
  recompter(H3);
  assert.deepEqual(H3.compteurs,{atoi:2,blocages:0,resultats:0,production:1});
  chrome=await launch(19469,options);
  await banc(chrome.port,cookie,1440,900,'bureau');
  await banc(chrome.port,cookie,844,390,'paysage');
  await banc(chrome.port,cookie,390,844,'mobile');
  await comparaison(chrome.port,cookie);
  await homonyme(chrome.port,cookie);
  await disparition(chrome.port,cookie);
  chrome.close();
} finally {
  chrome?.close();
  serveur?.kill();
}
