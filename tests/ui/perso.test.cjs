const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const N=require('../../apps/mission-control-web/navigation.js');
const WEB=path.join(__dirname,'../../apps/mission-control-web');
const read=f=>fs.readFileSync(path.join(WEB,f),'utf8');
test('sans accord du serveur, les écrans personnels sont refusés et retombent sur le chat',()=>{
  N.setPerso([]);
  for(const v of ['compta','pdca','pilotage'])assert.equal(N.pick(v),'chat',v);
  assert.ok(!N.all().includes('compta'));
});
test('un accord partiel n\'ouvre que les écrans accordés',()=>{
  N.setPerso(['pilotage']);
  assert.equal(N.pick('pilotage'),'pilotage');assert.equal(N.pick('compta'),'chat');assert.equal(N.pick('pdca'),'chat');
  N.setPerso(['compta','pdca','pilotage','inconnu','chat']);
  assert.deepEqual(N.all().filter(v=>N.PERSO.includes(v)).sort(),['compta','pdca','pilotage']);
  assert.equal(N.pick('inconnu'),'chat');
  N.setPerso(null);assert.equal(N.pick('compta'),'chat');
});
test('les onglets personnels sont cachés par défaut dans la page, groupe Cap, et Compta rangée sous Modules',()=>{
  const html=read('index.html');
  for(const v of ['pdca','pilotage','compta'])assert.match(html,new RegExp('<button class="tab" data-view="'+v+'" hidden>'),v);
  assert.match(html,/data-group="cap" hidden>Cap</);assert.match(html,/data-group="compta" hidden>Modules</);
  for(const id of ['view-pdca','view-pilotage','view-compta'])assert.match(html,new RegExp('id="'+id+'"[^>]*hidden'),id);
});
test('aucun style ni script en ligne, aucune ressource externe (CSP default-src self)',()=>{
  for(const f of ['index.html','compta-ui.js','pdca-ui.js','pilotage-ui.js']){
    const t=read(f);
    assert.ok(!/<script(?![^>]*\bsrc=)/.test(t),f+' : script en ligne');
    assert.ok(!/\sstyle="/.test(t),f+' : attribut style');
    assert.ok(!/https?:\/\/(?!www\.w3\.org)/.test(t.replace(/rel="noopener"/g,'')),f+' : adresse externe');
    assert.ok(!/\beval\(|new Function\(|\.innerHTML\s*=/.test(t),f+' : injection HTML');
  }
});
test('les trois écrans sont chargés avant app.js et rattachés aux chargeurs',()=>{
  const html=read('index.html'),app=read('app.js');
  assert.ok(html.indexOf('compta-ui.js')<html.indexOf('src="app.js"'));
  assert.match(app,/pdca: \(\) => PdcaUI\.load\(\)/);assert.match(app,/pilotage: \(\) => Cap\.load\(\)/);assert.match(app,/compta: \(\) => Compta\.load\(\)/);
});
test('Compta : zone « Devis préparés par l\'agent », validation par bouton humain, relecture automatique',()=>{
  const c=read('compta-ui.js');
  assert.match(c,/function aValider\(/);assert.match(c,/Devis préparés par l'agent/);
  assert.match(c,/post\("devis_valider"/);assert.match(c,/etat\.a_valider/);assert.match(c,/setInterval\(/);
  assert.doesNotMatch(c,/devis_vocal/,'le navigateur ne crée pas le devis : c\'est l\'agent');
});

test('Compta se range sous « Modules », après les modules branchés, et reste vide sans entreprise',()=>{
  const app=read('app.js'),c=read('compta-ui.js'),html=read('index.html');
  assert.doesNotMatch(html,/Comptabilité/);
  assert.match(app,/function placeCompta\(/);assert.match(app,/textContent === "Modules"/);
  assert.ok((app.match(/placeCompta\(\)/g)||[]).length>=4,'appelée après applyPerso et loadModules');
  assert.match(c,/Aucune entreprise n'est configurée/);assert.doesNotMatch(c,/lab3d/i);
});
