// Preuve synthétique avant/après — parcours de reprise dans Sunset 3D (#328, revue 8291801946).
// Usage : node avant_apres.mjs <dossier_app> <port_banc> <port_chrome> <variante> <dossier_captures>
// Données fictives, base jetable, aucun accès à la production. Le même scénario est rejoué sur
// l'ancienne version (a1e9729) et sur la nouvelle : bandeau « Depuis ma dernière visite », clic sur
// le terminal du dossier bloqué (approche puis fiche), et cible de l'action principale.
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const [appArg, portBanc = '18762', portChrome = '19472', variante = 'avant', dossierArg = '.'] =
  process.argv.slice(2);
const app = resolve(appArg || '.');
const dossier = resolve(dossierArg || '.');
mkdirSync(dossier, { recursive: true });
const { launch, newPage, sleep } = await import(join(app, 'tests/e2e/cdp.mjs'));

const tmp = mkdtempSync(join(tmpdir(), 'sunset3d-reprise-'));
const db = join(tmp, 'boards/gona/kanban.db');
const env = { ...process.env, HOME: tmp, TMPDIR: tmp, HERMES_KANBAN_DB: db, ATELIER_GONA_DB: db,
  ATELIER_QCM_DIR: join(tmp, 'qcm'), GONA_MC_ATELIER: '1', GONA_MC_BRIDGE_KEY_FILE: '' };
const base = 'http://127.0.0.1:' + portBanc;
const api = base + '/api/atelier/sunset3d/reel?board=gona';
const url = base + '/atelier?vue=sunset3d&monde=reel';
const options = ['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE = { ref: null, titre: 'Aucune mission dans cette zone', responsable: 'Non renseigné',
  etat: 'Libre', etat_code: 'libre', maj: null, blocage: null, resultat: null, avancement: null, echange: [] };
const jour = '2027-01-02T';
function mission(o) {
  return Object.assign({ ref: null, titre: '', responsable: 'GONA', etat: 'En cours', etat_code: 'en_cours',
    maj: jour + '09:00:00+01:00', blocage: null, resultat: null, avancement: null, echange: [],
    prochaine_etape: null, preuve: null }, o);
}
const DEC = mission({ ref: 'gona/t_dec', titre: 'Valider le devis du hall', etat: 'À toi', etat_code: 'a_toi',
  maj: jour + '09:12:00+01:00', preuve: { at: jour + '09:10:00+01:00', etape: null },
  prochaine_etape: 'Relire le devis puis trancher',
  echange: [{ auteur: 'GONA', at: jour + '09:12:00+01:00', texte: 'Devis prêt pour ta décision.' }] });
const BLO = mission({ ref: 'gona/t_blo', titre: 'Rattacher la pièce du dossier', etat: 'Bloqué', etat_code: 'bloque',
  maj: jour + '09:05:00+01:00', preuve: { at: jour + '09:04:00+01:00', etape: 2 },
  prochaine_etape: 'Rattacher la pièce puis relancer',
  blocage: { categorie: 'technique', cause: 'Pièce jointe absente',
    detail: 'La preuve demandée manque.', action: 'Rattacher la pièce puis relancer' },
  echange: [{ auteur: 'GONA', at: jour + '09:05:00+01:00', texte: 'Pièce attendue pour reprendre le contrôle.' }] });
const RES = mission({ ref: 'gona/t_res', titre: 'Classer les plans du patio', etat: 'Terminé', etat_code: 'termine',
  maj: jour + '09:02:00+01:00', preuve: { at: jour + '09:01:30+01:00', etape: null },
  resultat: 'Résultat disponible',
  echange: [{ auteur: 'GONA', at: jour + '09:01:30+01:00', texte: 'Classement terminé.' }] });
const ENC = mission({ ref: 'gona/t_enc', titre: 'Poursuivre la vérification', etat: 'En cours', etat_code: 'en_cours',
  maj: jour + '09:15:00+01:00', preuve: { at: jour + '09:14:00+01:00', etape: 5 },
  prochaine_etape: 'Poursuivre la vérification', echange: [] });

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
  const S = postesLibres(structuredClone(payload));
  for (const [id, m] of [['poste-1', BLO], ['poste-2', DEC], ['poste-3', RES], ['poste-4', ENC]]) {
    const poste = S.postes.find(p => p.id === id);
    poste.zone = 'production'; poste.mission = structuredClone(m);
  }
  S.temps = '2027-01-02T09:50:00+01:00';
  recompter(S);

  chrome = await launch(Number(portChrome), options);
  const page = await newPage(chrome.port, { width: 1440, height: 900 });
  await page.cmd('Page.addScriptToEvaluateOnNewDocument',
    { source: "try{localStorage.removeItem('atelier:visite:sunset3d:gona')}catch(e){}" });
  await page.cmd('Fetch.enable', { patterns: [{ urlPattern: base + '/api/atelier/sunset3d/reel*' }] });
  page.on(({ method, params }) => {
    if (method !== 'Fetch.requestPaused') return;
    page.cmd('Fetch.fulfillRequest', { requestId: params.requestId, responseCode: 200,
      body: Buffer.from(JSON.stringify(S)).toString('base64') }).catch(() => {});
  });
  await page.setCookie('gona_mc', cookie, base);
  await page.goto(url, 300);
  if (!await page.waitFor("document.body.dataset.pret==='1'", 20000)) throw Error('page non prête');
  const etat = () => page.eval('window.__sunset3d.etat()');
  const cam = s => [s.camera.x, s.camera.y, s.camera.z].map(v => +v.toFixed(3));
  const journal = [];

  // 1. Bandeau à l'ouverture d'une visite vierge.
  const bandeau = await page.eval(`(()=>{const e=document.querySelector('#suivi');
    return {cache:e.hidden, texte:e.innerText,
      action:(()=>{const b=document.querySelector('#reprise-action');return b&&!b.hidden?b.innerText:null})()}})()`);
  const depart = await etat();
  journal.push(['Bandeau à l’ouverture', { ...bandeau, camera: cam(depart), selection: depart.selection }]);
  await page.shot(join(dossier, variante + '-bandeau.png'));

  // 2. Clic sur le terminal du dossier bloqué : 140 ms après, puis état stable.
  const pt = await page.eval("window.__sunset3d.ecran('poste-1')");
  for (const type of ['mousePressed', 'mouseReleased'])
    await page.cmd('Input.dispatchMouseEvent', { type, x: pt.x, y: pt.y, button: 'left', clickCount: 1 });
  await sleep(140);
  const pendant = await etat();
  journal.push(['140 ms après le clic sur le terminal', { panneau: pendant.panneau, selection: pendant.selection,
    mode: pendant.mode, camera: cam(pendant), approche: pendant.approche ?? null }]);
  await page.shot(join(dossier, variante + '-clic.png'));
  await sleep(900);
  const apres = await etat();
  journal.push(['Fiche à l’arrivée', { panneau: apres.panneau, selection: apres.selection, mode: apres.mode,
    camera: cam(apres), fiche: await page.eval("document.querySelector('#fiche').innerText") }]);
  await page.shot(join(dossier, variante + '-fiche.png'));

  // 3. Retour, puis action principale du bandeau (2 gestes maximum : 1 ici).
  await page.eval("document.querySelector('#fermer').click()");
  await sleep(300);
  const action = await page.eval(`(()=>{const b=document.querySelector('#reprise-action');
    if (!b || b.hidden) return null; b.click(); return {ref:b.dataset.ref, texte:b.innerText}})()`);
  await sleep(900);
  const cible = await etat();
  journal.push(['Action principale du bandeau', { action, panneau: cible.panneau, selection: cible.selection,
    suivi: cible.suivi, camera: cam(cible) }]);
  await page.shot(join(dossier, variante + '-action.png'));

  writeFileSync(join(dossier, variante + '-etat.txt'),
    `=== ${variante} (scénario synthétique, base jetable) ===\n` +
    journal.map(([titre, v]) => `\n## ${titre}\n` + JSON.stringify(v, null, 1)).join('\n') + '\n');
  console.log(variante, JSON.stringify(journal.map(([t, v]) => [t, v.selection ?? null, v.action?.ref ?? null, v.camera ?? null])));
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode === null) { const fin = once(serveur, 'exit'); serveur.kill(); await fin; }
  rmSync(tmp, { recursive: true, force: true });
}
