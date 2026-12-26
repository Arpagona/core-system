// Banc fermé, aucun accès à la passerelle ou au dossier des décisions. Node 22 + Chrome.
import {chromium} from 'playwright-core';
import {setTimeout as sleep} from 'node:timers/promises';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
const web=f=>readFileSync(new URL('../../web/'+f,import.meta.url),'utf8');
const page=`<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><style>${['style.css','alpha.css','pdca.css','task-tracking.css'].map(web).join('\n')}</style>
<section id=view-pdca><div id=pdca-root></div></section><script>${web('task-tracking.js')}</script><script>${web('pdca-ui.js')}</script><script>
const choices=[{id:'oui',label:'Valider : lancer la préparation',reco:true},{id:'non',label:'Pas maintenant : ne rien installer'},{id:'autre',label:'Préciser',other:true}];
let calls=[],audio=0,items=['Lire le dossier ?','Accepter le devis de 40 € ?'].map((question,i)=>({set:'essai',id:'q'+i,question,choices,titre:'Décision — t_00000000',aide:'Voir reports/essai.pdf'}));
window.fetch=async path=>{if(path==='/api/voice/transcribe')audio++;return Response.json(path==='/api/qcm'?{items,lots:[]}:{text:'dictée témoin'})};
async function api(path,body){calls.push([path,body]);items=items.filter(c=>c.id!==body.item);return {reprise:{etat:'faite',msg:'Essai repris.'}}}
PdcaUI._set({gestes:{groupes:[]},domaines:{}},null,{items:[]},{items,lots:[]});PdcaUI.render();
</script>`;
const server=createServer((req,res)=>{res.setHeader('content-type','text/html');res.end(page)});
await new Promise(ok=>server.listen(0,'127.0.0.1',ok));
const b=await chromium.launch({channel:'chrome',args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
try {
 const p=await b.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,permissions:['microphone']});
 const errors=[];p.on('pageerror',err=>errors.push(err.message));
 const key=k=>p.keyboard.press(k);
 const tap=sel=>p.locator(sel).first().tap({timeout:3000});
 await p.goto('http://127.0.0.1:'+server.address().port);
 assert.deepEqual(errors,[]);
 assert.equal(await p.evaluate(`document.querySelector('article').dataset.item`),'q1');
 assert.ok(await p.evaluate(`document.querySelector('article a').href.includes('/api/file?') && !/PDCA|t_00000000/.test(document.body.innerText)`));
 assert.equal(await p.locator('article').count(),1);
 assert.equal(await p.locator('.at-row').count(),1);
 await tap('.at-row');assert.equal(await p.locator('article').getAttribute('data-item'),'q0');
 await key('k');await key('j');assert.equal(await p.evaluate('document.activeElement.dataset.item'),'q0');await key('k');
 for(let n=0;n<10&&!await p.evaluate(`document.activeElement.matches('.reco')`);n++)await key('Tab');
 await key('Enter');assert.ok(await p.evaluate(`!!document.querySelector('.at-undo')`));await key('Escape');
 await tap('article [data-choice=non]');assert.match(await p.locator('.at-undo').innerText(),/Refuser : ne rien installer/);
 await tap('.at-row');assert.equal(await p.locator('.at-undo').count(),0);await tap('.at-row');
 await key('/');assert.equal(await p.evaluate('document.activeElement.type'),'search');
 await tap('article .at-foot button');await p.evaluate(`document.querySelector('input[type=date]').value='2099-01-01'`);await tap('article .at-picker button');
 assert.equal(await p.evaluate(`document.querySelector('article').dataset.item`),'q0');await tap('.at-main > button');await tap('article .at-foot button');
 await tap('article [data-choice=autre]');await tap('article form button:last-child');await sleep(500);
 assert.ok(await p.evaluate(`document.querySelector('article form [type=submit]').disabled`));
 await p.evaluate(`document.getElementById('view-pdca').hidden=true`);await sleep(350);assert.equal(await p.evaluate('audio'),0);
 await p.evaluate(`document.getElementById('view-pdca').hidden=false`);await tap('article form button:last-child');await sleep(450);await tap('article form button:last-child');
 assert.ok(await p.waitForFunction(`document.querySelector('textarea').value==='dictée témoin'`,null,{timeout:2000}));
 await tap('article form button[type=submit]');assert.equal(await p.evaluate('calls.length'),0);
 assert.ok(await p.waitForFunction(`document.body.innerText.includes('Essai repris.')`,null,{timeout:5500}));
 assert.deepEqual(await p.evaluate('calls'),[['/api/qcm/answer',{set:'essai',item:'q1',choice:'autre',other:'dictée témoin'}]]);
 assert.deepEqual(errors,[]);console.log('PASS priorité, documents, clavier, annulation, tactile, report, micro annulé, dictée relue, réponse unique et suite');await p.close();
} finally {await b.close();server.close()}