// Agents réellement actifs dans Sunset 3D : terminal par exécution, bulle ancrée, transitions mesurées.
// Banc autonome, base et profil Chrome jetables. Lancer depuis apps/gona-mission-control.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const tmp = mkdtempSync(join(tmpdir(), 'sunset3d-actifs-'));
const db = join(tmp, 'boards/gona/kanban.db');
const proc = join(tmp, 'proc');
mkdirSync(proc, {recursive: true});
const env = {...process.env, HOME: tmp, TMPDIR: tmp, HERMES_KANBAN_DB: db, ATELIER_GONA_DB: db,
  ATELIER_QCM_DIR: join(tmp, 'qcm'), ATELIER_PROC_ROOT: proc, GONA_MC_ATELIER: '1', GONA_MC_BRIDGE_KEY_FILE: ''};
const base = 'http://127.0.0.1:18747';
const url = base + '/atelier?vue=sunset3d';
const options = ['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];
const epoque = () => Math.floor(Date.now() / 1000);

function sql(script) {
  execFileSync('python3', ['-c',
    'import sqlite3,sys\ncon=sqlite3.connect(sys.argv[1])\ncon.executescript(sys.argv[2])\ncon.commit()\ncon.close()',
    db, script], {env});
}

function planPayload(labels) {
  const steps = labels.map(([label, done]) => ({label, done}));
  const note = 'MC_PLAN_V1 ' + JSON.stringify({steps, next: steps.find(s => !s.done)?.label || 'Fin'});
  return JSON.stringify({note}).replace(/'/g, "''");
}

// Faux /proc : un Codex CLI Astra vivant, sans carte (donc sans attribution).
function cliAstra(pid) {
  const d = join(proc, String(pid));
  mkdirSync(d, {recursive: true});
  writeFileSync(join(d, 'cmdline'), Buffer.from('codex\0exec\0-m\0gpt-6.3-astra\0-s\0danger-full-access\0--skip-git-repo-check\0'.replace(/\\0/g, '\0')));
  writeFileSync(join(d, 'stat'), `${pid} (codex) S 1 ${pid} 0`);
  writeFileSync(join(d, 'environ'), 'PATH=/usr/bin');
}
function retirerCli(pid) { rmSync(join(proc, String(pid)), {recursive: true, force: true}); }

function runActif(id, task, pid, {battement = -3, plan = null} = {}) {
  const t = epoque();
  let s = `insert into task_runs (id,task_id,profile,status,worker_pid,started_at,last_heartbeat_at,outcome) ` +
    `values (${id},'${task}','gpt5','running',${pid},${t - 120},${t + battement},null);\n`;
  if (plan) s += `insert into task_events (task_id,run_id,kind,payload,created_at) values ('${task}',${id},'heartbeat','${planPayload(plan)}',${t});\n`;
  s += `insert into task_events (task_id,run_id,kind,payload,created_at) values ('${task}',${id},'worker_bound','{}',${t});\n`;
  sql(s);
}

async function parcours(port, cookie, pidServeur, width, height) {
  const page = await newPage(port, {width, height, mobile: width < 800});
  const texte = sel => page.eval(`document.querySelector('${sel}')?.innerText ?? ''`);
  const etat = () => page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos = await page.eval(`(()=>{const e=document.querySelector('${sel}');
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed', 'mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent', {type, ...pos, button: 'left', clickCount: 1});
  }
  async function pret(monde) {
    assert(await page.waitFor(`document.body.dataset.pret==='1' &&
      window.__sunset3d.etat().monde==='${monde}' && window.__sunset3d.etat().fictif===${monde === 'demo'}`, 20000),
      JSON.stringify([await texte('body'), page.consoleErrors()]));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
  }
  const bulles = () => page.eval(`Array.from(document.querySelectorAll('#bulles .bulle')).map(b=>({
    id:b.dataset.actif, texte:b.textContent, masquee:b.hidden, sans:b.dataset.sans,
    r:(()=>{const q=b.getBoundingClientRect();return {x:q.x,y:q.y,w:q.width,h:q.height}})()}))`);
  async function sansChevauchement() {
    const liste = (await bulles()).filter(b => !b.masquee);
    for (let i = 0; i < liste.length; i++) for (let j = i + 1; j < liste.length; j++) {
      const a = liste[i].r, b = liste[j].r;
      const choc = a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
      assert(!choc, `bulles superposées ${liste[i].id} / ${liste[j].id} ` +
        JSON.stringify(liste.map(b=>[b.id, Math.round(b.r.x), Math.round(b.r.y), Math.round(b.r.w), Math.round(b.r.h)])));
    }
    const cadre = await page.eval(`(()=>{const q=document.querySelector('#scene3d').getBoundingClientRect();
      return {x:q.x,y:q.y,w:q.width,h:q.height}})()`);
    for (const b of liste) {
      assert(b.r.x >= cadre.x - 1 && b.r.x + b.r.w <= cadre.x + cadre.w + 1, `bulle hors cadre ${b.id}`);
      assert(b.r.y >= cadre.y - 1 && b.r.y + b.r.h <= cadre.y + cadre.h + 1, `bulle hors cadre ${b.id}`);
    }
    return liste;
  }
  try {
    // Repart d'une base vierge : une seule exécution active pour commencer.
    sql(`delete from task_runs; delete from task_events; delete from tasks where id like 't_b%';
         update tasks set status='ready', completed_at=null, result=null, current_run_id=null,
           title='Mission active' where id='t_run';`);
    await page.setCookie('gona_mc', cookie, base);
    // ── 1. Démo fictive : bulles, progression, sélection, retour, cadrage ──
    await page.goto(url + '&monde=demo', 300);
    await pret('demo');
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===3", 10000), 'agents démo');
    const demo = await bulles();
    assert.equal(demo.length, 3);
    assert(demo.some(b => b.texte.includes('67 %') && b.texte.includes('Vérifier la liste')));
    assert(demo.some(b => b.texte.includes('Bloqué')));
    assert(demo.some(b => b.texte.includes('—') && b.texte.includes('Sans attribution') && b.sans === '1'));
    assert(!demo.some(b => /gona/i.test(b.texte)), 'GONA jamais une bulle d’agent');
    await sansChevauchement();
    // Les bulles s'écartent des bureaux : un poste reste cliquable sous une bulle voisine.
    for (const id of ['poste-1', 'poste-2'])
      assert.equal(await page.eval(`window.__sunset3d.visible('${id}')`), true, id + ' cliquable malgré les bulles');
    // Titre court lisible, titre complet au clic + progression réelle.
    const avant = await etat();
    await clic('.bulle[data-actif="demo:1"]');
    assert.equal(await page.eval("window.__sunset3d.etat().selection"), 'actif:demo:1');
    let fiche = await texte('#fiche');
    for (const mot of ['DeepSeek', 'Mission vérifiée · démo/FICT-04', 'Modèle observé · DeepSeek',
      'Progression réelle · 67 % des étapes validées (14/21)', 'Aucun blocage', 'Poste · Poste 2 · Production',
      'Télémétrie Atelier · lecture seule'])
      assert(fiche.includes(mot), mot);
    assert(fiche.includes('Vérifier la liste des livrables'), 'titre complet au clic');
    await clic('#retour');
    const apres = await etat();
    assert.deepEqual(apres.camera, avant.camera, 'cadrage rendu au Retour');
    assert.deepEqual(apres.cible, avant.cible);
    await clic('.bulle[data-actif="demo:3"]');
    fiche = await texte('#fiche');
    for (const mot of ['Modèle non observé', 'Modèle demandé par la carte, non observé · DeepSeek',
      'Progression non déclarée · état · Bloqué', '⚠ Blocage · Pièce jointe absente'])
      assert(fiche.includes(mot), mot);
    await clic('#retour');
    await clic('.bulle[data-actif="demo:2"]');
    fiche = await texte('#fiche');
    for (const mot of ['Sans attribution', 'Aucune mission vérifiée', 'Aucun poste attribué', 'processus vivant'])
      assert(fiche.includes(mot), mot);
    await clic('#retour');
    // Clic sur le terminal lui-même (pas seulement la bulle).
    await clic('#ensemble');
    await sleep(200);
    const point = await page.eval("window.__sunset3d.ecran('actif:demo:2')");
    for (const type of ['mousePressed', 'mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent', {type, x: point.x, y: point.y, button: 'left', clickCount: 1});
    const choisi = await page.eval('window.__sunset3d.etat().selection');
    if (width >= 800) assert.equal(choisi, 'actif:demo:2');
    else assert.match(choisi, /^actif:demo:\d$/, 'sur mobile, le clic atteint un terminal actif');
    await clic('#fermer');
    // Zoom : la bulle reste ancrée au-dessus du terminal, dans le cadre.
    await page.cmd('Input.dispatchMouseEvent', {type: 'mouseWheel', x: 300, y: 300, deltaX: 0, deltaY: -300});
    await sleep(200);
    await sansChevauchement();
    const ancre = await page.eval(`(()=>{const b=document.querySelector('.bulle[data-actif="demo:1"]').getBoundingClientRect();
      return {x:b.x+b.width/2,y:b.bottom}})()`);
    const poste = await page.eval("window.__sunset3d.ecran('actif:demo:1')");
    assert(Math.abs(ancre.x - poste.x) < 120, 'bulle ancrée au-dessus de son terminal');
    // Liste : les agents actifs y figurent, distincts des postes.
    await clic('#liste');
    assert.match(await texte('#fiche'), /Agents réellement actifs · 3/);
    assert.equal(await page.eval("document.querySelectorAll('#contenu [data-actif]').length"), 3);
    await clic('[data-filtre=active]');
    assert.match(await texte('#fiche'), /Agents réellement actifs · 3/);
    assert.match(await texte('#fiche'), /Poste 2 · Production/);
    await clic('#fermer');
    await page.goto(url + '&monde=demo', 300);
    await pret('demo');
    await page.eval("window.__sunset3d.selectionner('gona')");
    await sleep(300);
    assert.match(await texte('#fiche'), /GONA · conversation/);
    assert(!(await bulles()).some(b => /gona/i.test(b.id)), 'GONA distincte des agents');

    // ── 2. Réel : agents vérifiés, transitions mesurées, panne, débordement ──
    sql(`update tasks set status='running', current_run_id=7 where id='t_run';`);
    runActif(7, 't_run', pidServeur, {plan: [['Préparer la mission', true], ['Coder le rendu', true], ['Tester sur iMac', false]]});
    await page.goto(url, 300);
    await pret('reel');
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===1", 15000), 'agent réel détecté');
    let e = await etat();
    assert.equal(e.actifs[0].id, 'run:7');
    assert.equal(e.actifs[0].poste, 'poste-2');
    assert.equal(e.actifs[0].progression, 67);
    assert.equal(e.actifs[0].observe, false);
    assert.match(await texte('#actifs'), /^1 agent actif · \d\d:\d\d:\d\d$/);
    let bul = await sansChevauchement();
    assert.equal(bul.length, 1);
    assert(bul[0].texte.includes('67 %') && bul[0].texte.includes('Mission active'), bul[0].texte);
    const ancreReelle = await page.eval("window.__sunset3d.ecran('actif:run:7')");
    assert(Math.abs(bul[0].r.x + bul[0].r.w / 2 - ancreReelle.x) < 120, 'bulle centrée sur son terminal');
    // En vue rapprochée (sélection), la bulle est ancrée juste au-dessus du terminal.
    const avantReel = await etat();
    await clic('.bulle[data-actif="run:7"]');
    assert.equal(await page.eval('window.__sunset3d.etat().selection'), 'actif:run:7');
    const proche = await page.eval(`(()=>{const b=document.querySelector('.bulle[data-actif="run:7"]').getBoundingClientRect();
      return {bas:b.bottom, millieu:b.x+b.width/2}})()`);
    const posteProche = await page.eval("window.__sunset3d.ecran('actif:run:7')");
    if (!(proche.bas <= posteProche.y)) console.log('DEBUG mobile', width, JSON.stringify({proche, posteProche,
      rect: await page.eval(`(()=>{const b=document.querySelector('.bulle[data-actif="run:7"]');
        const e=b.getBoundingClientRect(); return {t:e.top,h:e.height,l:e.left,w:e.width,style:b.style.cssText,y:b.dataset.y,masquee:b.hidden}})()`),
      cam: (await etat()).camera, cible: (await etat()).cible, canvas: await page.eval("JSON.stringify(document.querySelector('#scene3d').getBoundingClientRect())")}));
    assert(proche.bas <= posteProche.y, 'bulle ancrée au-dessus du terminal en vue rapprochée');
    assert(Math.abs(proche.millieu - posteProche.x) < 220, 'bulle proche de son terminal');
    // La bulle ne recouvre jamais le poste : un clic sur le bureau ouvre la mission, pas l'agent.
    assert.equal(await page.eval("window.__sunset3d.visible('poste-2')"), true, 'poste 2 toujours cliquable');
    assert.match(await texte('#fiche'), /Mission active/, 'titre dans la fiche');
    // Occlusion : caméra passée derrière le bureau, la bulle se masque au lieu de flotter sur le décor.
    if (width >= 800) {
      const glisser = async dx => {
        await page.cmd('Input.dispatchMouseEvent', {type: 'mousePressed', x: 500, y: 660, button: 'left', clickCount: 1});
        for (let i = 1; i <= 6; i++)
          await page.cmd('Input.dispatchMouseEvent', {type: 'mouseMoved', x: 500 + dx * i / 6, y: 660,
            button: 'left', buttons: 1});
        await page.cmd('Input.dispatchMouseEvent', {type: 'mouseReleased', x: 500 + dx, y: 660,
          button: 'left', clickCount: 1});
        await sleep(350);
      };
      await glisser(-330);
      let b = (await bulles())[0];
      assert.equal(b.masquee, true, 'bulle masquée derrière le bureau');
      assert.equal(b.r.w, 0, 'bulle retirée de l’affichage quand masquée');
      await glisser(330);
      b = (await bulles())[0];
      assert.equal(b.masquee, false, 'bulle réaffichée quand le regard revient');
      // Retour : cadrage d'origine retrouvé.
      await clic('#fermer');
      const apresRetour = await etat();
      assert.deepEqual(apresRetour.camera, avantReel.camera, 'cadrage rendu après retour');
    } else {
      await clic('#fermer');
    }
    // Le titre est tronqué dans la bulle, complet dans la fiche.
    const titreLong = 'Mission active : vérifier les agents réellement visibles en trois dimensions';
    sql(`update tasks set title='${titreLong}' where id='t_run';
         insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',7,'heartbeat','{}',${epoque()});`);
    assert(await page.waitFor(`document.querySelector('.bulle')?.title.includes('trois dimensions')`, 12000), 'titre mis à jour');
    assert(await page.waitFor(`document.querySelector('.bulle').textContent.includes('Mission active :')`, 12000), 'bulle suit la mission');
    await clic('.bulle');
    assert.match(await texte('#fiche'), new RegExp(titreLong.slice(0, 40)), 'titre complet au clic après changement');
    await clic('#fermer');
    // Fin d'exécution : terminus et bulle disparaissent, délai mesuré.
    let t0 = Date.now();
    sql(`update task_runs set status='done', ended_at=${epoque()} where id=7;
         update tasks set status='done', completed_at=${epoque()} where id='t_run';
         insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',7,'completed','{}',${epoque()});`);
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===0", 8000), 'fin détectée');
    const delaiFin = Date.now() - t0;
    assert(delaiFin < 4000, 'fin en moins de 4 s : ' + delaiFin + ' ms');
    assert.equal((await bulles()).length, 0, 'aucune bulle après la fin');
    assert.match(await texte('#actifs'), /^Aucun agent actif vérifié/);
    // Réapparition : un nouvel agent, délai mesuré par les événements.
    sql(`update tasks set status='running', completed_at=null, current_run_id=8 where id='t_run';
         insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',8,'claimed','{}',${epoque()});`);
    t0 = Date.now();
    runActif(8, 't_run', pidServeur, {plan: [['Préparer la mission', true], ['Coder le rendu', true], ['Tester sur iMac', false]]});
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===1", 8000), 'agent réapparu');
    const delaiDebut = Date.now() - t0;
    assert(delaiDebut < 4000, 'apparition en moins de 4 s : ' + delaiDebut + ' ms');
    // Deux exécutions simultanées de la même mission : deux terminaux, deux bulles sans chevauchement.
    runActif(9, 't_run', pidServeur, {battement: -8});
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===2", 8000), 'deux exécutions');
    bul = await sansChevauchement();
    assert.equal(bul.length, 2);
    assert.equal((await etat()).actifs.filter(a => a.poste === 'poste-2').length, 2);
    assert.match(await texte('#actifs'), /^2 agents actifs/);
    mkdirSync('/home/thibaud/.hermes/profiles/gpt5/reports/2027-01-01-sunset3d-agents-actifs/captures',
      {recursive: true});
    await page.shot(`/home/thibaud/.hermes/profiles/gpt5/reports/2027-01-01-sunset3d-agents-actifs/captures/agents-${width}.png`);
    // Les deux terminaux sont à des places distinctes devant le poste (pas l'un dans l'autre).
    assert.equal(await page.eval(`(()=>{const e=window.__sunset3d.ecran('actif:run:8'),f=window.__sunset3d.ecran('actif:run:9');
      return Math.hypot(e.x-f.x,e.y-f.y)>4})()`), true);
    // Codex CLI vivant sans carte : affiché comme agent actif, sans attribution.
    cliAstra(9001);
    sql(`insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',8,'heartbeat','{}',${epoque()});`);
    assert(await page.waitFor("window.__sunset3d.etat().actifs.some(a=>a.id.startsWith('cli:'))", 8000),
      'Codex CLI détecté');
    let cli = (await etat()).actifs.find(a => a.id.startsWith('cli:'));
    assert.equal(cli.poste, null);
    assert.equal(cli.mission, null);
    assert.equal(cli.observe, true);
    assert.equal(cli.nom, 'Astra');
    assert.equal(cli.genre, 'processus');
    assert((await bulles()).some(b => b.texte.includes('Sans attribution')), 'bulle sans attribution');
    retirerCli(9001);
    sql(`insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',9,'heartbeat','{}',${epoque()});`);
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===2", 8000), 'Codex CLI parti');
    // Panne du flux d'agents : dernier état conservé, signalé non vérifié, puis péremption.
    await page.cmd('Fetch.enable', {patterns: [{urlPattern: base + '/api/atelier/sunset3d/agents*'}]});
    page.on(({method, params}) => {
      if (method === 'Fetch.requestPaused' && params.request.url.includes('/sunset3d/agents'))
        page.cmd('Fetch.fulfillRequest', {requestId: params.requestId, responseCode: 503,
          body: Buffer.from('{}').toString('base64')});
    });
    sql(`insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_run',8,'heartbeat','{}',${epoque()});`);
    assert(await page.waitFor("window.__sunset3d.etat().actifsErreur===true", 10000), 'panne signalée');
    assert.match(await texte('#actifs'), /^Activité non vérifiée · dernière lecture \d\d:\d\d:\d\d$/);
    assert.equal(await page.eval("document.querySelector('#actifs').dataset.etat"), 'panne');
    assert.equal((await bulles()).length, 2, 'dernier état conservé moins de 30 s');
    assert(await page.waitFor('window.__sunset3d.etat().actifs.length===0', 40000), 'péremption à 30 s');
    assert.equal((await bulles()).length, 0, 'aucune activité fictive après péremption');
    await page.cmd('Fetch.disable');
    assert(await page.waitFor("window.__sunset3d.etat().actifsErreur===false && window.__sunset3d.etat().actifs.length===2", 15000),
      'reprise après panne');

    // Débordement : 10 exécutions actives → 8 terminaux, +2 annoncés.
    let sqls = '';
    for (let i = 0; i < 8; i++) {
      sqls += `insert into tasks (id,title,status,assignee,tenant,created_at,current_run_id) ` +
        `values ('t_b${i}','Mission ${i}', 'running','gpt5','arpagona',1,${20 + i});\n`;
    }
    sql(sqls);
    for (let i = 0; i < 8; i++) runActif(20 + i, 't_b' + i, pidServeur, {battement: -4 - i});
    assert(await page.waitFor("window.__sunset3d.etat().actifs.length===8", 12000), 'huit agents affichés');
    const info = (await etat()).actifsInfo;
    assert.equal(info.total, 10);
    assert.equal(info.tronque, 2);
    assert.match(await texte('#actifs'), /^8 agents actifs · .* · \+2$/);
    bul = await sansChevauchement();
    assert(bul.length >= 6, 'bulles visibles : ' + bul.length);
    // Les missions rattachées à un poste passent avant les exécutions sans attribution.
    assert.equal((await etat()).actifs[0].poste, 'poste-2');
    // Un poste peut porter deux terminaux de missions différentes : identité vérifiée uniquement.
    const attribues = (await etat()).actifs.filter(a => a.poste);
    assert(attribues.every(a => a.poste && a.mission));
    await page.eval("window.__sunset3d.selectionner('ensemble')");
    await sleep(500);
    const dossier = '/home/thibaud/.hermes/profiles/gpt5/reports/2027-01-01-sunset3d-agents-actifs/captures';
    mkdirSync(dossier, {recursive: true});
    await page.shot(`${dossier}/agents-debordement-${width}.png`);
    assert.deepEqual(page.consoleErrors(), []);
    console.log(width + '×' + height, 'OK', JSON.stringify({delaiFin, delaiDebut}));
  } finally { page.close(); }
}

let serveur, chrome;
try {
  execFileSync('python3', ['-c', `
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='t_run', title='Mission active', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='t_autre', title='Autre dossier', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='t_libre', title='Dossier libre', status='triage', assignee='gpt5', tenant='arpagona', created_at=1),
])
  `], {env});
  serveur = spawn('python3', ['tests/e2e/sandbox.py', new URL(base).port], {env, stdio: ['ignore', 'pipe', 'inherit']});
  const [sortie] = await once(serveur.stdout, 'data', {signal: AbortSignal.timeout(10000)});
  assert.match(String(sortie), /sandbox prêt/);
  const login = await fetch(base + '/?t=sandbox-token', {redirect: 'manual'});
  assert.equal(login.status, 303);
  const cookie = login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  chrome = await launch(19461, options);
  await parcours(chrome.port, cookie, serveur.pid, 1440, 900);
  // Base neuve pour le mobile : mêmes scénarios, écran étroit.
  chrome.close();
  chrome = await launch(19462, options);
  await parcours(chrome.port, cookie, serveur.pid, 390, 844);
  chrome.close();
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode === null) {
    const fin = once(serveur, 'exit');
    serveur.kill();
    await fin;
  }
  rmSync(tmp, {recursive: true, force: true});
}
