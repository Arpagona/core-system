// Lectures masquées en mémoire uniquement, les variantes d'heure utilisent l'horloge du navigateur.
import {browser,sizes} from './sunset_pipe.mjs';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

const [real,demo]=JSON.parse(readFileSync(0,'utf8'));
const [dir,format]=process.argv.slice(2);
const [,w,h]=sizes.find(s=>s[0]===format);
const p=await browser((name,q)=>name==='health'?{boards:['gona','default']}:q.get('monde')==='demo'?demo:real);
let checks=0;
async function check(expression){
  assert.ok(await p.evaluate(expression),expression);checks++;
}
async function shot(label){
  await check('document.body.scrollWidth<=innerWidth && document.querySelector("header").scrollWidth<=innerWidth');
  await p.shot(dir+'/'+format+'-'+label+'.png');
}
async function close(){await p.click('#fermer');await sleep(125)}
async function menuSun(){
  await p.click('#menu');
  await p.evaluate("Array.from(document.querySelectorAll('#fiche button')).find(e=>/Figer|Suivre/.test(e.textContent)).click()");
  await close();
}
async function targets(){
  const failures=await p.evaluate(`Array.from(document.querySelectorAll('button,a,select')).filter(el=>{
    const r=el.getBoundingClientRect();
    if(!r.width||el.classList.contains('skip')||getComputedStyle(el).visibility==='hidden')return false;
    if(r.width<43.99||r.height<43.99)return true;
    if(el.closest('#villa,#fiche'))return false;
    return r.left<-.1||r.right>innerWidth+.1||r.bottom>innerHeight+.1||r.top<-.1||
      (el.tagName!=='SELECT'&&el.scrollWidth>el.clientWidth+1);
  }).map(e=>[e.id||e.dataset.filtre||e.className,e.offsetWidth,e.offsetHeight,e.scrollWidth])`);
  assert.deepEqual(failures,[]);checks++;
}
try{
  await p.resize(w,h);
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.hour=9;
    Date.prototype.getHours=function(){return window.hour};
    window.q=sel=>document.querySelector(sel);
  `});
  await p.goto('vue=sunset');
  await p.wait('q("#titre")?.textContent.includes("Sunset")');
  await p.evaluate('Promise.all([q("#decor").decode(),q("#gona img").decode()]).then(()=>true)');
  await p.wait('q("#terrasse").naturalWidth>0');
  await sleep(220);
  await targets();
  await check('q("#scene").dataset.heure==="matin"');
  await shot('matin');
  // La lecture du menu réévalue l'heure comme le minuteur de la scène.
  await p.evaluate('hour=23');
  await p.click('#menu');await close();
  await check('q("#scene").dataset.heure==="nuit"');
  await shot('nuit');
  await menuSun();
  await check('q("#scene").dataset.heure==="soir" && localStorage.getItem("atelier:soleil")==="fixe"');
  await check('getComputedStyle(q("[data-filtre=blocage] b")).fontSize!==getComputedStyle(q("[data-filtre=active] b")).fontSize');
  await check('q(".atoi").classList.contains("vide") && q("#attente").textContent.includes("Thibaud")');
  await check('q("#agent").textContent.match(/ancien|récent/) && q("#periode").textContent.includes("à jour")');
  await shot('ensemble');
  await p.click('#plus');await shot('poste');
  await p.click('#poste');await targets();
  await check('!q("aside").hidden && q("#fiche").textContent.includes("coins blancs")');
  await shot('fiche');
  await p.click('.journal');await targets();
  const run=real.taches.find(t=>t.titre.includes('Sunset')).run;
  await check('q("#traces") && q("#rubrique").textContent==="Journal · '+run+'"');
  await shot('journal');await close();
  await p.click('#centre');
  await p.click('[data-room=termine]');await p.click('#fiche button');
  await check('q("#fiche").textContent.includes("Clôture Kanban")');
  await shot('resultat');await close();
  await p.evaluate('q("#mode").value="demo";q("#mode").dispatchEvent(new Event("change"))');
  await p.wait('q("#titre").textContent.includes("Charente")');
  await check('q("[data-filtre=blocage]").classList.contains("urgent")&&!q(".atoi").classList.contains("vide")');
  await targets();await shot('demo');
  await menuSun();await check('q("#scene").dataset.heure==="nuit"');
  await p.evaluate("const oldNow=Date.now; Date.now=()=>oldNow()+190000");
  await p.wait('q("#signal").textContent.includes("expiré")');
  await check('q("#agent").textContent.includes("ancien") && q("#signal").textContent.includes("activité non confirmée")');
  assert.deepEqual(p.errors,[]);
  console.log(format,checks,'contrôles et 8 captures');
}finally{p.close()}
