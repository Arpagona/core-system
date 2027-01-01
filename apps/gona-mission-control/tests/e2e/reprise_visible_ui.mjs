// Contrôle d'affichage « Ta réponse » dans À toi (incident Sunset 01/01/2027, t_fadbd0f9).
// Page fermée, réseau simulé : aucun accès à la passerelle ni au dossier des décisions. Node 22 + Chrome (playwright-core).
//   NODE_PATH=<chemin node_modules contenant playwright-core> node tests/e2e/reprise_visible_ui.mjs
import {chromium} from 'playwright-core';
import {setTimeout as sleep} from 'node:timers/promises';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';

const web = f => readFileSync(new URL('../../web/' + f, import.meta.url), 'utf8');
const SNAP = {
  items: [], lots: [], declenchements: [],
  reprises: [
    {set: 'lot-a', titre: 'Atelier — Sunset Headquarters', card: 't_aabe4d65', etat: 'faite', ts: 1798803798,
     reponse: 'Oui, je valide le rendu', msg: 'La carte repart avec tes réponses.',
     carte: {titre: 'Atelier — Sunset Headquarters', statut: 'running', libelle: 'en cours', suite: 'Pousser la branche et ouvrir la mise en ligne'}},
    {set: 'lot-b', titre: 'Chantier en cours', card: 't_bbbbbbb2', etat: 'ignoree', ts: 1798803700,
     reponse: 'Oui, je valide le rendu', msg: 'Ta réponse est enregistrée. La carte est encore en cours : la reprise sera vérifiée dès qu’elle se mettra en attente.',
     carte: {titre: 'Chantier en cours', statut: 'running', libelle: 'en cours', suite: ''}},
    {set: 'lot-c', titre: 'Travail bloqué', card: 't_ccccccc3', etat: 'echec', ts: 1798803600,
     reponse: 'Non, je garde en recette', msg: 'La carte n’a pas repris : le déblocage a été refusé.',
     carte: {titre: 'Travail bloqué', statut: 'blocked', libelle: 'bloquée', suite: ''}}],
  historique: [],
};
const page = `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><style>${['style.css', 'alpha.css', 'pdca.css', 'task-tracking.css'].map(web).join('\n')}</style>
<section id=view-pdca><div id=pdca-root></div></section><script>${web('task-tracking.js')}</script><script>${web('pdca-ui.js')}</script><script>
window.__calls = []; window.openCard = (id) => { window.__opened = id; };
window.fetch = async () => Response.json(${JSON.stringify(SNAP)});
async function api(path, body) { window.__calls.push([path, body]); return {reprise: {etat: 'faite', msg: 'La carte repart avec tes réponses.'}}; }
PdcaUI._set({gestes: {groupes: []}, domaines: {}}, null, {items: []}, ${JSON.stringify(SNAP)});
PdcaUI.render();
</script>`;
const server = createServer((req, res) => { res.setHeader('content-type', 'text/html'); res.end(page); });
await new Promise(ok => server.listen(0, '127.0.0.1', ok));
const b = await chromium.launch({channel: 'chrome'});
let echecs = 0;
const check = (nom, ok, x = '') => { console.log((ok ? 'PASS ' : 'FAIL ') + nom + (x ? ' · ' + x : '')); if (!ok) echecs++; };
try {
  const p = await b.newPage({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true});
  const errors = []; p.on('pageerror', err => errors.push(err.message));
  await p.goto('http://127.0.0.1:' + server.address().port);
  await sleep(300);
  const txt = await p.evaluate('document.body.innerText');
  check('aucune erreur JS', errors.length === 0, errors.join(' | '));
  check('trois lignes de réponse', (await p.locator('.atoi-qok, .atoi-qerreur').count()) === 3, txt.slice(0, 300));
  check('ligne faite : réponse, carte en cours, suite', txt.includes('Ta réponse de') && txt.includes('Oui, je valide le rendu')
    && txt.includes('carte en cours') && txt.includes('suite : Pousser la branche et ouvrir la mise en ligne'));
  check('ligne en cours : message clair, pas une erreur', txt.includes('encore en cours') && (await p.locator('.atoi-qok').count()) === 2);
  check('ligne échec : alerte rouge + Relancer la reprise', (await p.locator('.atoi-qerreur').count()) === 1
    && (await p.locator('.atoi-qerreur button', {hasText: 'Relancer la reprise'}).count()) === 1);
  check('un seul bouton Relancer (échec seulement)', (await p.locator('button', {hasText: 'Relancer la reprise'}).count()) === 1);
  await p.locator('.atoi-qok button', {hasText: 'Ouvrir la carte'}).first().tap();
  check('Ouvrir la carte ouvre la bonne carte', (await p.evaluate('window.__opened')) === 't_aabe4d65');
  await p.locator('.atoi-qerreur button', {hasText: 'Relancer la reprise'}).tap();
  await sleep(400);
  const calls = await p.evaluate('window.__calls');
  check('Relancer la reprise appelle /api/qcm/reprendre avec le lot', calls.length === 1 && calls[0][1].set === 'lot-c', JSON.stringify(calls));
} finally { await b.close(); server.close(); }
console.log(JSON.stringify({echecs}));
process.exit(echecs ? 1 : 0);
