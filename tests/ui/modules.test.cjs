// Prise à modules côté écran (docs/MODULES.md) : sans module, la navigation est celle du noyau.
const {test}=require('node:test'),assert=require('node:assert/strict'),N=require('../../apps/mission-control-web/navigation.js');
const BASE=['chat','kanban','missions','tasks','reports','relances','memoire','drafts','engagements','audit','settings'];
const bon=(id,extra={})=>Object.assign({id,statut:'actif',titre:id.toUpperCase(),groupe:'Modules',ordre:100,ecran:'/modules/'+id+'/index.html'},extra);

test('sans module : les 11 écrans du noyau, dans le même ordre',()=>{
  N.setModules([]);
  assert.deepEqual(N.VIEWS,BASE);
  assert.deepEqual(N.all(),BASE);
  assert.deepEqual(N.fromModules([]),[]);
  assert.deepEqual(N.fromModules(undefined),[]);
  assert.equal(N.pick('module-bonjour'),'chat');
});

test('un module actif ajoute son écran après ceux du noyau',()=>{
  const e=N.fromModules([bon('bonjour',{titre:'Bonjour'})]);
  assert.deepEqual(e,[{view:'module-bonjour',id:'bonjour',titre:'Bonjour',groupe:'Modules',ecran:'/modules/bonjour/index.html'}]);
  N.setModules(e);
  assert.deepEqual(N.all(),BASE.concat(['module-bonjour']));
  assert.equal(N.pick('module-bonjour'),'module-bonjour');
  N.setModules([]);
  assert.equal(N.pick('module-bonjour'),'chat');
});

test('les modules douteux sont écartés, les bons restent',()=>{
  const e=N.fromModules([
    {id:'casse',statut:'ignore',raison:'module.json illisible'},
    bon('kanban'),                                   // nom d'un écran du noyau
    bon('Majuscule'),
    bon('sans-titre',{titre:'  '}),
    bon('ailleurs',{ecran:'https://exemple.invalid/x.html'}),
    bon('voisin',{ecran:'/modules/autre/index.html'}),
    null,'texte',
    bon('double'),bon('double'),
    bon('ductia',{titre:'Ductia',groupe:'Bureau d’études'}),
  ]);
  assert.deepEqual(e.map(x=>x.id),['double','ductia']);
  assert.equal(e[1].groupe,'Bureau d’études');
});

test('le dernier écran retenu reste valable si son module est toujours là',()=>{
  const m=new Map(),s={getItem:k=>m.has(k)?m.get(k):null,setItem:(k,x)=>m.set(k,String(x))};
  N.setModules(N.fromModules([bon('bonjour')]));
  N.remember(s,'module-bonjour');
  assert.equal(N.restore(s),'module-bonjour');
  N.setModules([]);                                   // module débranché : retour à la conversation
  assert.equal(N.restore(s),'chat');
});
