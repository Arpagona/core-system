// node --test tests/sunset_scene.test.mjs
// Le moteur, les maillages, projections, intersections et la boucle de la
// scène sont réels. Pas de navigateur, de rasterisation ni de transport.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import * as T from '../web/vendor/three.module.min.js';
import * as modele from '../web/sunset-directrice.js';

const script=readFileSync(new URL('../web/sunset3d.js',import.meta.url),'utf8')
  .replace("import('./vendor/three.module.min.js')",'moteur')
  .replace("import('./sunset-directrice.js')",'Promise.resolve(window.modele)');
const temps='2027-01-01T14:35:12Z';
const ids=['reception','poste-1','poste-2','poste-3','poste-4','technique'];
const source={ok:true,monde:'reel',fictif:false,board:'gona',temps,hors_scene:[],
  compteurs:{atoi:0,blocages:0,resultats:0,production:6},
  gona:{nom:'GONA',envoi:false,role:'Direction',note:'',fil:[]},
  postes:ids.map(id=>({id,nom:id,zone:'production',mission:{titre:id,ref:'test/'+id,
    responsable:'Exemple',etat:'En cours',etat_code:'en_cours',echange:[]}}))};
const agent=(id,poste=null)=>({id,nom:'Agent '+id,source:'worker',modele_observe:false,poste,
  mission:poste ? {ref:'test/'+poste,titre:'Tâche '+id} : null,activite:{at:temps,genre:'battement'},
  blocage:null,etat:null,progression:null});
const A=agent('A','poste-1'),B=agent('B','poste-2');
const lots=(agents,tronque=0)=>({...source,agents,total:agents.length+tronque,tronque});
const tick=()=>new Promise(r=>setImmediate(r));
const arr=v=>[v.x,v.y,v.z];

async function banc(w,h,reduit=false,liste=[A,B],init=[]) {
  let ms=0, seq=0, scene, camera, donnees=lots(liste), timer=0;
  const elements=new Map(), ecouteurs={}, frames=new Map(), intervalles=new Map();
  class Element {
    constructor(id='') {
      this.id=id;
      this.children=[];
      this.dataset={};
      this.classList={toggle(){}};
      this.textContent='';
      this.style={};
      this.scrollTop=0;
      this.hidden=id==='fiche';
      this.isConnected=true;
      this.clientWidth=w;
      this.clientHeight=h;
    }
    getBoundingClientRect(){
      const plein=['scene3d','bulles'].includes(this.id);
      return {x:0,y:0,left:0,top:0,width:plein?w:0,height:plein?h:0,right:w,bottom:h};
    }
    getContext(){
      const gradient=()=>({addColorStop(){}});
      return this.ctx ??= new Proxy({createLinearGradient:gradient,createRadialGradient:gradient,
        textes:[],fillRect(x,y){if (!x&&!y) this.textes=[]},fillText(s){this.textes.push(s)}},
        {get:(obj,k)=>obj[k]??(()=>{})});
    }
    focus(){doc.activeElement=this}
    setPointerCapture(){}
    setAttribute(k,v){this[k]=v}
    append(...x){this.children.push(...x)}
    remove(){this.isConnected=false}
    replaceChildren(){this.children.forEach(c=>c.remove());this.children=[]}
    contains(el){return this.children.includes(el)}
    closest(){return this}
    querySelector(s){
      return this.children.find(e=>'.'+e.className===s || s==='[data-actif="'+e.dataset.actif+'"]');
    }
  }
  function $(id){
    if (!elements.has(id)) elements.set(id,new Element(id));
    return elements.get(id);
  }
  const doc={body:$('body'),activeElement:$('scene3d'),getElementById:$,querySelector:$,
    querySelectorAll:()=>[],addEventListener(){},createElement:()=>new Element(),
    elementFromPoint:()=>$('scene3d')};
  const pref={matches:reduit,addEventListener(k,f){this[k]=f}};
  const origine='https://test.invalid';
  const moteur={...T,WebGLRenderer:class {
    shadowMap={};
    setSize(width,height){Object.assign($('scene3d'),{width,height})}
    render(s,c){scene=s;camera=c;s.updateMatrixWorld();c.updateMatrixWorld()}
  }};
  const contexte={document:doc,innerWidth:w,innerHeight:h,performance:{now:()=>ms},
    location:{search:'?monde=reel&tv=0',origin:origine},modele,moteur,matchMedia:()=>pref,
    Date:class extends Date {static now(){return 1e9+ms}},CSS:{escape:s=>s},AbortController,URLSearchParams,ResizeObserver:class{observe(){}},
    parent:{},addEventListener(k,f){ecouteurs[k]=f},
    requestAnimationFrame(f){frames.set(++timer,f);return timer},cancelAnimationFrame:i=>frames.delete(i),
    setTimeout(){return 1},clearTimeout(){},setInterval(f,d){intervalles.set(d,f)},clearInterval(){},
    async fetch(url){
      const d=url.includes('/agents?')?donnees:source;
      return {status:d?200:503,json:async()=>structuredClone(d)};
    }};
  contexte.window=contexte;
  const avant=globalThis.matchMedia;
  globalThis.matchMedia=()=>pref;
  try {
    const chargement=runInNewContext(script,contexte);
    for(const paquet of init) {
      ecouteurs.message({source:contexte.parent,origin:origine,data:{type:'sunset:voix',seq:++seq,...paquet}});
    }
    await chargement;
    await tick();
  }
  finally {if (avant) globalThis.matchMedia=avant;else delete globalThis.matchMedia}
  const api=contexte.__sunset3d;
  assert.equal(api.etat().directrice,true);
  assert.equal(api.collision,false);
  return {api,scene,camera,$,pref,doc,etat:api.etat,
    avancer(delta){
      ms+=delta;
      for(const [id,f] of [...frames]){frames.delete(id);f(ms)}
      if(!pref.matches) intervalles.get(1000/30)?.();
    },
    perimer(){ms+=31000;intervalles.get(1000)()},
    async flux(d){donnees=d;intervalles.get(3000)();await tick()},
    voix(data,origin=origine){
      ecouteurs.message({source:contexte.parent,origin,data:{type:'sunset:voix',seq:++seq,
        appel:true,etat:'écoute',ouverture:0,consultation:false,tour:1,...data}});
    },
    clic(id){
      const point=api.ecran(id);
      assert.ok(point,id);
      const e={pointerId:1,clientX:point.x,clientY:point.y};
      $('scene3d').onpointerdown(e);
      $('scene3d').onpointerup(e);
    }};
}

for(const [w,h] of [[1440,740],[390,496],[844,260]]) {
  test(w+' · deux dalles, deux fiches, Retour au cadrage et au focus',async()=>{
    const b=await banc(w,h);
    b.avancer(5000);
    const avant=b.etat();
    for(const a of [A,B]){
      b.clic('actif:'+a.id);
      b.avancer(800);
      assert.equal(b.etat().selection,'actif:'+a.id);
      assert.equal(b.$('titre').textContent,a.nom);
      assert.ok(b.api.visible('actif:'+a.id));
      assert.ok(b.api.visible(a.poste),a.poste);
      b.api.fermer();
      assert.deepEqual(b.etat().camera,avant.camera);
      assert.deepEqual(b.etat().cible,avant.cible);
      assert.equal(b.doc.activeElement,b.$('scene3d'));
    }
  });
  test(w+' · arrivée, appel, consultation, reprise, interruption et dossier',async()=>{
    const b=await banc(w,h);
    const g=b.scene.getObjectByName('GONA');
    assert.equal(b.etat().jeu.assise,0);
    b.avancer(2000);
    assert.ok(g.position.x<0 && g.position.x>-2.15);
    b.avancer(1970);
    const pieds=[];
    g.traverse(o=>{if(o.name==='Appui') pieds.push(o)});
    assert.ok(b.etat().jeu.assise>0 && b.etat().jeu.assise<1);
    assert.ok(pieds.every(p=>p.position.y<.001));
    b.avancer(1030);
    assert.equal(b.etat().jeu.assise,1);
    b.api.selectionner('poste-1');b.avancer(800);
    b.$('fiche').scrollTop=114;
    const avant=b.etat();
    b.voix({},'https://autre.invalid');
    assert.ok(!b.etat().planAppel);
    b.voix({});b.avancer(1250);
    const plan=b.etat();
    assert.ok(plan.planAppel);
    assert.equal(plan.approche,null);
    const tete=g.getObjectByName('Tête');
    const bouche=g.getObjectByName('Lèvres · arc de Cupidon');
    const moniteur=b.scene.getObjectByName('Moniteur · bureau');
    const coin=moniteur.localToWorld(new T.Vector3(-.5,.5,.5)).project(b.camera);
    assert.ok(coin.x>.2 && coin.x<1 && Math.abs(coin.y)<.8,JSON.stringify(coin));
    const cadre=()=>{
      for(const y of [145,0,-61]){
        const v=tete.localToWorld(new T.Vector3(0,y,85)).project(b.camera);
        assert.ok(v.x<coin.x && Math.abs(v.x)<.65 && v.y>-.36 && v.y<.94,JSON.stringify(v));
      }
    };
    cadre();
    b.voix({etat:'reflexion'});b.avancer(1100);
    assert.equal(b.etat().jeu.nuque,0);
    b.voix({consultation:'true'});b.voix({consultation:true,tour:1.2});
    assert.ok(!b.etat().voix.consultation);
    b.voix({etat:'reflexion',consultation:true});
    b.avancer(85);
    assert.equal(b.etat().jeu.yeux,1);
    assert.equal(b.etat().jeu.nuque,0);
    b.avancer(105);
    assert.ok(b.etat().jeu.nuque>0);
    assert.equal(b.etat().jeu.torsion,0);
    b.avancer(2810);
    assert.equal(b.etat().jeu.main,1);
    const souris=b.scene.getObjectByName('Souris');
    const main=g.getObjectByName('Main · souris'), v=new T.Vector3();
    let distance=Infinity;
    for(let i=0;i<main.geometry.attributes.position.count;i++){
      main.getVertexPosition(i,v).applyMatrix4(main.matrixWorld);
      distance=Math.min(distance,souris.worldToLocal(v).length());
    }
    assert.ok(distance>=.5 && distance<.56,'contact main et souris');
    cadre();
    b.voix({etat:'parole',ouverture:.8});b.avancer(30);
    assert.equal(bouche.morphTargetInfluences[0],.8);
    assert.equal(b.etat().jeu.yeux,0);
    b.voix({tour:2});
    assert.equal(bouche.morphTargetInfluences[0],0);
    b.voix({consultation:true});b.voix({etat:'parole',ouverture:1});b.avancer(1000);
    assert.equal(bouche.morphTargetInfluences[0],0);
    assert.equal(b.etat().jeu.nuque,0);
    assert.deepEqual(b.etat().camera,plan.camera);
    b.voix({tour:2,appel:false});
    assert.deepEqual(b.etat().camera,avant.camera);
    assert.deepEqual(b.etat().cible,avant.cible);
    assert.equal(b.$('fiche').scrollTop,114);
    assert.equal(b.etat().refVue,avant.refVue);
    assert.equal(b.etat().jeu.assise,1);
  });
}

test('DOCK · prise, ordre stable, panne, troncature, reprise et fin exhaustive',async()=>{
  const b=await banc(1440,740);
  const dock=id=>b.etat().docks.find(t=>t.id===id);
  const dalle=id=>b.scene.getObjectByName('Dalle · actif:'+id);
  const texture=dalle('A').material.map;
  const texte=()=>texture.image.getContext('2d').textes.join(' ');
  assert.equal(dock('A').etat,'yeux');
  const debut=dock('A').position.z;
  b.avancer(970);
  assert.ok(dock('A').position.z<debut && dock('A').prise>0 && dock('A').prise<1);
  assert.equal(dock('A').trace,false);
  b.avancer(500);
  assert.equal(dock('A').prise,1);
  assert.equal(dock('A').trace,true);
  assert.match(texte(),/Tâche A battement du worker/);
  assert.doesNotMatch(texte(),/%/);
  const position=dock('A').position, version=texture.version;
  await b.flux(lots([B,A]));
  assert.deepEqual(dock('A').position,position);
  assert.equal(dalle('A').material.map,texture);
  assert.equal(texture.version,version);
  const bloque={...A,blocage:{cause:'Pièce absente'},progression:{faites:2,total:3,pct:67}};
  await b.flux(lots([B,bloque]));
  assert.equal(dock('A').etat,'bloque');
  assert.equal(dock('A').trace,false);
  assert.ok(texture.version>version);
  assert.match(texte(),/BLOQUÉ 67 % .*Pièce absente/);
  assert.equal(dock('B').trace,true);
  await b.flux(null);
  assert.match(texte(),/INCONNU .*01\/01 14:35:12/);
  assert.doesNotMatch(texte(),/%/);
  assert.ok(b.etat().docks.every(t=>!t.trace && t.etat==='inconnu' && t.prise===1));
  b.perimer();
  assert.equal(b.etat().actifs.length,0);
  assert.equal(dock('A').etat,'inconnu');
  await b.flux(lots([B],1));
  assert.deepEqual(dock('A').position,position);
  assert.ok(b.etat().docks.every(t=>!t.trace && t.etat==='inconnu'));
  await b.flux(lots([B]));
  assert.equal(dock('A').etat,'yeux');
  assert.equal(dock('B').trace,true);
  let libere=0;
  texture.addEventListener('dispose',()=>libere++);
  b.avancer(160);
  assert.ok(dock('A').prise>0 && dock('A').prise<1);
  b.avancer(300);
  assert.equal(libere,1);
  assert.equal(dalle('A'),undefined);
  await b.flux(lots([]));
  b.avancer(500);
  assert.equal(b.etat().docks.length,0);
});

test('Neuf sans poste, deux sur le même poste, une référence incohérente',async()=>{
  const libres=Array.from({length:9},(_,i)=>agent('libre-'+i));
  const liste=[...libres,A,agent('C',A.poste),{...B,mission:A.mission}];
  const b=await banc(1440,740,true,liste);
  const positions=()=>Object.fromEntries(b.etat().docks.map(t=>[t.id,arr(t.position)]));
  const avant=positions();
  assert.equal(new Set(Object.values(avant).map(p=>p.join())).size,12);
  assert.equal(b.etat().docks.filter(t=>t.trace).length,2);
  assert.equal(b.etat().docks.find(t=>t.id==='B').poste,null);
  await b.flux(lots([...liste].reverse()));
  assert.deepEqual(positions(),avant);
  for (const a of libres) {
    b.$('liste').onclick();
    b.$('contenu').querySelector('[data-actif="'+a.id+'"]').onclick();
    assert.equal(b.$('titre').textContent,a.nom);
    b.api.fermer();
  }
});

test('Mouvement réduit · pose et cadrage directs, parole, retour sans délai',async()=>{
  const b=await banc(390,496,true);
  assert.equal(b.etat().jeu.assise,1);
  assert.equal(b.etat().docks[0].prise,1);
  b.voix({});
  const plan=b.etat();
  assert.equal(plan.approche,null);
  b.voix({etat:'reflexion',consultation:true});
  assert.equal(b.etat().jeu.nuque,1);
  b.voix({etat:'reflexion'});
  assert.equal(b.etat().jeu.nuque,0);
  assert.deepEqual(b.etat().camera,plan.camera);
  b.voix({etat:'parole',ouverture:.65});
  const levres=b.scene.getObjectByName('Lèvres · arc de Cupidon');
  assert.equal(levres.morphTargetInfluences[0],.65);
  b.voix({appel:false});
  assert.equal(levres.morphTargetInfluences[0],0);
  b.voix({etat:'parole',ouverture:1});
  assert.equal(b.etat().planAppel,false);
});

test('Appel immédiat, geste manuel en cours de trajet, aucune reprise automatique',async()=>{
  const b=await banc(844,260);
  b.voix({});
  assert.equal(b.etat().jeu.assise,1);
  b.avancer(410);
  const toile=b.$('scene3d');
  toile.onpointerdown({pointerId:1,clientX:240,clientY:120});
  assert.equal(b.etat().approche,null);
  toile.onpointermove({pointerId:1,clientX:250,clientY:120});
  const position=b.etat().camera;
  b.voix({consultation:true,etat:'reflexion'});
  b.avancer(1600);
  assert.deepEqual(b.etat().camera,position);
  assert.equal(b.etat().planAppel,false);
  assert.equal(b.etat().jeu.assise,1);
});

test('Silhouette · tête V1, mains au-dessus du chant et pieds fixes en conversation',()=>{
  const g=modele.directrice(T);
  for (const [piece,n] of [['Visage · mandibule',9256],['Lèvres · arc de Cupidon',980],
    ['Yeux · gris-vert',814],['Paupières',1332],['Argent · demi-attache',10720]]) {
    assert.equal(g.getObjectByName(piece).geometry.attributes.position.count,n,piece);
  }
  const mains=[], pieds=[];
  g.traverse(o=>{
    if (o.isMesh && /Main ·|Poignet de veste/.test(o.name)) mains.push(o);
    if (o.name==='Appui') pieds.push(o);
  });
  assert.equal(mains.length,4);
  assert.equal(pieds.length,2);
  const p=new T.Vector3();
  for(let i=0;i<=100;i++){
    g.userData.animer(.1,{assise:i/100});
    g.updateMatrixWorld();
    for(const m of mains){
      for(let j=0;j<m.geometry.attributes.position.count;j++){
        m.getVertexPosition(j,p).applyMatrix4(m.matrixWorld);
        // Secteur elliptique du bureau, repère local de la mezzanine.
        if (p.z>.27+.193*Math.abs(p.x)) assert.ok(p.y>.724 || p.y<.656,'assise '+i);
      }
    }
  }
  const appuis=()=>pieds.map(o=>o.getWorldPosition(p).toArray());
  const avant=appuis();
  for(const [t,etat] of [[1,'écoute'],[2,'reflexion'],[3,'reflexion'],[4,'parole']]){
    g.userData.animer(t,{appel:true,tour:1,assise:1,etat,consultation:etat==='reflexion',ouverture:.8});
    assert.deepEqual(appuis(),avant);
    assert.equal(g.getObjectByName('Lèvres · arc de Cupidon').morphTargetInfluences[0],etat==='parole' ? .8 : 0);
  }
});

test('Chargement · écoute immédiate, seul le dernier état valide du tour est retenu',async()=>{
  const question={appel:true,ouverture:0,etat:'écoute',tour:3,consultation:false};
  const b=await banc(390,496,false,[],[
    {...question,tour:2,etat:'reflexion',consultation:true},
    question,
    {...question,tour:2,etat:'parole',ouverture:.8},
    {...question,consultation:1}
  ]);
  assert.equal(b.etat().voix.tour,3);
  assert.equal(b.etat().voix.etat,'écoute');
  assert.equal(b.etat().jeu.assise,1);
  assert.equal(b.etat().jeu.lecture,false);
  b.avancer(2000);
  assert.equal(b.etat().planAppel,true);
  assert.equal(b.scene.getObjectByName('Lèvres · arc de Cupidon').morphTargetInfluences[0],0);
});

test('V1 · sans signal enrichi, une pause ne déclenche jamais une consultation',async()=>{
  const b=await banc(1440,740);
  const ancien={consultation:undefined,tour:undefined};
  b.voix({...ancien,etat:'reflexion'});
  b.avancer(3000);
  assert.equal(b.etat().jeu.lecture,false);
  assert.equal(b.etat().jeu.nuque,0);
  b.voix({...ancien,etat:'parole',ouverture:.5});
  assert.equal(b.scene.getObjectByName('Lèvres · arc de Cupidon').morphTargetInfluences[0],.5);
  b.voix({...ancien,appel:false});
  assert.equal(b.etat().planAppel,false);
});

test('Hermès · visée sur la face de la dalle, dégagement et retour après consultation',async()=>{
  const b=await banc(1440,740);
  b.voix({});
  b.avancer(1300);
  const objet=nom=>b.scene.getObjectByName(nom);
  const tete=objet('Tête'), buste=objet('Buste'), dalle=objet('Hermès · dalle');
  const iris=objet('Yeux · gris-vert').material.map.offset;
  const epaules=buste.children.filter(o=>o.name==='Épaule');
  const position=o=>o.getWorldPosition(new T.Vector3());
  const axe=()=>tete.getWorldDirection(new T.Vector3());
  const faceUtilisateur=()=>assert.ok(axe().angleTo(position(b.camera).sub(position(tete)))<.01);
  const plan=b.camera.matrixWorld.clone();
  function verifierLecture(){
    const rayon=new T.Raycaster(tete.localToWorld(new T.Vector3(0,0,80)),axe());
    const [impact]=rayon.intersectObject(dalle);
    assert.ok(impact,'le visage vise la dalle');
    const p=dalle.worldToLocal(impact.point);
    assert.ok(p.distanceTo(new T.Vector3(0,0,-.5))<.01,'centre de la face côté fauteuil');
    assert.ok(iris.length()<.001,'iris recentrés après le balayage');
    assert.ok(b.camera.matrixWorld.equals(plan));
  }
  const blazer=objet('Blazer · coupe croisée'), dossier=objet('Dossier · fauteuil');
  const centreBureau=position(objet('mezzanine-bureau'));
  const moniteur=objet('Moniteur · bureau');
  const mains=[];
  b.scene.traverse(o=>{if(/Main ·|Poignet de veste/.test(o.name)) mains.push(o)});
  function verifierDegagement(){
    const p=new T.Vector3();
    const inverse=dossier.matrixWorld.clone().invert().multiply(blazer.matrixWorld);
    for(let i=0;i<blazer.geometry.attributes.position.count;i++){
      blazer.getVertexPosition(i,p).applyMatrix4(inverse);
      assert.ok(p.lengthSq()>.25,'blazer hors du dossier');
    }
    const versEcran=moniteur.matrixWorld.clone().invert();
    const q=new T.Vector3();
    for(const m of mains){
      for(let i=0;i<m.geometry.attributes.position.count;i++){
        m.getVertexPosition(i,p).applyMatrix4(m.matrixWorld);
        q.copy(p).applyMatrix4(versEcran);
        // Le verre dépasse de 3 mm la face avant du boîtier de 32 mm.
        assert.ok(q.z<-.6 || Math.abs(q.x)>.5 || Math.abs(q.y)>.5,'main hors du moniteur');
        p.sub(centreBureau);
        if(p.z>.193*Math.abs(p.x)) assert.ok(p.y>.034,'main au-dessus du plateau');
      }
    }
  }
  faceUtilisateur();
  b.voix({etat:'reflexion',attente:true});
  b.avancer(1800);
  verifierLecture();
  assert.ok(dossier.parent.rotation.y > .45);
  assert.ok(buste.getWorldDirection(new T.Vector3()).x > .5);
  b.voix({etat:'parole',ouverture:.8});b.avancer(900);
  assert.equal(dossier.parent.rotation.y,0);
  faceUtilisateur();
  b.voix({etat:'reflexion',consultation:true});
  b.avancer(90);
  assert.ok(iris.x<-.05 && iris.y>.05,'les yeux partent en premier');
  for(let i=0;i<16;i++){b.avancer(50);verifierDegagement()}
  b.avancer(1000);
  verifierLecture();
  assert.ok(position(epaules[0]).z-position(epaules[1]).z>.08);
  const cap=buste.rotation.y;
  // Changer le parent de la dalle dans les trois axes démasque une pose figée.
  dalle.parent.position.add(new T.Vector3(-.15,.095,.08));
  dalle.parent.rotation.y-=.24;
  b.avancer(50);
  verifierLecture();
  assert.ok(buste.rotation.y<cap-.05);
  b.voix({etat:'parole',ouverture:.7});
  for(let i=0;i<14;i++){b.avancer(50);verifierDegagement()}
  faceUtilisateur();
  assert.ok(Math.abs(buste.rotation.y)<.015);
  b.voix({etat:'reflexion',consultation:true});
  b.avancer(800);
  b.voix({tour:2});
  b.avancer(700);
  faceUtilisateur();
  b.voix({tour:2,etat:'reflexion',consultation:true});
  b.avancer(800);
  b.voix({tour:2,appel:false});
  b.avancer(700);
  assert.ok(Math.abs(buste.rotation.y)<.015);
  faceUtilisateur();
});
