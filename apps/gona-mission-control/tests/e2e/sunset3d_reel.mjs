// Banc autonome, base et profil Chrome jetables. Lancer depuis apps/gona-mission-control.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage } from './cdp.mjs';

const tmp=mkdtempSync(join(tmpdir(),'sunset3d-'));
const db=join(tmp,'boards/gona/kanban.db');
const env={...process.env,HOME:tmp,TMPDIR:tmp,HERMES_KANBAN_DB:db,ATELIER_GONA_DB:db,
  ATELIER_QCM_DIR:join(tmp,'qcm'),GONA_MC_ATELIER:'1',GONA_MC_BRIDGE_KEY_FILE:''};
const base='http://127.0.0.1:18746';
const url=base+'/atelier?vue=sunset3d';
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

async function parcours(port,cookie,width,height) {
  const page=await newPage(port,{width,height,mobile:width<800});
  const texte=sel=>page.eval(`document.querySelector('${sel}').innerText`);
  const compteurs=()=>page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>+e.textContent)");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector('${sel}');
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
  }
  async function pret(monde) {
    assert(await page.waitFor(`document.body.dataset.pret==='1' &&
      window.__sunset3d.etat().monde==='${monde}' && window.__sunset3d.etat().fictif===${monde==='demo'}`,20000),
      JSON.stringify([await texte('body'),page.consoleErrors()]));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
  }
  try {
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url+'&monde=reel',300);
    await pret('reel');
    assert.equal(await texte('#origine'),'Source réelle · lecture seule');
    assert.equal(await page.eval("document.querySelector('#legere').href"),base+'/atelier?vue=sunset&monde=reel&board=gona');
    assert.deepEqual(await compteurs(),[0,1,1,1]);
    await clic('[data-filtre=blocage]');
    assert.equal(await texte('#titre'),'Poste 1 · Production');
    const fiche=await texte('#fiche');
    for (const mot of ['Technique','raison technique','Cause détaillée indisponible','Source réelle · Kanban gona · lecture seule'])
      assert(fiche.includes(mot),mot);
    assert.doesNotMatch(fiche,/Action utile|\/home|privé/);
    await clic('#liste');
    assert.equal(await page.eval("document.querySelectorAll('[data-poste]').length"),6);
    const liste=await texte('#fiche');
    for (const titre of ['Accueil','Contrôle','Dossier','Livraison','Demain','Aucune mission dans cette zone'])
      assert(liste.includes(titre),titre);
    assert.doesNotMatch(liste,/\/home|privé/);
    await clic('[data-poste=poste-4]');
    assert.match(await texte('#fiche'),/Zone libre · Référence non renseignée/);
    await clic('[data-filtre=decision]');
    assert.match(await texte('#fiche'),/Aucune décision dans la source/);
    await clic('[data-personnage=gona]');
    assert.match(await texte('#fiche'),/Direction · directrice 3D originale.*fil de conversation n’est pas connecté/s);
    assert.equal(await page.eval("document.querySelectorAll('.message').length"),0);
    await clic('#bascule');
    await pret('demo');
    assert.equal(await texte('#origine'),'Démo fictive');
    assert.deepEqual(await compteurs(),[1,1,1,2]);

    // Erreur HTTP sur bureau, réponse 200 hors contrat sur mobile.
    await page.cmd('Fetch.enable',{patterns:[{urlPattern:base+'/api/atelier/sunset3d/reel*'}]});
    page.on(({method,params})=>{
      if (method==='Fetch.requestPaused') page.cmd('Fetch.fulfillRequest',{
        requestId:params.requestId,responseCode:width===1440 ? 503 : 200,
        body:Buffer.from('{}').toString('base64')});
    });
    await clic('#bascule');
    assert(await page.waitFor("document.querySelector('#origine')?.textContent.includes('indisponible')",20000));
    await pret('demo');
    assert.equal(await texte('#origine'),'Source réelle indisponible · démo fictive');
    assert.equal(await texte('[role=status]'),'Source réelle indisponible · démo fictive affichée');
    assert.deepEqual(await compteurs(),[1,1,1,2]);
    await clic('#focus');
    assert.match(await texte('#fiche'),/Démo fictive affichée · source réelle indisponible/);
    const requetes=page.events.filter(e=>e.method==='Network.requestWillBeSent').map(e=>e.params.request);
    assert(requetes.every(r=>r.method==='GET' && r.url.startsWith(base+'/')));
    assert(requetes.some(r=>r.url===base+'/api/atelier/sunset3d/reel?board=gona'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log(width+'×'+height,'OK');
  } finally { page.close(); }
}

let serveur,chrome;
try {
  execFileSync('python3',['-c',`
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='a', title='Dossier /home/exemple/x', status='running'),
    dict(id='b', title='Contrôle', status='blocked', block_kind='outil'),
    dict(id='c', title='Livraison', status='done', completed_at=980, result='privé'),
    dict(id='d', title='Accueil', status='ready'),
    dict(id='e', title='Demain', status='scheduled', scheduled_until=2000000000),
], events=[('c', None, 'completed', None, 980)])
`],{env});
  serveur=spawn('python3',['tests/e2e/sandbox.py',new URL(base).port],{env,stdio:['ignore','pipe','inherit']});
  const [sortie]=await once(serveur.stdout,'data',{signal:AbortSignal.timeout(10000)});
  assert.match(String(sortie),/sandbox prêt/);
  const login=await fetch(base+'/?t=sandbox-token',{redirect:'manual'});
  assert.equal(login.status,303);
  const cookie=login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  chrome=await launch(19456,options);
  await parcours(chrome.port,cookie,1440,900);
  await parcours(chrome.port,cookie,390,844);
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode===null) {
    const fin=once(serveur,'exit');
    serveur.kill();
    await fin;
  }
  rmSync(tmp,{recursive:true,force:true});
}
