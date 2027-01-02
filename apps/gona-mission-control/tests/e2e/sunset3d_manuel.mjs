// Même sandbox synthétique que atelier_sunset_defaut.mjs.
import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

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

async function manuel(port,mobile,repli=false) {
  const page=await newPage(port,mobile ? {width:390,height:844,mobile} : {width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const texte=()=>page.eval("document.querySelector('#fiche').innerText");
  const viser=id=>page.eval(`window.__sunset3d.ecran('${id}')`);
  const visible=id=>page.eval(`window.__sunset3d.visible('${id}')`);
  const centre=sel=>page.eval(`(()=>{
    const element=document.querySelector('${sel}');
    element.scrollIntoView({block:'nearest'});
    const r=element.getBoundingClientRect();
    return {x:r.x+r.width/2,y:r.y+r.height/2};
  })()`);
  const souris=(type,p,buttons=0)=>page.cmd('Input.dispatchMouseEvent',
    {type,...p,buttons,button:'left',clickCount:1});
  async function geste(p,fin) {
    if (mobile) {
      await page.cmd('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[p]});
      if (fin) await page.cmd('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[fin]});
      await page.cmd('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
      // Laisser Chrome terminer le geste de glissement avant le prochain toucher.
      if (fin) await sleep(400);
    } else {
      await souris('mousePressed',p,1);
      if (fin) await souris('mouseMoved',fin,1);
      await souris('mouseReleased',fin || p);
    }
    await page.eval('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))');
  }
  // Toute approche de caméra en cours se termine avant l'assertion suivante.
  const arriver=()=>page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null",4000);
  const clic=async sel=>{ await geste(await centre(sel)); await arriver(); };
  async function touche(key,windowsVirtualKeyCode) {
    for (const type of ['keyDown','keyUp']) await page.cmd('Input.dispatchKeyEvent',
      {type,key,code:key,windowsVirtualKeyCode,text:key==='Enter' && type==='keyDown' ? '\r' : ''});
  }
  async function retour(avant) {
    const apres=await etat();
    for (const k of ['camera','cible','selection','suivi','panneau']) assert.deepEqual(apres[k],avant[k],k);
  }
  async function dossierBloque() {
    const s=await etat();
    assert.equal(s.selection,'poste-1');
    assert.equal(s.panneau,'fiche');
    const contenu=await texte();
    for (const mot of ['⚠ Blocage · Pièce jointe absente','Technique',"Cause métier · La preuve demandée n'est pas rattachée à la mission.",
      'Action utile · Rattacher la pièce jointe au dossier, puis relancer la vérification.']) assert(contenu.includes(mot),contenu);
    return page.eval(`['small','h3','.alerte'].map(sel=>document.querySelector('#contenu '+sel).innerText)`);
  }
  try {
    await page.setCookie('gona_mc',cookie,BASE);
    if (mobile) await page.cmd('Emulation.setTouchEmulationEnabled',{enabled:true});
    await page.goto(url,300);
    if (repli) {
      assert(await page.waitFor(`location.href==='${BASE}/atelier?vue=sunset&monde=demo'`));
      return;
    }
    const pret="document.body.dataset.pret==='1'";
    assert(await page.waitFor(pret,20000));
    const api=BASE+'/api/atelier/sunset3d/demo';
    const demo=await (await fetch(api,{headers:{cookie:'gona_mc='+cookie}})).json();
    const parId=Object.fromEntries(demo.postes.map(p=>[p.id,p]));
    const initial=await etat();
    assert.equal(initial.mode,'manuel');
    assert.equal(initial.collision,false);
    await page.shot(join(dossier,mobile?'mobile-ensemble.png':'bureau-ensemble.png'));
    assert(await visible('agent'),'agent au départ');
    if (!mobile) {
      for (const id of ['poste-3','poste-4']) {
        await clic('#liste');
        await clic('[data-poste='+id+']');
        const vue=await etat();
        assert.equal(vue.selection,id);
        assert.deepEqual(vue.masque,['traverse']);
        assert.equal(vue.traverseVisible,false);
        assert(await visible(id),id);
        await clic('#fermer');
        assert.deepEqual((await etat()).masque,[]);
        assert.equal((await etat()).traverseVisible,true);
      }
    }
    assert(await page.eval(`document.documentElement.scrollWidth<=innerWidth &&
      document.querySelector('header a').innerText==='Vue légère' &&
      document.querySelector('header a').getAttribute('href')==='/atelier?vue=sunset&monde=demo' &&
      [...document.querySelectorAll('[data-filtre]')].every(b=>b.offsetHeight>=42)`));
    await clic('[data-filtre=blocage]');
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche'"));
    const attendu=await dossierBloque();
    assert.notDeepEqual((await etat()).camera,initial.camera);
    await page.shot(join(dossier,mobile?'mobile-blocage.png':'bureau-blocage.png'));
    await clic('#fermer');
    await retour(initial);
    assert(await visible('poste-1'),'poste visible');
    await geste(await viser('poste-1'));
    await arriver();
    assert.deepEqual(await dossierBloque(),attendu);
    await clic('#retour');
    await retour(initial);
    for (const [filtre,id] of [['decision','reception'],['resultat','poste-3']]) {
      await clic('[data-filtre='+filtre+']');
      assert.equal((await etat()).selection,id);
      await clic('#retour');
    }
    await clic('[data-filtre=active]');
    // Le panneau Production liste aussi les agents réellement actifs : on lit les postes.
    assert.deepEqual(await page.eval("[...document.querySelectorAll('#contenu button[data-poste]')].map(b=>b.dataset.poste)"),['poste-2','poste-4']);
    await clic('[data-poste=poste-4]');
    const poste4=await etat();
    assert.equal(poste4.selection,'poste-4');
    assert.equal(poste4.suivi,parId['poste-4'].mission.ref);
    assert.equal(poste4.panneau,'fiche');
    await clic('#ensemble');
    const large=await etat();
    assert.equal(large.traverseVisible,true);
    for (const k of ['selection','suivi','panneau','etape','t']) assert.equal(large[k],poste4[k]);
    assert.notDeepEqual(large.camera,poste4.camera);
    const ref4=parId['poste-4'].mission.ref;
    assert((await texte()).includes(ref4));
    await clic('#liste');
    await clic('[data-personnage=gona]');
    assert.equal((await etat()).selection,'gona');
    await clic('#fermer');
    await retour(large);
    assert((await texte()).includes(ref4));
    await clic('#fermer');
    await retour(initial);
    // Point libre de la scène : une bulle d'agent actif peut occuper le centre sur écran étroit.
    const milieu=await page.eval(`(()=>{const c=document.querySelector('canvas');const r=c.getBoundingClientRect();
      for (const [fx,fy] of [[.5,.5],[.5,.8],[.7,.85],[.5,.9],[.85,.6],[.15,.8]])
        { const x=Math.round(r.left+r.width*fx), y=Math.round(r.top+r.height*fy);
          if (document.elementFromPoint(x,y)===c) return {x,y}; }
      return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height*.8)};})()`);
    await geste(milieu,{x:milieu.x-28,y:milieu.y});
    const orbite=await etat();
    assert.notDeepEqual(orbite.camera,initial.camera);
    assert(await visible('gona'),'GONA visible');
    await geste(await viser('gona'));
    assert.equal((await etat()).selection,'gona');
    assert.equal((await etat()).panneau,'fil');
    assert.match(await texte(),/Lecture seule · aucun envoi/);
    await clic('#fermer');
    await retour(orbite);
    assert(await visible('agent'),'agent visible');
    await geste(await viser('agent'));
    assert.equal((await etat()).selection,'agent');
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche'",12000));
    const mission=await etat();
    assert.deepEqual(await dossierBloque(),attendu);
    await clic('#liste');
    // 2 personnages + 6 postes + 3 agents actifs de la démo (section distincte).
    assert.deepEqual(await page.eval(`[document.querySelectorAll('#contenu button[data-personnage]').length,
      document.querySelectorAll('#contenu button[data-poste]').length,
      document.querySelectorAll('#contenu button[data-actif]').length]`),[2,6,3]);
    if (mobile) await clic('[data-personnage=gona]');
    else {
      await touche('Tab',9);
      await touche('Tab',9);
      assert.equal(await page.eval('document.activeElement.dataset.personnage'),'gona');
      await touche('Enter',13);
    }
    assert.equal((await etat()).selection,'gona');
    assert.match(await texte(),/Lecture seule · aucun envoi/);
    if (mobile) await clic('#fermer');
    else await touche('Escape',27);
    await retour(mission);
    await clic('#retour');
    await retour(orbite);
    await clic('[data-filtre=blocage]');
    assert.deepEqual(await dossierBloque(),attendu);
    await clic('#retour');
    await retour(orbite);
    // À hauteur d’homme, depuis l’extérieur de la façade ouest.
    const p={x:60,y:milieu.y};
    await geste(p,{x:p.x+(mobile?224:267),y:p.y-130});
    const mur=await etat();
    assert(mur.camera.x < -11 && mur.camera.y < 2.7);
    const cache=await viser('poste-2');
    assert(await page.eval(`document.elementFromPoint(${cache.x},${cache.y})?.tagName==='CANVAS'`));
    assert.equal(await visible('poste-2'),false);
    await souris('mouseMoved',cache);
    assert.equal((await etat()).survol,'');
    await geste(cache);
    await retour(mur);
    await clic('#ensemble');
    for (const k of ['camera','cible']) assert.deepEqual((await etat())[k],large[k]);
    if (mobile) assert.notDeepEqual((await etat()).camera,initial.camera);
    else await retour(initial);
    await page.eval('window.__sunset3d.allerA(0)');
    for (const k of ['camera','cible']) assert.deepEqual((await etat())[k],large[k]);

    const premiere=parId['poste-1'].mission;
    const bloquee=structuredClone(premiere);
    const blocage=premiere.blocage;
    delete blocage.detail;
    delete blocage.action;
    await page.cmd('Fetch.enable',{patterns:[{urlPattern:api}]});
    page.on(({method,params})=>{
      if (method==='Fetch.requestPaused') page.cmd('Fetch.fulfillRequest',{
        requestId:params.requestId,responseCode:200,body:Buffer.from(JSON.stringify(demo)).toString('base64')});
    });
    async function variante() {
      await page.goto(url,300);
      assert(await page.waitFor(pret,20000));
    }
    const resume=()=>page.eval("document.querySelector('#focus').innerText");
    await variante();
    await clic('#focus');
    assert.match(await texte(),/Cause détaillée indisponible/);
    assert.doesNotMatch(await texte(),/Action utile/);
    Object.assign(premiere,{blocage:null,etat:'En cours',etat_code:'en_cours'});
    demo.compteurs.blocages=0;
    demo.compteurs.production=3;
    await variante();
    assert.match(await resume(),/^Mission en cours/);
    await clic('[data-filtre=blocage]');
    assert.equal((await etat()).panneau,'liste');
    assert.match(await texte(),/Aucun blocage/);
    await clic('[data-poste=poste-4]');
    assert.match(await resume(),/^Mission suivie/);
    assert((await resume()).includes(parId['poste-4'].mission.titre));
    await clic('#fermer');

    parId['poste-1'].mission=bloquee;
    const seconde=parId['poste-2'].mission;
    seconde.etat=bloquee.etat;
    seconde.etat_code='bloque';
    seconde.blocage={cause:'Validation en attente'};
    demo.compteurs.blocages=2;
    demo.compteurs.production=1;
    await variante();
    await clic('[data-filtre=blocage]');
    assert.equal((await etat()).panneau,'liste');
    assert.match(await texte(),/2 blocages · choisissez un dossier/);
    assert.deepEqual(await page.eval("[...document.querySelectorAll('#contenu button')].map(b=>b.dataset.poste)"),
      ['poste-1','poste-2']);
    await clic('[data-poste=poste-2]');
    assert.equal((await etat()).selection,'poste-2');
    assert.match(await texte(),/⚠ Blocage · Validation en attente/);
    assert.match(await resume(),/^Blocage prioritaire/);
    assert((await resume()).includes(bloquee.titre));
    assert.match(await resume(),/Pièce jointe absente/);
    await clic('#focus');
    await dossierBloque();

    parId['poste-1'].mission=premiere;
    demo.compteurs.blocages=1;
    demo.compteurs.production=2;
    await variante();
    await clic('#focus');
    assert.equal((await etat()).selection,'poste-2');
    for (const {mission} of demo.postes) Object.assign(mission,{ref:null,etat_code:'libre',blocage:null});
    for (const cle of Object.keys(demo.compteurs)) demo.compteurs[cle]=0;
    await variante();
    assert(await page.eval("document.querySelector('#focus').hidden"));
    console.log(mobile?'mobile OK':'bureau OK');
  } finally {
    page.close();
    assert.deepEqual(page.consoleErrors(),[]);
  }
}
const chrome=await launch(19454,options);
try {
  await manuel(chrome.port,false);
  await manuel(chrome.port,true);
} finally { chrome.close(); }
const sansGL=await launch(19453,[...options,'--disable-webgl']);
try { await manuel(sansGL.port,false,true); console.log('repli OK'); }
finally { sansGL.close(); }
