// Identité de l’espace Sunset 3D (revue REVUE-02, §3) : accueil ambre courbe, îlots cyan,
// bureau panoramique de la mezzanine, ombres de palmes et reflets sur les vitres au soleil rasant,
// couleurs d’alerte lisibles, résultat confirmé qui allume brièvement le terminal concerné,
// mouvement réduit respecté. Banc autonome, base et profil Chrome jetables.
// Lancer depuis apps/gona-mission-control : node tests/e2e/sunset3d_identite.mjs <captures>
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const dossier=process.argv[2] || '.';
mkdirSync(dossier,{recursive:true});
const tmp=mkdtempSync(join(tmpdir(),'sunset3d-identite-'));
const db=join(tmp,'boards/gona/kanban.db');
const env={...process.env,HOME:tmp,TMPDIR:tmp,HERMES_KANBAN_DB:db,ATELIER_GONA_DB:db,
  ATELIER_QCM_DIR:join(tmp,'qcm'),GONA_MC_ATELIER:'1',GONA_MC_BRIDGE_KEY_FILE:''};
const base='http://127.0.0.1:18757';
const urlDemo=base+'/atelier?vue=sunset3d&monde=demo';
const urlReel=base+'/atelier?vue=sunset3d&monde=reel';
const api=base+'/api/atelier/sunset3d/reel?board=gona';
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE={ref:null,titre:'Aucune mission dans cette zone',responsable:'Non renseigné',
  etat:'Libre',etat_code:'libre',maj:null,blocage:null,resultat:null,avancement:null,echange:[]};
const mission=(o)=>({ref:o.ref,titre:o.titre,responsable:'Non renseigné',etat:o.etat,etat_code:o.etat_code,
  maj:'2027-01-02T09:00:00+01:00',blocage:null,resultat:o.resultat ?? null,avancement:null,echange:[]});
function recompter(p) {
  const toutes=[...p.postes.map(x=>x.mission), ...p.hors_scene];
  const n=code=>toutes.filter(m=>m.etat_code===code).length;
  p.compteurs={...(p.compteurs||{}),atoi:n('a_toi'),blocages:n('bloque'),resultats:n('termine'),production:n('en_cours')};
  return p;
}
function postesLibres(p) {
  for (const poste of p.postes) { poste.zone='libre'; poste.mission=structuredClone(LIBRE); }
  p.hors_scene=[];
  return p;
}
// Interception : 'passe' relaie, sinon le corps fourni remplace la réponse réelle.
async function brancher(page) {
  const reponse={mode:'passe',corps:null};
  await page.cmd('Fetch.enable',{patterns:[{urlPattern:base+'/api/atelier/sunset3d/reel*'}]});
  page.on(({method,params})=>{
    if (method!=='Fetch.requestPaused') return;
    const envoi = reponse.mode==='passe'
      ? page.cmd('Fetch.continueRequest',{requestId:params.requestId})
      : reponse.mode==='panne'
        ? page.cmd('Fetch.fulfillRequest',{requestId:params.requestId,responseCode:503,
            body:Buffer.from('{}').toString('base64')})
        : page.cmd('Fetch.fulfillRequest',{requestId:params.requestId,responseCode:200,
            body:Buffer.from(JSON.stringify(reponse.corps)).toString('base64')});
    envoi.catch(()=>{});
  });
  return reponse;
}
async function clic(page, sel) {
  const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
    e.scrollIntoView({block:'center'});
    const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  for (const type of ['mousePressed','mouseReleased'])
    await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
  // Une approche de caméra en cours se termine avant l'assertion suivante.
  await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
}

// Identité visible : structure, palette du panorama, interactions intactes, alertes lisibles.
async function demo(port,cookie,width,height,mobile,nom) {
  const page=await newPage(port,{width,height,mobile});
  const identite=()=>page.eval('window.__sunset3d.identite.etat()');
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const pano=()=>page.eval('window.__sunset3d.panorama.etat()');
  try {
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(urlDemo,400);
    assert(await page.waitFor("document.body.dataset.pret==='1'",25000),JSON.stringify(page.consoleErrors()));
    assert.equal(await page.eval('document.documentElement.scrollWidth<=innerWidth'),true,'pas de débordement horizontal');
    assert.equal((await etat()).collision,false,'parcours guidé sans collision');
    // 1 · Structure de l’identité : comptoir courbe ambre, quatre liserés cyan + deux lampes,
    //     bureau panoramique de la mezzanine, ombres de palmes, reflets sur les vitres.
    const i0=await identite();
    assert.equal(i0.accueil.courbe,true,'comptoir d’accueil courbe');
    assert.equal(i0.accueil.rampe,true,'rampe ambre du comptoir');
    assert(i0.accueil.lampe>=5,'lampe ambre allumée : '+i0.accueil.lampe);
    assert.equal(i0.ilots.liseres,4,'quatre liserés cyan (un par poste)');
    assert.equal(i0.ilots.lampes,2,'deux lampes cyan (une par îlot)');
    assert(i0.ilots.cyan>=3,'lampes cyan allumées');
    assert.equal(i0.mezzanine.bureau,'courbe','bureau panoramique courbe');
    assert.equal(i0.mezzanine.silhouette,true,'GONA en volume sur la mezzanine');
    assert(i0.mezzanine.lampe>=3,'lampe dorée de la mezzanine');
    assert.equal(i0.ombres.plans,2,'deux nappes d’ombres de palmes au sol');
    assert.equal(i0.reflets.plans,7,'six vitres fixes et le bassin');
    // 2 · La palette du panorama pilote la rasance : coucher fort, jour faible, nuit éteinte.
    // La scène accuse l’heure figée au rendu suivant : attendre la palette avant de mesurer.
    const figerAttendre=async h=>{
      await page.eval(`window.__sunset3d.panorama.figer(${h})`);
      const hauteur=await page.eval(`window.SunsetPanorama.atmosphere(${h}).hauteur`);
      assert(await page.waitFor(`(()=>{const p=window.__sunset3d.identite.etat().palette;
        return !!p && Math.abs(p.hauteur-${hauteur})<.2})()`,6000),'palette '+h+' appliquée à l’identité');
    };
    await figerAttendre(18.8);
    const coucher=await identite();
    assert(coucher.soleilRasant.intensite>=.5,'soleil rasant au coucher : '+coucher.soleilRasant.intensite);
    assert(coucher.ombres.opacite>=.35,'ombres de palmes marquées au coucher : '+coucher.ombres.opacite);
    assert(coucher.reflets.opacite>=.3,'reflets marqués au coucher : '+coucher.reflets.opacite);
    await page.shot(join(dossier,nom+'-ensemble-coucher.png'));
    assert(await page.eval("window.__sunset3d.visible('agent')"),'agent toujours cliquable');
    assert(await page.eval("window.__sunset3d.visible('gona')"),'GONA toujours cliquable');
    await page.eval("window.__sunset3d.selectionner('reception')");
    await sleep(400);
    await page.shot(join(dossier,nom+'-accueil-coucher.png'));
    await page.eval("window.__sunset3d.selectionner('poste-1')");
    await sleep(400);
    await page.shot(join(dossier,nom+'-production-coucher.png'));
    await page.eval("window.__sunset3d.selectionner('gona')");
    await sleep(500);
    await page.shot(join(dossier,nom+'-mezzanine-coucher.png'));
    // Alerte lisible : le bandeau rose et le blocage gardent leur couleur, contraste ≥ 4,5.
    await clic(page,'#fermer');
    await clic(page,'[data-filtre=blocage]');
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche' && document.querySelectorAll('#contenu .alerte').length===1",12000),'fiche de blocage ouverte');
    const alerte=await page.eval(`(()=>{
      const mesure=(color,bg)=>{const rgb=t=>t.match(/[\\d.]+/g).slice(0,3).map(Number);
        const f=c=>{c/=255;return c<=.03928?c/12.92:Math.pow((c+.055)/1.055,2.4)};
        const L=c=>.2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2]);
        const a=L(rgb(color)),b=L(rgb(bg));return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);};
      const al=[...document.querySelectorAll('#contenu .alerte')].map(e=>getComputedStyle(e).borderLeftColor);
      const badge=document.querySelector('#origine');
      badge.classList.add('perime');
      const s=getComputedStyle(badge);
      const contraste=mesure(s.color,s.backgroundColor);
      badge.classList.remove('perime');
      return {alerte:al, contraste, filtre:getComputedStyle(document.querySelector('[data-filtre=blocage] strong')).color};
    })()`);
    assert(alerte.alerte.length===1,'blocage affiché dans la fiche');
    assert.equal(alerte.alerte[0],'rgb(255, 92, 138)','bordure d’alerte rose inchangée');
    assert.equal(alerte.filtre,'rgb(255, 92, 138)','compteur Blocages rose inchangé');
    assert(alerte.contraste>=4.5,'contraste du bandeau périmé : '+alerte.contraste.toFixed(2));
    // Au repos, aucun terminal allumé (la démo contient pourtant un poste terminé au chargement).
    assert.equal((await etat()).allumage,null,'aucun éclat décoratif au repos');
    await figerAttendre(13);
    const jour=await identite();
    assert(jour.soleilRasant.intensite<coucher.soleilRasant.intensite*.5,'soleil rasant plus faible le jour');
    assert(jour.ombres.opacite<coucher.ombres.opacite,'ombres plus faibles le jour');
    await page.shot(join(dossier,nom+'-ensemble-jour.png'));
    await figerAttendre(23);
    const nuit=await identite();
    assert.equal(nuit.soleilRasant.intensite,0,'soleil rasant éteint la nuit');
    assert(nuit.ombres.opacite<=.12,'ombres discrètes la nuit : '+nuit.ombres.opacite);
    assert(nuit.reflets.opacite<=.3,'reflets sobres la nuit : '+nuit.reflets.opacite);
    await page.shot(join(dossier,nom+'-ensemble-nuit.png'));
    await page.eval('window.__sunset3d.panorama.figer(null)');
    await sleep(250);
    assert.equal((await pano()).figee,null,'retour à l’heure locale');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log(nom+' identité OK');
  } finally { page.close(); }
}

// Mouvement réduit : éclat fixe sans animation, puis extinction ; pas de boucle d’animation.
async function mouvementReduit(port,cookie) {
  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  try {
    await page.cmd('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(urlDemo,400);
    assert(await page.waitFor("document.body.dataset.pret==='1'",25000),JSON.stringify(page.consoleErrors()));
    await page.eval('window.__sunset3d.panorama.figer(18.8)');
    await sleep(350);
    assert.equal((await page.eval('window.__sunset3d.panorama.etat()')).anim,false,'pas de boucle animée en mouvement réduit');
    assert.equal(await page.eval("window.__sunset3d.identite.allumer('poste-3')"),true,'allumage accepté');
    const pendant=await etat();
    assert.deepEqual(pendant.allumage,{poste:'poste-3',fixe:true},'éclat fixe sans animation');
    await page.shot(join(dossier,'reduit-terminal-allume.png'));
    await sleep(2800);
    assert.equal((await etat()).allumage,null,'extinction après 2,5 s');
    assert.equal(await page.eval("window.__sunset3d.identite.allumer('reception')"),false,'aucun terminal aux postes sans écran');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('mouvement réduit OK');
  } finally { page.close(); }
}

// Résultat confirmé : seul un passage réel à « terminé » allume brièvement le terminal concerné.
async function resultatConfirme(port,cookie,payload) {
  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const actif=mission({ref:'gona/t_m3',titre:'Dossier en cours au poste 3',etat:'En cours',etat_code:'en_cours'});
  const fini=mission({ref:'gona/t_m3',titre:'Dossier en cours au poste 3',etat:'Terminé',etat_code:'termine',
    resultat:'Résultat disponible'});
  const D0=postesLibres(structuredClone(payload));
  D0.postes.find(p=>p.id==='poste-3').mission=structuredClone(actif);
  D0.temps='2027-01-02T10:00:00+01:00'; recompter(D0);
  const D1=structuredClone(D0);
  D1.postes.find(p=>p.id==='poste-3').mission=structuredClone(fini);
  D1.temps='2027-01-02T10:05:00+01:00'; recompter(D1);
  const D2=structuredClone(D1);
  D2.postes.find(p=>p.id==='poste-2').mission=structuredClone(actif);
  D2.temps='2027-01-02T10:10:00+01:00'; recompter(D2);
  try {
    const reponse=await brancher(page);
    reponse.mode='corps'; reponse.corps=D0;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(urlReel,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",25000),JSON.stringify(page.consoleErrors()));
    assert.equal((await etat()).allumage,null,'aucun éclat au chargement');
    reponse.corps=D1;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true,'rafraîchissement réel');
    const pendant=await etat();
    assert.equal(pendant.allumage?.poste,'poste-3','le terminal du poste 3 s’allume');
    assert.equal(pendant.allumage.fixe,false,'éclat animé hors mouvement réduit');
    await sleep(400);
    await page.shot(join(dossier,'reel-terminal-allume.png'));
    await sleep(2300);
    assert.equal((await etat()).allumage,null,'extinction après 2,1 s');
    reponse.corps=D2;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    assert.equal((await etat()).allumage,null,'aucun nouvel éclat sans nouveau résultat confirmé');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('résultat confirmé OK');
  } finally { page.close(); }
}

// Éclat de résultat (REVUE-02 sur #337 a81aac8) : uniquement sur une transition documentée vers
// « terminé » d’une même référence, postes et hors scène. Permutation T/D, premier chargement et
// reprise sans référence antérieure : aucun éclat. A en cours → A terminée : un seul éclat.
async function eclatTransition(port,cookie,payload) {
  const T=mission({ref:'gona/t_T',titre:'Dossier T déjà livré',etat:'Terminé',etat_code:'termine',
    resultat:'Résultat disponible'});
  const D=mission({ref:'gona/t_D',titre:'Dossier D déjà livré',etat:'Terminé',etat_code:'termine',
    resultat:'Résultat disponible'});
  const A=mission({ref:'gona/t_A',titre:'Dossier A suivi',etat:'En cours',etat_code:'en_cours'});
  const Afini=mission({ref:'gona/t_A',titre:'Dossier A suivi',etat:'Terminé',etat_code:'termine',
    resultat:'Résultat disponible'});
  const Bfini=mission({ref:'gona/t_B',titre:'Dossier B livré pendant la panne',etat:'Terminé',
    etat_code:'termine',resultat:'Résultat disponible'});
  const hors=m=>({ref:m.ref,titre:m.titre,etat:m.etat,etat_code:m.etat_code,responsable:m.responsable});
  // D0 : T au poste 3, D hors scène, les deux déjà terminés.
  const D0=postesLibres(structuredClone(payload));
  D0.postes.find(p=>p.id==='poste-3').mission=structuredClone(T);
  D0.hors_scene=[hors(D)];
  D0.temps='2027-01-02T11:00:00+01:00'; recompter(D0);
  // D1 : permutation seule — D au poste 3, T hors scène ; aucun travail ne vient de finir.
  const D1=structuredClone(D0);
  D1.postes.find(p=>p.id==='poste-3').mission=structuredClone(D);
  D1.hors_scene=[hors(T)];
  D1.temps='2027-01-02T11:05:00+01:00'; recompter(D1);
  // D2 : A arrive en cours au poste 1, puis D3 : A y passe à terminé.
  const D2=structuredClone(D1);
  D2.postes.find(p=>p.id==='poste-1').mission=structuredClone(A);
  D2.temps='2027-01-02T11:10:00+01:00'; recompter(D2);
  const D3=structuredClone(D2);
  D3.postes.find(p=>p.id==='poste-1').mission=structuredClone(Afini);
  D3.temps='2027-01-02T11:15:00+01:00'; recompter(D3);
  // D4 : rafraîchissement identique (seule l’heure change).
  const D4=structuredClone(D3);
  D4.temps='2027-01-02T11:20:00+01:00';
  // D5 : après une panne, B terminée apparaît : référence jamais vue avant.
  const D5=structuredClone(D4);
  D5.postes.find(p=>p.id==='poste-2').mission=structuredClone(Bfini);
  D5.temps='2027-01-02T11:30:00+01:00'; recompter(D5);

  const page=await newPage(port,{width:1440,height:900});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const compteurs=()=>page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>e.textContent)");
  let reponse;
  const actualiser=async corps=>{
    reponse.mode='corps'; reponse.corps=corps;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true,'rafraîchissement réel');
  };
  try {
    reponse=await brancher(page);
    reponse.mode='corps'; reponse.corps=D0;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(urlReel,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",25000),JSON.stringify(page.consoleErrors()));
    // 1 · Premier chargement avec deux missions déjà terminées : aucun éclat décoratif.
    assert.equal((await etat()).allumage,null,'aucun éclat au premier chargement');
    // 2 · Permutation T/D : le poste 3 change d’occupant, aucun travail ne vient de finir.
    await actualiser(D1);
    assert.equal((await etat()).allumage,null,'aucun éclat sur permutation T/D');
    assert.equal((await compteurs())[2],'2','compteur des résultats inchangé après permutation');
    assert.equal((await etat()).horsScene,1,'un dossier hors scène');
    // 3 · A en cours → A terminée : un seul éclat, sur son poste.
    await actualiser(D2);
    assert.equal((await etat()).allumage,null,'aucun éclat quand A est encore en cours');
    await actualiser(D3);
    assert.equal((await etat()).allumage?.poste,'poste-1','un seul éclat : terminal du poste 1');
    await sleep(2300);
    assert.equal((await etat()).allumage,null,'extinction après 2,1 s');
    // 4 · Rafraîchissement identique : aucun nouvel éclat.
    await actualiser(D4);
    assert.equal((await etat()).allumage,null,'aucun éclat au rafraîchissement identique');
    // 5 · Reprise après panne avec une référence jamais vue : neutre.
    reponse.mode='panne';
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),false,'panne signalée');
    assert.equal((await etat()).perime,true,'instantané marqué périmé');
    await actualiser(D5);
    assert.equal((await etat()).allumage,null,'aucun éclat pour B sans état antérieur');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('éclat sur transition documentée OK');
  } finally { page.close(); }
  // 6 · Premier chargement impossible puis reprise : base inconnue, aucun éclat.
  const page2=await newPage(port,{width:1440,height:900});
  try {
    const rep2=await brancher(page2);
    rep2.mode='panne';
    await page2.setCookie('gona_mc',cookie,base);
    await page2.goto(urlReel,300);
    assert(await page2.waitFor("document.body.dataset.pret==='1'",25000),JSON.stringify(page2.consoleErrors()));
    const e2=()=>page2.eval('window.__sunset3d.etat()');
    assert.equal((await e2()).indisponible,true,'source indisponible au chargement');
    assert.equal((await e2()).allumage,null,'aucun éclat au chargement en panne');
    rep2.mode='corps'; rep2.corps=D3;
    assert.equal(await page2.eval('window.__sunset3d.actualiser()'),true,'reprise réelle');
    assert.equal((await e2()).indisponible,false,'source de nouveau disponible');
    assert.equal((await e2()).allumage,null,'aucun éclat à la reprise sans référence antérieure');
    assert.deepEqual(page2.consoleErrors(),[]);
    console.log('reprise sans référence antérieure OK');
  } finally { page2.close(); }
}

let serveur,chrome;
try {
  execFileSync('python3',['-c',`
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='a', title='Dossier accueil', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='b', title='Dossier bloqué', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=2),
    dict(id='c', title='Dossier en cours', status='running', assignee='gpt5', tenant='arpagona', created_at=3),
    dict(id='d', title='Dossier livré', status='done', completed_at=980, result='Rapport privé', assignee='gpt5', tenant='arpagona', created_at=4),
], events=[('d', None, 'completed', None, 980)])
`],{env});
  serveur=spawn('python3',['tests/e2e/sandbox.py',new URL(base).port],{env,stdio:['ignore','pipe','inherit']});
  const [sortie]=await once(serveur.stdout,'data',{signal:AbortSignal.timeout(10000)});
  assert.match(String(sortie),/sandbox prêt/);
  const login=await fetch(base+'/?t=sandbox-token',{redirect:'manual'});
  assert.equal(login.status,303);
  const cookie=login.headers.get('set-cookie').match(/gona_mc=([^;]+)/)[1];
  const payload=await (await fetch(api,{headers:{cookie:'gona_mc='+cookie}})).json();
  assert.equal(payload.postes.length,6);
  chrome=await launch(19468,options);
  await demo(chrome.port,cookie,1440,900,false,'bureau');
  await demo(chrome.port,cookie,390,844,true,'mobile');
  await mouvementReduit(chrome.port,cookie);
  await resultatConfirme(chrome.port,cookie,payload);
  await eclatTransition(chrome.port,cookie,payload);
  chrome.close();
} finally {
  chrome?.close();
  if (serveur && serveur.exitCode===null) {
    const fin=once(serveur,'exit');
    serveur.kill();
    await fin;
  }
  rmSync(tmp,{recursive:true,force:true});
}
