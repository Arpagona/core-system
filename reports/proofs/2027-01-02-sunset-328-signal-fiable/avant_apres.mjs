// Preuve synthétique avant/après : un agent toujours actif mais hors des 8 affichés.
// Usage : node avant_apres.mjs <dossier_app> <port_banc> <port_chrome> <variante> <dossier_captures>
// Données fictives, base jetable, aucun accès à la production.
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [app, port, chromePort, variante, dossier] = process.argv.slice(2);
const { launch, newPage, sleep } = await import('file://' + app + '/tests/e2e/cdp.mjs');

const tmp = mkdtempSync(join(tmpdir(), 'sunset3d-avant-apres-'));
const db = join(tmp, 'boards/gona/kanban.db');
const proc = join(tmp, 'proc');
mkdirSync(proc, {recursive: true});
const env = {...process.env, HOME: tmp, TMPDIR: tmp, HERMES_KANBAN_DB: db, ATELIER_GONA_DB: db,
  ATELIER_QCM_DIR: join(tmp, 'qcm'), ATELIER_PROC_ROOT: proc, GONA_MC_ATELIER: '1', GONA_MC_BRIDGE_KEY_FILE: ''};
const base = 'http://127.0.0.1:' + port;
const url = base + '/atelier?vue=sunset3d';
const epoque = () => Math.floor(Date.now() / 1000);

function sql(script) {
  execFileSync('python3', ['-c',
    'import sqlite3,sys\ncon=sqlite3.connect(sys.argv[1])\ncon.executescript(sys.argv[2])\ncon.commit()\ncon.close()',
    db, script], {env});
}

function runActif(id, task, pid, battement) {
  const t = epoque();
  sql(`insert into task_runs (id,task_id,profile,status,worker_pid,started_at,last_heartbeat_at,outcome) ` +
    `values (${id},'${task}','gpt5','running',${pid},${t - 120},${t + battement},null);\n` +
    `insert into task_events (task_id,run_id,kind,payload,created_at) values ('${task}',${id},'worker_bound','{}',${t});\n`);
}

let serveur, chrome;
try {
  const taches = ["dict(id='t_a', title='Mission A · toujours en cours', status='archived', assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=40)"];
  for (let i = 0; i < 9; i++)
    taches.push(`dict(id='t_b${i}', title='Mission ${i}', status='running', assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=${20 + i})`);
  execFileSync('python3', ['-c', `
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [${taches.join(',\n    ')}])
`], {env, cwd: app});
  serveur = spawn('python3', ['tests/e2e/sandbox.py', port], {env, cwd: app, stdio: ['ignore', 'pipe', 'inherit']});
  const [sortie] = await once(serveur.stdout, 'data', {signal: AbortSignal.timeout(10000)});
  if (!/sandbox prêt/.test(String(sortie))) throw Error('banc non prêt : ' + sortie);
  const login = await fetch(base + '/?t=sandbox-token', {redirect: 'manual'});
  const cookie = login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  chrome = await launch(Number(chromePort), ['--disable-background-networking']);
  const page = await newPage(chrome.port, {width: 1440, height: 900});
  await page.setCookie('gona_mc', cookie, base);
  await page.goto(url, 300);
  if (!await page.waitFor("document.body.dataset.pret==='1' && window.__sunset3d.etat().monde==='reel'", 20000))
    throw Error('page non prête : ' + JSON.stringify({pret: await page.eval('document.body.dataset.pret'),
      titre: await page.eval('document.title'), texte: await page.eval("document.body.innerText.slice(0,400)"),
      erreurs: page.consoleErrors(), etat: await page.eval('window.__sunset3d ? window.__sunset3d.etat().monde : null')}));
  // Neuf autres exécutions, plus anciennes que A : A est affiché, deux exécutions sont masquées.
  runActif(40, 't_a', serveur.pid, -1);
  for (let i = 0; i < 9; i++) runActif(20 + i, 't_b' + i, serveur.pid, -10 - i);
  if (!await page.waitFor("window.__sunset3d.etat().actifs.some(a=>a.id==='run:40')", 15000))
    throw Error('agent A non détecté');
  await page.eval("window.__sunset3d.selectionner('actif:run:40')");
  const ouvert = await page.eval("document.querySelector('#fiche').innerText");
  // Les neuf autres deviennent plus récentes : A passe au 10e rang sans s'arrêter.
  sql(`update task_runs set last_heartbeat_at=${epoque()} where id between 20 and 28;
       insert into task_events (task_id,run_id,kind,payload,created_at) values ('t_a',40,'heartbeat','{}',${epoque()});`);
  if (!await page.waitFor("window.__sunset3d.etat().actifs.length===8 && !window.__sunset3d.etat().actifs.some(a=>a.id==='run:40')", 20000))
    throw Error('A toujours affiché');
  await sleep(400);
  const fiche = await page.eval("document.querySelector('#fiche').innerText");
  const info = await page.eval('window.__sunset3d.etat().actifsInfo');
  mkdirSync(dossier, {recursive: true});
  await page.shot(`${dossier}/${variante}-hors-8.png`);
  writeFileSync(`${dossier}/${variante}-fiche.txt`, `=== ${variante} ===\n${fiche}\n`);
  writeFileSync(`${dossier}/${variante}-ouvert.txt`, `=== ${variante} · A dans les 8 ===\n${ouvert}\n`);
  console.log(variante, JSON.stringify({info, fiche: fiche.replace(/\s+/g, ' ')}));
  page.close();
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode === null) { const fin = once(serveur, 'exit'); serveur.kill(); await fin; }
  rmSync(tmp, {recursive: true, force: true});
}
