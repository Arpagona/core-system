import {browser,sizes} from './sunset_pipe.mjs';
import {readFileSync} from 'node:fs';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';

const demo=JSON.parse(readFileSync(0,'utf8'));
const p=await browser(name=>name==='health'?{boards:['gona']}:name==='snapshot'?demo:{ok:true,disponible:false});
try{
  for(const [format,w,h] of sizes){
    if(process.argv[3] && format!==process.argv[3])continue;
    await p.resize(w,h);
    await p.goto('monde=demo');
    await p.wait('window.__atelier?.etat.snap?.demo');
    await sleep(650);
    if(process.env.MANUAL)await p.evaluate(`(async()=>{
      // Conserver les pixels WebGL pendant le passage par le compositeur d’impression.
      app.ticker.update(performance.now());app.render();
      const image=new Image();image.src=canvas.toDataURL();await image.decode();
      image.id=canvas.id;canvas.replaceWith(image);
    })()`);
    await p.shot(process.argv[2]+'/'+format+'.png');
    if(!process.env.MANUAL)console.log(format,await p.perf('#canvas'),'i/s');
    assert.deepEqual(p.errors,[]);
  }
}finally{p.close()}
