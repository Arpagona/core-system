'use strict';

(async function sunset() {
  // Mètres, Y vertical, Z positif vers le patio.
  const demiLargeur = 11, fond = -7, avant = 7, seuil = 2, passage = 1.21, etage = 3;
  const postes = {
    reception: [-7, 5], 'poste-1': [-2.4, -1.5], 'poste-2': [-5, -1.5],
    'poste-3': [2.4, -1.5], 'poste-4': [5, -1.5], technique: [8.6, -4]
  };
  const $ = id => document.getElementById(id);
  const canvas = $('scene3d'), status = document.querySelector('[role=status]');
  const reduit = matchMedia('(prefers-reduced-motion: reduce)');
  let T, renderer, demo;
  try {
    const test = document.createElement('canvas');
    if (!(test.getContext('webgl2') || test.getContext('webgl'))) throw Error();
    T = await import('./vendor/three.module.min.js');
    renderer = new T.WebGLRenderer({canvas, alpha:true, antialias:true});
  } catch {
    location.replace('/atelier?vue=sunset&monde=demo');
    return;
  }
  try {
    const res = await fetch('/api/atelier/sunset3d/demo');
    if (res.status !== 200) throw Error();
    demo = await res.json();
    if (demo?.fictif!==true || !demo.ok || demo.gona?.envoi!==false ||
        !demo.compteurs || !Array.isArray(demo.postes) || demo.postes.length!==6 ||
        !Object.keys(postes).every(id=>demo.postes.some(p=>p.id===id && p.mission))) throw Error();
  } catch {
    status.textContent = 'Démo fictive indisponible · utilisez le lien Vue légère';
    return;
  }

  const scene = new T.Scene(), camera = new T.PerspectiveCamera(46, 1, .04, 150);
  const vec = (...args) => new T.Vector3(...args);
  const soleil = new T.DirectionalLight(0xffdfbf, 2.15);
  soleil.position.set(-9, 12, 7);
  scene.add(soleil, new T.HemisphereLight(0xfffaff, 0xb9aebe, 1.65));
  renderer.shadowMap.enabled = true;
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(1024, 1024);
  Object.assign(soleil.shadow.camera, {left:-15, right:15, top:15, bottom:-15, near:.1, far:40});
  soleil.shadow.normalBias = .025;

  const pierre = 0xe6e5e3, sol = 0xc6c5c4, metal = 0x838388, encre = 0x34343b;
  const vitrage = 0xc3deec;
  const cube = new T.BoxGeometry(), obstacles = [], cibles = [];
  function bloc(x,y,z,w,h,d,c, {id, verre=0, parent=scene, solide=true} = {}) {
    const mesh = new T.Mesh(cube, new T.MeshStandardMaterial({
      color:c, transparent:!!verre, opacity:verre || 1, depthWrite:!verre
    }));
    mesh.position.set(x,y,z);
    mesh.scale.set(w,h,d);
    mesh.castShadow = mesh.receiveShadow = !verre;
    parent.add(mesh);
    if (id) {
      mesh.userData.id = id;
      cibles.push(mesh);
    }
    if (parent === scene && solide) obstacles.push({x,y,z,w,h,d});
    return mesh;
  }
  const largeur = demiLargeur*2;
  bloc(0,-.2,0,largeur,.4,avant-fond,sol,{solide:false});
  bloc(0,1.35,fond,largeur,2.7,.18,pierre);
  bloc(-demiLargeur,1.35,0,.18,2.7,avant-fond,pierre);
  bloc(demiLargeur,1.35,(seuil+fond)/2,.18,2.7,seuil-fond,pierre);
  // Le portique prolonge l’aile ouest devant la baie, en retour sur le patio.
  bloc(-7.3,2.85,avant,7.4,.15,.25,pierre);
  bloc(-3.6,2.85,(avant+seuil)/2,.25,.15,avant-seuil,pierre);
  bloc(-3.6,1.4,avant,.18,2.8,.18,metal);
  // Dalles de circulation et bassin du patio.
  for (let z=avant-1; z>fond; z-=2) bloc(0,.01,z,2.6,.02,1.94,pierre,{solide:false});
  bloc(6.6,.09,4.6,7.6,.18,3.8,pierre);
  bloc(6.6,.19,4.6,7.1,.04,3.3,metal);
  bloc(6.6,.23,4.6,7.1,.04,3.3,pierre,{verre:.22});
  const vantaux = [];
  bloc(0,.022,seuil,2*passage,.004,.30,metal,{solide:false});
  bloc(0,.028,seuil,2*passage,.012,.25,0xffffff,{solide:false});
  bloc(0,2.525,seuil,2*passage,.55,.07,vitrage,{verre:.42});
  bloc(0,2.25,seuil,2*passage,.1,.12,metal);
  for (const signe of [-1,1]) {
    const l = demiLargeur-passage;
    bloc(signe*(passage+l/2),1.4,seuil,l,2.8,.07,vitrage,{verre:.42});
    for (let i=0; i<=3; i++) bloc(signe*(passage+l*i/3),1.4,seuil,.12,2.8,.12,metal);

    const parent = new T.Group(), w = passage-.06;
    parent.position.set(signe*w,0,seuil);
    parent.rotation.y = signe*T.MathUtils.degToRad(83);
    scene.add(parent);
    const milieu = -signe*w/2;
    bloc(milieu,1.12,0,w-.1,2.06,.035,vitrage,{parent,verre:.42});
    for (const y of [.065,2.175]) bloc(milieu,y,0,w,.05,.06,metal,{parent});
    for (const x of [.025,w-.025]) bloc(-signe*x,1.12,0,.05,2.06,.06,metal,{parent});
    const poignee = -signe*(w-.14);
    for (const y of [.82,1.32]) bloc(poignee,y,.06,.035,.035,.1,encre,{parent});
    bloc(poignee,1.07,.11,.045,.56,.045,encre,{parent});
    // Enveloppe conservatrice après rotation, poignée comprise.
    vantaux.push(new T.Box3().setFromObject(parent));
  }
  bloc(0,2.85,seuil,largeur,.15,.25,pierre);
  bloc(7,1.4,-4,.09,2.8,6,pierre,{verre:.22});
  bloc(9,1.4,-1,4,2.8,.08,pierre,{verre:.22});
  bloc(7,1.4,-1,.12,2.8,.12,metal);
  bloc(9,2.8,-1,4,.1,.14,metal);
  bloc(7,2.8,-4,.14,.1,6,metal);
  for (let i=1; i<=15; i++) {
    const h = etage*i/15;
    bloc(-9+(i-.5)*.4,h/2,-5.5,.4,h,2,pierre);
  }
  bloc(1,etage-.15,-5.4,8,.3,3.2,pierre);
  for (const x of [-2.7,4.7]) bloc(x,1.4,-5.5,.35,2.8,.35,metal);
  bloc(1,etage+.45,-3.85,8,.9,.05,pierre,{verre:.22});
  for (const x of [-2.96,1,4.96]) bloc(x,etage+.45,-3.85,.08,.9,.08,metal);
  bloc(1,etage+.92,-3.85,8,.05,.07,metal);
  bloc(0,etage+.82,-4.8,3,.14,.95,pierre);
  for (const x of [-1.25,1.25]) bloc(x,etage+.38,-4.8,.16,.76,.85,encre);

  for (const [id,[x,z]] of Object.entries(postes)) {
    if (id === 'reception') {
      bloc(x,.48,z,3.5,.96,1.2,pierre,{id});
      bloc(x,1,z,3.7,.09,1.35,metal,{id});
      continue;
    }
    if (id === 'technique') {
      for (const dx of [-.65,.65]) {
        bloc(x+dx,1.1,z,1.12,2.2,1.3,metal,{id});
        for (let i=0; i<6; i++) bloc(x+dx,.4+i*.29,z+.66,.91,.18,.04,encre,{id});
      }
      continue;
    }
    bloc(x,.76,z,2.55,.12,1.25,pierre,{id});
    for (const dx of [-1.08,1.08]) bloc(x+dx,.35,z,.16,.7,1.15,metal,{id});
    bloc(x,.91,z,.42,.18,.42,encre,{id});
    bloc(x,1.36,z-.08,1,.76,.63,metal,{id});
    bloc(x,1.38,z+.245,.82,.54,.035,encre,{id});
    bloc(x,.85,z+.46,.77,.06,.24,metal,{id});
  }

  function mannequin(direction) {
    const parent = new T.Group(), c = direction ? pierre : encre;
    scene.add(parent);
    const piece = (...args) => bloc(...args,{parent});
    piece(0,.73,0,.56,.72,.4,c);
    piece(0,1.38,0,.68,.54,.54,c);
    piece(0,1.39,.28,.54,.28,.04,direction ? encre : metal);
    const pieds = [];
    for (const s of [-1,1]) {
      piece(s*.13,1.42,.31,.06,.1,.02,pierre);
      piece(s*.35,.76,0,.12,.52,.28,metal);
      pieds.push(piece(s*.15,.18,.04,.24,.36,.33,encre));
    }
    return {parent,pieds};
  }
  const agent = mannequin(false), gona = mannequin(true).parent;
  gona.scale.setScalar(1.2);
  gona.position.set(-2.15,etage,-5.85);
  const cameraGona=vec(-5.7,6.7,.1);
  const faceCamera=Math.atan2(cameraGona.x-gona.position.x,cameraGona.z-gona.position.z);
  const borne = (x,a,b) => Math.min(b,Math.max(a,x));
  const fraction = (t,a,b) => borne((t-a)/(b-a),0,1);
  function doux(t,a,b) {
    const u = fraction(t,a,b);
    return u*u*(3-2*u);
  }
  const [rx,rz] = postes.reception, [px,pz] = postes['poste-1'];
  const chemin = [[2,rx+2.6,rz],[4.3,0,seuil+2.25],[5.8,0,seuil],[6.7,0,seuil-1.6],[8,px,pz+1.5]];
  function marche(t) {
    let i=1;
    while (i<chemin.length-1 && t>chemin[i][0]) i++;
    const [a,x,z] = chemin[i-1], [b,X,Z] = chemin[i];
    const u = fraction(t,a,b);
    return vec(x+(X-x)*u,0,z+(Z-z)*u);
  }
  function verifier() {
    const rayon = .45;
    for (let i=0; i<=80; i++) {
      const t=i/10, {x,z}=marche(t);
      const corps = vec(x,1,z);
      if (vantaux.some(v => v.distanceToPoint(corps)<rayon+.25))
        return {t,x,z,obstacle:'vantail'};
      const obstacle = obstacles.find(o => o.y-o.h/2<1.7 &&
        Math.abs(o.x-x)<o.w/2+rayon && Math.abs(o.z-z)<o.d/2+rayon);
      if (obstacle || Math.abs(x)+rayon>demiLargeur || z-rayon<fond || z+rayon>avant)
        return {t,x,z,obstacle:obstacle || 'hors sol'};
    }
    return null;
  }
  const detail = verifier(), collision = !!detail;

  const parId = Object.fromEntries(demo.postes.map(p=>[p.id,p]));
  for (const [id,n] of Object.entries(demo.compteurs)) $(id).textContent=n;
  const contenu = $('contenu'), fiche = $('fiche');
  const heure = at => at ? at.slice(11,19) : 'non renseignée';
  function ajouter(tag,texte,classe='',parent=contenu) {
    const e=document.createElement(tag);
    e.textContent=texte;
    e.className=classe;
    parent.append(e);
    return e;
  }
  function messages(fil) {
    for (const m of fil) {
      const ligne=ajouter('div','','message');
      ajouter('small',(m.auteur || m.de)+' · '+heure(m.at),'',ligne);
      ligne.append(m.texte);
    }
  }
  let selection='', panneau='', survol='', etape='', t=0, depart, animation;
  function afficher(type,id=selection) {
    if (type===panneau && id===selection) return;
    selection=id;
    panneau=type;
    $('suivi').hidden=!id;
    $('suivi').textContent=id ? 'Mission suivie · '+parId[id].mission.titre : '';
    fiche.hidden=!type;
    contenu.replaceChildren();
    fiche.scrollTop=0;
    if (type==='liste') {
      $('titre').textContent='Liste des postes';
      for (const p of demo.postes) {
        const m=p.mission, ligne=ajouter('button',p.nom);
        ligne.dataset.poste=p.id;
        ajouter('small',m.titre+' · '+m.responsable+' · '+m.etat,'',ligne);
        ligne.onclick=()=>selectionner(p.id);
      }
    } else if (type==='fil') {
      $('titre').textContent='GONA · conversation (lecture seule)';
      ajouter('b','Lecture seule · aucun envoi');
      ajouter('p',demo.gona.role);
      messages(demo.gona.fil);
      ajouter('p',demo.gona.note);
    } else if (type==='fiche') {
      const {nom,zone,mission:m}=parId[id];
      $('titre').textContent=nom;
      ajouter('small','Zone '+zone+' · '+m.ref);
      ajouter('h3',m.titre);
      ajouter('div','Responsable · '+m.responsable);
      ajouter('div','État · '+m.etat);
      ajouter('div','Dernière mise à jour · '+heure(m.maj));
      ajouter('p',m.blocage ? '⚠ Blocage · '+m.blocage.cause : 'Aucun blocage',m.blocage?'alerte':'');
      const a=m.avancement;
      if (a) ajouter('p','Avancement déclaré · '+a.faites+'/'+a.total+' '+a.unite);
      if (m.resultat) ajouter('p',m.resultat);
      if (m.echange.length) {
        ajouter('h3','Échange associé');
        messages(m.echange);
      } else ajouter('p','Aucun échange associé');
      ajouter('small','Données fictives · référence Hermès/Kanban non connectée en V1');
    }
  }

  const axe=vec(0,1,0), cible=vec();
  const etapes=['ensemble','orbite','entree','agent','poste','mission','retour','gona','final'];
  const debut=[0,1.2,4,7,8,10,12,14,17];
  // Décaler la projection dès l’approche pour réserver la place du volet.
  let decalage=0;
  const vue=(position,point,marge=0)=>({position,point,marge});
  const actuel=()=>vue(camera.position.clone(),cible.clone(),decalage);
  const ensemble=()=>vue(vec(0,19,24).applyAxisAngle(axe,.34),vec(0,1,0));
  const poste=()=>vue(vec(-.55,2.1,1.72),vec(px,1,-.72),1);
  function cadrage(s) {
    const large=ensemble();
    large.position.applyAxisAngle(axe,-Math.PI/6*doux(s,1.2,4));
    if (s<=4) return large;
    const agentVu=marche(s).add(vec(0,1,0));
    const baie=vec(0,1.35,seuil);
    const mission=vue(vec(-1.15,2.02,.25),vec(px,1.24,pz+.28),1);
    const bureau=vue(cameraGona.clone(),vec(-3.25,3.55,-5.4),1);
    const plans=[
      [4,large], [5.4,vue(vec(-2.1,1.92,7.15),baie)], [6.2,vue(vec(-1.6,1.8,6.95),baie.clone())],
      [7,vue(vec(0,1.9,seuil-.15),agentVu)], [8,poste()],
      [10,poste()], [10.8,mission], [12,mission], [13,poste()], [14,poste()],
      [15.5,bureau], [17,bureau], [19,ensemble()]
    ];
    for (let i=1; i<plans.length; i++) {
      const [a,A]=plans[i-1], [b,B]=plans[i];
      if (s<=b) {
        if (s===b) return B;
        const u=doux(s,a,b);
        return vue(A.position.lerp(B.position,u),A.point.lerp(B.point,u),A.marge+(B.marge-A.marge)*u);
      }
    }
    return ensemble();
  }
  function placer(v) {
    camera.position.copy(v.position);
    cible.copy(v.point);
    decalage=v.marge;
    orbite=0;
  }
  let orbite=0;
  function dessiner() {
    // Conserver la villa entière sur les écrans étroits, sans éloigner les gros plans.
    const distance=camera.position.distanceTo(cible);
    const vertical=Math.max(.425, Math.min(.95,.39/camera.aspect), .53/camera.aspect*doux(distance,6,26));
    camera.fov=2*Math.atan(vertical)*180/Math.PI;
    const w=canvas.width, h=canvas.height;
    const portrait=window.innerWidth<=660;
    camera.setViewOffset(w,h,portrait ? 0 : Math.min(w*.2,205)*decalage,
      portrait ? h*.215*decalage : 0,w,h);
    camera.lookAt(cible);
    for (const mesh of cibles) {
      const id=mesh.userData.id;
      mesh.material.emissive.setHex(id===survol ? 0x996332 : id===selection ? 0x703423 : 0);
    }
    renderer.render(scene,camera);
    Object.assign(document.body.dataset,{etape,selection,panneau,pret:'1'});
  }
  function taille() {
    const w=canvas.clientWidth || 1, h=canvas.clientHeight || 1;
    camera.aspect=w/h;
    renderer.setSize(w,h,false);
    dessiner();
  }
  function identifier(id) {
    survol=id;
    status.textContent=id ? parId[id].nom : '';
  }
  let precedent=null;
  function prise(secondes) {
    t=borne(secondes,0,20);
    const index=debut.findLastIndex(d=>d<=t);
    etape=etapes[index];
    agent.parent.position.copy(marche(t));
    agent.parent.rotation.y=Math.PI - 1.18*(1-doux(t,4,4.6)) + 1.35*doux(t,6.5,7.1)*(1-doux(t,7.6,8));
    agent.pieds.forEach((p,i)=>{
      const pas=t>2 && t<8 && !reduit.matches ? Math.sin((t-2)*Math.PI*3+i*Math.PI) : 0;
      p.position.set(p.position.x,.18+.12*Math.max(0,pas),.04+.18*pas);
    });
    gona.rotation.y=Math.PI-(Math.PI-faceCamera)*doux(t,14,15.4);
    placer(cadrage(reduit.matches ? [0,3.8,5.45,7,8,11,8,15.5,19][index] : t));
    precedent=t>=10 && t<17 ? poste() : null;
    afficher(etape==='mission' ? 'fiche' : t>=15.25 && t<17 ? 'fil' : '',t>=8?'poste-1':'');
    dessiner();
  }
  function pause() { cancelAnimationFrame(animation); }
  function allerA(s) {
    pause();
    identifier('');
    prise(s);
  }
  function rejouer() {
    allerA(0);
    depart=performance.now();
    function boucle() {
      prise((performance.now()-depart)/1000);
      if (t<20) animation=requestAnimationFrame(boucle);
    }
    animation=requestAnimationFrame(boucle);
  }
  function selectionner(id) {
    if (!Object.hasOwn(parId,id)) return;
    pause();
    identifier('');
    precedent=actuel();
    const [x,z]=postes[id];
    placer(vue(vec(x+1.35,2.6,z+3.1),vec(x,1,z),1));
    afficher('fiche',id);
    dessiner();
    $('fermer').focus();
  }
  function fermer() {
    pause();
    identifier('');
    if (panneau!=='liste') {
      placer(panneau && precedent ? precedent : ensemble());
      precedent=null;
    }
    afficher('',selection);
    dessiner();
    $('retour').focus();
  }
  $('liste').onclick=()=>{
    pause();
    identifier('');
    afficher('liste');
    dessiner();
    $('fermer').focus();
  };
  $('retour').onclick=$('fermer').onclick=fermer;
  $('rejouer').onclick=rejouer;
  window.addEventListener('keydown',e=>{ if (e.key==='Escape') fermer(); });

  const rayon=new T.Raycaster(), doigts=new Map();
  let glisse=false, origine;
  function pointer(e) {
    const r=canvas.getBoundingClientRect();
    rayon.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
    return rayon.intersectObjects(cibles,false)[0]?.object.userData.id || '';
  }
  function zoom(facteur) {
    pause();
    const v=camera.position.clone().sub(cible);
    camera.position.copy(cible).add(v.setLength(borne(v.length()*facteur,1.8,42)));
    dessiner();
  }
  canvas.onwheel=e=>{
    e.preventDefault();
    zoom(Math.exp(borne(e.deltaY,-150,150)*.002));
  };
  function ecart() {
    const [a,b]=doigts.values();
    return Math.max(1,Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY));
  }
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    doigts.set(e.pointerId,e);
    glisse=doigts.size>1;
    origine=e;
  };
  canvas.onpointermove=e=>{
    const avant=doigts.get(e.pointerId);
    if (!avant) {
      if (e.pointerType==='mouse') {
        const id=pointer(e);
        if (survol!==id) { identifier(id); dessiner(); }
      }
      return;
    }
    if (doigts.size===2) {
      const d=ecart();
      doigts.set(e.pointerId,e);
      zoom(d/ecart());
    } else if (glisse || Math.hypot(e.clientX-origine.clientX,e.clientY-origine.clientY)>5) {
      pause();
      glisse=true;
      const suivant=borne(orbite+(avant.clientX-e.clientX)*.008,-1.15,1.15);
      camera.position.sub(cible).applyAxisAngle(axe,suivant-orbite).add(cible);
      orbite=suivant;
      doigts.set(e.pointerId,e);
      dessiner();
    }
  };
  canvas.onpointerleave=e=>{
    if (e.pointerType==='mouse') { identifier(''); dessiner(); }
  };
  canvas.onpointercancel=e=>doigts.delete(e.pointerId);
  canvas.onpointerup=e=>{
    doigts.delete(e.pointerId);
    if (glisse) return;
    const id=pointer(e);
    if (id && (e.pointerType==='mouse' || survol===id)) selectionner(id);
    else { pause(); identifier(id); dessiner(); }
  };

  const xyz=({x,y,z})=>({x,y,z});
  window.__sunset3d={
    pret:true, collision, detail, allerA, rejouer, selectionner, fermer,
    etat:()=>({t,etape,selection,panneau,camera:xyz(camera.position),cible:xyz(cible),
      suivi:selection,collision,postes:Object.keys(postes)})
  };
  taille();
  new ResizeObserver(taille).observe(canvas);
  rejouer();
})();
