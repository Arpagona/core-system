// Preuve synthétique avant/après — continuité du travail dans Sunset 3D (#328, revue 8292772003).
// Usage : node avant_apres.mjs <dossier_app> <port_banc> <port_chrome> <variante> <dossier_captures>
// Données fictives, base jetable, aucun accès à la production. Le même scénario est rejoué sur
// l'ancienne version (bc734a3) et sur la nouvelle : poste 2 → poste 4, sortie de scène, puis
// paysage 844 × 390 avec le volet ouvert et Ensemble.
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const [appArg, portBanc = '18761', portChrome = '19471', variante = 'avant', dossierArg = '.'] =
  process.argv.slice(2);
const app = resolve(appArg || '.');
const dossier = resolve(dossierArg || '.');
mkdirSync(dossier, { recursive: true });
const { launch, newPage, sleep } = await import(join(app, 'tests/e2e/cdp.mjs'));

const tmp = mkdtempSync(join(tmpdir(), 'sunset3d-continuite-'));
const db = join(tmp, 'boards/gona/kanban.db');
const env = { ...process.env, HOME: tmp, TMPDIR: tmp, HERMES_KANBAN_DB: db, ATELIER_GONA_DB: db,
  ATELIER_QCM_DIR: join(tmp, 'qcm'), GONA_MC_ATELIER: '1', GONA_MC_BRIDGE_KEY_FILE: '' };
const base = 'http://127.0.0.1:' + portBanc;
const api = base + '/api/atelier/sunset3d/reel?board=gona';
const url = base + '/atelier?vue=sunset3d&monde=reel';
const options = ['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE = { ref: null, titre: 'Aucune mission dans cette zone', responsable: 'Non renseigné',
  etat: 'Libre', etat_code: 'libre', maj: null, blocage: null, resultat: null, avancement: null, echange: [] };
function recompter(p) {
  const toutes = [...p.postes.map(x => x.mission), ...p.hors_scene];
  const n = code => toutes.filter(m => m.etat_code === code).length;
  p.compteurs = { atoi: n('a_toi'), blocages: n('bloque'), resultats: n('termine'), production: n('en_cours') };
  return p;
}
function postesLibres(p) {
  for (const poste of p.postes) { poste.zone = 'libre'; poste.mission = structuredClone(LIBRE); }
  p.hors_scene = [];
  return p;
}
const missionLongue = (ref, titre) => ({ ref, titre, responsable: 'Non renseigné', etat: 'En cours',
  etat_code: 'en_cours', maj: '2027-01-02T11:00:00+01:00', blocage: null, resultat: null, avancement: null,
  echange: Array.from({ length: 16 }, (_, i) => ({ auteur: 'GONA',
    at: '2027-01-02T11:' + String(i).padStart(2, '0') + ':00+01:00',
    texte: 'Échange ' + (i + 1) + ' · lecture longue pour contrôler la position de défilement du dossier.' })) });

let serveur, chrome;
try {
  execFileSync('python3', ['-c', `
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='c', title='Dossier en cours A', status='running', assignee='gpt5', tenant='arpagona', created_at=3),
    dict(id='d', title='Dossier livré', status='done', completed_at=980, result='Rapport privé', assignee='gpt5', tenant='arpagona', created_at=4),
    dict(id='g', title='Dossier hors scène 1', status='ready', assignee='gpt5', tenant='arpagona', created_at=7),
], events=[('d', None, 'completed', None, 980)])
`], { env, cwd: app });
  serveur = spawn('python3', ['tests/e2e/sandbox.py', String(portBanc)], { env, cwd: app, stdio: ['ignore', 'pipe', 'inherit'] });
  const [sortie] = await once(serveur.stdout, 'data', { signal: AbortSignal.timeout(10000) });
  if (!/sandbox prêt/.test(String(sortie))) throw Error('banc non prêt : ' + sortie);
  const login = await fetch(base + '/?t=sandbox-token', { redirect: 'manual' });
  const cookie = login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  const repPayload = await fetch(api, { headers: { cookie: 'gona_mc=' + cookie } });
  const payload = await repPayload.json();
  if (!Array.isArray(payload.postes)) throw Error('instantané de banc illisible : ' + repPayload.status + ' ' + JSON.stringify(payload).slice(0, 200));
  const titreA4 = 'Dossier A · continuité au poste 4';
  const S0 = postesLibres(structuredClone(payload));
  S0.postes.find(p => p.id === 'poste-1').mission = missionLongue('gona/t_cont_c', 'Dossier C · visité au poste 1');
  S0.postes.find(p => p.id === 'poste-2').mission = missionLongue('gona/t_cont_a', 'Dossier A · continuité au poste 2');
  S0.postes.find(p => p.id === 'poste-3').mission = missionLongue('gona/t_cont_b', 'Dossier B · autre dossier');
  S0.hors_scene = [{ ref: 'gona/t_cont_h', titre: 'Dossier H · hors scène', etat: 'En cours',
    etat_code: 'en_cours', responsable: 'Non renseigné' }];
  S0.temps = '2027-01-02T11:00:00+01:00';
  recompter(S0);
  const S1 = structuredClone(S0);
  S1.postes.find(p => p.id === 'poste-2').mission = structuredClone(LIBRE);
  S1.postes.find(p => p.id === 'poste-4').mission = missionLongue('gona/t_cont_a', titreA4);
  S1.temps = '2027-01-02T11:05:00+01:00';
  recompter(S1);
  const S2 = structuredClone(S1);
  S2.postes.find(p => p.id === 'poste-4').mission = structuredClone(LIBRE);
  S2.hors_scene.push({ ref: 'gona/t_cont_a', titre: titreA4, etat: 'En cours', etat_code: 'en_cours',
    responsable: 'Non renseigné' });
  S2.temps = '2027-01-02T11:10:00+01:00';
  recompter(S2);

  chrome = await launch(Number(portChrome), options);
  const page = await newPage(chrome.port, { width: 1440, height: 900 });
  const reponse = { corps: S0 };
  await page.cmd('Fetch.enable', { patterns: [{ urlPattern: base + '/api/atelier/sunset3d/reel*' }] });
  page.on(({ method, params }) => {
    if (method !== 'Fetch.requestPaused') return;
    page.cmd('Fetch.fulfillRequest', { requestId: params.requestId, responseCode: 200,
      body: Buffer.from(JSON.stringify(reponse.corps)).toString('base64') }).catch(() => {});
  });
  await page.setCookie('gona_mc', cookie, base);
  await page.goto(url, 300);
  if (!await page.waitFor("document.body.dataset.pret==='1'", 20000)) throw Error('page non prête');
  const etat = () => page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos = await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed', 'mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent', { type, ...pos, button: 'left', clickCount: 1 });
  }
  const resume = s => ({ selection: s.selection, panneau: s.panneau, suivi: s.suivi,
    camera: [s.camera.x, s.camera.y, s.camera.z].map(v => +v.toFixed(3)) });
  const journal = [];
  await clic('#liste');
  await clic('[data-poste=poste-2]');
  await page.eval("document.querySelector('#fiche').scrollTop=450");
  journal.push(['A ouverte au poste 2, lecture 450 px', { ...resume(await etat()),
    defil: await page.eval("document.querySelector('#fiche').scrollTop") }]);
  // 1. La mission A passe du poste 2 au poste 4.
  reponse.corps = S1;
  await page.eval('window.__sunset3d.actualiser()');
  await sleep(400);
  journal.push(['A passe au poste 4 (instantané)', { ...resume(await etat()),
    defil: await page.eval("document.querySelector('#fiche').scrollTop"),
    titreFiche: await page.eval("document.querySelector('#titre').innerText") }]);
  await page.shot(join(dossier, variante + '-poste4.png'));
  // 2. La mission A quitte la scène.
  reponse.corps = S2;
  await page.eval('window.__sunset3d.actualiser()');
  await sleep(400);
  journal.push(['A quitte la scène (instantané)', { ...resume(await etat()),
    titreFiche: await page.eval("document.querySelector('#titre').innerText"),
    extraitFiche: await page.eval("document.querySelector('#fiche').innerText.slice(0,160)") }]);
  await page.shot(join(dossier, variante + '-hors-scene.png'));
  // 3. Paysage 844 × 390 : volet ouvert sur un hors scène, puis Ensemble.
  const paysage = await newPage(chrome.port, { width: 844, height: 390, mobile: true });
  await paysage.cmd('Fetch.enable', { patterns: [{ urlPattern: base + '/api/atelier/sunset3d/reel*' }] });
  paysage.on(({ method, params }) => {
    if (method !== 'Fetch.requestPaused') return;
    paysage.cmd('Fetch.fulfillRequest', { requestId: params.requestId, responseCode: 200,
      body: Buffer.from(JSON.stringify(S2)).toString('base64') }).catch(() => {});
  });
  await paysage.setCookie('gona_mc', cookie, base);
  await paysage.goto(url, 300);
  if (!await paysage.waitFor("document.body.dataset.pret==='1'", 20000)) throw Error('page paysage non prête');
  async function clicPaysage(sel) {
    const pos = await paysage.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed', 'mouseReleased'])
      await paysage.cmd('Input.dispatchMouseEvent', { type, ...pos, button: 'left', clickCount: 1 });
  }
  await clicPaysage('#liste');
  await clicPaysage('[data-hors="gona/t_cont_h"]');
  await clicPaysage('#ensemble');
  await sleep(400);
  const pt = await paysage.eval("window.__sunset3d.ecran('technique')");
  const info = { visibleTechnique: await paysage.eval("window.__sunset3d.visible('technique')"),
    elementAuPoint: await paysage.eval(`document.elementFromPoint(${pt.x},${pt.y})?.id || document.elementFromPoint(${pt.x},${pt.y})?.tagName`),
    point: { x: Math.round(pt.x), y: Math.round(pt.y) },
    voletOuvert: await paysage.eval("!document.querySelector('#fiche').hidden"),
    volet: await paysage.eval(`(()=>{const r=document.querySelector('#fiche').getBoundingClientRect();return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}})()`),
    points: await paysage.eval(`['reception','poste-1','poste-2','poste-3','poste-4','technique'].map(id=>({id,
      x:Math.round(window.__sunset3d.ecran(id).x), visible:window.__sunset3d.visible(id)}))`) };
  journal.push(['Paysage 844 × 390, Ensemble + volet ouvert', info]);
  await paysage.shot(join(dossier, variante + '-paysage.png'));
  writeFileSync(join(dossier, variante + '-etat.txt'),
    `=== ${variante} (scénario synthétique, base jetable) ===\n` + journal.map(([titre, v]) => `\n## ${titre}\n` + JSON.stringify(v, null, 1)).join('\n') + '\n');
  console.log(variante, JSON.stringify(journal.map(([t, v]) => [t, v.selection, v.camera || v.visibleTechnique])));
  paysage.close();
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode === null) { const fin = once(serveur, 'exit'); serveur.kill(); await fin; }
  rmSync(tmp, { recursive: true, force: true });
}
