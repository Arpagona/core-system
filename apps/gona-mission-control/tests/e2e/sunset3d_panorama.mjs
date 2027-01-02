// Panorama côtier Sunset 3D : heure locale réelle, heures simulées, orbite et parallaxe, animation,
// transitions douces sans rechargement, interactions préservées. Banc synthétique (démo fictive).
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const { BASE, TOKEN } = process.env;
assert.match(BASE || '', /^http:\/\/127\.0\.0\.1:[1-9]\d*$/);
assert(!['8710', '8790'].includes(new URL(BASE).port));
assert.equal(TOKEN, 'sandbox-token');
const dossier = process.argv[2] || '.';
mkdirSync(dossier, { recursive: true });

const login = await fetch(BASE + '/?t=' + TOKEN, { redirect: 'manual' });
assert.equal(login.status, 303);
const cookie = login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
const options = ['--disable-background-networking', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];
const url = BASE + '/atelier?vue=sunset3d&monde=demo';
const empreinte = chemin => createHash('sha1').update(readFileSync(chemin)).digest('hex');
const rouge = hex => parseInt(hex.slice(1, 3), 16);
const HEURES = [[7.5, 'matin'], [13, 'jour'], [18.8, 'coucher'], [23, 'nuit']];

async function panorama(port, mobile) {
  const page = await newPage(port, mobile ? { width: 390, height: 844, mobile } : { width: 1440, height: 900 });
  const scene = () => page.eval('window.__sunset3d.etat()');
  const pano = () => page.eval('window.__sunset3d.panorama.etat()');
  const projeter = az => page.eval(`window.__sunset3d.panorama.projeter(${az})`);
  const centre = sel => page.eval(`(()=>{const e=document.querySelector('${sel}');const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  const souris = (type, p, buttons = 0) => page.cmd('Input.dispatchMouseEvent', { type, ...p, buttons, button: 'left', clickCount: 1 });
  async function geste(p, fin) {
    if (mobile) {
      await page.cmd('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [p] });
      if (fin) await page.cmd('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [fin] });
      await page.cmd('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      if (fin) await sleep(400);
    } else {
      await souris('mousePressed', p, 1);
      if (fin) await souris('mouseMoved', fin, 1);
      await souris('mouseReleased', fin || p);
    }
    await page.eval('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))');
  }
  const clic = async sel => { await geste(await centre(sel));
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000); };
  try {
    await page.setCookie('gona_mc', cookie, BASE);
    if (mobile) await page.cmd('Emulation.setTouchEmulationEnabled', { enabled: true });
    await page.goto(url, 800);
    assert(await page.waitFor("document.body.dataset.pret==='1'", 20000), 'scène prête');
    // Témoin : doit survivre à tous les changements d’heure (aucun rechargement).
    await page.eval('window.__temoin="sans-rechargement"');

    // 1 · Heure locale réelle du navigateur, sans paramètre.
    const reelle = await page.eval('(()=>{const d=new Date();return d.getHours()+d.getMinutes()/60+d.getSeconds()/3600;})()');
    const depart = await pano();
    assert(Math.abs(depart.heure - reelle) < 0.05, `heure locale ${depart.heure} ≈ ${reelle}`);
    assert.equal(depart.figee, null, 'heure non figée par défaut');
    assert.equal(depart.plans, 3, 'trois plans de skyline');
    assert.equal(depart.palmiers, 10, 'palmiers en profondeur');
    assert.equal(depart.nuages, 12, 'nuages');
    assert.equal(depart.anim, !mobile || true, 'animation du panorama');
    const prefixe = mobile ? 'mobile' : 'bureau';
    await page.eval('new Promise(r=>setTimeout(()=>r(true),250))');
    const c0 = join(dossier, prefixe + '-ensemble-reelle.png');
    await page.shot(c0);
    assert.equal(await page.eval('document.documentElement.scrollWidth<=innerWidth'), true, 'pas de débordement horizontal');

    // 2 · Interactions préservées : filtres, fiches, liste, caméra.
    await clic('[data-filtre=blocage]');
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche'", 12000), 'fiche de blocage');
    assert.match(await page.eval("document.querySelector('#fiche').innerText"), /Pièce jointe absente/);
    await clic('#fermer');
    await clic('#liste');
    // Six postes + l’agent rétro + GONA + un bouton par agent actif de la démo (trois).
    const actifsDemo = (await scene()).actifs.length;
    assert.equal(await page.eval("document.querySelectorAll('#contenu button').length"), 8 + actifsDemo, 'liste des postes, personnages et agents actifs');
    await clic('#fermer');
    assert(await page.eval("window.__sunset3d.visible('agent')"), 'agent visible');
    assert(await page.eval("window.__sunset3d.visible('gona')"), 'GONA visible');

    // 3 · Orbite : glisser vers le haut abaisse la caméra à hauteur d’homme → ciel, horizon, skyline.
    // Point libre de la scène : les bulles d'agents actifs sont cliquables et peuvent occuper le centre.
    const c = await page.eval(`(()=>{const r=document.getElementById('scene3d').getBoundingClientRect();
      for (const [fx,fy] of [[.5,.8],[.7,.85],[.9,.6],[.5,.9],[.15,.82],[.85,.9],[.05,.55]])
        { const x=Math.round(r.left+r.width*fx), y=Math.round(r.top+r.height*fy);
          const e=document.elementFromPoint(x,y);
          if (e && e.id==='scene3d') return {x,y}; }
      return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height*.8)};})()`);
    await geste(c, { x: c.x, y: c.y - (mobile ? 220 : 320) });
    const orbite = await scene();
    assert(orbite.camera.y < 2.2, 'caméra abaissée en orbite, y=' + orbite.camera.y);
    assert.equal((await pano()).plans, 3);
    await sleep(300);
    await page.shot(join(dossier, prefixe + '-orbite-reelle.png'));
    const orbProche = await projeter(20);
    assert.equal(orbProche.length, 3);

    // 4 · Heures simulées : chaque période change la palette ET l’image, sans recharger.
    const hashes = [empreinte(c0)];
    const ciels = [];
    for (const [h, nom] of HEURES) {
      await page.eval(`window.__sunset3d.panorama.figer(${h})`);
      await sleep(450);
      const e = await pano();
      assert.equal(e.heure, h, 'heure figée ' + nom);
      assert.equal(e.periode, nom, 'période ' + nom);
      ciels.push(e.ciel.join(','));
      const f = join(dossier, prefixe + '-orbite-' + nom + '.png');
      await page.shot(f);
      hashes.push(empreinte(f));
      assert.equal(await page.eval('window.__temoin'), 'sans-rechargement', 'aucun rechargement');
    }
    assert.equal(new Set(hashes).size, hashes.length, 'chaque heure produit une image distincte');
    assert.equal(new Set(ciels.map(c => c.split(',')[0])).size, 4, 'quatre ciels différents');

    // 5 · Transition douce : interpolation continue et monotone entre deux repères.
    const teinte = async h => {
      await page.eval(`window.__sunset3d.panorama.figer(${h})`);
      await sleep(320);
      return rouge((await pano()).ciel[0]);
    };
    const rJour = await teinte(16.2);
    const r17 = await teinte(17.0);
    const r17b = await teinte(17.6);
    const r18 = await teinte(18.2);
    const rSoir = await teinte(18.6);
    assert(rJour < r17 && r17 < r17b && r17b < r18 && r18 < rSoir,
      `dégradé continu jour→coucher : ${[rJour, r17, r17b, r18, rSoir].join(' ')}`);
    assert.equal(await page.eval('window.__temoin'), 'sans-rechargement');

    // 6 · Panorama animé : à heure figée, deux images rapprochées diffèrent (rides, nuages).
    await page.eval('window.__sunset3d.panorama.figer(18.8)');
    await sleep(300);
    const a1 = join(dossier, prefixe + '-animation-a.png'), a2 = join(dossier, prefixe + '-animation-b.png');
    await page.shot(a1); await sleep(1000); await page.shot(a2);
    assert.notEqual(empreinte(a1), empreinte(a2), 'panorama animé à heure figée');

    // 7 · Parallaxe : trois plans distincts, écart qui change avec la position de la caméra.
    const az = await projeter(20);
    const ecartOrbite = Math.abs(az[0].x - az[2].x);
    assert(ecartOrbite > 0.02, 'plans séparés en profondeur : ' + ecartOrbite);
    await clic('#ensemble');
    const ens = await scene();
    assert(ens.camera.y > 10, 'retour en vue d’ensemble');
    const azEns = await projeter(20);
    const ecartEnsemble = Math.abs(azEns[0].x - azEns[2].x);
    assert(Math.abs(ecartOrbite - ecartEnsemble) > 0.004,
      `parallaxe : écart orbite ${ecartOrbite.toFixed(4)} ≠ ensemble ${ecartEnsemble.toFixed(4)}`);

    // 8 · Fond présent en vue d’ensemble, à jour et de nuit, sans masquer l’intérieur.
    for (const [h, nom] of [[13, 'jour'], [23, 'nuit']]) {
      await page.eval(`window.__sunset3d.panorama.figer(${h})`);
      await sleep(420);
      await page.shot(join(dossier, prefixe + '-ensemble-' + nom + '.png'));
      assert(await page.eval("window.__sunset3d.visible('agent')"), 'agent visible à ' + nom);
      assert(await page.eval("window.__sunset3d.visible('gona')"), 'GONA visible à ' + nom);
    }
    await page.eval('window.__sunset3d.panorama.figer(null)');
    await sleep(250);
    assert.equal((await pano()).figee, null, 'retour à l’heure réelle');
    console.log(prefixe + ' OK');
  } finally {
    page.close();
    assert.deepEqual(page.consoleErrors(), []);
  }
}

const chrome = await launch(19464, options);
try {
  await panorama(chrome.port, false);
  await panorama(chrome.port, true);
} finally { chrome.close(); }
