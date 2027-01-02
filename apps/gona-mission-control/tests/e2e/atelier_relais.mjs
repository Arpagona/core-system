// Banc local uniquement ; le scénario tourne dans la scène, sans injection de positions.
import {launch,newPage,sleep} from './cdp.mjs';
import {writeFileSync,mkdirSync} from 'node:fs';
import assert from 'node:assert/strict';
const dir=process.argv[2], base=process.env.BASE||'http://127.0.0.1:8745';
mkdirSync(dir,{recursive:true});
const b=await launch(9396);
try {
  const p=await newPage(b.port,{width:1440,height:900});
  await p.goto(base+'/?t='+process.env.TOKEN,800);
  const ecritures=[];
  p.on(m=>{
    if(m.method==='Network.requestWillBeSent' && m.params.request.method!=='GET')
      ecritures.push(m.params.request.method+' '+m.params.request.url);
  });
  for (const query of ['monde=demo','monde=reel&relais=1']) {
    await p.goto(base+'/atelier?'+query);
    assert.ok(await p.waitFor('!!window.__atelier?.etat.snap',15000));
    assert.equal(await p.eval('!!__atelier.etat.relais'),false,query);
  }
  await p.goto(base+'/atelier?monde=demo&relais=1',2100);
  assert.ok(await p.waitFor('!!window.__atelier?.etat.relais',15000));
  await p.shot(dir+'/initial.png');
  assert.ok(await p.eval('!!window.__atelier?.etat?.relais'), 'relais absent');
  const frames=[], journal=[];
  p.on(m=>{
    if(m.method!=='Page.screencastFrame') return;
    const {metadata,data,sessionId}=m.params;
    frames.push({t:metadata.timestamp,data});
    p.cmd('Page.screencastFrameAck',{sessionId}).catch(()=>{});
  });
  await p.cmd('Page.startScreencast',{format:'jpeg',quality:96,everyNthFrame:1});
  await p.eval('__atelier.etat.relais.debut=performance.now()');
  assert.ok(await p.waitFor("__atelier.etat.relais.phase==='codage'"),'début du cycle non affiché');
  const start=Date.now(); let shot=false;
  while(Date.now()-start<14000){
    // passe A 31/12 : suivre le dossier sur son étagère ou son porteur.
    const state=await p.eval(`(()=>{
      const m=__atelier.etat,d=m.relais.t,t=m.taches.get(d.key) || etageres.get(d.zone);
      const unique=m.taches.size===Number(!!d.porteur) && t.c.parent===dyn;
      return [m.relais.phase,d.key,d.porteur,unique ? m.tachesListe.length : 0,m.agents.size,
        ...['ds','astra'].map(id=>Math.round(m.agents.get(id).c.x)),Math.round(t.c.x),m.relais.route.visible];
    })()`);
    journal.push([Date.now()-start,...state]);
    if(!shot && state[0]==='transport' && state[5]>39){await p.shot(dir+'/production.png');shot=true;}
    await sleep(120);
  }
  await p.cmd('Page.stopScreencast');
  writeFileSync(dir+'/journal.json',JSON.stringify(journal));
  const phases=[...new Set(journal.map(s=>s[1]))];
  console.log(phases,frames.length,frames.at(-1).t-frames[0].t);
  assert.deepEqual(phases,['codage','transport','revue','reprise']);
  assert.ok(journal.every(s=>s[2]==='demo/of-1'&&s[4]===1&&s[5]===2&&s[3]===({transport:'ds',reprise:'astra'}[s[1]]||null)&&s[9]===(s[1]==='transport')));
  for(const k of [6,7,8])assert.ok(new Set(journal.map(s=>s[k])).size>5);
  const textures=`(()=>{const a=__atelier.etat.agents.get('ds');
    return [a.ordi.texture.uid,a.ordi.width,a.ordi.texture.source.resolution,a.ecran.text]})()`;
  const [uid,width,resolution]=await p.eval(textures);
  // passe A 31/12 : 48 px de châssis et deux marges de 6 px.
  assert.equal(width,60);
  assert.equal(resolution,2);
  assert.ok(await p.waitFor(textures+'[0]!=='+uid,3000),'texture du CRT immobile');
  await p.eval('__atelier.etat.relais.debut=performance.now()-4000');
  assert.ok(await p.waitFor('__atelier.etat.relais.route.visible'));
  const pose=`[...(${textures}), ...[...M.agents.values(),...M.taches.values()].map(o=>[o.c.x,o.c.y])]`;
  await p.eval('__atelier.etat.fluxOk=false');
  assert.ok(await p.waitFor('!M.relais.route.visible && !M.agents.get("ds").led.visible'));
  const frozen=await p.eval(pose);await sleep(620);assert.deepEqual(await p.eval(pose),frozen);
  await p.cmd('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await p.eval('__atelier.etat.fluxOk=true');
  assert.ok(await p.waitFor('M.agents.get("ds").led.visible && !M.relais.route.visible'));
  const fixed=await p.eval(textures);
  assert.match(fixed[3],/^> [^\n]+▮$/);
  await sleep(800);assert.deepEqual(await p.eval(textures),fixed);
  assert.deepEqual(ecritures,[]);
  console.log('Relais opt-in, CRT actif à 2×, gel, ligne fixe et GET uniquement contrôlés');
  writeFileSync(dir+'/liste.txt',frames.map(({t,data},i)=>{
    const path=`${dir}/${i}.jpg`;writeFileSync(path,Buffer.from(data,'base64'));
    return `file '${path}'\nduration ${frames[i+1]?frames[i+1].t-t:0.1}`;
  }).join('\n'));
} finally {b.close();}