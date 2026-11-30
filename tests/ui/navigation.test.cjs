const {test}=require('node:test'),assert=require('node:assert/strict'),N=require('../../apps/mission-control-web/navigation.js');
function store(v){const m=new Map();return{getItem:k=>m.has(k)?m.get(k):null,setItem:(k,x)=>m.set(k,String(x))};}
test('chaque rubrique a sa page, paramètres incluse',()=>{for(const v of ['chat','kanban','missions','drafts','engagements','audit','settings'])assert.equal(N.pick(v),v);});
test('une valeur inconnue ne casse pas l’accueil',()=>{assert.equal(N.pick('inconnu'),'chat');assert.equal(N.pick(null),'chat');});
test('la dernière page est retrouvée, le stockage cassé retombe sur le chat',()=>{const s=store();N.remember(s,'kanban');assert.equal(N.restore(s),'kanban');assert.equal(N.restore({getItem(){throw new Error('privé')}}),'chat');});
test('la densité se limite à deux valeurs',()=>{assert.equal(N.density('compact'),'compact');assert.equal(N.density('xxl'),'confort');assert.equal(N.densityClass(undefined),'densite-confort');});
