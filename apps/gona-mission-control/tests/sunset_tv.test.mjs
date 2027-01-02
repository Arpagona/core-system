// node --test tests/sunset_tv.test.mjs — Three.js du dépôt, DOM et transport synthétiques.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as T from '../web/vendor/three.module.min.js';

class Element extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag;
    this.style = {};
    this.children = [];
    this.isConnected = true;
    this.scrollHeight = this.scrollTop = this.clientHeight = 0;
  }
  append(...els) { this.children.push(...els); }
  after(el) { document.body.append(el); }
  setAttribute(n, v) { this[n] = v; }
  replaceChildren() { this.children = []; }
  remove() { this.isConnected = false; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() { document.activeElement = this; }
  get texte() { return [this.textContent, ...this.children.map(c => c.texte)].join(' '); }
  getContext() {
    return {
      fillRect:(x, y) => { if (!x && !y) this.mur = []; },
      fillText:t => this.mur.push(t),
      measureText:t => ({width:t.length*20})
    };
  }
  getBoundingClientRect() { return {left:0, top:0, width:1440, height:760}; }
}
globalThis.window = new EventTarget();
globalThis.document = Object.assign(new EventTarget(), {
  querySelector:() => null, createElement:tag => new Element(tag)
});
globalThis.PointerEvent = class extends Event {
  constructor(nom, props) { super(nom); Object.assign(this, props); }
};
const {installerTV} = await import('../web/sunset-tv.js');
const tour = () => new Promise(resolve => setImmediate(resolve));

function banc(t, search = '?monde=reel') {
  globalThis.location = {search, origin:'https://fictif.invalid'};
  const canvas = new Element('canvas');
  canvas.id = 'scene3d';
  document.body = new Element('body');
  document.getElementById = id => id === canvas.id ? canvas : null;
  const requetes = [], refs = [];
  globalThis.fetch = (url, options) => new Promise(resolve => {
    requetes.push({url, options, repondre:(d, status=200) =>
      resolve({status, ok:status === 200, json:async () => d})});
  });
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(46, 1440/760, .04, 150);
  camera.position.set(0,19,24).applyAxisAngle(new T.Vector3(0,1,0), .34);
  camera.lookAt(0,1,0);
  camera.updateMatrixWorld();
  const tv = installerTV({T, scene, ouvrirRef:ref => refs.push(ref)});
  if (!tv) return {scene, requetes};
  t.after(() => tv.detruire());
  scene.updateMatrixWorld();
  const renderer = {domElement:canvas, render:() => scene.onAfterRender(renderer, scene, camera)};
  renderer.render();
  const [bouton, vue] = document.body.children;
  const dalle = scene.getObjectByName('sunset-tv').children[1];
  const mur = () => dalle.material.map.image.mur.join(' ');
  return {scene, camera, canvas, tv, bouton, vue, mur, dalle, requetes, refs,
    dossier:vue.children.at(-1), retour:vue.children[0].children[0]};
}

const ts = '2026-12-10T12:34:56Z';
const ligne = (cle, id=1) => ({cle, id, ts, genre:'message', texte:'ligne-'+cle+'-'+id});
const instant = (cle, evenements=[ligne(cle)], curseur=1) => ({
  ok:true, etat:'actif', run:{cle, flux:true, carte:'t_'+cle, ref:'gona/t_'+cle,
    mission:{board:'gona', carte:'t_'+cle}}, curseur, evenements
});
const signal = nom => window.dispatchEvent(new Event(nom));

test('démo sans lecture, rayon Three, glissé, obstacle, Retour et Échap', t => {
  const {vue, camera, scene, dalle, mur, bouton, canvas, requetes, retour} = banc(t, '?monde=demo');
  const depart = camera.matrixWorld.clone();
  const p = dalle.getWorldPosition(new T.Vector3()).project(camera);
  assert.ok(Math.abs(p.x)<1 && Math.abs(p.y)<1 && p.z<1);
  assert.equal(dalle.geometry.parameters.width/dalle.geometry.parameters.height, 16/9);
  const doigt = (nom, dx=0) => canvas.dispatchEvent(new PointerEvent('pointer'+nom,
    {pointerId:1, button:0, isPrimary:true, clientX:(p.x+1)*720+dx, clientY:(1-p.y)*380}));
  doigt('down'); doigt('move', 30); doigt('up');
  assert.ok(!vue.open);
  const obstacle = new T.Mesh(new T.BoxGeometry(1,1,1), new T.MeshBasicMaterial());
  obstacle.position.copy(dalle.getWorldPosition(new T.Vector3())).lerp(camera.position, .5);
  scene.add(obstacle);
  scene.updateMatrixWorld();
  doigt('down'); doigt('up');
  assert.ok(!vue.open);
  scene.remove(obstacle);
  bouton.focus();
  let sceneCliquee = false;
  canvas.addEventListener('pointerup', () => { sceneCliquee = true; });
  doigt('down'); doigt('up');
  assert.ok(vue.open);
  assert.equal(sceneCliquee, false);
  assert.match(mur(), /Démo/);
  assert.match(vue.texte, /désactivé/);
  retour.onclick();
  assert.ok(!vue.open && document.activeElement === bouton);
  bouton.onclick();
  window.dispatchEvent(Object.assign(new Event('keydown'), {key:'Escape'}));
  assert.ok(!vue.open);
  assert.deepEqual(camera.matrixWorld, depart);
  assert.equal(requetes.length, 0);
});

test('tv=0 ne crée ni écran ni requête', t => {
  const {scene, requetes} = banc(t, '?tv=0');
  assert.equal(scene.children.length, 0);
  assert.equal(requetes.length, 0);
});

test('A, coupure, B, réponse A tardive, reconnexion, révocation sur les deux vues', async t => {
  const {vue, tv, mur, requetes, dossier, refs} = banc(t);
  tv.ouvrir();
  assert.equal(requetes.length, 1);
  const a = requetes[0];
  assert.equal(a.url.pathname, '/api/atelier/terminal');
  assert.equal(a.options.cache, 'no-store');
  assert.equal(a.options.mode, 'same-origin');
  a.repondre(instant('A'));
  await tour();
  for (const texte of [vue.texte, mur()]) assert.match(texte, /ligne-A/);
  signal('online');
  const tardive = requetes.at(-1);
  assert.equal(tardive.url.searchParams.get('curseur'), '1');
  signal('offline');
  assert.ok(tardive.options.signal.aborted);
  assert.match(mur(), /Déconnecté/);
  assert.ok(dossier.hidden);
  signal('online');
  requetes.at(-1).repondre(instant('B', []));
  await tour();
  for (const texte of [vue.texte, mur()]) assert.doesNotMatch(texte, /ligne-A/);
  signal('online');
  assert.equal(requetes.at(-1).url.searchParams.get('curseur'), '0');
  requetes.at(-1).repondre(instant('B', [ligne('A'), ligne('B'), ligne('B'),
    {...ligne('B', 2), genre:'__proto__', texte:'brut'}], 2));
  await tour();
  tardive.repondre(instant('A', [ligne('A', 2)], 2));
  await tour();
  signal('online');
  requetes.at(-1).repondre(instant('B', [ligne('B')], 2));
  await tour();
  for (const texte of [vue.texte, mur()]) {
    assert.equal(texte.match(/ligne-B/g)?.length, 1);
    assert.doesNotMatch(texte, /ligne-A|brut/);
    assert.match(texte, /\d\d:34:56/);
  }
  assert.ok(!dossier.hidden);
  dossier.onclick();
  assert.deepEqual(refs, ['gona/t_B']);
  tv.ouvrir();
  requetes.at(-1).repondre(null, 403);
  await tour();
  assert.ok(dossier.hidden);
  dossier.onclick();
  assert.equal(refs.length, 1);
  for (const texte of [vue.texte, mur()]) {
    assert.match(texte, /Accès refusé/);
    assert.doesNotMatch(texte, /ligne-|:34:56/);
  }
});

test('pas de lien par simple carte, pas de fin par silence, purge sur 401', async t => {
  const {dossier, mur, vue, requetes} = banc(t, '?board=default');
  const r = instant('C');
  requetes[0].repondre(r);
  await tour();
  assert.ok(dossier.hidden);
  signal('online');
  requetes.at(-1).repondre({...r, evenements:[]});
  await tour();
  assert.match(mur(), /Direct/);
  signal('online');
  requetes.at(-1).repondre({...r, etat:'fin', run:{...r.run, fin:ts}});
  await tour();
  assert.match(mur(), /Terminé/);
  signal('online');
  requetes.at(-1).repondre(null, 401);
  await tour();
  assert.doesNotMatch(mur()+vue.texte, /ligne-C/);
});

test('une réponse JSON suspendue ne peut repeupler la TV après un refus', async t => {
  const {vue, mur, requetes, dossier} = banc(t);
  let terminer;
  const attente = new Promise(resolve => { terminer = resolve; });
  requetes[0].repondre(attente);
  await tour();
  signal('offline');
  signal('online');
  requetes.at(-1).repondre(null, 403);
  await tour();
  terminer(instant('A'));
  await tour();
  for (const texte of [vue.texte, mur()]) {
    assert.match(texte, /Accès refusé/);
    assert.doesNotMatch(texte, /ligne-A/);
  }
  assert.ok(dossier.hidden);
});
