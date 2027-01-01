// Fixture isolée. Fenêtre de 38 dossiers, 5 changements numérotés et une molette continue.
import {browser,sizes} from './sunset_pipe.mjs';
import {setTimeout as sleep} from 'node:timers/promises';
import {execFileSync} from 'node:child_process';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import assert from 'node:assert/strict';
const iso=()=>new Date().toISOString();
let cursor=10;
function snapshot(name){
  if(name==='health')return {boards:['gona']};
  const taches=Array.from({length:38},(_,i)=>({key:'gona/'+i,titre:'Simulation · Dossier '+i,
    zone:i===0?'production':i<8?'reception':i<35?'reporte':'termine',journal:[]}));
  Object.assign(taches[0],{agent:'DeepSeek',faites:cursor-10,total:8,unite:'étapes',signal:iso()});
  return {ok:true,board:'gona',monde:'reel',temps:iso(),seuil:180,curseur:cursor,closes:3,taches};
}
for(const [format,w,h] of sizes){
  const p=await browser(snapshot);
  try{
    await p.resize(w,h);
    await p.send('Page.addScriptToEvaluateOnNewDocument',{source:`
      window.samples=[];window.zero=performance.timeOrigin;
      window.EventSource=class extends EventTarget{
        constructor(){super();window.stream=this;setTimeout(()=>this.onopen(),10)}
        close(){}
      };
      const json=Response.prototype.json;
      Response.prototype.json=async function(){
        const value=await json.call(this);
        if(value.taches)window.received=performance.now();
        return value;
      };
      addEventListener('DOMContentLoaded',()=>{
        const el=document.querySelector('#avance');
        new MutationObserver(()=>{
          if(!el.textContent||el.textContent===samples.at(-1)?.label)return;
          el.getBoundingClientRect();
          samples.push({received:window.received,dom:performance.now(),label:el.textContent});
        }).observe(el,{childList:true});
      });
    `});
    cursor=10;
    await p.goto('vue=sunset');
    await p.wait('window.samples?.length && document.querySelector("#terrasse").naturalWidth>0');
    await sleep(250);
    const crop=await p.evaluate(`(()=>{const r=document.querySelector('#avance').getBoundingClientRect();
      return 'crop=14:14:'+Math.floor(r.x)+':'+Math.floor(r.y+2)})()`);
    console.log(format,'décor chargé');
    await p.evaluate('document.getAnimations().forEach(a=>a.pause())');
    const frames=[];
    await p.record({format:'png',everyNthFrame:1},(at,data)=>frames.push({at,data}));
    await sleep(250);
    for(let i=1;i<=5;i++){
      cursor++;
      await p.evaluate("stream.dispatchEvent(new MessageEvent('change',{lastEventId:'"+cursor+"'}))");
      await p.wait('samples.length>'+i);await sleep(250);
    }
    await p.stop();
    console.log(frames.length,'images reçues');
    const [zero,samples]=await p.evaluate('[zero,samples]');
    const dir=mkdtempSync(tmpdir()+'/mesures-');
    let pixels;
    try{
      writeFileSync(dir+'/images',Buffer.concat(frames.map(f=>f.data)));
      execFileSync('ffmpeg',['-v','error','-f','image2pipe','-c:v','png','-i',dir+'/images',
        '-vf',crop,'-f','rawvideo','-pix_fmt','rgb24',dir+'/pixels'],{stdio:'inherit'});
      pixels=readFileSync(dir+'/pixels');
    }finally{rmSync(dir,{recursive:true,force:true})}
    const size=14*14*3;
    assert.equal(pixels.length,frames.length*size);
    const zone=i=>pixels.subarray(i*size,(i+1)*size);
    const changes=frames.filter((f,i)=>i>0&&!zone(i).equals(zone(i-1)));
    const round=n=>+n.toFixed(1);
    const visible=changes.map((f,i)=>round(f.at-zero-samples[i+1]?.received));
    console.log(format,'premier DOM',round(samples[0].dom),'ms, DOM après JSON',samples.slice(1).map(s=>round(s.dom-s.received)),
      'ms, pixels',visible,'ms,',frames.length,'captures');
    assert.equal(changes.length,5);
    assert.ok(visible.every(t=>t>=0&&t<1000));
    await p.evaluate('document.getAnimations().forEach(a=>a.play())');
    const rate=await p.perf('#scene');
    console.log(format,rate,'rAF/s sur 2 s de molette',p.requests.includes('GET /vendor/pixi.min.js')?'Pixi':'image');
    assert.deepEqual(p.errors,[]);
  }finally{p.close()}
}
