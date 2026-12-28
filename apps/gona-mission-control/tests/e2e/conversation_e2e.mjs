// Banc sandbox.py exclusivement. Captures comparables avec et sans refonte.
import {launch,newPage,sleep} from './cdp.mjs';
import assert from 'node:assert/strict';
const out=process.argv[2] || '.', phase=process.argv[3] || 'apres';
const b=await launch(9476);
try {
 for(const mobile of [false,true]) {
  const name=mobile?'mobile':'bureau';
  const p=await newPage(b.port,mobile?{width:390,height:844,mobile}:{width:1440,height:900});
  const shot=async label=>{await sleep(250);await p.shot(`${out}/${phase}-${name}-${label}.png`);};
  await p.goto('http://127.0.0.1:8745/?t=sandbox-token',1600);
  assert.ok(await p.waitFor(`document.querySelector('#text')?.offsetWidth>0`));
  const question='Comment préparer la démonstration de vendredi ?';
  const answer=`Je commencerais par **un exemple concret** : une demande client, puis le devis obtenu à partir de cette demande.

### Déroulé proposé

| Étape | Durée |
| --- | --- |
| Montrer la demande initiale | 2 min |
| Préparer le devis | 5 min |
| Vérifier le résultat ensemble | 3 min |

Garde les dernières minutes pour les questions. Prévois aussi une copie du devis si la connexion tombe.`;
  await p.eval(`document.querySelector('#log').replaceChildren()`);
  await shot('vide');
  await p.eval(`addMessage('user',${JSON.stringify(question)});addMessage('assistant',${JSON.stringify(answer)});true`);
  await shot('fil');
  if(phase==='avant') continue;
  const check=async expr=>assert.ok(await p.waitFor(expr,5000),name+': '+expr);
  await check(`chatLog.scrollWidth<=chatLog.clientWidth && chatLog.clientWidth<=800 &&
    getComputedStyle(document.querySelector('.msg.assistant')).fontSize==='16px'`);
  const long='Un long paragraphe de contrôle. '.repeat(240)+'\n\n```\n'+'a'.repeat(160)+'\n```';
  await p.eval(`addMessage('assistant',${JSON.stringify(long)});chatLog.scrollTop=0`);
  await check(`!chatBottom.hidden && chatLog.scrollWidth<=chatLog.clientWidth`);
  await shot('remontee');
  await p.eval(`addMessage('assistant','Suite de la réponse');true`);
  assert.equal(await p.eval('chatLog.scrollTop'),0);
  await p.click('#chat-bottom');
  await check(`chatBottom.hidden && chatLog.scrollTop>0 && !!chatLog.querySelector("pre")`);
  await p.eval(`chatLog.replaceChildren()`);
  await p.click('.chat-start button');
  await check(`document.activeElement.id==='text' && !document.querySelector('#send').disabled`);
  const type=async value=>p.eval(`(()=>{const t=document.querySelector('#text');t.focus();t.value=${JSON.stringify(value)};t.dispatchEvent(new Event('input',{bubbles:true}))})()`);
  await type('/');
  await check(`!document.querySelector('#command-menu').hidden`);
  await type('lent Prépare une démonstration de dix minutes');
  const center=id=>p.eval(`(()=>{const r=document.querySelector('#${id}').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
  const send=await center('send');
  await p.click('#send');
  await check(`!!document.querySelector('.streaming') && !document.querySelector('#stop').hidden && !document.querySelector('#send').offsetWidth`);
  assert.deepEqual(await center('stop'),send);
  await check(`document.querySelector('.streaming')?.innerText.includes('Réponse')`);
  await shot('flux');
  await p.click('#stop');
  await check(`document.querySelector('#stop').hidden`);
  await p.eval(`(()=>{const dt=new DataTransfer();dt.items.add(new File(['Exemple'], 'devis.txt',{type:'text/plain'}));const f=document.querySelector('#filepick');f.files=dt.files;f.dispatchEvent(new Event('change'))})()`);
  await check(`document.querySelector('#attach-list').textContent.includes('devis.txt')`);
  await shot('piece');
  assert.deepEqual(p.consoleErrors(),[]);
  console.log('PASS',name,send);
  p.close();
 }
} finally { b.close(); }
