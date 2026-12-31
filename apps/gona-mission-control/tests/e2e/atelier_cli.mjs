// Banc isolé sans autre lancement Astra visible. Une réponse réelle puis un arrêt de groupe.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {launch,newPage,sleep} from './cdp.mjs';

const base=process.env.BASE || 'http://127.0.0.1:18745';
const dir=process.argv[2] || '/tmp/proof';
mkdirSync(dir,{recursive:true});
const browser=await launch(Number(process.env.CDP_PORT || 19402));
let enfant;
function tuer() {
  if (!enfant?.pid) return;
  try { process.kill(-enfant.pid,'SIGKILL'); }
  catch (e) { if (e.code!=='ESRCH') throw e; }
}
function lancer(erreur=false) {
  const args=['exec','-m','gpt-6.3-astra','-s','read-only','--json',
    erreur ? '--option-invalide-atelier' : 'Réponds seulement: OK'];
  enfant=spawn('codex',args,{detached:true,stdio:['ignore','pipe','ignore']});
  let ok=false, reste='';
  enfant.stdout.setEncoding('utf8').on('data',data=>{
    const lignes=(reste+data).split('\n');
    reste=lignes.pop();
    for (const ligne of lignes) {
      if (!ligne) continue;
      const event=JSON.parse(ligne);
      if (event.type==='item.completed' && event.item?.text?.trim()==='OK') ok=true;
    }
  });
  return new Promise((resolve,reject)=>{
    const limite=setTimeout(tuer,90000);
    enfant.once('error',reject);
    enfant.once('close',(code,signal)=>{
      clearTimeout(limite);
      resolve({code,signal,ok,fin:Date.now()});
    });
  });
}
try {
  const p=await newPage(browser.port,{width:1440,height:900});
  await p.goto(base+'/?t='+process.env.TOKEN,900);
  const ecritures=[];
  p.on(m=>{
    if (m.method==='Network.requestWillBeSent' && m.params.request.method!=='GET')
      ecritures.push(m.params.request.method);
  });
  await p.goto(base+'/atelier?monde=reel',1800);
  assert.ok(await p.waitFor("window.__atelier?.etat.snap?.monde==='reel' && M.fluxOk"));
  const presence=`(()=>{
    const b=gona.c.getBounds();
    return gona.c.parent===world && gona.c.visible && gona.personnage.visible &&
      gona.etiquette.text==='GONA' && gona.etiquette.visible && b.x>=0 && b.y>=0 &&
      b.right<=app.screen.width && b.bottom<=app.screen.height &&
      M.agentsListe.every(a=>a.nom!=='GONA');
  })()`;
  const absent="M.agents.size===0 && !M.agentsListe.length && !M.snap.agents.length && !document.querySelector('#p-titre').textContent.includes('astra cli')";
  const actif=`(()=>{
    const o=M.agents.get('astra-cli');
    return M.agents.size===1 && M.agentsListe.length===1 && M.snap.agents.length===1 &&
      o?.etiquette.text==='astra cli' && o.accent==='Astra' && o.led.visible && !!o.ecran.text &&
      o.ordi.texture===ArtAtelier.texture('ordi','Astra');
  })()`;
  async function verifier(expr,debut,nom) {
    assert.ok(await p.waitFor(expr,8000-(Date.now()-debut)),nom);
    const ms=Date.now()-debut;
    assert.ok(ms<=8000);
    assert.ok(await p.eval(presence),'GONA '+nom);
    console.log(nom,ms+' ms');
  }
  async function prochainCycle() {
    const avant=await p.eval('M.derniereSynchro');
    assert.ok(await p.waitFor('M.derniereSynchro>'+avant,6000));
    await sleep(1450); // Laisser moins d'une seconde avant la prochaine lecture périodique.
  }
  assert.ok(await p.eval(absent+' && !M.taches.size'),'le banc doit être au repos');
  assert.ok(await p.eval(presence));
  await p.shot(dir+'/reel-global.png');
  await p.eval("entrerSalle('production')");
  await sleep(1500);
  assert.ok(await p.eval(presence));
  await p.shot(dir+'/reel-repos.png');
  await prochainCycle();
  let debut=Date.now();
  const fin=lancer();
  await verifier(actif,debut,'apparition');
  await p.shot(dir+'/reel-actif.png');
  await p.eval("selectionner('agent','astra-cli')");
  assert.ok(await p.eval(`document.querySelector('#p-titre').textContent==='Agent astra cli' &&
    document.querySelector('#p-corps').textContent.includes('worker Codex CLI') &&
    !document.querySelector('#p-corps form')`));
  await p.shot(dir+'/reel-panneau.png');
  const normal=await fin;
  await verifier(absent,normal.fin,'disparition après sortie '+normal.code);
  await p.shot(dir+'/reel-fin.png');
  await prochainCycle();
  debut=Date.now();
  const interrompu=lancer();
  await verifier(actif,debut,'relance');
  await sleep(Math.max(0,1500-(Date.now()-debut)));
  tuer();
  const arret=await interrompu;
  assert.equal(arret.signal,'SIGKILL');
  await verifier(absent,arret.fin,'disparition après SIGKILL');
  const erreur=await lancer(true);
  assert.ok(erreur.code>0);
  await verifier('M.derniereSynchro>'+erreur.fin+' && '+absent,erreur.fin,'aucun résidu après erreur');
  assert.deepEqual(ecritures,[]);
  assert.deepEqual(p.consoleErrors(),[]);
  console.log('GONA visible, aucun doublon, aucune requête non-GET');
  assert.equal(normal.code,0);
  assert.ok(normal.ok,'réponse OK attendue');
  console.log('Codex CLI Astra a répondu OK');
} finally {
  tuer();
  browser.close();
}
