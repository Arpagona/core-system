// Revue 3 Sunset 3D : reprise après panne (données périmées), identité de la mission suivie
// portée par sa référence (hors scène, absente), visite guidée distincte de l'activité réelle.
// Banc autonome, base et profil Chrome jetables. Lancer depuis apps/gona-mission-control.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, rmSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { launch, newPage, sleep } from './cdp.mjs';

const dossier=process.argv[2] || '.';
mkdirSync(dossier,{recursive:true});
const tmp=mkdtempSync(join(tmpdir(),'sunset3d-revue3-'));
const db=join(tmp,'boards/gona/kanban.db');
const env={...process.env,HOME:tmp,TMPDIR:tmp,HERMES_KANBAN_DB:db,ATELIER_GONA_DB:db,
  ATELIER_QCM_DIR:join(tmp,'qcm'),GONA_MC_ATELIER:'1',GONA_MC_BRIDGE_KEY_FILE:''};
const base='http://127.0.0.1:18751';
const api=base+'/api/atelier/sunset3d/reel?board=gona';
const url=base+'/atelier?vue=sunset3d&monde=reel';
const options=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'];

const LIBRE={ref:null,titre:'Aucune mission dans cette zone',responsable:'Non renseigné',
  etat:'Libre',etat_code:'libre',maj:null,blocage:null,resultat:null,avancement:null,echange:[]};
const ACTIVE={ref:'gona/t_actif',titre:'Dossier actif au poste 2',responsable:'Non renseigné',
  etat:'En cours',etat_code:'en_cours',maj:'2027-01-02T08:12:00+01:00',blocage:null,resultat:null,
  avancement:null,echange:[{auteur:'GONA',at:'2027-01-02T08:12:00+01:00',texte:'Reprise en cours.'}]};

function recompter(p) {
  const toutes=[...p.postes.map(x=>x.mission), ...p.hors_scene];
  const n=code=>toutes.filter(m=>m.etat_code===code).length;
  p.compteurs={atoi:n('a_toi'),blocages:n('bloque'),resultats:n('termine'),production:n('en_cours')};
  return p;
}
function postesLibres(p) {
  for (const poste of p.postes) { poste.zone='libre'; poste.mission=structuredClone(LIBRE); }
  p.hors_scene=[];
  return p;
}
// Remplacer une interception par une autre : 'passe' relaie, 'panne' répond 503, sinon le corps fourni.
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

async function reprise(port,cookie,width,height,nom) {
  const mobile=width<800;
  const page=await newPage(port,{width,height,mobile});
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const compteurs=()=>page.eval("Array.from(document.querySelectorAll('#compteurs strong'),e=>e.textContent)");
  const statut=()=>page.eval("document.querySelector('[role=status]').textContent");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  try {
    const reponse=await brancher(page);
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    const avant=await etat();
    const compteurs0=await compteurs();
    assert.match(await texte('#origine'),/^Source réelle · lecture seule · instantané \d\d:\d\d:\d\d$/);
    assert(await page.eval("document.querySelector('#reessayer').hidden"));
    await page.eval("window.__marque='pas-recharge'");
    const heure=avant.temps.slice(11,19);
    const libellePerime='Source réelle · lecture seule · données périmées · dernier succès '+heure;
    // 1. Panne après chargement réussi : l'instantané reste affiché, signalé périmé.
    reponse.mode='panne';
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),false);
    assert(await page.waitFor("window.__sunset3d.etat().perime===true",3000));
    let s=await etat();
    assert.equal(s.indisponible,false); assert.equal(s.monde,'reel'); assert.equal(s.fictif,false);
    assert.equal(s.dernierSucces,avant.temps);
    assert.equal(await texte('#origine'),libellePerime);
    assert(await page.eval("document.querySelector('#origine').classList.contains('perime')"));
    assert(await page.eval("!document.querySelector('#reessayer').hidden && document.querySelector('#reessayer').innerText==='Réessayer'"));
    assert.equal(await statut(),'Données périmées : dernier succès à '+heure+'. Relance toutes les 20 s, ou bouton Réessayer.');
    assert(await page.eval("document.querySelector('[role=status]').getClientRects().length>0"));
    assert.deepEqual(await compteurs(),compteurs0);
    assert(await page.eval("!document.querySelector('#focus').hidden"));
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
    assert(!(await page.eval('document.body.innerText')).includes('FICT-'));
    await page.shot(join(dossier,nom+'-perime.png'));
    // 2. Deuxième 503 : même état, aucun basculement en démo, dernière donnée intacte.
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),false);
    await sleep(300);
    s=await etat();
    assert.equal(s.perime,true); assert.equal(s.dernierSucces,avant.temps);
    assert.equal(await texte('#origine'),libellePerime);
    assert(!page.events.some(e=>e.method==='Network.requestWillBeSent' &&
      e.params.request.url.includes('/sunset3d/demo')),'aucun appel démo');
    // L'instantané reste consultable pendant la panne.
    await clic('#liste');
    assert.equal(await page.eval("document.querySelectorAll('[data-poste]').length"),6);
    await clic('#fermer');
    assert(await page.eval("document.querySelector('#fiche').hidden"));
    assert.equal(await texte('#origine'),libellePerime);
    // 3. Relance par le bouton Réessayer : alerte retirée, même page (aucun rechargement).
    reponse.mode='passe';
    await clic('#reessayer');
    assert(await page.waitFor("window.__sunset3d.etat().perime===false",5000));
    assert.equal(await page.eval('window.__marque'),'pas-recharge');
    assert.match(await texte('#origine'),/^Source réelle · lecture seule · instantané \d\d:\d\d:\d\d$/);
    assert(await page.eval("!document.querySelector('#origine').classList.contains('perime')"));
    assert(await page.eval("document.querySelector('#reessayer').hidden"));
    assert.equal(await statut(),'');
    assert.deepEqual(await compteurs(),compteurs0);
    await page.shot(join(dossier,nom+'-reprise.png'));
    // 4. Reprise au retour sur l'onglet.
    reponse.mode='panne';
    await page.eval('window.__sunset3d.actualiser()');
    assert(await page.waitFor("window.__sunset3d.etat().perime===true",3000));
    reponse.mode='passe';
    await page.eval("Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});"+
      "document.dispatchEvent(new Event('visibilitychange'));true");
    assert(await page.waitFor("window.__sunset3d.etat().perime===false",5000),'reprise au retour sur l’onglet');
    assert.match(await texte('#origine'),/instantané/);
    // 5. Reprise par le minuteur de 20 s (bureau : une seule fois).
    if (!mobile) {
      reponse.mode='panne';
      await page.eval('window.__sunset3d.actualiser()');
      assert(await page.waitFor("window.__sunset3d.etat().perime===true",3000));
      reponse.mode='passe';
      assert(await page.waitFor("window.__sunset3d.etat().perime===false",26000),'reprise automatique 20 s');
      assert.match(await texte('#origine'),/instantané/);
      assert.equal(await statut(),'');
    }
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('reprise '+nom+' OK');
  } finally { page.close(); }
}

async function identite(port,cookie,payload) {
  const page=await newPage(port,{width:1440,height:900});
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const etat=()=>page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  try {
    const reponse=await brancher(page);
    await page.setCookie('gona_mc',cookie,base);
    // État de départ : A (« Dossier en cours A ») au poste 2, aucun blocage actif.
    const depart=structuredClone(payload);
    const p1=depart.postes.find(p=>p.id==='poste-1');
    if (p1.mission.ref) {
      depart.hors_scene.push({ref:p1.mission.ref,titre:p1.mission.titre,etat:p1.mission.etat,
        etat_code:p1.mission.etat_code,responsable:p1.mission.responsable});
      p1.zone='libre'; p1.mission=structuredClone(LIBRE);
    }
    recompter(depart);
    reponse.mode='corps'; reponse.corps=depart;
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    const A=depart.postes.find(p=>p.id==='poste-2').mission;
    assert(A.ref && A.titre && A.etat_code==='en_cours','A au poste 2');
    const B=structuredClone(A);
    Object.assign(B,{ref:'gona/t_remplacant',titre:'Dossier B arrivé au poste 2',etat:'En cours',
      etat_code:'en_cours',maj:null,blocage:null,resultat:null,avancement:null,echange:[]});
    // P1 : A passe hors scène, B occupe le poste 2. P2 : A est retirée du tableau.
    const P1=structuredClone(depart);
    P1.postes.find(p=>p.id==='poste-2').mission=structuredClone(B);
    P1.hors_scene.push({ref:A.ref,titre:A.titre,etat:A.etat,etat_code:A.etat_code,responsable:A.responsable});
    P1.temps='2027-01-02T09:40:00+01:00';
    recompter(P1);
    const P2=structuredClone(P1);
    P2.hors_scene=P2.hors_scene.filter(h=>h.ref!==A.ref);
    P2.temps='2027-01-02T09:45:00+01:00';
    recompter(P2);
    // A ouverte au poste 2.
    await clic('#liste');
    await clic('[data-poste=poste-2]');
    let s=await etat();
    assert.equal(s.selection,'poste-2'); assert.equal(s.suivi,A.ref); assert.equal(s.panneau,'fiche');
    assert((await texte('#fiche')).includes(A.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre);
    // GONA ouvert : la mission A reste suivie.
    await clic('#liste');
    await clic('[data-personnage=gona]');
    s=await etat();
    assert.equal(s.panneau,'fil'); assert.equal(s.selection,'gona'); assert.equal(s.suivi,A.ref);
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre);
    // Actualisation : A hors scène, B au même poste.
    reponse.mode='corps'; reponse.corps=P1;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.panneau,'fil');
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre+' · hors scène');
    assert.match(await texte('#focus'),/^Mission suivie · hors scène/);
    assert((await texte('#focus')).includes(A.titre));
    // Retour : la fiche de A hors scène, jamais celle de B.
    await clic('#fermer');
    s=await etat();
    assert.equal(s.panneau,'fiche'); assert.equal(s.suivi,A.ref); assert.equal(s.selection,'');
    const ficheHors=await texte('#fiche');
    assert(ficheHors.includes(A.titre),'titre de A');
    assert(ficheHors.includes('Hors scène · '+A.ref),'référence de A');
    assert(ficheHors.includes('n’occupe plus de poste dans la villa'));
    assert(!ficheHors.includes(B.titre),'jamais la mission qui occupe désormais le poste');
    assert(!ficheHors.includes(B.ref));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre+' · hors scène');
    await page.shot(join(dossier,'bureau-hors-scene.png'));
    // A retirée du tableau : indisponibilité explicite, jamais B.
    reponse.mode='corps'; reponse.corps=P2;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    const ficheAbsente=await texte('#fiche');
    assert(ficheAbsente.includes(A.titre),'dernier titre connu de A');
    assert(ficheAbsente.includes('Mission absente de l’instantané'));
    assert(ficheAbsente.includes('ne figure plus dans l’instantané actuel'));
    assert(ficheAbsente.includes('Aucune autre mission n’est affichée à sa place'));
    assert(!ficheAbsente.includes(B.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre+' · absente de l’instantané');
    assert.match(await texte('#focus'),/^Mission suivie · absente/);
    await page.shot(join(dossier,'bureau-absente.png'));
    // Retour : fermeture propre, aucune mission n'a été suivie par erreur.
    await clic('#fermer');
    s=await etat();
    assert.equal(s.panneau,''); assert.equal(s.suivi,''); assert.equal(s.selection,'');
    // Le poste 2 montre maintenant B, sans confusion avec A.
    await clic('#liste');
    await clic('[data-poste=poste-2]');
    s=await etat();
    assert.equal(s.suivi,B.ref); assert.equal(s.selection,'poste-2');
    assert((await texte('#fiche')).includes(B.titre));
    await clic('#fermer');
    // Un dossier hors scène de la liste s'ouvre par sa référence.
    const hors=P2.hors_scene[0];
    assert(hors,'un dossier hors scène dans l’instantané');
    await clic('#liste');
    await clic(`[data-hors="${hors.ref}"]`);
    s=await etat();
    assert.equal(s.suivi,hors.ref); assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    const ficheH=await texte('#fiche');
    assert(ficheH.includes(hors.titre)); assert(ficheH.includes('Hors scène · '+hors.ref));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('identité OK');
  } finally { page.close(); }
}

async function parcours(port,cookie,V1,V2) {
  const page=await newPage(port,{width:1440,height:900});
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const etat=()=>page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  try {
    const reponse=await brancher(page);
    reponse.mode='corps'; reponse.corps=V1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    assert.equal(V1.postes.find(p=>p.id==='poste-1').mission.ref,null);
    assert.equal(V1.postes.find(p=>p.id==='poste-2').mission.ref,ACTIVE.ref);
    let s=await etat();
    assert.equal(s.suivi,''); assert.equal(s.horsScene,0);
    assert(await page.eval("document.querySelector('#suivi-ligne').hidden"));
    // Rejouer en réel : visite du Poste 1, libre ; aucune mission inventée.
    await page.eval('window.__sunset3d.allerA(9)');
    s=await etat();
    assert.equal(s.etape,'poste'); assert.equal(s.selection,'poste-1');
    assert.equal(s.suivi,''); assert.equal(s.visite,'poste-1');
    assert.equal(await texte('#suivi-ligne'),'Visite guidée · Poste 1 · libre');
    await page.eval('window.__sunset3d.allerA(11)');
    s=await etat();
    assert.equal(s.etape,'mission'); assert.equal(s.panneau,'fiche');
    assert.equal(s.selection,'poste-1'); assert.equal(s.suivi,'');
    assert.equal(await page.eval("document.querySelector('#titre').innerText"),'Poste 1 · Production');
    const fiche=await texte('#fiche');
    assert(fiche.includes('Poste libre'));
    assert(fiche.includes('Aucun agent ne travaille à ce poste dans cet instantané.'));
    assert(fiche.includes('Visite guidée : la caméra montre ce poste'));
    assert(!fiche.includes('Mission suivie'));
    assert(!fiche.includes(ACTIVE.titre),'la mission du poste 2 reste au poste 2');
    assert.match(await texte('#focus'),/^Mission en cours/);
    assert((await texte('#focus')).includes(ACTIVE.titre));
    await page.shot(join(dossier,'bureau-parcours-poste-libre.png'));
    await page.eval('window.__sunset3d.allerA(15.6)');
    s=await etat();
    assert.equal(s.etape,'gona'); assert.equal(s.panneau,'fil'); assert.equal(s.suivi,'');
    assert(await page.eval("document.querySelector('#suivi-ligne').hidden"));
    await page.eval('window.__sunset3d.allerA(19)');
    s=await etat();
    assert.equal(s.panneau,''); assert.equal(s.selection,''); assert.equal(s.suivi,'');
    assert(!(await page.eval('document.body.innerText')).includes('Mission suivie'));
    // Panneau agent : la visite guidée est dite, l'activité réelle est au poste 2.
    await clic('#liste');
    await clic('[data-personnage=agent]');
    const agent=await texte('#fiche');
    assert(agent.includes('Visite guidée : l’agent rétro traverse la villa jusqu’au Poste 1'));
    assert(agent.includes('Poste 1 · libre : aucun agent ne travaille à ce poste.'));
    assert(agent.includes('Activité réelle · Poste 2 · '+ACTIVE.titre+' · En cours'));
    assert(!agent.includes('Mission suivie'));
    await page.shot(join(dossier,'bureau-agent-poste-libre.png'));
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche' && window.__sunset3d.etat().selection==='poste-1' && window.__sunset3d.etat().mode==='manuel'",15000));
    s=await etat();
    assert.equal(s.visite,'poste-1'); assert.equal(s.suivi,'');
    assert.equal(await texte('#suivi-ligne'),'Visite guidée · Poste 1 · libre');
    const apres=await texte('#fiche');
    assert(apres.includes('Poste libre')); assert(!apres.includes(ACTIVE.titre));
    // Tableau vide : la visite le dit, sans mission fictive.
    reponse.corps=V2;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,''); assert.equal(s.horsScene,0);
    assert(await page.eval("document.querySelector('#focus').hidden"));
    assert.equal(await texte('#origine'),'Source réelle · aucune tâche · instantané 09:55:00');
    await page.eval('window.__sunset3d.allerA(11)');
    s=await etat();
    assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'poste-1'); assert.equal(s.suivi,'');
    const vide=await texte('#fiche');
    assert(vide.includes('Poste libre'));
    assert(vide.includes('Source réelle vide'));
    assert.equal(await texte('#suivi-ligne'),'Visite guidée · Poste 1 · libre');
    await page.shot(join(dossier,'bureau-parcours-tableau-vide.png'));
    await page.eval('window.__sunset3d.allerA(0)');
    await clic('#liste');
    await clic('[data-personnage=agent]');
    const agentVide=await texte('#fiche');
    assert(agentVide.includes('Poste 1 · libre : aucun agent ne travaille à ce poste.'));
    assert(agentVide.includes('Tableau vide : aucune mission dans l’instantané.'));
    assert(await page.waitFor("window.__sunset3d.etat().panneau==='fiche' && window.__sunset3d.etat().mode==='manuel'",15000));
    assert((await texte('#fiche')).includes('Poste libre'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('parcours réel OK');
  } finally { page.close(); }
}

async function parcoursMobile(port,cookie,V1) {
  const page=await newPage(port,{width:390,height:844,mobile:true});
  try {
    const reponse=await brancher(page);
    reponse.mode='corps'; reponse.corps=V1;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await page.eval('window.__sunset3d.allerA(11)');
    assert.equal(await page.eval("document.querySelector('#suivi-ligne').innerText"),'Visite guidée · Poste 1 · libre');
    assert.equal(await page.eval("document.querySelector('#suivi-ligne').hidden"),false);
    assert(await page.eval('document.documentElement.scrollWidth<=innerWidth'));
    const fiche=await page.eval("document.querySelector('#fiche').innerText");
    assert(fiche.includes('Poste libre')); assert(!fiche.includes('Mission suivie'));
    await page.shot(join(dossier,'mobile-parcours-poste-libre.png'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('parcours mobile OK');
  } finally { page.close(); }
}

// Retour après rafraîchissement : le titre annoncé reste celui de la référence suivie (A),
// jamais celui du dernier dossier ouvert (B) ni celui du nouveau venu (X).
async function retourTitre(port,cookie,payload) {
  const page=await newPage(port,{width:1440,height:900});
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const etat=()=>page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  const mission=({ref,titre})=>({ref,titre,responsable:'Non renseigné',etat:'En cours',etat_code:'en_cours',
    maj:'2027-01-02T09:00:00+01:00',blocage:null,resultat:null,avancement:null,echange:[]});
  const A={ref:'gona/t_premier',titre:'Dossier A ouvert au poste 2'};
  const B={ref:'gona/t_second',titre:'Dossier B toujours au poste 4'};
  const X={ref:'gona/t_nouveau',titre:'Dossier X arrivé au poste 2'};
  // Départ : A au poste 2, B au poste 4, tous les autres postes libres.
  const D0=postesLibres(structuredClone(payload));
  D0.postes.find(p=>p.id==='poste-2').mission=mission(A);
  D0.postes.find(p=>p.id==='poste-4').mission=mission(B);
  D0.temps='2027-01-02T10:00:00+01:00';
  recompter(D0);
  // Rafraîchissement : A retirée de l'instantané, X au poste 2, B conservée au poste 4.
  const D1=structuredClone(D0);
  D1.postes.find(p=>p.id==='poste-2').mission=mission(X);
  D1.temps='2027-01-02T10:05:00+01:00';
  recompter(D1);
  // Variante : A seulement hors scène (toujours listée), X au poste 2, B au poste 4.
  const D2=structuredClone(D1);
  D2.hors_scene.push({ref:A.ref,titre:A.titre,etat:'En cours',etat_code:'en_cours',responsable:'Non renseigné'});
  D2.temps='2027-01-02T10:10:00+01:00';
  recompter(D2);
  async function ouvrirApuisB() {
    await clic('#liste');
    await clic('[data-poste=poste-2]');
    let s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.suiviTitre,A.titre);
    assert((await texte('#fiche')).includes(A.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre);
    // Détour par la Liste : B, au poste 4, devient la mission suivie.
    await clic('#liste');
    await clic('[data-poste=poste-4]');
    s=await etat();
    assert.equal(s.suivi,B.ref); assert.equal(s.suiviTitre,B.titre);
    assert((await texte('#fiche')).includes(B.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+B.titre);
  }
  try {
    const reponse=await brancher(page);
    await page.setCookie('gona_mc',cookie,base);
    reponse.mode='corps'; reponse.corps=D0;
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    // 1. A ouverte au poste 2, puis B ouverte via la Liste.
    await ouvrirApuisB();
    // 2. Rafraîchissement : A absente de l'instantané, X au poste 2, B toujours au poste 4.
    reponse.corps=D1;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    let s=await etat();
    assert.equal(s.suivi,B.ref); assert.equal(s.suiviTitre,B.titre);
    // 3. Retour : la référence suivie est A, son titre aussi, dans les trois surfaces.
    await clic('#fermer');
    s=await etat();
    assert.equal(s.suivi,A.ref);
    assert.equal(s.suiviTitre,A.titre);
    assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    assert.equal(await texte('#titre'),A.titre);
    const fiche=await texte('#fiche');
    assert(fiche.includes(A.titre),'titre de A dans la fiche');
    assert(fiche.includes('Mission absente de l’instantané · '+A.ref),'référence A dans la fiche');
    assert(fiche.includes('Aucune autre mission n’est affichée à sa place'));
    assert(!fiche.includes(B.titre),'jamais le titre de B dans la fiche');
    assert(!fiche.includes(X.titre),'jamais le titre de X dans la fiche');
    assert(!fiche.includes(B.ref)); assert(!fiche.includes(X.ref));
    const bandeau=await texte('#suivi-ligne');
    assert.equal(bandeau,'Mission suivie · '+A.titre+' · absente de l’instantané');
    assert(!bandeau.includes(B.titre)); assert(!bandeau.includes(X.titre));
    const resume=await texte('#focus');
    assert.match(resume,/^Mission suivie · absente/);
    assert(resume.includes(A.titre),'titre de A dans le résumé');
    assert(resume.includes('Absente de l’instantané'));
    assert(!resume.includes(B.titre),'jamais le titre de B dans le résumé');
    assert(!resume.includes(X.titre),'jamais le titre de X dans le résumé');
    await page.shot(join(dossier,'bureau-retour-titre-A.png'));
    // 4. B rouverte par la liste : toujours disponible à son poste, sans passer par A.
    await clic('#fermer');
    s=await etat();
    assert.equal(s.suivi,''); assert.equal(s.panneau,''); assert.equal(s.selection,'');
    await clic('#liste');
    await clic('[data-poste=poste-4]');
    s=await etat();
    assert.equal(s.suivi,B.ref); assert.equal(s.suiviTitre,B.titre); assert.equal(s.selection,'poste-4');
    assert((await texte('#fiche')).includes(B.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+B.titre);
    // 5. Variante : au rafraîchissement A passe seulement hors scène.
    reponse.corps=D0;
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    await ouvrirApuisB();
    reponse.corps=D2;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,B.ref); assert.equal(s.suiviTitre,B.titre);
    await clic('#fermer');
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.suiviTitre,A.titre);
    assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    assert.equal(await texte('#titre'),A.titre);
    const ficheH=await texte('#fiche');
    assert(ficheH.includes(A.titre));
    assert(ficheH.includes('Hors scène · '+A.ref));
    assert(ficheH.includes('n’occupe plus de poste dans la villa'));
    assert(!ficheH.includes(B.titre)); assert(!ficheH.includes(X.titre));
    assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+A.titre+' · hors scène');
    const resumeH=await texte('#focus');
    assert.match(resumeH,/^Mission suivie · hors scène/);
    assert(resumeH.includes(A.titre));
    assert(!resumeH.includes(B.titre)); assert(!resumeH.includes(X.titre));
    await page.shot(join(dossier,'bureau-retour-titre-A-hors-scene.png'));
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('retour titre par référence OK');
  } finally { page.close(); }
}

// cdp.mjs ferme le WebSocket mais pas l'onglet : libérer les flux SSE des onglets déjà testés
// avant d'ouvrir le suivant (six connexions par hôte, sinon la navigation reste suspendue).
async function libererOnglets(port) {
  const cibles=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  for (const c of cibles) if (c.type==='page' && c.url.startsWith(base)) {
    await fetch(`http://127.0.0.1:${port}/json/close/${c.id}`).catch(()=>{});
  }
  await sleep(300);
}

// Continuité du travail (revue 8292772003) : recadrage au changement de poste, lecture stable,
// contexte rendu par référence après Rejouer (fin 20 s) / Retour / Échap.
async function continuite(port,cookie,payload) {
  await libererOnglets(port);
  const page=await newPage(port,{width:1440,height:900});
  const texte=sel=>page.eval(`document.querySelector(${JSON.stringify(sel)}).innerText`);
  const etat=()=>page.eval('window.__sunset3d.etat()');
  const defil=()=>page.eval("document.querySelector('#fiche').scrollTop");
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  async function echap() {
    for (const type of ['keyDown','keyUp'])
      await page.cmd('Input.dispatchKeyEvent',{type,key:'Escape',code:'Escape'});
  }
  const proche=(a,b)=>Math.abs(a-b)<1e-6;
  const auCadre=(s,id)=>{
    const [x,z]=id==='poste-2'?[-5,-1.5]:[5,-.35];
    return proche(s.camera.x,x+1.35) && proche(s.camera.y,2.6) && proche(s.camera.z,z+3.1) &&
      proche(s.cible.x,x) && proche(s.cible.y,1) && proche(s.cible.z,z);
  };
  const missionLongue=(ref,titre)=>Object.assign(structuredClone(ACTIVE),{ref,titre,
    echange:Array.from({length:16},(_,i)=>({auteur:'GONA',
      at:'2027-01-02T11:'+String(i).padStart(2,'0')+':00+01:00',
      texte:'Échange '+(i+1)+' · lecture longue pour contrôler la position de défilement du dossier.'}))});
  const A=missionLongue('gona/t_cont_a','Dossier A · continuité au poste 2');
  const B=missionLongue('gona/t_cont_b','Dossier B · autre dossier');
  const C=missionLongue('gona/t_cont_c','Dossier C · visité au poste 1');
  const H={ref:'gona/t_cont_h',titre:'Dossier H · hors scène',etat:'En cours',etat_code:'en_cours',
    responsable:'Non renseigné'};
  const base0=postesLibres(structuredClone(payload));
  base0.postes.find(p=>p.id==='poste-1').mission=structuredClone(C);
  base0.postes.find(p=>p.id==='poste-2').mission=structuredClone(A);
  base0.postes.find(p=>p.id==='poste-3').mission=structuredClone(B);
  base0.hors_scene=[structuredClone(H)];
  base0.temps='2027-01-02T11:00:00+01:00';
  recompter(base0);
  // A ouverte au poste 2, puis au poste 4, puis hors scène, puis de retour au poste 4.
  const titreA4='Dossier A · continuité au poste 4';
  const D1=structuredClone(base0);
  D1.postes.find(p=>p.id==='poste-2').mission=structuredClone(LIBRE);
  D1.postes.find(p=>p.id==='poste-4').mission=missionLongue(A.ref,titreA4);
  D1.temps='2027-01-02T11:05:00+01:00';
  recompter(D1);
  const D2=structuredClone(D1);
  D2.postes.find(p=>p.id==='poste-4').mission=structuredClone(LIBRE);
  D2.hors_scene.push({ref:A.ref,titre:titreA4,etat:A.etat,etat_code:A.etat_code,responsable:A.responsable});
  D2.temps='2027-01-02T11:10:00+01:00';
  recompter(D2);
  // A quitte le tableau puis revient au poste 4.
  const D3=structuredClone(D1);
  D3.hors_scene=[structuredClone(H)];
  D3.temps='2027-01-02T11:15:00+01:00';
  recompter(D3);
  // Seul un autre dossier change (titre de B).
  const D4=structuredClone(D3);
  D4.postes.find(p=>p.id==='poste-3').mission=missionLongue(B.ref,'Dossier B · autre dossier renommé');
  D4.temps='2027-01-02T11:20:00+01:00';
  recompter(D4);
  try {
    const reponse=await brancher(page);
    reponse.mode='corps'; reponse.corps=base0;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    const initial=await etat();
    // 1. A ouverte au poste 2, lecture descendue à 450 px.
    await clic('#liste');
    await clic('[data-poste=poste-2]');
    let s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.selection,'poste-2'); assert.equal(s.panneau,'fiche');
    assert(auCadre(s,'poste-2'),JSON.stringify(s.camera));
    await page.eval("document.querySelector('#fiche').scrollTop=450");
    assert.equal(await defil(),450,'fiche assez longue pour défiler à 450 px');
    const hexSelection=await page.eval("window.__sunset3d.surbrillance('poste-2')");
    const hexBase=await page.eval("window.__sunset3d.surbrillance('poste-3')");
    assert.notDeepEqual(hexSelection,hexBase,'surbrillance du poste sélectionné');
    // 2. Changement de poste (poste 2 → poste 4) : recadrage, surbrillance et volet suivent sans clic.
    reponse.corps=D1;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'poste-4');
    assert(auCadre(s,'poste-4'),'caméra recadrée sur le poste 4 : '+JSON.stringify(s.camera));
    assert.deepEqual(await page.eval("window.__sunset3d.surbrillance('poste-4')"),hexSelection,
      'surbrillance au poste 4');
    assert.deepEqual(await page.eval("window.__sunset3d.surbrillance('poste-2')"),hexBase,
      'plus de surbrillance sur le poste quitté');
    const fiche4=await texte('#fiche');
    assert(fiche4.includes(titreA4),'titre de A'); assert(fiche4.includes('Zone'));
    assert.equal(await defil(),450,'position de lecture conservée au changement de poste');
    await page.shot(join(dossier,'bureau-continuite-poste-4.png'));
    // 3. La mission quitte la scène : fiche hors scène + repli sur le plan large.
    reponse.corps=D2;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    assert.deepEqual(s.camera,initial.camera,'plan large après sortie de scène');
    const ficheHors=await texte('#fiche');
    assert(ficheHors.includes('Hors scène · '+A.ref)); assert(ficheHors.includes(titreA4));
    assert(!ficheHors.includes(B.titre),'jamais un autre dossier');
    await page.shot(join(dossier,'bureau-continuite-hors-scene.png'));
    // 4. Elle revient : recadrage sur son poste.
    reponse.corps=D3;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.selection,'poste-4');
    assert(auCadre(s,'poste-4'),'recadrage au retour : '+JSON.stringify(s.camera));
    assert((await texte('#fiche')).includes(titreA4));
    // Lecture remise à 450 px, focus sur une commande du bandeau.
    await page.eval("document.querySelector('#fiche').scrollTop=450");
    assert.equal(await defil(),450);
    await page.eval("document.querySelector('#retour').focus()");
    const cadreA=await etat();
    // 5. Seul un autre dossier change : aucun recadrage, défilement et focus intacts.
    reponse.corps=D4;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.suivi,A.ref); assert.equal(s.selection,'poste-4'); assert.equal(s.panneau,'fiche');
    assert.deepEqual(s.camera,cadreA.camera,'aucun recadrage sur un autre dossier');
    assert.deepEqual(s.cible,cadreA.cible);
    assert.equal(await defil(),450,'défilement conservé');
    assert.equal(await page.eval('document.activeElement.id'),'retour','focus conservé');
    assert((await texte('#fiche')).includes(titreA4));
    // Focus et défilement conservés dans la Liste aussi.
    await clic('#liste');
    await page.eval("document.querySelector('#fiche').scrollTop=120");
    await page.eval("document.querySelector('[data-poste=poste-3]').focus()");
    const D5=structuredClone(D4);
    D5.postes.find(p=>p.id==='poste-3').mission=missionLongue(B.ref,'Dossier B · encore renommé');
    D5.temps='2027-01-02T11:25:00+01:00';
    recompter(D5);
    reponse.corps=D5;
    assert.equal(await page.eval('window.__sunset3d.actualiser()'),true);
    s=await etat();
    assert.equal(s.panneau,'liste');
    assert.equal(await page.eval('document.activeElement.dataset.poste'),'poste-3','focus conservé dans la Liste');
    assert.equal(await defil(),120,'défilement conservé dans la Liste');
    await clic('#fermer');
    s=await etat();
    assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'poste-4'); assert.equal(s.suivi,A.ref);
    assert.equal(await defil(),450,'retour sur la fiche A à sa position de lecture');
    // 6. Cinq sorties de visite (Retour/Échap à 3 s et 9 s, fin à 20 s) : même contexte de travail.
    await clic('#liste');
    await clic('[data-poste=poste-4]');
    const pointRetour=(await etat()).historique;
    assert(pointRetour>=1,'un point de retour mémorisé avant la visite');
    await page.eval("document.querySelector('#fiche').scrollTop=450");
    assert.equal(await defil(),450);
    async function verifierRetour(label) {
      const v=await etat();
      assert.equal(v.suivi,A.ref,label+' · référence suivie');
      assert.equal(v.suiviTitre,titreA4,label+' · titre suivi');
      assert.equal(v.panneau,'fiche',label+' · fiche rouverte');
      assert.equal(v.selection,'poste-4',label+' · poste courant');
      assert.equal(v.visite,'',label+' · plus de visite');
      assert.equal(v.visiteActive,false,label+' · visite terminée');
      assert.equal(v.mode,'manuel',label+' · mode manuel');
      assert.equal(v.historique,pointRetour,label+' · point de retour intact');
      assert.equal(await defil(),450,label+' · position de lecture rendue');
      const f=await texte('#fiche');
      assert(f.includes(titreA4),label+' · fiche de A');
      assert(!f.includes('Visite guidée'),label+' · aucune mention de visite');
      assert(!f.includes(B.titre) && !f.includes(C.titre),label+' · jamais un autre dossier');
      assert.deepEqual([v.camera,v.cible],[cadreA.camera,cadreA.cible],label+' · cadrage de A');
      assert.equal(await texte('#suivi-ligne'),'Mission suivie · '+titreA4,label+' · bandeau');
    }
    await clic('#rejouer');
    await sleep(3000);
    s=await etat();
    assert.equal(s.mode,'guide'); assert.equal(s.suivi,A.ref,'Rejouer ne change pas la mission suivie');
    assert.equal(s.historique,pointRetour,'Rejouer ne vide pas le point de retour');
    await clic('#retour');
    await verifierRetour('Retour à 3 s');
    await clic('#rejouer');
    await sleep(3000);
    await echap();
    await verifierRetour('Échap à 3 s');
    await page.shot(join(dossier,'bureau-continuite-apres-echap.png'));
    await clic('#rejouer');
    await sleep(9000);
    s=await etat();
    assert.equal(s.etape,'poste'); assert.equal(s.visite,'poste-1');
    assert.equal(s.suivi,A.ref,'la visite a sa propre cible');
    assert.equal(s.refVue,C.ref,'cible de visite distincte de la mission suivie');
    assert.match(await texte('#suivi-ligne'),/^Visite guidée · Poste 1 · /);
    await clic('#retour');
    await verifierRetour('Retour à 9 s');
    await clic('#rejouer');
    await sleep(9000);
    await echap();
    await verifierRetour('Échap à 9 s');
    await clic('#rejouer');
    assert(await page.waitFor("window.__sunset3d.etat().mode==='manuel' && window.__sunset3d.etat().visiteActive===false",30000),
      'fin des 20 s sans clic');
    await verifierRetour('fin à 20 s');
    // Le point de retour existe encore : Échap le dépile et rend la même fiche.
    await echap();
    s=await etat();
    assert.equal(s.historique,pointRetour-1,'le point de retour d’avant la visite est dépilé');
    assert.equal(s.panneau,'fiche'); assert.equal(s.suivi,A.ref); assert.equal(await defil(),450);
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('continuité OK');
  } finally { page.close(); }
}

// Paysage 844 × 390 : volet ouvert et Ensemble, le local technique reste atteignable au pointeur.
async function paysagePointeur(port,cookie,payload) {
  await libererOnglets(port);
  const page=await newPage(port,{width:844,height:390,mobile:true});
  const etat=()=>page.eval('window.__sunset3d.etat()');
  async function clic(sel) {
    const pos=await page.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});
      e.scrollIntoView({block:'center'});
      const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,...pos,button:'left',clickCount:1});
    // Une approche de caméra en cours se termine avant l'assertion suivante.
    await page.waitFor("!window.__sunset3d || window.__sunset3d.etat().approche === null", 4000);
  }
  try {
    const reponse=await brancher(page);
    const corps=postesLibres(structuredClone(payload));
    corps.postes.find(p=>p.id==='poste-2').mission=structuredClone(ACTIVE);
    corps.hors_scene=[{ref:'gona/t_cont_h',titre:'Dossier H · hors scène',etat:'En cours',
      etat_code:'en_cours',responsable:'Non renseigné'}];
    corps.temps='2027-01-02T11:30:00+01:00';
    recompter(corps);
    reponse.mode='corps'; reponse.corps=corps;
    await page.setCookie('gona_mc',cookie,base);
    await page.goto(url,300);
    assert(await page.waitFor("document.body.dataset.pret==='1'",20000),JSON.stringify(page.consoleErrors()));
    // Volet ouvert sur un dossier hors scène, puis Ensemble : la scène recule sous le volet.
    await clic('#liste');
    await clic('[data-hors="gona/t_cont_h"]');
    let s=await etat();
    assert.equal(s.panneau,'fiche'); assert.equal(s.selection,'');
    await clic('#ensemble');
    s=await etat();
    assert.equal(s.panneau,'fiche','volet resté ouvert');
    assert(await page.eval("!document.querySelector('#fiche').hidden"));
    const pt=await page.eval("window.__sunset3d.ecran('technique')");
    assert(await page.eval("document.elementFromPoint("+pt.x+","+pt.y+")?.id==='scene3d'"),
      'le local technique n’est pas recouvert par le volet');
    assert.equal(await page.eval("window.__sunset3d.visible('technique')"),true,
      'local technique cliquable, Ensemble + volet ouvert, 844 × 390');
    await page.shot(join(dossier,'paysage-844x390-ensemble-volet.png'));
    for (const type of ['mousePressed','mouseReleased'])
      await page.cmd('Input.dispatchMouseEvent',{type,x:pt.x,y:pt.y,button:'left',clickCount:1});
    await page.waitFor("window.__sunset3d && window.__sunset3d.etat().approche === null",4000);
    s=await etat();
    assert.equal(s.selection,'technique','clic réel sur le local technique');
    assert.equal(s.panneau,'fiche');
    assert.deepEqual(page.consoleErrors(),[]);
    console.log('paysage 844 × 390 pointeur OK');
  } finally { page.close(); }
}

let serveur,chrome;
try {
  execFileSync('python3',['-c',`
from pathlib import Path
from tests.test_atelier_projection import base
base(Path.home(), [
    dict(id='a', title='Dossier accueil', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
    dict(id='b', title='Dossier bloqué', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=2),
    dict(id='c', title='Dossier en cours A', status='running', assignee='gpt5', tenant='arpagona', created_at=3),
    dict(id='d', title='Dossier livré', status='done', completed_at=980, result='Rapport privé', assignee='gpt5', tenant='arpagona', created_at=4),
    dict(id='e', title='Dossier reporté', status='scheduled', scheduled_until=2000000000, assignee='gpt5', tenant='arpagona', created_at=5),
    dict(id='f', title='Dossier parallèle', status='running', assignee='gpt5', tenant='arpagona', created_at=6),
    dict(id='g', title='Dossier hors scène 1', status='ready', assignee='gpt5', tenant='arpagona', created_at=7),
    dict(id='h', title='Dossier hors scène 2', status='running', assignee='gpt5', tenant='arpagona', created_at=8),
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
  assert.equal(payload.hors_scene.length,2);
  const V1=postesLibres(structuredClone(payload));
  Object.assign(V1.postes.find(p=>p.id==='poste-2'),{zone:'production'});
  V1.postes.find(p=>p.id==='poste-2').mission=structuredClone(ACTIVE);
  V1.temps='2027-01-02T09:50:00+01:00';
  recompter(V1);
  const V2=postesLibres(structuredClone(payload));
  V2.temps='2027-01-02T09:55:00+01:00';
  recompter(V2);
  assert.deepEqual(V1.compteurs,{atoi:0,blocages:0,resultats:0,production:1});
  assert.deepEqual(V2.compteurs,{atoi:0,blocages:0,resultats:0,production:0});
  assert.equal(payload.postes.find(p=>p.id==='poste-2').mission.etat_code,'en_cours','A active au poste 2');
  chrome=await launch(19461,options);
  await reprise(chrome.port,cookie,1440,900,'bureau');
  await reprise(chrome.port,cookie,390,844,'mobile');
  await identite(chrome.port,cookie,payload);
  await retourTitre(chrome.port,cookie,payload);
  await parcours(chrome.port,cookie,V1,V2);
  await parcoursMobile(chrome.port,cookie,V1);
  await continuite(chrome.port,cookie,payload);
  await paysagePointeur(chrome.port,cookie,payload);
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
