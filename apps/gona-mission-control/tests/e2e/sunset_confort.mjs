// Gestes simulés dans le DOM par CDP. Aucune base ni session réelle.
import assert from 'node:assert/strict';
import {browser} from './sunset_pipe.mjs';
import {setTimeout as sleep} from 'node:timers/promises';
const p=await browser(name=>name==='health'?{boards:['gona']}:{
  monde:'demo',board:'demo',ok:true,seuil:20,temps:new Date().toISOString(),closes:0,
  taches:[{key:'demo/a',titre:'Mission Émeraude',zone:'production',agent:'Qwen',journal:[],run:1},
    {key:'demo/b',titre:'Décider',zone:'atoi',journal:[]},{key:'demo/c',titre:'Livraison',zone:'termine',resultat:true,journal:[]}]
});
let count=0;
async function check(expression){
  assert.ok(await p.evaluate(expression),expression);count++;
}
const touch=async (type,...points)=>{
  // Le banc sans compositeur tactile ne renvoie pas l'accusé Input.dispatchTouchEvent.
  await p.evaluate('window.gesture('+JSON.stringify(type)+','+JSON.stringify(points)+')');
  await sleep(60);
};
async function key(key){
  await p.evaluate("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,key:"+JSON.stringify(key)+"}))");
  if(key==='Enter')await p.evaluate('document.activeElement.click()');

}
try{
  await p.send('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:3});
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
    window.q=sel=>document.querySelector(sel);
    window.box=sel=>q(sel).getBoundingClientRect();
    window.center=sel=>[box(sel).x+box(sel).width/2,box(sel).y+box(sel).height/2];
    let contacts=[];
    window.gesture=(type,points)=>{
      if(type==='Start')contacts=points.map(([x,y])=>document.elementFromPoint(x,y));
      contacts.forEach((target,i)=>{
        const [clientX,clientY]=points[i]||[0,0];
        target.dispatchEvent(new PointerEvent(({Start:'pointerdown',Move:'pointermove',End:'pointerup'})[type],
          {pointerType:'touch',pointerId:i+1,clientX,clientY,bubbles:true}));
      });
      if(type==='End')contacts[0].dispatchEvent(new MouseEvent('click',{bubbles:true,detail:1}));
    };
    Object.defineProperty(navigator,'connection',{value:{saveData:true}});
  `});
  await p.resize(390,844);
  await p.goto('vue=sunset&monde=demo');
  await p.wait('window.q && q("#decor")?.naturalWidth>0');
  await check("q('#decor').naturalWidth===1024 && q('#scene').classList.contains('sobre')");
  assert.ok(!p.requests.some(r=>/terrasse|pixi|sunset[.]webp/.test(r)));
  await p.evaluate("window.start=box('#villa').width;window.initial=box('#villa').x");
  const [x,y]=await p.evaluate("center('#poste')");
  await touch('Start',[x,y]);await touch('Move',[x+45,y+15]);await touch('End');
  await check("q('aside').hidden && box('#villa').x>initial+30");
  await touch('Start',[110,y],[250,y]);await touch('Move',[70,y],[290,y]);await touch('End');
  await check("box('#villa').width>start*1.35 && q('aside').hidden");
  await p.evaluate("q('#centre').click()");
  await check("Math.abs(box('#villa').width-start)<1");
  await touch('Start',[x,y]);await touch('End');
  await p.wait("!q('aside').hidden");
  for(const [w,h] of [[390,844],[760,780],[844,390],[1440,900]]){
    await p.resize(w,h);await sleep(130);
    await check("q('#fiche').textContent.includes('Émeraude') && box('#fermer').width>=44 && box('#fermer').bottom<=innerHeight && box('#fermer').right<=innerWidth");
    await check("box('#liste').x>=0 && box('#centre').height>=44 && box('#plus').right<=box('#scene').right && box('#scene').height>0");
  }
  await check("box('aside').left>=box('#scene').right-1");
  await key('Escape');await check("q('aside').hidden");
  await sleep(180);
  await p.evaluate("q('#scene').focus()");
  await key('+');await key('+');await check("q('#scene').classList.contains('rapproche')");
  await key('Home');await check("!q('#scene').classList.contains('rapproche')");
  await p.send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await p.evaluate("q('#villa').hidden=true;q('#liste').focus()");
  await key('Enter');await p.wait("!q('aside').hidden");
  await check("q('.dossiers').children.length===3 && document.activeElement===q('#fermer') && !document.getAnimations().length");
  const tree=await p.send('Accessibility.getFullAXTree');
  for(const name of ['Mission Émeraude','Décider','Livraison','Fermer']){
    assert.ok(tree.nodes.some(n=>n.role?.value==='button'&&n.name?.value.includes(name)),name);
    count++;
  }
  await p.evaluate('history.back()');await p.wait("q('aside').hidden");
  await check("document.activeElement===q('#liste')");
  await p.resize(390,844);
  await p.send('Emulation.setSafeAreaInsetsOverride',{insets:{top:34,bottom:22,left:0,right:0}});
  await sleep(170);
  await check("box('header').top>=34 && box('footer').bottom<=innerHeight-22");
  await p.evaluate("Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))");
  await check("q('#scene').classList.contains('pause')");
  await p.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))");
  await check("!q('#scene').classList.contains('pause')");
  await p.goto('');
  await p.wait("document.querySelector('#canvas') && window.__atelier");
  await check("!document.querySelector('#villa')");
  assert.deepEqual(p.errors,[]);
  console.log(count,'contrôles confort, arbre accessible, économie et retour');
}finally{p.close()}
