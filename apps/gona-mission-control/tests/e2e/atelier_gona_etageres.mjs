// BASE=… TOKEN=… node tests/e2e/atelier_gona_etageres.mjs <captures> <préfixe>
// Utiliser server.py avec un board réel lisible. Les scénarios synthétiques restent en mémoire.
import {mkdirSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import {launch,newPage,sleep} from './cdp.mjs';

const base=(process.env.BASE || 'http://127.0.0.1:8719').replace(/\/$/,'');
const [dir='.',prefixe='passe-a']=process.argv.slice(2);
mkdirSync(dir,{recursive:true});
const browser=await launch(Number(process.env.CDP_PORT || 9397));
const zones=['reception','production','atoi','reporte','termine'];
const separes=(a,b)=>Math.abs(a.x-b.x)>=(a.w+b.w)/2 || a.y<=b.y-b.h || b.y<=a.y-a.h;
const confortable=o=>o.css.every(n=>n>=44);

async function cliquer(p,expr) {
  const {x,y}=await p.eval(expr);
  assert.ok(await p.eval(`document.elementFromPoint(${x},${y})===app.canvas`),expr+' accessible');
  for (const [type,buttons] of [['mouseMoved',0],['mousePressed',1],['mouseReleased',0]]) {
    await p.cmd('Input.dispatchMouseEvent',{type,x,y,buttons,button:'left',clickCount:1});
  }
}

async function verifier(p,mobile) {
  const format=mobile?'mobile':'bureau';
  const capture=nom=>p.shot(join(dir,prefixe+'-'+format+'-'+nom+'.png'));
  const ecritures=[];
  p.on(({method,params})=>{
    if (method==='Network.requestWillBeSent' && params.request.method!=='GET') ecritures.push(params.request.method);
  });
  // Suivre la redirection d’authentification sans lancer l’application parente.
  if (process.env.TOKEN) {
    await p.cmd('Emulation.setScriptExecutionDisabled',{value:true});
    await p.goto(base+'/?t='+encodeURIComponent(process.env.TOKEN),900);
    await p.cmd('Emulation.setScriptExecutionDisabled',{value:false});
  }
  await p.goto(base+'/atelier?monde=reel');
  assert.ok(await p.waitFor("window.__atelier?.etat.snap?.monde==='reel'",15000),'instantané réel');
  // Figer la lecture entre les cinq clics pour comparer une même génération du board.
  await p.eval(`(()=>{
    arreterLecture(); fermerFlux(); clearTimeout(refreshMinuteur); requete++;
    document.querySelector('#p-fermer').click();
  })()`);
  await sleep(350);
  await capture('initial');
  const g=await p.eval('__atelier.geometrie()');
  assert.ok(await p.eval(`(()=>{
    const a=__atelier.art, cv=a.texture('gona').source.resource;
    return a.gonaSource==='svg' && cv.getContext('2d').getImageData(0,0,cv.width,cv.height)
      .data.some((v,i)=>i%4===3 && v>0);
  })()`),'SVG peint');
  assert.ok(g.gona.h<=52 && confortable(g.gona),'taille et cible de GONA');
  await cliquer(p,"__atelier.coordsObjet('gona')");
  assert.ok(await p.waitFor(`document.querySelector('#toast.visible')?.textContent==="La conversation s'ouvre depuis Mission Control."`),'clic sur GONA');
  console.log('OK',format,'SVG, dimensions et clic sur GONA');

  const source=await p.eval(`(async()=>{
    const r=await fetch('/api/atelier/snapshot?monde=reel&board='+encodeURIComponent(M.board),{cache:'no-store'});
    const s=await r.json();
    if (!r.ok || !s.ok) throw Error('instantané indisponible');
    return Object.fromEntries(__atelier.zones.map(z=>[z,s.taches.filter(t=>!t.disparue && t.zone===z).length]));
  })()`);
  const objets=await p.eval('__atelier.objets()');
  assert.equal(objets.etageres,5);
  assert.equal(objets.dynamiques,5+objets.agents+objets.taches);
  assert.deepEqual(objets.etageresParZone,source);
  assert.deepEqual(g.etageres.map(o=>o.zone),zones);
  const rooms=await p.eval('__atelier.rooms');
  if (mobile) {
    assert.ok(await p.eval("M.salle==='production' && Math.abs(cam.z-390*.82/456)<.001"));
    await p.click('#retour');
    await sleep(950);
  }
  await capture('global');
  for (const o of g.etageres) {
    const z=o.zone,[x,y]=o.ancre,r=rooms[z];
    assert.ok(x>r.x0 && x<r.x1 && y>r.y0 && y<r.y1,z+' dans la pièce');
    assert.ok(o.cible[0]>o.w && o.cible[1]>o.h,z+' marge de clic');
    assert.ok([...g.postes,...g.portes,g.gona,...g.dossiers].every(b=>separes(o,b)),z+' dégagement');
    await cliquer(p,`__atelier.coordsObjet('etagere','${z}')`);
    assert.ok(await p.waitFor(`M.salle==='${z}' && !camAnim && document.querySelector('#panneau.ouvert #p-titre')?.textContent===ROOMS['${z}'].label`),z+' panneau ouvert');
    const ligne=await p.eval(`__atelier.etageres().find(o=>o.zone==='${z}')`);
    const n=source[z];
    assert.deepEqual(ligne,{zone:z,compteurAffiche:n,compteurLigne:n,nbListe:n,nbSource:n});
    assert.equal(await p.eval("document.querySelectorAll('#p-corps .dossiers button.ligne').length"),n);
    assert.ok(await p.eval(`__atelier.geometrie().etageres.find(o=>o.zone==='${z}').css.every(n=>n>=44)`));
    if (!n) assert.ok(await p.eval("!!document.querySelector('#p-corps .vide')"));
    if (z==='reception') assert.ok(await p.eval("!!document.querySelector('#p-corps form')"));
    if (z==='production' || z==='reporte') await capture(z);
    console.log('OK',format,z,n,'dossiers, enseigne, étagère et liste');
    await p.click('#p-fermer');
    await p.click('#retour');
    await sleep(950);
  }

  // Quatre postes même si le board est au repos. Conserver la caméra de Production.
  await p.eval(`(()=>{
    M.selection=null;
    const agents=postes.map(({reel:pos},i)=>({
      id:'test-'+i,nom:'DeepSeek',modele:'DeepSeek',pos,cible:pos,etat:'attente',zone:'production'
    }));
    const taches=Array.from({length:65},(_,i)=>({
      id:'f'+i,key:'test/f'+i,board:'test',titre:'Dossier '+i,zone:'reporte',disparue:i===64,
      progression:{faites:2,total:3},actions:[],pos:[11,1],etat:'attente'
    }));
    appliquerSnapshot({...M.snap,agents,taches,info:{}});
    ouvrirProductionMobile();
  })()`);
  await sleep(300);
  const machines=await p.eval('__atelier.geometrie().agents');
  assert.equal(machines.length,4);
  for (const a of machines) {
    assert.ok(a.w<=50 && a.h<=46 && a.cible[0]>=56 && a.cible[1]>=70 && confortable(a),'CRT et cible');
    assert.ok(a.complet,'nom complet');
  }
  assert.ok(await p.eval(`[...M.agents.values()].every(o=>[...M.agents.values()].every(v=>{
    const a=o.plaque.getBounds(), b=v.ordi.getBounds();
    return o===v || a.right<=b.x || b.right<=a.x || a.bottom<=b.y || b.bottom<=a.y;
  }))`),'plaques dégagées');
  await capture('quatre-postes');
  console.log('OK',format,'CRT et plaques, cible CSS',machines[0].css);
  await p.eval("vueGlobale(false)");
  await sleep(200);
  await cliquer(p,"__atelier.coordsObjet('tache','test/f63')");
  assert.ok(await p.waitFor("M.salle==='reporte' && !camAnim && document.querySelectorAll('.dossiers button').length===64"));
  assert.ok(await p.eval("__atelier.objets().etageresParZone.reporte===64 && !__atelier.coordsObjet('tache','f64')"));
  await p.click('.dossiers button:last-child');
  assert.ok(await p.waitFor(`M.selection?.id==='test/f63' && document.querySelector('#p-titre').textContent==='Dossier f63' &&
    etageres.get('reporte').halo.visible && etageres.get('reporte').etiquette.text.includes('2 / 3 étapes faites')`));
  await p.eval("entrerSalle('reception')");
  assert.ok(await p.eval(`document.querySelector('#p-corps .vide').textContent==='Aucun dossier dans cette pièce pour le moment.' &&
    !!document.querySelector('#p-corps form') && __atelier.objets().etageresParZone.reception===0`));
  console.log('OK',format,'64 dossiers, dernière fiche, disparition et réception vide');

  await p.goto(base+'/atelier?monde=demo&relais=1');
  assert.ok(await p.waitFor("window.__atelier?.etat.relais?.phase==='transport'",18000),'transport en relais');
  const transit=await p.eval(`(()=>{
    const o=M.taches.get(M.relais.t.key), a=M.agents.get('ds');
    return {scene:__atelier.geometrie(),mobile:M.taches.size===1 && o?.c.parent===dyn && o.g.visible &&
      o.g.texture===ArtAtelier.texture('dossier') && Math.abs(o.c.x-a.c.x-33)<.01};
  })()`);
  assert.ok(transit.mobile && transit.scene.etageres.every(e=>separes(e,transit.scene.dossiers[0])),'dossier mobile dégagé');
  assert.deepEqual(ecritures,[]);
  assert.deepEqual(p.consoleErrors(),[]);
  console.log('OK',format,'transport, console et GET uniquement');
}

try {
  for (const mobile of [false,true]) {
    const p=await newPage(browser.port,mobile?{width:390,height:844,mobile}:{width:1440,height:900});
    try { await verifier(p,mobile); } finally { p.close(); }
  }
} finally { browser.close(); }
