import {browser,sizes} from './sunset_pipe.mjs';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

const [real,demo,probe]=JSON.parse(readFileSync(0,'utf8'));
const [dir,format]=process.argv.slice(2);
const [,w,h]=sizes.find(s=>s[0]===format);
const started=Date.now();
const p=await browser((name,q)=>name==='b70'?{...probe,age:probe?.age+(Date.now()-started)/1000}:name==='health'?{boards:['gona','default']}:q.get('monde')==='demo'?demo:real);
try{
  await p.resize(w,h);
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:"localStorage.setItem('atelier:soleil','fixe')"});
  await p.goto('vue=sunset&monde=reel');
  await p.wait('document.querySelector("#titre")?.textContent.length>0');
  await p.evaluate('document.querySelector("#decor").decode()');
  await sleep(350);
  const shot=async label=>{
    console.log(format,label,await p.evaluate(`[document.body.scrollWidth,document.querySelector('#villa').style.transform,document.querySelector('#decor').hidden,document.querySelector('header').scrollWidth]`));
    assert.ok(await p.evaluate('document.querySelector("header").scrollWidth<=innerWidth'));
    assert.ok(await p.evaluate('document.body.scrollWidth<=innerWidth'));
    await p.shot(dir+'/'+format+'-'+label+'.png');
  };
  await shot('large');
  const close=async()=>{await p.click('#fermer');await sleep(180)};
  const room=async key=>{await p.click('[data-room='+key+']');await p.wait('!document.querySelector("aside").hidden')};
  const count=async (zone,snap=real)=>{
    const expected=new Set(snap.taches.filter(t=>t.zone===zone).map(t=>t.key)).size;
    assert.equal(await p.evaluate("document.querySelectorAll('#fiche button span').length"),expected);
    assert.equal(await p.evaluate("document.querySelector('[data-room="+zone+"] b').textContent"),String(expected));
  };
  await room('technique');
  if(probe?.disponible)await p.wait('document.querySelector("#mesure")?.textContent.includes("à ")');
  await shot('technique');await close();
  await room('reception');await count('reception');await shot('reception');await close();
  await p.click('#plus');await shot('zoom');
  await p.click('#poste');await shot('production');await close();
  await p.click('#centre');
  await room('atoi');await count('atoi');await shot('a-toi');await close();
  await room('reporte');await count('reporte');await shot('archives');await close();
  await room('termine');await count('termine');await shot('livrables');
  await p.click('#fiche button');
  await p.wait('document.querySelector("#fiche").textContent.includes("Clôture Kanban")');
  await shot('resultat');await close();
  await p.click('#gona');await shot('direction');await close();
  await p.evaluate("const modeSel=document.querySelector('#mode');modeSel.value='demo';modeSel.dispatchEvent(new Event('change'))");
  await p.wait('document.querySelector("#titre").textContent.includes("Charente")');
  assert.ok(await p.evaluate("document.querySelector('#signal').textContent.includes('Simulation')"));
  await shot('demo-production');
  await room('atoi');await count('atoi',demo);await shot('demo-decision');await close();
  await room('technique');await shot('demo-b70');
  await p.click('#fiche button');
  assert.ok(await p.evaluate("document.querySelector('#mesure').textContent.includes('état courant inconnu')"));
  await shot('demo-expiree');
  assert.deepEqual(p.errors,[]);
}finally{p.close()}
