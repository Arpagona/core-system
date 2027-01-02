// Même sandbox synthétique que atelier_sunset_defaut.mjs.
import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { launch, newPage } from './cdp.mjs';

const {BASE,TOKEN}=process.env;
assert.match(BASE || '',/^http:\/\/127\.0\.0\.1:[1-9]\d*$/);
assert(!['8710','8790'].includes(new URL(BASE).port));
assert.equal(TOKEN,'sandbox-token');
const dossier=process.argv[2] || '.';
mkdirSync(dossier,{recursive:true});
// Consommer la redirection de connexion sans lancer les autres onglets de l'application.
const login=await fetch(BASE+'/?t='+TOKEN,{redirect:'manual'});
assert.equal(login.status,303);
const cookie=login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];
const url=BASE+'/atelier?vue=sunset3d&monde=demo';

async function parcours(port,nom,width,height,repli=false) {
  const page=await newPage(port,{width,height,mobile:width<800});
  const capture=label=>page.shot(join(dossier,nom+'-'+label+'.png'));
  const lire=expr=>page.eval('window.__sunset3d.'+expr);
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector('${sel}');e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  try {
    await page.setCookie('gona_mc',cookie,BASE);
    await page.goto(url,300);
    if (repli) {
      assert(await page.waitFor(`location.href==='${BASE}/atelier?vue=sunset&monde=demo' &&
        document.querySelector('#decor')?.naturalWidth>0`));
      await capture('sunset');
    } else {
      assert(await page.waitFor("document.body.dataset.pret==='1'",20000),
        JSON.stringify([await page.eval('document.title'),page.consoleErrors()]));
      assert.equal((await lire('etat()')).mode,'manuel');
      // Contexte de travail avant la visite : cadrage rendu à la sortie de visite.
      const depart=await lire('etat()');
      await capture('initial');
      await clic('#rejouer');
      assert.equal((await lire('etat()')).mode,'guide');
      const plans={};
      for (const [t,etape] of [[.5,'ensemble'],[2.5,'orbite'],[5.6,'entree'],[6.2,'entree'],[7,'agent'],[7.5,'agent'],[8,'poste'],
                               [11,'mission'],[13,'retour'],[15.5,'gona'],[19,'final']]) {
        await lire('allerA('+t+')');
        const s=plans[etape]=await lire('etat()');
        assert.equal(s.etape,etape);
        assert.equal(s.collision,false);
        assert.equal(s.selection,t===15.5?'gona':t>=8&&t<15.25?'poste-1':'');
        // La visite guidée a sa propre cible (refVue) : Rejouer ne change jamais la mission suivie.
        assert.equal(s.refVue,t>=8&&t<15.25?'démo/FICT-02':'');
        assert.equal(s.suivi,'');
        assert(await page.eval(`document.documentElement.scrollWidth<=innerWidth &&
          document.querySelector('header').scrollWidth<=innerWidth &&
          document.querySelector('#suivi-ligne').hidden===${!(t>=8&&t<15.25)}`));
        const texte=await page.eval("document.querySelector('#fiche').innerText");
        if (t===11) {
          assert.equal(s.panneau,'fiche');
          for (const mot of ['Préparer la démonstration Sunset','Responsable','Agent rétro','Bloqué',
                             'Blocage','Pièce jointe absente','Échange associé','17:41:20']) assert(texte.includes(mot),mot);
        } else if (t===15.5) {
          assert.equal(s.panneau,'fil');
          assert.match(texte,/Lecture seule · aucun envoi/);
          assert.match(texte,/Direction · directrice 3D originale/);
          assert(await page.eval(`!document.querySelector('input,textarea,[contenteditable],form') &&
            !Array.from(document.querySelectorAll('button')).some(b=>/envoi|envoyer/i.test(b.innerText))`));
        } else assert.equal(s.panneau,'');
        if (etape==='entree') assert(s.camera.z>2);
        if (t===7) assert(s.camera.z<2);
        await capture(t===5.6 ? 'porte' : t===6.2 ? 'porte-6.2' : t===7 ? 'entree' : etape);
      }
      assert.equal(new Set(['ensemble','orbite','entree','poste','gona'].map(k=>JSON.stringify(plans[k].camera))).size,5);
      assert.notDeepEqual(plans.mission.camera,plans.poste.camera);
      await lire('allerA(14)');
      const a14=await lire('etat()');
      for (const cle of ['camera','cible']) {
        assert.deepEqual(a14[cle],plans.poste[cle]);
        assert.deepEqual(plans.retour[cle],plans.poste[cle]);
        assert.deepEqual(plans.final[cle],plans.ensemble[cle]);
      }
      await lire('allerA(19)');
      await clic('#liste');
      assert.equal(await page.eval("document.querySelectorAll('[data-poste]').length"),6);
      await clic('[data-poste=technique]');
      assert.equal((await lire('etat()')).selection,'technique');
      assert.match(await page.eval("document.querySelector('#fiche').innerText"),/Dernière mise à jour · non renseignée.*Aucun échange associé/s);
      await capture('technique');
      await page.cmd('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape'});
      async function verifierFermeture() {
        const s=await lire('etat()');
        assert.equal(s.panneau,'');
        assert.equal(s.selection,'');
        assert.deepEqual(s.camera,depart.camera);
        assert.deepEqual(s.cible,depart.cible);
        assert(await page.eval(`document.body.dataset.selection==='' &&
          document.querySelector('#fiche').hidden &&
          document.querySelector('#suivi-ligne').hidden`));
      }
      await verifierFermeture();
      await clic('#liste');
      await clic('#fermer');
      await verifierFermeture();
      await lire("selectionner('technique')");
      await clic('#retour');
      await verifierFermeture();
      await clic('#rejouer');
      assert.equal((await lire('etat()')).selection,'');
      if (nom==='bureau' && process.argv.includes('--temps-reel')) {
        assert(await page.waitFor('window.__sunset3d.etat().t===20',25000));
        assert.deepEqual((await lire('etat()')).camera,plans.ensemble.camera);
        assert.equal((await lire('etat()')).mode,'manuel');
      }
      const requetes=page.events.filter(e=>e.method==='Network.requestWillBeSent').map(e=>e.params.request);
      assert(requetes.every(r=>r.method==='GET' && r.url.startsWith(BASE+'/')));
      assert.deepEqual(requetes.filter(r=>r.url.includes('/api/')).map(r=>r.url).sort(),
        [BASE+'/api/atelier/sunset3d/agents?monde=demo',BASE+'/api/atelier/sunset3d/demo']);
    }
    if (nom==='bureau') {
      // Simuler une API inaccessible, sans modifier la session des autres formats.
      await page.cmd('Network.setBlockedURLs',{urls:[BASE+'/api/atelier/sunset3d/demo']});
      await page.goto(url,300);
      assert(await page.waitFor(`document.body.innerText.includes('Démo fictive indisponible') &&
        document.querySelector('header a')?.getAttribute('href')==='/atelier?vue=sunset&monde=demo'`));
    }
    assert.deepEqual(page.consoleErrors(),[]);
    console.log(nom,'OK');
  } finally { page.close(); }
}

const chrome=await launch(19450,options);
try {
  await parcours(chrome.port,'bureau',1440,900);
  await parcours(chrome.port,'pliable',390,844);
  await parcours(chrome.port,'paysage',717,512);
} finally { chrome.close(); }
const sansGL=await launch(19451,[...options,'--disable-webgl']);
try { await parcours(sansGL.port,'repli',1440,900,true); }
finally { sansGL.close(); }
