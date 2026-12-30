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
  await p.goto(base+'/atelier?monde=demo&relais=1',2100);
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
  const start=Date.now(); let shot=false;
  while(Date.now()-start<14000){
    const state=await p.eval(`(()=>{const m=__atelier.etat,t=[...m.taches.values()][0];return [m.relais.phase,t.key,t.donnee.porteur,m.taches.size,m.agents.size,...['ds','astra'].map(id=>Math.round(m.agents.get(id).c.x)),Math.round(t.c.x),m.relais.route.visible]})()`);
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
  const textures=`(()=>{const a=__atelier.etat.agents.get('ds');return [a.buste.texture.uid,a.buste.width]})()`;
  const [uid,width]=await p.eval(textures);
  assert.equal(width,72);
  await sleep(600);assert.notEqual((await p.eval(textures))[0],uid);
  await p.eval('__atelier.etat.fluxOk=false');
  const frozen=await p.eval(textures);await sleep(620);assert.deepEqual(await p.eval(textures),frozen);
  await p.eval('__atelier.etat.fluxOk=true');
  await p.cmd('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await sleep(450);const fixed=await p.eval(textures);await sleep(800);assert.deepEqual(await p.eval(textures),fixed);
  console.log('CRT actif, gel coupure, mouvement réduit et largeur 2× contrôlés');
  writeFileSync(dir+'/liste.txt',frames.map(({t,data},i)=>{
    const path=`${dir}/${i}.jpg`;writeFileSync(path,Buffer.from(data,'base64'));
    return `file '${path}'\nduration ${frames[i+1]?frames[i+1].t-t:0.1}`;
  }).join('\n'));
} finally {b.close();}