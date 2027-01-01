// Parcours réel filtré, sans piste audio. Les horodatages du compositeur fixent la durée.
import {browser} from './sunset_pipe.mjs';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {execFileSync} from 'node:child_process';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';
const [real]=JSON.parse(readFileSync(0,'utf8'));
const dir=mkdtempSync(tmpdir()+'/visite-');
const p=await browser(name=>name==='health'?{boards:['gona']}:real);
const frames=[];
try{
  await p.resize(1152,720);
  await p.send('Page.addScriptToEvaluateOnNewDocument',{source:"localStorage.setItem('atelier:soleil','fixe')"});
  await p.goto('vue=sunset');
  await p.wait('document.querySelector("#terrasse")?.naturalWidth>0 && document.querySelector("#titre").textContent.includes("Sunset")');
  await p.record({format:'jpeg',quality:87,everyNthFrame:2},(at,data)=>{
    if(frames.length&&at-frames.at(-1).at<40)return;
    const file=frames.length+'.jpg';
    writeFileSync(dir+'/'+file,data);frames.push({at,file});
  });
  await sleep(2200);
  console.log('zoom',frames.length);await p.click('#plus');await sleep(1200);
  console.log('poste',frames.length);await p.click('#poste');await sleep(2200);
  await p.click('.journal');await sleep(2400);
  await p.click('#fermer');await sleep(400);
  await p.click('#centre');await sleep(600);
  await p.click('[data-room=termine]');await sleep(1400);
  await p.click('#fiche button');await sleep(2600);
  await p.stop();assert.deepEqual(p.errors,[]);
  assert.ok(frames.length>=10);
  const concat=frames.map(({file,at},i)=>'file '+file+'\nduration '+((frames[i+1]?.at||at+300)-at)/1000).join('\n');
  writeFileSync(dir+'/frames.txt',concat+'\nfile '+frames.at(-1).file+'\n');
  execFileSync('ffmpeg',['-v','error','-y','-f','concat','-i',dir+'/frames.txt','-vf','fps=25,format=yuv420p',
    '-an','-c:v','libx264','-threads','6','-crf','19','-movflags','+faststart',process.argv[2]],{stdio:'inherit'});
  console.log(frames.length,'images du parcours',frames.at(-1).at-frames[0].at,'ms');
}finally{p.close();rmSync(dir,{recursive:true,force:true})}
