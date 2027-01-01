import {browser,sizes} from './sunset_pipe.mjs';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

const [real,demo]=JSON.parse(readFileSync(0,'utf8'));
const [dir,format]=process.argv.slice(2);
const [,w,h]=sizes.find(s=>s[0]===format);
const p=await browser((name,q)=>name==='health'?{boards:['gona','default']}:q.get('monde')==='demo'?demo:real);
try{
  await p.resize(w,h);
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
  await p.click('#plus');await shot('zoom');
  await p.click('#focus');await p.wait('!document.querySelector("aside").hidden');
  await shot('fiche');
  await p.click('#fermer');await sleep(250);
  await p.click('#centre');
  if(format==='bureau'&&real.taches.some(t=>t.zone==='termine'&&t.resultat)){
    await p.click('[data-filtre="resultat"]');
    await p.click('#fiche button');
    await p.wait('document.querySelector("#fiche").textContent.includes("Clôture Kanban")');
    await p.click('.journal');
    await shot('resultat');
    await p.click('#fermer');await sleep(220);
  }
  await p.evaluate("const modeSel=document.querySelector('#mode');modeSel.value='demo';modeSel.dispatchEvent(new Event('change'))");
  await p.wait('document.querySelector("#titre").textContent.includes("Charente")');
  await p.click('#focus');
  assert.ok(await p.evaluate("document.querySelector('aside').textContent.includes('67 %')"));
  await p.evaluate("const realClock=Date.now;Date.now=()=>realClock()+181000");
  await p.wait('document.querySelector("#activite")?.textContent.includes("non confirmée")');
  await shot('silence');
  assert.deepEqual(p.errors,[]);
}finally{p.close()}
