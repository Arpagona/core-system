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
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  async function pret(monde) {
    assert(await page.waitFor(`document.body.dataset.pret==='1' &&
      window.__sunset3d.etat().monde==='${monde}' && window.__sunset3d.etat().fictif===${monde==='demo'}`,20000),
      JSON.stringify([await texte('body'),page.consoleErrors()]));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
  }
  try {
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    await pret('reel');
    assert.match(await texte('#origine'),/^Source réelle · lecture seule · instantané \d\d:\d\d:\d\d$/);
    assert(await page.eval("document.querySelector('#bascule').hidden && !__sunset3d.etat().indisponible"));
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
    assert.match(await texte('#fiche'),/Zone libre · aucune mission.*Poste libre.*Aucun agent ne travaille à ce poste/s);
    await clic('[data-filtre=decision]');
    assert.match(await texte('#fiche'),/Aucune décision dans la source/);
    await clic('[data-personnage=gona]');
    assert.equal(await texte('#titre'),'GONA · conversation');
    assert.match(await texte('#fiche'),/Direction · directrice 3D originale.*Parler à GONA.*Mission Control/s);
    await page.eval("document.querySelector('#parler-gona').focus()");
    for (const type of ['keyDown','keyUp'])
      await page.cmd('Input.dispatchKeyEvent',{type,key:' ',code:'Space',windowsVirtualKeyCode:32});
    assert.match(await texte('#fiche'),/Ouvre l'onglet Atelier de Mission Control/);
    assert.equal(await page.eval("document.querySelectorAll('.message').length"),0);
    await page.goto(url+'&monde=demo',300);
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
    assert.equal(await page.eval("document.querySelector('#bascule').href"),url+'&monde=reel&board=gona');
    await clic('#bascule');
    await pret('reel');
    assert(await page.eval("__sunset3d.etat().indisponible && document.querySelector('#bascule').hidden && document.querySelector('#focus').hidden"));
    assert.equal(await texte('#origine'),'Source réelle indisponible');
    assert(await page.eval("!document.querySelector('#reessayer').hidden && document.querySelector('#reessayer').innerText==='Réessayer'"));
    assert.match(await texte('[role=status]'),/Source réelle indisponible.*Vue légère/);
    assert.deepEqual(await page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>e.textContent)"),Array(4).fill('–'));
    await clic('#liste');
    assert.equal((await texte('#fiche')).match(/Donnée indisponible/g)?.length,6);
    await clic('[data-poste=poste-1]');
    assert.match(await texte('#fiche'),/Donnée indisponible.*État · Indisponible/s);
    assert.doesNotMatch(await texte('body'),/démo|fictif|FICT-|Préparer la démonstration/i);
    const requetes=page.events.filter(e=>e.method==='Network.requestWillBeSent').map(e=>e.params.request);
    assert.equal(requetes.filter(r=>r.url===base+'/api/atelier/sunset3d/demo').length,1);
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
  chrome.close();
  chrome=await launch(19457,[...options,'--disable-webgl']);
  const page=await newPage(chrome.port);
  try {
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor(`location.href==='${base}/atelier?vue=sunset&monde=reel&board=gona' &&
      document.querySelector('#decor')?.naturalWidth>0 && document.querySelector('#mode')?.textContent.startsWith('Réel')`));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('Repli réel sans WebGL OK');
  } finally { page.close(); }
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode===null) {
    const fin=once(serveur,'exit');
    serveur.kill();
    await fin;
  }
  rmSync(tmp,{recursive:true,force:true});
}
