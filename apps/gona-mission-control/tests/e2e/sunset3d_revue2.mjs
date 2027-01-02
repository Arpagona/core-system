// Revue 2 Sunset 3D : compteurs = filtres = postes, hors scène consultables, fraîcheur,
// transition vers Terminé sans perdre la mission suivie, Réessayer et source vide.
// Banc autonome, base et profil Chrome jetables. Lancer depuis apps/gona-mission-control.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const dossier=process.argv[2] || '.';
mkdirSync(dossier,{recursive:true});
const tmp=mkdtempSync(join(tmpdir(),'sunset3d-revue2-'));
const db=join(tmp,'boards/gona/kanban.db');
const env={...process.env,HOME:tmp,TMPDIR:tmp,HERMES_KANBAN_DB:db,ATELIER_GONA_DB:db,
  ATELIER_QCM_DIR:join(tmp,'qcm'),GONA_MC_ATELIER:'1',GONA_MC_BRIDGE_KEY_FILE:''};
const base='http://127.0.0.1:18749';
const api=base+'/api/atelier/sunset3d/reel?board=gona';
const url=base+'/atelier?vue=sunset3d&monde=reel';
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE={ref:null,titre:'Aucune mission dans cette zone',responsable:'Non renseigné',
  etat:'Libre',etat_code:'libre',maj:null,blocage:null,resultat:null,avancement:null,echange:[]};

function compte(payload,code) {
  return payload.postes.filter(p=>p.mission.etat_code===code).length +
    payload.hors_scene.filter(h=>h.etat_code===code).length;
}

async function controler(port,cookie) {
  const page=await newPage(port,{width:1440,height:900});
  const texte=sel=>page.eval(`document.querySelector('${sel}').innerText`);
  const compteurs=()=>page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>e.textContent)");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector('${sel}');
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  const pret=()=>page.waitFor("document.body.dataset.pret==='1'",20000);
  const recharger=async()=>{ await page.goto(url,200); assert(await pret(),JSON.stringify(page.consoleErrors())); };
  try {
    await page.setCookie('gona_mc',cookie,base);
    await recharger();
    // 1. Source réelle : 8 tâches, 1 bloquée, 2 hors scène (hors des six postes).
    const avant=await (await fetch(api,{headers:{cookie:'gona_mc='+cookie}})).json();
    assert.equal(avant.postes.length,6);
    assert.equal(avant.hors_scene.length,2);
    assert.deepEqual([avant.compteurs.atoi,avant.compteurs.blocages,avant.compteurs.resultats,avant.compteurs.production],
      [0,1,1,2]);
    for (const [k,code] of [['atoi','a_toi'],['blocages','bloque'],['resultats','termine'],['production','en_cours']])
      assert.equal(compte(avant,code),avant.compteurs[k],'compteur '+k+' = postes + hors scène');
    await page.eval("document.querySelector('#reessayer').hidden");
    assert.match(await texte('#origine'),/^Source réelle · lecture seule · instantané \d\d:\d\d:\d\d$/);
    assert((await texte('#origine')).includes(avant.temps.slice(11,19)),'instantané affiché');
    assert.deepEqual(await compteurs(),['0','1','1','2']);
    const bloquee=avant.postes.find(p=>p.mission.etat_code==='bloque');
    assert(bloquee,'un poste bloqué');
    // 2. Liste : postes + dossiers hors scène consultables, comptés.
    await clic('#liste');
    assert.equal(await page.eval("document.querySelectorAll('[data-poste]').length"),6);
    assert.equal(await page.eval("document.querySelectorAll('[data-hors]').length"),2);
    assert.equal(await texte('#contenu h3'),'Hors scène · 2');
    const liste=await texte('#fiche');
    for (const h of avant.hors_scene) assert(liste.includes(h.titre),h.titre);
    await page.shot(join(dossier,'bureau-liste.png'));
    // 3. Filtre Blocages : même critère que le compteur, la mission bloquée est suivie.
    await clic('[data-filtre=blocage]');
    assert.equal(await page.eval('window.__sunset3d.etat().selection'),bloquee.id);
    assert.equal(await page.eval('window.__sunset3d.etat().suivi'),bloquee.mission.ref);
    assert.match(await texte('#fiche'),/État · Bloqué/);
    assert.match(await texte('#focus'),/^Blocage prioritaire/);
    // 4. Transition vers Terminé : fiche, résumé et compteurs actualisés, mission suivie conservée.
    const apres=structuredClone(avant);
    const terminee=structuredClone(bloquee.mission);
    Object.assign(terminee,{etat:'Terminé',etat_code:'termine',blocage:null,resultat:'Résultat disponible'});
    const ancienPoste3=apres.postes.find(p=>p.id==='poste-3');
    if (ancienPoste3.mission.ref) apres.hors_scene.push({ref:ancienPoste3.mission.ref,
      titre:ancienPoste3.mission.titre,etat:ancienPoste3.mission.etat,
      etat_code:ancienPoste3.mission.etat_code,responsable:ancienPoste3.mission.responsable});
    apres.postes.find(p=>p.id===bloquee.id).mission=structuredClone(LIBRE);
    ancienPoste3.mission=terminee;
    apres.compteurs.blocages-=1;
    apres.compteurs.resultats+=1;
    apres.temps='2027-01-02T09:30:15+01:00';
    let mode='passe', corps=null;
    await page.cmd('Fetch.enable',{patterns:[{urlPattern:base+'/api/atelier/sunset3d/reel*'}]});
    page.on(({method,params})=>{
      if (method!=='Fetch.requestPaused') return;
      if (mode==='passe') return page.cmd('Fetch.continueRequest',{requestId:params.requestId});
      if (mode==='panne') return page.cmd('Fetch.fulfillRequest',{requestId:params.requestId,responseCode:503,
        body:Buffer.from('{}').toString('base64')});
      return page.cmd('Fetch.fulfillRequest',{requestId:params.requestId,responseCode:200,
        body:Buffer.from(JSON.stringify(corps)).toString('base64')});
    });
    mode='apres'; corps=apres;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    const suivi=await page.eval('window.__sunset3d.etat()');
    assert.equal(suivi.selection,'poste-3');
    assert.equal(suivi.suivi,bloquee.mission.ref);
    assert.equal(suivi.panneau,'fiche');
    const fiche=await texte('#fiche');
    assert(fiche.includes(bloquee.mission.titre),'même mission suivie');
    assert.match(fiche,/État · Terminé/);
    assert.match(fiche,/Résultat disponible/);
    assert.doesNotMatch(fiche,/Blocage/);
    assert(await page.eval("!document.querySelector('#suivi-ligne').hidden && document.querySelector('#suivi-ligne').innerText==='Mission suivie · "+bloquee.mission.titre.replaceAll("'","\\'")+"'"));
    assert.match(await texte('#focus'),/^Mission suivie · 2 en production/);
    assert((await texte('#focus')).includes(bloquee.mission.titre));
    assert.deepEqual((await compteurs()).map(Number),[0,0,2,2]);
    assert((await texte('#origine')).includes('09:30:15'),'fraîcheur actualisée');
    await page.shot(join(dossier,'bureau-transition.png'));
    await clic('[data-filtre=blocage]');
    assert.match(await texte('#fiche'),/Aucun blocage dans la source/);
    // 5. Panne : état indisponible + bouton Réessayer qui relance le chargement réel.
    await clic('#fermer');
    mode='panne';
    await recharger();
    assert.equal(await page.eval('window.__sunset3d.etat().indisponible'),true);
    assert.equal(await texte('#origine'),'Source réelle indisponible');
    assert(await page.eval("!document.querySelector('#reessayer').hidden && document.querySelector('#reessayer').innerText==='Réessayer'"));
    assert.match(await texte('[role=status]'),/Source réelle indisponible.*Vue légère/);
    assert.deepEqual(await compteurs(),['–','–','–','–']);
    mode='passe';
    await clic('#reessayer');
    assert(await page.waitFor('window.__sunset3d.etat().indisponible===false',10000));
    assert.deepEqual(await compteurs(),['0','1','1','2']);
    assert(await page.eval("document.querySelector('#reessayer').hidden"));
    assert.match(await texte('#origine'),/^Source réelle · lecture seule · instantané \d\d:\d\d:\d\d$/);
    await page.shot(join(dossier,'bureau-reessayer.png'));
    // 6. Source vide : valide, sans tâche ; distincte de la panne.
    const vide=structuredClone(avant);
    for (const p of vide.postes) p.mission=structuredClone(LIBRE);
    vide.postes[0].zone='libre';
    vide.compteurs={atoi:0,blocages:0,resultats:0,production:0};
    vide.hors_scene=[];
    vide.temps='2027-01-02T09:35:00+01:00';
    mode='vide'; corps=vide;
    await recharger();
    assert.equal(await page.eval('window.__sunset3d.etat().indisponible'),false);
    assert.equal(await texte('#origine'),'Source réelle · aucune tâche · instantané 09:35:00');
    assert.deepEqual((await compteurs()).map(Number),[0,0,0,0]);
    assert(await page.eval("document.querySelector('#focus').hidden && document.querySelector('#reessayer').hidden"));
    await clic('#liste');
    assert.match(await texte('#fiche'),/Source réelle vide/);
    assert.equal(await page.eval("document.querySelectorAll('[data-hors]').length"),0);
    assert.equal(await page.eval("document.querySelectorAll('#contenu h3').length"),0);
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('bureau OK');
  } finally { page.close(); }
}

async function mobile(port,cookie) {
  const page=await newPage(port,{width:390,height:844,mobile:true});
  try {
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
    assert.match(await page.eval("document.querySelector('#origine').innerText"),/instantané/);
    await page.eval("document.querySelector('#liste').click()");
    await page.waitFor("document.querySelectorAll('[data-hors]').length===2",5000);
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
    await page.shot(join(dossier,'mobile-liste.png'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('mobile OK');
  } finally { page.close(); }
}

let serveur,chrome;
try {
  execFileSync('python3',['-c',`
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='a', title='Dossier accueil', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='b', title='Dossier bloqué', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=2),
    dict(id='c', title='Dossier en cours', status='running', assignee='gpt5', tenant='arpagona', created_at=3),
    dict(id='d', title='Dossier livré', status='done', completed_at=980, result='Rapport privé', assignee='gpt5', tenant='arpagona', created_at=4),
    dict(id='e', title='Dossier reporté', status='scheduled', scheduled_until=2000000000, assignee='gpt5', tenant='arpagona', created_at=5),
    dict(id='f', title='Dossier triage', status='triage', assignee='gpt5', tenant='arpagona', created_at=6),
    dict(id='g', title='Dossier hors scène 1', status='running', assignee='gpt5', tenant='arpagona', created_at=7),
    dict(id='h', title='Dossier hors scène 2', status='ready', assignee='gpt5', tenant='arpagona', created_at=8),
], events=[('d', None, 'completed', None, 980)])
`],{env});
  serveur=spawn('python3',['tests/e2e/sandbox.py',new URL(base).port],{env,stdio:['ignore','pipe','inherit']});
  const [sortie]=await once(serveur.stdout,'data',{signal:AbortSignal.timeout(10000)});
  assert.match(String(sortie),/sandbox prêt/);
  const login=await fetch(base+'/?t=sandbox-token',{redirect:'manual'});
  assert.equal(login.status,303);
  const cookie=login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  chrome=await launch(19460,options);
  await controler(chrome.port,cookie);
  await mobile(chrome.port,cookie);
  chrome.close();
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode===null) {
    const fin=once(serveur,'exit');
    serveur.kill();
    await fin;
  }
  rmSync(tmp,{recursive:true,force:true});
}
