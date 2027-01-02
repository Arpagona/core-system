'use strict';

(async function sunset() {
  // Mètres, Y vertical, Z positif vers le patio.
  const demiLargeur = 11, fond = -7, avant = 7, seuil = 2, passage = 1.21, etage = 3;
  const postes = {
    reception: [-7.55, 5], 'poste-1': [-2.4, -1.5], 'poste-2': [-5, -1.5],
    'poste-3': [2.4, -.35], 'poste-4': [5, -.35], technique: [8.6, -4]
  };
  const $ = id => document.getElementById(id);
  const canvas = $('scene3d'), status = document.querySelector('[role=status]');
  const reduit = matchMedia('(prefers-reduced-motion: reduce)');
  const params = new URLSearchParams(location.search);
  const reel = params.get('monde') !== 'demo';
  const board = params.get('board') === 'default' ? 'default' : 'gona';
  $('legere').href = '/atelier?vue=sunset&monde='+(reel ? 'reel&board='+board : 'demo');
  if (!reel) {
    $('origine').textContent = 'Démo fictive';
    $('bascule').href = '?vue=sunset3d&monde=reel&board='+board;
    $('bascule').hidden = false;
  }
  let T, renderer, source;
  try {
    const test = document.createElement('canvas');
    if (!(test.getContext('webgl2') || test.getContext('webgl'))) throw Error();
    T = await import('./vendor/three.module.min.js');
    renderer = new T.WebGLRenderer({canvas, alpha:true, antialias:true});
  } catch {
    location.replace($('legere').href);
    return;
  }
  const compteurs = ['atoi','blocages','resultats','production'];
  // Champs de fiche facultatifs (un dossier hors scène peut ne porter que son identité).
  // Ce qui est présent doit être valide ; rien n'est inventé pour autant.
  function ficheValide(m) {
    return (m.maj===undefined || m.maj===null || typeof m.maj==='string') &&
      (m.blocage===undefined || m.blocage===null ||
        typeof m.blocage?.cause==='string' && (!m.blocage.categorie || typeof m.blocage.categorie==='string')) &&
      (m.resultat===undefined || m.resultat===null || typeof m.resultat==='string') &&
      (m.avancement===undefined || m.avancement===null || Number.isInteger(m.avancement?.faites)) &&
      (m.echange===undefined || Array.isArray(m.echange) &&
        m.echange.every(e=>typeof e?.texte==='string' && (!e.at || typeof e.at==='string'))) &&
      (m.preuve===undefined || m.preuve===null || typeof m.preuve?.at==='string' &&
        (m.preuve.etape===null || m.preuve.etape===undefined || Number.isInteger(m.preuve.etape))) &&
      (m.prochaine_etape===undefined || m.prochaine_etape===null || typeof m.prochaine_etape==='string');
  }
  function posteValide(p) {
    const m = p?.mission;
    return typeof p?.nom === 'string' && typeof p.zone === 'string' &&
      [m?.etat_code,m?.etat,m?.titre,m?.responsable].every(v=>typeof v==='string' && v) &&
      (m.ref===null || typeof m.ref==='string') && ficheValide(m);
  }
  // Dossier hors scène : mêmes états que les postes, sans position dans la villa.
  function horsValide(h) {
    return ['ref','titre','etat','etat_code','responsable'].every(k=>typeof h?.[k]==='string' && h[k]) &&
      ficheValide(h);
  }
  async function charger(monde) {
    const fictif = monde === 'demo';
    const arret = new AbortController();
    const minuteur = setTimeout(()=>arret.abort(),12000);
    try {
      const res = await fetch('/api/atelier/sunset3d/'+(fictif ? 'demo' : 'reel?board='+board),{signal:arret.signal});
      if (res.status !== 200) throw Error();
      const d = await res.json();
      if (d?.ok !== true || d.fictif !== fictif || d.monde !== monde || d.gona?.envoi !== false ||
          !Array.isArray(d.gona.fil) || typeof d.gona.note!=='string' || typeof d.gona.role!=='string' ||
          d.gona.nom!=='GONA' || (!fictif && (d.board !== board || d.gona.fil.length)) ||
          (!fictif && typeof d.temps !== 'string') ||
          !compteurs.every(k=>Number.isInteger(d.compteurs?.[k]) && d.compteurs[k]>=0) ||
          !Array.isArray(d.hors_scene) || !d.hors_scene.every(horsValide) ||
          !Array.isArray(d.postes) || d.postes.length !== 6 ||
          !Object.keys(postes).every(id=>d.postes.some(p=>p?.id===id && posteValide(p)))) throw Error();
      return d;
    } finally { clearTimeout(minuteur); }
  }
  let indisponible = false;
  let perime = false;
  const alerte = 'Source réelle indisponible. Réessayez ou ouvrez la Vue légère.';
  const alerteVide = 'Source réelle vide : aucune tâche dans ce board pour le moment.';
  const alertePerime = () =>
    'Données périmées : dernier succès à '+heure(source.temps)+'. Relance toutes les 20 s, ou bouton Réessayer.';
  function sourceIndisponible() {
    return {
      monde:'reel', fictif:false, board, temps:null, compteurs:{}, hors_scene:[],
      gona:{nom:'GONA', role:'Direction · directrice 3D originale', note:alerte, fil:[], envoi:false},
      postes:Object.keys(postes).map(id=>({
        id, nom:id==='reception' ? 'Réception' : id==='technique' ? 'Local technique' : 'Poste '+id.slice(-1)+' · Production',
        zone:'indisponible',
        mission:{ref:null, titre:'Donnée indisponible', responsable:'Non renseigné',
          etat_code:'indisponible', etat:'Indisponible', maj:null, blocage:null, resultat:null, avancement:null, echange:[]}
      }))
    };
  }
  try {
    source = await charger(reel ? 'reel' : 'demo');
  } catch {
    if (!reel) {
      status.textContent = 'Démo fictive indisponible · utilisez le lien Vue légère';
      return;
    }
    indisponible = true;
    source = sourceIndisponible();
  }
  function provenance() {
    if (indisponible) return alerte;
    return source.fictif ? 'Données fictives · aucune donnée réelle' : 'Source réelle · Kanban '+board+' · lecture seule';
  }
  function estVide() {
    return !source.fictif && !indisponible && !source.hors_scene.length &&
      source.postes.every(p=>p.mission.ref==null);
  }

  const scene = new T.Scene(), camera = new T.PerspectiveCamera(46, 1, .04, 150);
  const vec = (...args) => new T.Vector3(...args);
  const soleil = new T.DirectionalLight(0xffdfbf, 2.15);
  soleil.position.set(-9, 12, 7);
  const lumiereCiel = new T.HemisphereLight(0xfffaff, 0xb9aebe, 1.65);
  scene.add(soleil, lumiereCiel);
  // Panorama côtier (sunset3d-panorama.js) : fond seul, hors villa, hors clics.
  const panorama = window.SunsetPanorama?.creer(T, scene, {camera, reduit, soleil, lumiere: lumiereCiel}) ?? null;
  renderer.shadowMap.enabled = true;
  // Ombres recalculées seulement quand un personnage bouge (la boucle du panorama ne les refait pas).
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(1024, 1024);
  Object.assign(soleil.shadow.camera, {left:-15, right:15, top:15, bottom:-15, near:.1, far:40});
  soleil.shadow.normalBias = .025;

  const pierre = 0xe6e5e3, sol = 0x99999e, metal = 0x56565e, encre = 0x34343b;
  const vitrage = 0x8794a0;
  const cube = new T.BoxGeometry(), obstacles = [], cibles = [], opaques = [];
  function bloc(x,y,z,w,h,d,c, {id, verre=0, parent=scene, solide=true, geo=cube} = {}) {
    const mesh = new T.Mesh(geo, new T.MeshStandardMaterial({
      color:c, transparent:!!verre, opacity:verre || 1, depthWrite:!verre
    }));
    mesh.position.set(x,y,z);
    mesh.scale.set(w,h,d);
    mesh.castShadow = mesh.receiveShadow = !verre;
    parent.add(mesh);
    if (!verre) opaques.push(mesh);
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
  bloc(-6.9,2.85,avant,8.2,.15,.25,pierre);
  bloc(-2.8,2.85,(avant+seuil)/2,.25,.15,avant-seuil,pierre);
  bloc(-2.8,1.4,avant,.18,2.8,.18,metal);
  // Dalles de circulation et bassin du patio.
  for (let z=avant-1; z>fond; z-=2) bloc(0,.01,z,2.6,.02,1.94,pierre,{solide:false});
  bloc(6.6,.09,4.6,7.6,.18,3.8,pierre);
  bloc(6.6,.19,4.6,7.1,.04,3.3,metal);
  bloc(6.6,.23,4.6,7.1,.04,3.3,pierre,{verre:.22});
  const vantaux = [];
  bloc(0,.022,seuil,2*passage,.004,.30,metal,{solide:false});
  bloc(0,.028,seuil,2*passage,.012,.25,0xffffff,{solide:false});
  bloc(0,2.525,seuil,2*passage,.55,.07,vitrage,{verre:.42});
  // Traverses de baie : une par vitrage fixe, la porte centrale reste libre.
  const traverses=[-1,1].map(signe=>{
    const l = demiLargeur-passage;
    const t=bloc(signe*(passage+l/2),2.25,seuil,l,.1,.12,metal);
    t.name='traverse';
    return t;
  });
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
  const linteau=bloc(0,2.85,seuil,largeur,.15,.25,pierre);
  linteau.name='linteau';
  const bandeau=[...traverses,linteau];
  bloc(7,1.4,-4,.09,2.8,6,pierre,{verre:.22});
  bloc(9,1.4,-1,4,2.8,.08,pierre,{verre:.22});
  bloc(7,1.4,-1,.12,2.8,.12,metal);
  bloc(9,2.8,-1,4,.1,.14,metal);
  bloc(7,2.8,-4,.14,.1,6,metal);
  for (let i=1; i<=15; i++) {
    const h = etage*i/15;
    // Palier libre à gauche de la première marche.
    const x=-8.4+(i-.5)*.36;
    bloc(x,h/2,-5.5,.36,h,2,metal);
    bloc(x,h,-5.5,.36,.04,2,0xbcbcc0);
  }
  bloc(1,etage-.15,-5.4,8,.3,3.2,pierre);
  for (const x of [-2.7,4.7]) bloc(x,1.4,-5.5,.35,2.8,.35,metal);
  bloc(1,etage+.45,-3.85,8,.9,.05,pierre,{verre:.22});
  for (const x of [-2.96,1,4.96]) bloc(x,etage+.45,-3.85,.08,.9,.08,metal);
  bloc(1,etage+.92,-3.85,8,.05,.07,metal);
  // Secteurs arrondis (rayon 0,5 sur une base unitaire) : comptoir d’accueil et bureau de la mezzanine.
  // L’arc est centré sur +Z (l’entrée) : la courbe regarde le visiteur et la salle.
  const arcAccueil = new T.CylinderGeometry(.5,.5,1,28,1,false,-1.05,2.1);
  const arcBureau = new T.CylinderGeometry(.5,.5,1,26,1,false,-1,2);
  // Bureau panoramique de la mezzanine : console courbe tournée vers la salle, GONA derrière.
  bloc(0,etage+.82,-5.25,3.6,.12,1.1,pierre,{solide:false,geo:arcBureau}).name='mezzanine-bureau';
  for (const x of [-1.25,1.25]) bloc(x,etage+.38,-4.8,.16,.76,.85,encre);

  const ecrans=new Map();
  for (const [id,[x,z]] of Object.entries(postes)) {
    if (id === 'reception') {
      // Comptoir courbe : corps et plateau en arc, retour droit à l’ouest (identique à la V1).
      bloc(x,.48,z-.55,3.9,.96,2.7,pierre,{id,geo:arcAccueil}).name='accueil-courbe';
      bloc(x,1,z-.55,4.05,.09,2.85,metal,{id,geo:arcAccueil}).name='accueil-plateau';
      bloc(x-1.25,.48,z-1.4,1,.96,1.6,pierre,{id});
      bloc(x-1.25,1,z-1.5,1.2,.09,1.65,metal,{id});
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
    bloc(x,.92,z-.2,.42,.2,.42,encre,{id});
    bloc(x,1.44,z-.22,1.18,.86,.63,metal,{id});
    const dalle=bloc(x,1.45,z+.105,1.04,.71,.035,encre,{id});
    ecrans.set(id,dalle);
    // Écran cyan : la production se lit à sa couleur (l’état réel passe par la fiche et le contour).
    dalle.userData.emissive=new T.Color(0x1c9bbd);
    bloc(x,.85,z+.46,.86,.06,.28,encre,{id});
    for (const dz of [-.08,0,.08]) bloc(x,.886,z+.46+dz,.76,.018,.05,sol,{id});
    bloc(x-.74,.34,z,.49,.68,1,metal,{id});
    for (const y of [.23,.54]) bloc(x-.74,y,z+.51,.44,.27,.04,sol,{id});
  }

  // ----- Identité de l’espace (revue REVUE-02, §3) -----
  // Trajet entrée → production → mezzanine : accueil ambre, îlots cyan, bureau panoramique de GONA,
  // ombres de palmes et reflets sur les vitres au soleil rasant. Repères fixes, peints par code,
  // sans image ni asset tiers. Aucun mouvement décoratif : rien ne mime un travail réel.
  function graine(fixe) {
    let s = (fixe >>> 0) || 1;
    return () => { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; };
  }
  function toile(largeur, hauteur) {
    const c = document.createElement('canvas');
    c.width = largeur; c.height = hauteur;
    return c;
  }
  // Ombres de palmes : trois couronnes projetées, frondes écrasées par la projection rasante.
  function peindreOmbresPalmes() {
    const c = toile(1024, 512), g = c.getContext('2d'), rnd = graine(73);
    g.clearRect(0, 0, 1024, 512);
    g.fillStyle = '#ffffff';
    const couronne = (cx, cy, echelle, inclinaison) => {
      g.save();
      g.translate(cx, cy);
      g.rotate(inclinaison);
      g.scale(echelle, echelle * .5);
      for (let i = 0; i < 16; i++) {
        g.save();
        g.rotate((i / 16) * Math.PI * 2 + rnd() * .22);
        const longueur = 120 + rnd() * 150;
        for (let j = 0; j < 26; j++) {
          const u = j / 26, px = u * longueur, py = longueur * (.85 * u * u - .5 * u);
          const f = longueur * .2 * Math.sin(Math.PI * u) + 5;
          g.beginPath();
          g.moveTo(px, py - 3); g.lineTo(px + 10, py + 6 * u);
          g.quadraticCurveTo(px + 16, py + f * .4, px + f * .5, py + f);
          g.fill();
        }
        g.restore();
      }
      g.restore();
    };
    couronne(206, 220, 1.25, -.35);
    couronne(520, 170, 1.55, -.18);
    couronne(838, 244, 1.15, .12);
    return c;
  }
  // Reflets sur les vitres : bandes obliques chaudes, horizon et halo du couchant, palmes très douces.
  function peindreReflets() {
    const c = toile(512, 256), g = c.getContext('2d'), rnd = graine(131);
    g.clearRect(0, 0, 512, 256);
    for (let i = 0; i < 9; i++) {
      const x = 20 + rnd() * 470, w = 6 + rnd() * 30;
      const d = g.createLinearGradient(x, 0, x + 120, 256);
      d.addColorStop(0, 'rgba(255,255,255,0)');
      d.addColorStop(.48, 'rgba(255,255,255,' + (.16 + .3 * rnd()).toFixed(2) + ')');
      d.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = d;
      g.beginPath(); g.moveTo(x, 0); g.lineTo(x + w, 0); g.lineTo(x + w - 96, 256); g.lineTo(x - 96, 256);
      g.closePath(); g.fill();
    }
    const h = g.createLinearGradient(0, 196, 0, 256);
    h.addColorStop(0, 'rgba(255,255,255,0)'); h.addColorStop(.55, 'rgba(255,255,255,.35)');
    h.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = h; g.fillRect(0, 196, 512, 60);
    const halo = g.createRadialGradient(150, 226, 0, 150, 226, 120);
    halo.addColorStop(0, 'rgba(255,255,255,.8)'); halo.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = halo; g.beginPath(); g.arc(150, 226, 120, 0, Math.PI * 2); g.fill();
    return c;
  }
  const identite = (() => {
    const groupe = new T.Group();
    groupe.name = 'identite';
    scene.add(groupe);
    const decor = (mat, geo, x, y, z, w, h, d, ry = 0) => {
      const m = new T.Mesh(geo, mat);
      m.position.set(x, y, z);
      m.scale.set(w, h, d);
      m.rotation.y = ry;
      groupe.add(m);
      return m;
    };
    const plat = new T.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
    const face = new T.PlaneGeometry(1, 1);

    // 1 · Accueil : comptoir courbe, rampe ambre sous le plateau et lampe chaude.
    const matAmbre = new T.MeshStandardMaterial({color: 0x3a2412, emissive: 0xffa63d, emissiveIntensity: 1.15, roughness: .5});
    const rampeAccueil = decor(matAmbre, arcAccueil, postes.reception[0], .93, postes.reception[1] - .55, 3.96, .035, 2.76);
    rampeAccueil.name = 'accueil-rampe-ambre';
    const socleAccueil = decor(matAmbre, arcAccueil, postes.reception[0], .045, postes.reception[1] - .55, 3.94, .03, 2.74);
    socleAccueil.name = 'accueil-socle-ambre';
    const lumiereAmbre = new T.PointLight(0xffb45a, 12, 11, 1.4);
    lumiereAmbre.position.set(-7.1, 1.8, 5.1);
    lumiereAmbre.name = 'accueil-lampe-ambre';
    groupe.add(lumiereAmbre);

    // 2 · Production : liseré cyan autour de chaque plateau, deux lampes cyan (une par îlot), LED des armoires.
    const matCyan = new T.MeshStandardMaterial({color: 0x08222b, emissive: 0x1fd8f2, emissiveIntensity: 1.1, roughness: .5});
    const liseres = [];
    for (const id of ['poste-1', 'poste-2', 'poste-3', 'poste-4']) {
      const [x, z] = postes[id];
      const m = decor(matCyan, cube, x, .705, z, 2.61, .035, 1.31);
      m.name = 'ilot-lisere-' + id;
      liseres.push(m);
    }
    const lampesCyan = [[-3.7, 2.5, -1.2], [3.7, 2.5, -.1]].map(([x, y, z], i) => {
      const l = new T.PointLight(0x3fe7ff, 5, 8, 1.7);
      l.position.set(x, y, z);
      l.name = 'ilot-lampe-cyan-' + (i + 1);
      groupe.add(l);
      return l;
    });
    for (const dx of [-.65, .65]) for (const y of [1.78, 1.56]) {
      decor(matCyan, cube, postes.technique[0] + dx, y, postes.technique[1] + .67, .72, .028, .02).name = 'technique-led';
    }

    // 3 · Mezzanine : bureau panoramique courbe, rampe ambre du bureau et du garde-corps, lampe dorée
    //     qui détache la silhouette de GONA en volume devant la mer.
    decor(matAmbre, arcBureau, 0, etage + .75, -5.25, 3.66, .03, 1.16).name = 'mezzanine-rampe-bureau';
    decor(matAmbre, cube, 1, etage + .022, -3.9, 7.8, .028, .04).name = 'mezzanine-rampe-garde-corps';
    const lumiereMezzanine = new T.PointLight(0xffc074, 7, 9, 1.6);
    lumiereMezzanine.position.set(.4, 4.9, -5.2);
    lumiereMezzanine.name = 'mezzanine-lampe-doree';
    groupe.add(lumiereMezzanine);

    // 4 · Soleil rasant : lumière chaude rasante venant du patio, sans ombre portée (carte d’ombres stable).
    const soleilRasant = new T.DirectionalLight(0xffd2a0, 0);
    soleilRasant.position.set(-13, 2.2, 12);
    soleilRasant.target.position.set(1, 1.2, -2);
    soleilRasant.name = 'soleil-rasant';
    groupe.add(soleilRasant, soleilRasant.target);

    // 5 · Ombres de palmes : deux nappes au sol (patio et salle) et deux voiles sur les vitres fixes.
    const texOmbres = new T.CanvasTexture(peindreOmbresPalmes());
    texOmbres.colorSpace = T.NoColorSpace;
    const matOmbres = new T.MeshBasicMaterial({map: texOmbres, transparent: true, depthWrite: false,
      color: new T.Color(0x2a1436), opacity: .3});
    const matOmbresVerre = matOmbres.clone();
    matOmbresVerre.opacity = .12;
    const planOmbres = (mat, geo, x, y, z, w, d, ry = 0) => {
      const m = decor(mat, geo, x, y, z, w, 1, d, ry);
      m.renderOrder = 1;
      return m;
    };
    const ombres = [
      planOmbres(matOmbres, plat, -3, .045, 4.6, 11.6, 4.4, -.32),
      planOmbres(matOmbres, plat, -4, .04, -.6, 9, 3.4, -.2)
    ];
    const l = demiLargeur - passage;
    for (const signe of [-1, 1]) {
      planOmbres(matOmbresVerre, face, signe * (passage + l / 2), 1.12, seuil + .02, l, 2.15);
    }

    // 6 · Reflets sur les vitres : six panneaux fixes et le bassin du patio (additif, piloté par la palette).
    const texReflets = new T.CanvasTexture(peindreReflets());
    texReflets.colorSpace = T.SRGBColorSpace;
    const matReflets = new T.MeshBasicMaterial({map: texReflets, transparent: true, depthWrite: false,
      blending: T.AdditiveBlending, color: new T.Color(0xffb98a), opacity: .3});
    const reflets = [];
    for (const signe of [-1, 1]) for (let i = 0; i < 3; i++) {
      const m = decor(matReflets, face, signe * (passage + l * (i + .5) / 3), 1.12, seuil + .085, l / 3 - .1, 2.15, 1);
      m.renderOrder = 2;
      reflets.push(m);
    }
    const bassin = decor(matReflets, plat, 6.6, .262, 4.6, 6.9, 1, 3.1);
    bassin.renderOrder = 2;
    reflets.push(bassin);

    // La palette du panorama pilote la rasance : soleil bas et non lunaire = lumière et ombres fortes.
    let derniere = null;
    function rafraichir(A) {
      if (!A) return;
      const lune = A.lune ?? 0, hauteur = A.hauteur ?? 30;
      const rasance = Math.min(1, Math.max(.12, (38 - hauteur) / 28));
      const jour = 1 - lune;
      const s = A.soleil || [1, .87, .75, 2];
      soleilRasant.color.setRGB(s[0], s[1], s[2], T.SRGBColorSpace);
      soleilRasant.intensity = Number((.9 * rasance * jour * (s[3] / 2.2)).toFixed(3));
      const o = Number((.06 + .44 * rasance * jour).toFixed(3));
      matOmbres.opacity = o;
      matOmbresVerre.opacity = Number((o * .45).toFixed(3));
      matReflets.opacity = Number((.2 + .3 * rasance * jour + .06 * (1 - jour)).toFixed(3));
      derniere = A;
    }
    function etat() {
      return {
        accueil: {courbe: true, rampe: true, lampe: Number(lumiereAmbre.intensity.toFixed(1))},
        ilots: {liseres: liseres.length, lampes: lampesCyan.length,
          cyan: Number(lampesCyan[0].intensity.toFixed(1))},
        mezzanine: {bureau: 'courbe', silhouette: true, lampe: Number(lumiereMezzanine.intensity.toFixed(1))},
        soleilRasant: {intensite: Number(soleilRasant.intensity.toFixed(3)),
          couleur: '#' + soleilRasant.color.getHexString()},
        ombres: {plans: ombres.length, opacite: matOmbres.opacity, verre: matOmbresVerre.opacity},
        reflets: {plans: reflets.length, opacite: matReflets.opacity},
        palette: derniere ? {hauteur: derniere.hauteur, lune: derniere.lune} : null
      };
    }
    return {groupe, rafraichir, etat};
  })();

  const rayonRoue=.085;
  function terminal(ident='agent') {
    const parent=new T.Group(), roues=[];
    scene.add(parent);
    const piece=(...args)=>bloc(...args,{parent,id:ident});
    piece(0,.89,-.055,.5,.4,.43,metal);
    for (const y of [.91,.955,1]) piece(0,y,-.273,.34,.018,.012,encre);
    piece(0,.89,.17,.56,.44,.1,pierre);
    const dalle=piece(0,.9,.224,.46,.32,.018,encre);
    dalle.userData.emissive=new T.Color(0x214642);
    piece(0,.65,.065,.58,.04,.68,metal);
    piece(0,.69,.31,.48,.04,.17,encre).rotation.x=.18;
    piece(0,.48,0,.18,.3,.2,sol);
    piece(0,.245,0,.54,.19,.53,encre);
    const pneu=new T.CylinderGeometry(rayonRoue,rayonRoue,.085,16).rotateZ(Math.PI/2);
    for (const x of [-.23,.23]) for (const z of [-.18,.18]) {
      const roue=bloc(x,rayonRoue,z,1,1,1,0x202026,{parent,id:ident,geo:pneu});
      bloc(0,0,0,.09,.025,.115,sol,{parent:roue,id:ident});
      roues.push(roue);
    }
    return {parent,roues};
  }

  function directrice() {
    const gris=0x6e727d, peau=0xe6b69e, noir=0x0b0c11, cuir=0x26262c, blanc=0xf5f5fa;
    const rond=new T.SphereGeometry(.5,10,7);
    const fuseau=(haut,bas)=>new T.CylinderGeometry(haut/2,bas/2,1,10);
    const droit=fuseau(1,1), manche=fuseau(1,.8);
    function pivot(parent,nom,x=0,y=0,z=0) {
      const joint=new T.Group();
      joint.name=nom;
      joint.position.set(x,y,z);
      parent.add(joint);
      return joint;
    }
    function forme(parent,geo,c,x,y,z,w,h,d,angle=0) {
      const mesh=bloc(x,y,z,w,h,d,c,{parent,id:'gona',solide:false,geo});
      mesh.rotation.z=angle;
      if (c===peau || c===blanc || c===noir) {
        mesh.receiveShadow=false;
        mesh.material.emissiveIntensity=.25;
      }
      if (c===peau) mesh.userData.emissive=new T.Color(0xab7961);
      return mesh;
    }
    // Trois facettes franches, lisibles même sur quelques pixels.
    function prisme(parent,x,y,z,largeur,hauteur,angle,inclinaison=0) {
      const support=pivot(parent,'prisme',x,y,z);
      support.rotation.set(0,inclinaison,angle,'ZYX');
      [0xff5249,0xffc333,0x12dffa].forEach((c,i)=>{
        const bande=forme(support,cube,c,(i-1)*largeur/3,0,0,largeur/3,hauteur,.008);
        bande.receiveShadow=false;
        bande.material.color.multiplyScalar(.55);
        bande.material.emissiveIntensity=.35;
        bande.userData.emissive=new T.Color(c);
      });
    }

    const racine=pivot(scene,'racine'), bassin=pivot(racine,'bassin',0,.88);
    const torse=pivot(bassin,'torse',0,.095);
    forme(torse,fuseau(1,.68),gris,0,.19,0,.39,.38,.225);
    forme(bassin,fuseau(.68,1),gris,0,.01,0,.39,.2,.225);
    forme(torse,droit,cuir,0,.014,0,.28,.036,.164);
    forme(torse,rond,blanc,0,.014,.086,.036,.036,.018);
    const cou=pivot(torse,'cou',0,.38);
    forme(cou,droit,peau,0,.036,0,.095,.105,.095);
    const tete=pivot(cou,'tete',0,.195);
    forme(tete,new T.SphereGeometry(.5,16,12),peau,0,0,.025,.253,.316,.25);
    // Carré court à gauche, longue mèche et barrette à droite.
    forme(tete,fuseau(.85,1),gris,0,-.021,-.054,.318,.316,.223);
    forme(tete,rond,gris,0,.107,-.015,.316,.205,.29);
    forme(tete,rond,gris,-.118,-.036,.058,.081,.397,.108,.075);
    forme(tete,rond,gris,.127,.013,.046,.062,.242,.112,.12);
    forme(tete,rond,gris,-.055,.111,.102,.231,.094,.1,.49);
    forme(tete,rond,gris,.088,.103,.091,.156,.085,.097,-.81);
    prisme(tete,-.117,.063,.14,.099,.029,1.08,-.42);
    // Col et revers forment une seule silhouette de chaque côté.
    const revers=new T.Shape();
    revers.moveTo(.006,.078);
    for (const [x,y] of [[.135,.268],[.107,.285],[.151,.321],[.062,.381],[.023,.34],[.083,.283]]) {
      revers.lineTo(x,y);
    }
    revers.closePath();
    const pan=new T.ExtrudeGeometry(revers,{depth:.012,bevelEnabled:false});
    for (const s of [-1,1]) {
      const oeil=pivot(tete,'oeil',s*.051,.002,.138);
      oeil.rotation.y=s*.38;
      forme(oeil,rond,noir,0,0,0,.066,.049,.024);
      prisme(oeil,0,0,.014,.042,.03,0,-oeil.rotation.y);
      forme(oeil,cube,noir,0,.042,.001,.056,.009,.009,-s*.12);
      forme(torse,pan,blanc,0,0,.113,s,1,1);
    }
    forme(tete,rond,0xd4afa0,0,-.036,.149,.019,.042,.026,-.14);
    forme(tete,rond,noir,0,-.077,.135,.064,.013,.011,.09);

    for (const s of [-1,1]) {
      const droite=s<0, cote=droite?'Droite':'Gauche', brasCote=droite?'Droit':'Gauche';
      const hanche=pivot(bassin,'hanche'+cote,s*.084);
      hanche.rotation.z=droite?-.16:.035;
      const cuisse=pivot(hanche,'jambe'+cote);
      forme(cuisse,manche,gris,0,-.195,0,.165,.413,.18);
      const tibia=pivot(cuisse,'tibia'+brasCote,0,-.395);
      forme(tibia,droit,gris,0,-.165,0,.131,.35,.146);
      const pied=pivot(tibia,'bottine'+cote,0,.395-.88/Math.cos(hanche.rotation.z));
      pied.rotation.z=-hanche.rotation.z;
      pied.rotation.y=s*.17;
      forme(tibia,fuseau(1,.87),cuir,0,-.37,0,.14,.169,.155);
      forme(pied,rond,cuir,0,.062,.037,.13,.118,.226);
      forme(pied,droit,noir,0,.017,.037,.134,.034,.227);

      const epaule=pivot(torse,'epaule'+cote,s*.184,.326);
      forme(epaule,rond,gris,0,0,0,.124,.121,.149);
      const bras=pivot(epaule,'bras'+brasCote);
      bras.rotation.z=droite?-.65:.16;
      forme(bras,manche,gris,0,-.144,0,.12,.293,.132);
      const avantBras=pivot(bras,'avantBras'+brasCote,0,-.29);
      forme(avantBras,rond,gris,0,0,0,.098,.098,.108);
      forme(avantBras,manche,gris,0,-.117,0,.103,.242,.115);
      forme(avantBras,droit,blanc,0,-.244,0,.085,.024,.094);
      const main=pivot(avantBras,'main'+cote,0,-.25);
      if (droite) {
        avantBras.rotation.set(-.309,0,1.37,'ZXY');
        main.rotation.z=.42;
        forme(main,rond,peau,0,-.055,0,.075,.133,.067);
        forme(main,rond,peau,.033,-.043,.021,.036,.071,.04,.38);
      } else {
        forme(main,rond,peau,0,-.038,0,.085,.089,.045);
        forme(main,rond,peau,-.045,-.052,-.009,.028,.072,.031,-.64);
        const doigt=new T.SphereGeometry(.5,7,5);
        for (const i of [-1,0,1]) {
          forme(main,doigt,peau,i*.032,-.092,0,.023,i ? .071 : .09,.026,i*.17);
        }
      }
    }
    const brasGauche=racine.getObjectByName('brasGauche');
    const avantBrasGauche=racine.getObjectByName('avantBrasGauche');
    function poser(temps,salut) {
      const souffle=reduit.matches ? 0 : .018*Math.sin(temps*1.7);
      torse.rotation.z=.029+souffle;
      tete.rotation.z=-.055-souffle*.6-.13*salut;
      tete.rotation.x=-.19*salut;
      brasGauche.rotation.z=.16+.55*salut;
      avantBrasGauche.rotation.set(-Math.PI*salut,0,-.16-.87*salut,'ZXY');
    }
    return {racine,poser};
  }
  const agent = terminal();
  const direction=directrice(), gona=direction.racine;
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
  const chemin = [[2,rx+2.6,rz-1],[4.3,0,seuil+2.25],[5.8,0,seuil],[6.7,0,seuil-1.6],[8,px,pz+1.5]];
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

  const contenu = $('contenu'), fiche = $('fiche');
  const heure = at => at ? at.slice(11,19) : 'non renseignée';
  // Date et heure d'un horodatage ISO, sans conversion ni invention (heure d'origine du serveur).
  function quand(at, court=false) {
    if (typeof at !== 'string' || at.length < 16) return 'non renseignée';
    const jour = at.slice(8,10)+'/'+at.slice(5,7), h = at.slice(11,court ? 16 : 19);
    return jour+' '+h;
  }
  let parId, ordonnes, missions, prioritaire, courante, panneauFiltre = null;
  // Dernier titre connu par référence : un titre n’est jamais emprunté à une autre référence.
  const titresParRef = {};
  function noterTitre(ref, titre) {
    if (ref && titre) titresParRef[ref] = titre;
    return titre;
  }
  function libelleOrigine() {
    if (indisponible) return 'Source réelle indisponible';
    if (source.fictif) return 'Démo fictive';
    const base = estVide() ? 'Source réelle · aucune tâche' : 'Source réelle · lecture seule';
    if (perime) return base+' · données périmées · dernier succès '+heure(source.temps);
    return base+(source.temps ? ' · instantané '+heure(source.temps) : '');
  }
  function majEntete() {
    $('origine').textContent = libelleOrigine();
    $('origine').classList.toggle('perime', perime && !indisponible);
    $('reessayer').hidden = !(indisponible || perime);
  }
  function preparer() {
    parId = Object.fromEntries(source.postes.map(p=>[p.id,p]));
    ordonnes = Object.keys(postes).map(id=>parId[id]);
    missions = ordonnes.filter(p=>p.mission.ref!=null);
    prioritaire = missions.find(p=>p.mission.etat_code==='bloque');
    courante = missions.find(p=>p.mission.etat_code==='en_cours') ?? missions[0];
    for (const id of compteurs) {
      $(id).textContent = source.compteurs[id] ?? '–';
      $(id).closest('button').disabled = indisponible;
    }
    for (const p of source.postes) if (p.mission.ref) noterTitre(p.mission.ref, p.mission.titre);
    for (const h of source.hors_scene) noterTitre(h.ref, h.titre);
    majEntete();
  }
  preparer();
  // État antérieur par référence : postes ET hors scène. Une même référence garde son état
  // quand elle change d’emplacement (un poste n’est pas une identité).
  function etatsParRef(s) {
    const etats = new Map();
    for (const p of s.postes) if (p.mission.ref) etats.set(p.mission.ref, p.mission.etat_code);
    for (const h of s.hors_scene) etats.set(h.ref, h.etat_code);
    return etats;
  }
  // Base fiable d’état antérieur : absente tant qu’aucun instantané réel n’a été lu (premier chargement, reprise).
  let etatsPrecedents = indisponible ? null : etatsParRef(source);
  // ── « Depuis ma dernière visite » : même mécanique que la Vue légère ──────────────
  // Mémoire par référence (postes ET hors scène), jamais par numéro de poste ni liste tronquée.
  // Clé et contrat de la Vue légère (`atelier:visite:<lecteur>:<board>`) : une carte par vue.
  const CLE_VISITE = 'atelier:visite:sunset3d:'+board;
  let visitePrecedente = reel ? undefined : null;
  function lireVisite() {
    try {
      const brut = JSON.parse(localStorage.getItem(CLE_VISITE) || 'null');
      if (!brut || typeof brut.at !== 'string' || !Number.isFinite(Date.parse(brut.at)) ||
          !brut.refs || typeof brut.refs !== 'object' || Array.isArray(brut.refs)) return null;
      const refs = {};
      for (const [ref, code] of Object.entries(brut.refs)) if (typeof code === 'string') refs[ref] = code;
      return {refs, at: brut.at};
    } catch { return null; }
  }
  // Comme la Vue légère : le point de comparaison est celui de la visite précédant la page,
  // puis chaque lecture réussie l'écrit pour la prochaine visite. Aucune lecture en échec n'écrit.
  function remember(s) {
    if (!reel || s.fictif || indisponible) return;
    if (visitePrecedente === undefined) visitePrecedente = lireVisite();
    try {
      const refs = {};
      for (const [ref, code] of etatsParRef(s)) refs[ref] = code;
      localStorage.setItem(CLE_VISITE, JSON.stringify({refs, at: s.temps}));
    } catch { if (visitePrecedente === undefined) visitePrecedente = null; }
  }
  remember(source);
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
  // Identité d'une mission = sa référence (jamais un numéro de poste, qui peut changer d'occupant).
  function posteDeRef(ref) {
    if (!ref) return '';
    const p = source.postes.find(p=>p.mission.ref===ref);
    return p ? p.id : '';
  }
  function horsDeRef(ref) {
    return ref ? source.hors_scene.find(h=>h.ref===ref) || null : null;
  }
  function titreDeRef(ref) {
    if (!ref) return '';
    const id = posteDeRef(ref);
    if (id) return noterTitre(ref, parId[id].mission.titre);
    const h = horsDeRef(ref);
    if (h) return noterTitre(ref, h.titre);
    // Référence absente de l’instantané : son propre dernier titre, sinon la référence elle-même.
    return titresParRef[ref] || ref;
  }
  function suivre(ref) {
    suivi = ref || '';
    suiviTitre = suivi ? titreDeRef(suivi) : '';
  }
  function etiquettePoste(id) {
    const nom = parId[id]?.nom || id;
    return nom.replace(/ · Production$/,'');
  }
  function texteSuivi() {
    if (visite) return 'Visite guidée · '+etiquettePoste(visite)+' · '+(refVue ? titreDeRef(refVue) : 'libre');
    if (!suivi) return '';
    if (posteDeRef(suivi)) return 'Mission suivie · '+titreDeRef(suivi);
    if (horsDeRef(suivi)) return 'Mission suivie · '+titreDeRef(suivi)+' · hors scène';
    return 'Mission suivie · '+titreDeRef(suivi)+' · absente de l’instantané';
  }
  function majSuivi() {
    const el = $('suivi-ligne'), texte = texteSuivi();
    if (el.dataset.texte !== texte) { el.dataset.texte = texte; el.textContent = texte; }
    el.hidden = !texte;
    majReprise();
    $('suivi').hidden = el.hidden && $('reprise').hidden;
  }
  // ── Reprise : ce qui demande l'attention, l'action unique, et ce qui a changé ──────
  // Une action principale seulement, désignée par sa référence stable (jamais un rang ni un titre).
  // Sans point de comparaison : « État actuel ». Jamais d'urgence ni de progrès inventés.
  let annonceRef = '', refAbsente = '', derniereReprise = null, boiteSuivi = '', apresBandeau = null;
  function missionsToutes() {
    const liste = [];
    for (const id of Object.keys(postes)) {
      const p = parId[id];
      if (p?.mission?.ref) liste.push({ref: p.mission.ref, m: p.mission, hote: id});
    }
    for (const h of source.hors_scene) liste.push({ref: h.ref, m: h, hote: ''});
    return liste;
  }
  function preuveAt(m) {
    if (m?.preuve && typeof m.preuve.at === 'string' && m.preuve.at) return m.preuve.at;
    const e = Array.isArray(m?.echange) && m.echange.length ? m.echange[m.echange.length-1] : null;
    return e && typeof e.at === 'string' ? e.at : '';
  }
  function fraicheur(x) { return preuveAt(x.m) || x.m.maj || ''; }
  function plusRecent(a, b) {
    const da = Date.parse(fraicheur(a)) || 0, db = Date.parse(fraicheur(b)) || 0;
    return db - da || (a.ref < b.ref ? -1 : a.ref > b.ref ? 1 : 0);
  }
  function resoudreRef(ref) { return !!ref && !!(posteDeRef(ref) || horsDeRef(ref)); }
  function calculerReprise() {
    const comparaison = indisponible ? null : (visitePrecedente || null);
    const liste = indisponible ? [] : missionsToutes();
    const parCode = c => liste.filter(x=>x.m.etat_code===c).sort(plusRecent);
    const decisions = parCode('a_toi'), resultats = parCode('termine');
    // Un blocage sur lequel on peut agir (action déclarée) passe devant les autres.
    const blocages = parCode('bloque').sort((a,b)=>
      (b.m.blocage?.action ? 1 : 0) - (a.m.blocage?.action ? 1 : 0) || plusRecent(a,b));
    const res = resultats[0] || null;
    const nouveau = !!(res && comparaison && comparaison.refs[res.ref] !== 'termine');
    const principal = decisions[0] || blocages[0] || res || null;
    let action = null;
    if (principal) {
      const verbe = {a_toi:'Examiner', bloque:'Voir le blocage', termine:'Voir le résultat'}[principal.m.etat_code]
        || 'Voir le dossier';
      action = {ref: principal.ref, texte: verbe+' · '+titreCourt(titreDeRef(principal.ref), 44)};
    }
    return {comparaison, decisions, blocages, resultats, res, nouveau, action};
  }
  function fixeTexte(id, texte) {
    const e = $(id);
    if (e.textContent !== texte) e.textContent = texte;
    e.hidden = !texte;
    return texte;
  }
  function majReprise() {
    const bloc = $('reprise');
    if (!bloc) return;
    const r = calculerReprise();
    // Référence annoncée disparue : son absence est signalée, jamais remplacée en silence.
    if (annonceRef && !resoudreRef(annonceRef)) refAbsente = annonceRef;
    if (refAbsente && resoudreRef(refAbsente)) refAbsente = '';
    annonceRef = r.action ? r.action.ref : '';
    const tete = r.comparaison
      ? 'Depuis ma dernière visite · '+quand(r.comparaison.at, true)
      : 'État actuel';
    const perimeNote = perime && !indisponible ? ' · données périmées' : '';
    let dec, blo, res, abs;
    if (indisponible) {
      dec = 'Source réelle indisponible : aucune décision lisible';
      blo = ''; res = ''; abs = '';
    } else {
      if (r.decisions.length) {
        const d0 = r.decisions[0];
        dec = (r.decisions.length === 1 ? '1 décision t’attend · '
          : r.decisions.length+' décisions t’attendent · la plus récente : ')
          + titreCourt(titreDeRef(d0.ref), 60);
      } else dec = 'Aucune décision en attente';
      const b0 = r.blocages[0];
      if (!b0) blo = 'Aucun blocage';
      else {
        const cause = b0.m.blocage?.cause, action = b0.m.blocage?.action;
        blo = (r.blocages.length > 1 ? r.blocages.length+' blocages · ' : 'Blocage · ')
          + titreCourt(titreDeRef(b0.ref), 48) + ' · '
          + (cause ? titreCourt(cause, 60) : 'cause non renseignée')
          + (action ? ' · à faire : '+titreCourt(action, 60) : '');
      }
      if (!r.res) res = 'Aucun résultat';
      else {
        const at = preuveAt(r.res.m);
        res = 'Dernier résultat · '+titreCourt(titreDeRef(r.res.ref), 48)+' · '+
          (at ? quand(at, true) : 'date non renseignée')+
          (r.nouveau ? ' · nouveau depuis ta dernière visite' : '');
      }
      abs = refAbsente ? 'Référence absente de l’instantané · '+refAbsente : '';
    }
    const t = fixeTexte('reprise-tete', tete+perimeNote);
    const d = fixeTexte('reprise-decision', dec);
    const b = fixeTexte('reprise-blocage', blo);
    const s = fixeTexte('reprise-resultat', res);
    const a = fixeTexte('reprise-absente', abs);
    const bouton = $('reprise-action');
    if (r.action) {
      if (bouton.dataset.ref !== r.action.ref) bouton.dataset.ref = r.action.ref;
      if (bouton.textContent !== r.action.texte) bouton.textContent = r.action.texte;
      bouton.hidden = false;
    } else { bouton.hidden = true; bouton.dataset.ref = ''; }
    derniereReprise = {tete:t, decision:d, blocage:b, resultat:s, absence:a, annonce:annonceRef,
      action:r.action, decisions:r.decisions.map(x=>x.ref), blocages:r.blocages.map(x=>x.ref),
      resultats:r.resultats.map(x=>x.ref), nouveau:r.nouveau,
      comparaison:r.comparaison ? {at:r.comparaison.at, refs:Object.keys(r.comparaison.refs).length} : null};
    // Le bandeau grandit ou rétrécit (lignes, bouton) : les bulles d'agents se replacent hors de lui.
    const q = bloc.getBoundingClientRect();
    const cle = Math.round(q.width)+'x'+Math.round(q.height)+(bloc.hidden ? 'h' : '');
    if (cle !== boiteSuivi) { boiteSuivi = cle; if (apresBandeau) apresBandeau(); }
  }
  function cibleFiche(ref, libre='') {
    return ref ? posteDeRef(ref) : libre;
  }
  const resume=$('focus');
  function actualiserResume() {
    const suivie = suivi ? missions.find(p=>p.mission.ref===suivi) : null;
    const horsSuivie = suivi && !suivie ? horsDeRef(suivi) : null;
    let cible = null, libelle = '';
    if (prioritaire) {
      cible = {id:prioritaire.id, m:prioritaire.mission}; libelle = 'Blocage prioritaire';
    } else if (suivie) {
      cible = {id:suivie.id, m:suivie.mission}; libelle = 'Mission suivie';
    } else if (horsSuivie) {
      cible = {ref:horsSuivie.ref, m:{titre:horsSuivie.titre, etat:horsSuivie.etat,
        responsable:horsSuivie.responsable, blocage:null}};
      libelle = 'Mission suivie · hors scène';
    } else if (suivi) {
      cible = {ref:suivi, m:{titre:titreDeRef(suivi),
        etat:'Absente de l’instantané', responsable:'—', blocage:null}};
      libelle = 'Mission suivie · absente';
    } else if (courante) {
      cible = {id:courante.id, m:courante.mission}; libelle = 'Mission en cours';
    }
    resume.hidden = !cible;
    if (!cible) return;
    const m = cible.m, cause = m.blocage?.cause;
    resume.replaceChildren();
    ajouter('small',libelle+' · '+(source.compteurs.production ?? '–')+' en production · '+m.responsable,'',resume);
    ajouter('strong',m.titre,'',resume);
    ajouter('span',m.etat+(cause ? ' · '+cause : ''),'',resume);
    resume.onclick=()=>cible.id ? selectionner(cible.id) : selectionnerRef(cible.ref);
  }
  const noms={agent:'Agent rétro',gona:source.gona.nom};
  let selection='', panneau='', suivi='', suiviTitre='', visite='', survol='', etape='ensemble', t=0, animation, mode='manuel';
  let chargement=false;
  // Trois notions distinctes : suivi = mission de travail (référence suivie) ; refVue = référence
  // affichée par le volet (cible de visite pendant Rejouer) ; retourVisite = point de retour de la visite.
  let refVue='', visiteActive=false, retourVisite=null;
  actualiserResume();
  majSuivi();
  // Action principale du bandeau : un clic, un lieu (approche courte), une mission (fiche).
  $('reprise-action').onclick=()=>{
    const ref = $('reprise-action').dataset.ref;
    if (!ref) return;
    refAbsente = '';
    selectionnerRef(ref);
    majReprise();
  };
  function elementHors(h) {
    const ligne=ajouter('button','','hors-item');
    ligne.dataset.hors=h.ref;
    ajouter('strong',h.titre,'',ligne);
    ajouter('small',h.etat+' · '+h.responsable+' · '+h.ref,'',ligne);
    ligne.onclick=()=>selectionnerRef(h.ref);
  }
  function listerHors(code=null) {
    const items=code===null ? source.hors_scene : source.hors_scene.filter(h=>h.etat_code===code);
    if (!items.length) return 0;
    ajouter('h3',(code===null ? 'Hors scène · ' : 'Hors scène correspondants · ')+items.length,'',contenu);
    for (const h of items) elementHors(h);
    return items.length;
  }
  // Champs communs d'un dossier (poste, hors scène) : cause, dernière preuve datée, prochaine étape.
  function prochaineEtape(m) {
    if (typeof m.prochaine_etape === 'string' && m.prochaine_etape) return m.prochaine_etape;
    if (m.etat_code === 'a_toi') return 'décision attendue de Thibaud (onglet « À toi » de Mission Control)';
    if (m.blocage?.action) return m.blocage.action;
    return '';
  }
  function detailsDossier(m) {
    if (typeof m.etat === 'string') ajouter('div','État · '+m.etat);
    if (m.preuve && typeof m.preuve.at === 'string' && m.preuve.at)
      ajouter('div','Dernière preuve · '+quand(m.preuve.at)+
        (Number.isInteger(m.preuve.etape) ? ' · étape '+m.preuve.etape : ''));
    else {
      const e = Array.isArray(m.echange) && m.echange.length ? m.echange[m.echange.length-1] : null;
      if (e && typeof e.at === 'string' && e.at)
        ajouter('div','Dernière trace datée · '+quand(e.at)+' · '+e.texte);
    }
    if ('maj' in m) ajouter('div','Dernière mise à jour · '+heure(m.maj));
    if ('blocage' in m) {
      ajouter('p',m.blocage ? '⚠ Blocage'+(m.blocage.cause ? ' · '+m.blocage.cause : '') : 'Aucun blocage',
        m.blocage ? 'alerte' : '');
      if (m.blocage) {
        const {categorie,detail,action}=m.blocage;
        if (categorie) ajouter('small',categorie[0].toUpperCase()+categorie.slice(1));
        ajouter('p',detail ? 'Cause métier · '+detail : 'Cause détaillée indisponible');
        if (action) ajouter('p','Action utile · '+action);
      }
    }
    const suite = prochaineEtape(m);
    if (typeof m.etat_code === 'string')
      ajouter('div','Prochaine étape · '+(suite || 'non annoncée'));
    const a=m.avancement;
    if (a) ajouter('p','Avancement déclaré · '+a.faites+(a.total == null ? '' : '/'+a.total)+' '+a.unite);
    if (m.resultat) ajouter('p',m.resultat);
    if (Array.isArray(m.echange)) {
      if (m.echange.length) {
        ajouter('h3','Échange associé');
        messages(m.echange);
      } else ajouter('p','Aucun échange associé');
    }
  }
  function remplirFiche(id, ref) {
    const p = id ? parId[id] : null;
    if (indisponible && p) {
      const m = p.mission;
      $('titre').textContent = p.nom;
      ajouter('small','Zone '+p.zone+' · '+(m.ref ?? 'Référence non renseignée'));
      ajouter('h3',m.titre);
      ajouter('div','Responsable · '+m.responsable);
      ajouter('div','État · '+m.etat);
      ajouter('div','Dernière mise à jour · '+heure(m.maj));
      ajouter('small',provenance());
      return;
    }
    if (!ref) {
      if (!p) {
        $('titre').textContent = 'Poste indisponible';
        ajouter('small','Aucun poste associé');
        ajouter('p','La fiche ne correspond à aucun poste ni aucune mission de l’instantané actuel.','explication');
        ajouter('small',provenance());
        return;
      }
      // Poste sans mission : la visite guidée ne déclare aucune activité.
      $('titre').textContent = p.nom;
      ajouter('small','Zone '+p.zone+' · aucune mission');
      ajouter('h3','Poste libre');
      ajouter('p','Aucun agent ne travaille à ce poste dans cet instantané.');
      if (estVide()) ajouter('p',alerteVide,'explication');
      if (visite) ajouter('p','Visite guidée : la caméra montre ce poste ; aucune activité n’y est déclarée.','explication');
      ajouter('small',provenance());
      return;
    }
    const hote = posteDeRef(ref);
    if (hote) {
      const {nom,zone,mission:m} = parId[hote];
      $('titre').textContent = nom;
      ajouter('small','Zone '+zone+' · '+m.ref);
      ajouter('h3',m.titre);
      ajouter('div','Responsable · '+m.responsable);
      detailsDossier(m);
      ajouter('small',provenance());
      return;
    }
    const h = horsDeRef(ref);
    if (h) {
      $('titre').textContent = h.titre;
      ajouter('small','Hors scène · '+h.ref);
      ajouter('div','Responsable · '+h.responsable);
      detailsDossier(h);
      ajouter('p','Cette mission n’occupe plus de poste dans la villa : elle est hors scène. '+
        'Sa fiche complète reste dans Mission Control.','explication');
      ajouter('small',provenance());
      return;
    }
    $('titre').textContent = titreDeRef(ref) || 'Mission indisponible';
    ajouter('small','Mission absente de l’instantané · '+ref);
    ajouter('p','Cette mission ne figure plus dans l’instantané actuel : elle a été retirée du tableau ou n’est plus lisible. '+
      'Aucune autre mission n’est affichée à sa place.','explication');
    ajouter('small',provenance());
  }
  function cleFocus(el) {
    if (el.id) return '#'+el.id;
    for (const attr of ['poste','actif','hors','personnage'])
      if (el.dataset && el.dataset[attr]) return '[data-'+attr+'="'+el.dataset[attr]+'"]';
    return '';
  }
  function afficher(type,ref=refVue,cible='',filtre=null,force=false) {
    if (type==='fiche') cible = cibleFiche(ref, cible);
    if (!force && type!=='liste' && type===panneau && cible===selection && ref===refVue) { majSuivi(); return; }
    if (panneau==='fil' && type!=='fil' && mode==='manuel') {
      gona.rotation.y=troisQuarts;
      direction.poser(t,0);
    }
    // Redessin de la même vue (nouvelles données, changement de validité) : garder défilement et focus.
    const memeVue = type===panneau && cible===selection && ref===refVue &&
      (type!=='liste' || (filtre||null)===(panneauFiltre||null));
    const defil = fiche.scrollTop;
    const focus = contenu.contains(document.activeElement) ? cleFocus(document.activeElement) : '';
    selection=cible;
    panneau=type;
    // Le volet affiche cette référence ; la mission de travail (suivi) n’est changée que par
    // une action explicite (ouvrir un dossier) ou par une restauration.
    refVue=ref;
    if (suivi) suiviTitre = titreDeRef(suivi);
    majSuivi();
    fiche.hidden=!type;
    contenu.replaceChildren();
    if (type==='liste' || type==='active') {
      panneauFiltre = type==='active' ? null : filtre;
      const code = type==='active' ? 'en_cours' : filtre;
      $('titre').textContent=type==='active' ? 'Production en cours' : filtre ? 'Liste filtrée' : 'Liste des postes et personnages';
      if (type==='liste' && filtre) ajouter('p',texteFiltre(filtre),'explication');
      else if (type==='liste' && explicationListe) ajouter('p',explicationListe,'explication');
      else if (type==='liste' && estVide()) ajouter('p',alerteVide,'explication');
      if (type==='liste' && !filtre) for (const [cle,nom] of Object.entries(noms)) {
        const ligne=ajouter('button',nom);
        ligne.dataset.personnage=cle;
        ligne.onclick=()=>selectionner(cle);
      }
      for (const p of source.postes) {
        if (code && p.mission.etat_code!==code) continue;
        const m=p.mission, ligne=ajouter('button',p.nom);
        ligne.dataset.poste=p.id;
        ajouter('small',m.titre+' · '+m.responsable+' · '+m.etat,'',ligne);
        ligne.onclick=()=>selectionner(p.id);
      }
      listerHors(code);
      if (type==='active' || (!code && !filtre)) listerActifs();
    } else if (type==='actif') {
      const id = cible.slice(6);
      const a = actifs.find(x=>x.id===id);
      const connu = actifsConnus.get(id);
      const etat = etatActifs();
      if (!a) {
        // Trois états distincts : jamais de fin conclue sur une panne ni sur une liste tronquée.
        $('titre').textContent = connu?.nom || 'Exécution non affichée';
        if (connu?.titre) ajouter('h3', connu.titre);
        ajouter('small','Exécution · '+id);
        if (etat !== 'confirme') {
          ajouter('small','État inconnu · activité non vérifiée');
          ajouter('p','La dernière lecture des agents a échoué ou n’a pas abouti : cette exécution n’est ni confirmée active, ni déclarée terminée.','explication');
        } else if (actifsInfo.tronque > 0) {
          ajouter('small','Hors des 8 affichés · état à confirmer');
          ajouter('p','Cet agent n’est pas parmi les 8 exécutions affichées et la liste est tronquée (total '+
            actifsInfo.total+') : son état n’est pas confirmé, aucune fin n’est conclue.','explication');
        } else {
          ajouter('small','Agent inactif · fin confirmée');
          ajouter('p','Cette exécution n’est plus active : elle ne figure plus dans la télémétrie vérifiée de cet instantané.','explication');
        }
        ajouter('small',provenanceActifs());
      } else {
        $('titre').textContent = a.nom;
        ajouter('small', etat === 'confirme'
          ? 'Agent actif · '+(a.source==='cli' ? 'Codex CLI' : 'worker Hermes')
          : 'Dernière observation · état inconnu');
        if (a.mission) {
          ajouter('h3', a.mission.titre || 'Mission sans titre');
          ajouter('div','Mission vérifiée · '+a.mission.ref);
        } else {
          ajouter('h3','Sans attribution');
          ajouter('p','Aucune mission vérifiée n’est rattachée à cette exécution : elle est affichée sans attribution.','explication');
        }
        ajouter('div','Dernière activité vérifiée · '+heure(a.activite.at)+' · '+GENRES[a.activite.genre]);
        if (a.modele_observe) ajouter('div','Modèle observé · '+a.nom);
        else {
          ajouter('div','Modèle non observé');
          if (a.modele_demande) ajouter('small','Modèle demandé par la carte, non observé · '+a.modele_demande);
        }
        // Le blocage reste lisible à côté du pourcentage, jamais remplacé par lui.
        const bloc = a.blocage ? ' · ⚠ Blocage'+(a.blocage.cause ? ' · '+a.blocage.cause : '') : ' · Aucun blocage';
        if (a.progression) ajouter('div','Progression réelle · '+a.progression.pct+' % des étapes validées ('+
          a.progression.faites+'/'+a.progression.total+')'+bloc, a.blocage ? 'alerte' : '');
        else {
          ajouter('div', a.etat ? 'Progression non déclarée · état · '+a.etat : 'Progression non déclarée');
          ajouter('p', a.blocage ? '⚠ Blocage'+(a.blocage.cause ? ' · '+a.blocage.cause : '') : 'Aucun blocage',
            a.blocage ? 'alerte' : '');
        }
        ajouter('small', a.poste ? 'Poste · '+parId[a.poste].nom : (a.mission ? 'Mission hors des postes affichés · affichée sans attribution' : 'Aucun poste attribué'));
        ajouter('small',provenanceActifs());
      }
    } else if (type==='agent') {
      $('titre').textContent='Agent rétro · Production';
      ajouter('p','Visite guidée : l’agent rétro traverse la villa jusqu’au Poste 1. Il ne déclare aucune activité.','explication');
      const hote=parId['poste-1'].mission;
      if (indisponible) ajouter('p','État du Poste 1 indisponible.');
      else if (hote.ref) ajouter('p','Poste 1 · '+hote.titre+' · '+hote.etat);
      else ajouter('p','Poste 1 · libre : aucun agent ne travaille à ce poste.');
      const reelle=prioritaire ?? courante;
      if (!indisponible) {
        if (estVide()) ajouter('p','Tableau vide : aucune mission dans l’instantané.');
        else if (reelle) ajouter('p','Activité réelle · '+etiquettePoste(reelle.id)+' · '+reelle.mission.titre+' · '+reelle.mission.etat);
      }
      ajouter('button','Suivre la visite jusqu’au Poste 1').onclick=()=>selectionner('agent');
    } else if (type==='fil') {
      $('titre').textContent=reel ? 'GONA · conversation' : 'GONA · conversation (lecture seule)';
      if (!reel) ajouter('b','Lecture seule · aucun envoi');
      ajouter('p',source.gona.role);
      if (reel) {
        const parler=ajouter('button','Parler à GONA');
        parler.id='parler-gona';
        parler.onclick=()=>{
          if (window.parent !== window) {
            window.parent.postMessage({source:'gona-atelier',type:'conversation:ouvrir'},location.origin);
          } else {
            info.textContent="Ouvre l'onglet Atelier de Mission Control pour parler à GONA.";
          }
        };
        const info=ajouter('p','');
        info.setAttribute('aria-live','polite');
      } else messages(source.gona.fil);
      ajouter('p',source.gona.note);
    } else if (type==='fiche') {
      remplirFiche(cible, ref);
    }
    // Défilement rétabli une fois le contenu reconstruit (sinon le volet vide le borne à 0).
    fiche.scrollTop = memeVue ? defil : 0;
    if (focus) {
      const suivant = (focus[0]==='#' ? document : contenu).querySelector(focus);
      if (suivant && typeof suivant.focus==='function') suivant.focus({preventScroll:true});
      else $('fermer').focus();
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
  const observateur=ensemble().position.sub(gona.position);
  const troisQuarts=Math.atan2(observateur.x,observateur.z)-Math.PI/4;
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
  }

  const visee=new T.Raycaster();
  const visibles=mesh=>mesh.visible;
  function degagerPoste() {
    for (const mesh of bandeau) mesh.visible=true;
    const dalle=ecrans.get(selection);
    if (panneau!=='fiche' || !dalle) return;
    scene.updateMatrixWorld();
    const direction=dalle.position.clone().sub(camera.position);
    visee.far=direction.length();
    visee.set(camera.position,direction.normalize());
    const premier=visee.intersectObjects(opaques.filter(visibles),false)[0]?.object;
    if (bandeau.includes(premier)) premier.visible=false;
  }

  let pulse = null, animationPulse = 0, minuteurPulse = 0, heureIdentite = -1;
  const teintePulse = new T.Color();
  // Résultat confirmé : le terminal du poste concerné s’allume brièvement (jamais pour décorer).
  // En mouvement réduit, éclat fixe sans animation puis extinction au bout de 2,5 s.
  function allumerPoste(id) {
    if (!ecrans.has(id)) return false;
    cancelAnimationFrame(animationPulse);
    clearTimeout(minuteurPulse);
    pulse = {id, debut: performance.now(), duree: reduit.matches ? 0 : 2100, fixe: reduit.matches};
    if (reduit.matches) {
      dessiner();
      minuteurPulse = setTimeout(() => { pulse = null; dessiner(); }, 2500);
    } else {
      const battre = () => {
        if (!pulse) return;
        dessiner();
        if (performance.now() - pulse.debut < pulse.duree) animationPulse = requestAnimationFrame(battre);
        else { pulse = null; dessiner(); }
      };
      animationPulse = requestAnimationFrame(battre);
    }
    return true;
  }
  function rafraichirIdentite() {
    if (!panorama || !window.SunsetPanorama?.atmosphere) return;
    const h = panorama.heure();
    if (Math.abs(h - heureIdentite) < 1/600) return;
    heureIdentite = h;
    identite.rafraichir(window.SunsetPanorama.atmosphere(h));
  }
  function dessiner() {
    degagerPoste();
    // Conserver la villa entière sur les écrans étroits, sans éloigner les gros plans.
    const distance=camera.position.distanceTo(cible);
    const vertical=Math.max(.425, Math.min(.95,.39/camera.aspect), .53/camera.aspect*doux(distance,6,26));
    camera.fov=2*Math.atan(vertical)*180/Math.PI;
    const w=canvas.width, h=canvas.height;
    const portrait=window.innerWidth<=660;
    // Volet ouvert en paysage (ex. 844 × 390) : réserver sa place, y compris sur le plan large,
    // pour que le local technique reste atteignable au pointeur.
    const marge = Math.max(decalage, (!portrait && !fiche.hidden) ? 1 : 0);
    camera.setViewOffset(w,h,portrait ? 0 : Math.min(w*.2,205)*marge,
      portrait ? h*.215*decalage : 0,w,h);
    camera.lookAt(cible);
    const reste = pulse ? (pulse.fixe ? 1 : Math.max(0, 1 - (performance.now() - pulse.debut) / pulse.duree)) : 0;
    for (const mesh of cibles.filter(visibles)) {
      const id=mesh.userData.id;
      mesh.material.emissive.setHex(id===survol ? 0x996332 : id===selection ? 0x703423 : 0);
      if (mesh.userData.emissive) mesh.material.emissive.add(mesh.userData.emissive);
      if (reste > 0 && id === pulse.id && ecrans.get(id) === mesh)
        mesh.material.emissive.add(teintePulse.setHex(0x49e9ff).multiplyScalar(.5 + 1.6 * reste));
    }
    if (panorama) panorama.rafraichir(camera);
    rafraichirIdentite();
    renderer.render(scene,camera);
    majBulles();
    Object.assign(document.body.dataset,{etape,selection,panneau,pret:'1'});
  }
  function taille() {
    const w=canvas.clientWidth || 1, h=canvas.clientHeight || 1;
    camera.aspect=w/h;
    renderer.setSize(w,h,false);
    dessiner();
  }
  function nomDe(id) {
    if (id.startsWith('actif:')) {
      const a = actifs.find(x=>x.id===id.slice(6));
      return a ? a.nom+' · '+(a.mission?.titre || 'sans attribution') : 'Agent actif';
    }
    return noms[id] || parId[id]?.nom || '';
  }
  function identifier(id) {
    survol=id;
    status.textContent = indisponible ? alerte
      : id ? nomDe(id)
      : perime ? alertePerime() : '';
  }
  const historique=[];
  function personnages(t) {
    renderer.shadowMap.needsUpdate = true;
    agent.parent.position.copy(marche(t));
    agent.parent.rotation.y=Math.PI - 1.18*(1-doux(t,4,4.6)) + 1.35*doux(t,6.5,7.1)*(1-doux(t,7.6,8));
    // Distance absolue pour conserver la phase lors des sauts dans la prise.
    let distance=0;
    for (let i=1;i<chemin.length;i++) {
      const [a,x,z]=chemin[i-1], [b,X,Z]=chemin[i];
      distance+=fraction(t,a,b)*Math.hypot(X-x,Z-z);
    }
    for (const roue of agent.roues) roue.rotation.x=distance/rayonRoue;
    const tour=reduit.matches ? Number(t>=14 && t<17) : doux(t,14,15.4)*(1-doux(t,17,18.4));
    gona.rotation.y=troisQuarts+(faceCamera-troisQuarts)*tour;
    direction.poser(t,reduit.matches ? Number(t>=14 && t<17) : doux(t,14.7,15.5)*(1-doux(t,17,17.7)));
  }
  function prise(secondes) {
    t=borne(secondes,0,20);
    const index=debut.findLastIndex(d=>d<=t);
    etape=etapes[index];
    placer(cadrage(reduit.matches ? [0,3.8,5.45,7,8,11,8,15.5,19][index] : t));
    const fil=t>=15.25 && t<17;
    const auPoste=t>=8 && t<15.25;
    visite = auPoste ? 'poste-1' : '';
    const ref1 = parId['poste-1'].mission.ref || '';
    // Visite guidée : elle montre le Poste 1 tel qu’il est, libre ou occupé, sans inventer de mission.
    // Sa cible (refVue) est distincte de la mission de travail suivie : Rejouer ne change pas suivi.
    if (fil) afficher('fil', '', 'gona');
    else if (auPoste) afficher(etape==='mission' ? 'fiche' : '', ref1, 'poste-1');
    else afficher('', '', '');
    personnages(t);
    if (t===20) mode='manuel';
    dessiner();
  }
  // Courte approche de la caméra vers un poste : interrompable (pause, glissement, molette,
  // Échap, autre clic), saut direct en mouvement réduit. La fiche s'ouvre à l'arrivée.
  let approche = null;
  const APPROCHE_MS = 620;
  function approcher(id, ref, but, fin) {
    cancelAnimationFrame(animation);
    const depart = actuel();
    if (reduit.matches) { approche = null; placer(but); fin(); dessiner(); return; }
    approche = {id, ref, but, fin, depart, debut: performance.now()};
    mode = 'approche';
    function pas() {
      if (!approche) return;
      const p = approche;
      const u = doux(performance.now() - p.debut, 0, APPROCHE_MS);
      placer(vue(p.depart.position.clone().lerp(p.but.position, u),
        p.depart.point.clone().lerp(p.but.point, u),
        p.depart.marge + (p.but.marge - p.depart.marge) * u));
      dessiner();
      if (u < 1) { animation = requestAnimationFrame(pas); return; }
      approche = null;
      mode = 'manuel';
      p.fin();
    }
    pas();
  }
  function pause() {
    cancelAnimationFrame(animation);
    approche = null;
    if (panneau==='fil') direction.poser(t,1);
    mode='manuel';
    identifier('');
  }
  // Contexte de travail : référence suivie, volet, cadrage, lecture. Une visite guidée le met de côté
  // (retourVisite) sans toucher suivi ni le point de retour (historique).
  function contexteTravail() {
    return {vue:actuel(),selection,panneau,suivi,suiviTitre,refVue,visite,t,mode,
      scroll:fiche.scrollTop,focus:document.activeElement};
  }
  function entrerVisite() {
    if (!visiteActive) { retourVisite = contexteTravail(); visiteActive = true; }
  }
  function oublierVisite() { visiteActive = false; retourVisite = null; }
  // Sortie de visite (fin des 20 s, Retour, Échap) : restaurer le contexte de travail par référence.
  function quitterVisite() {
    if (!visiteActive || !retourVisite) return false;
    const r = retourVisite;
    oublierVisite();
    cancelAnimationFrame(animation);
    mode = r.mode || 'manuel';
    t = r.t;
    personnages(t);
    if (r.panneau === 'fil') { gona.rotation.y = faceCamera; direction.poser(t,1); }
    visite = r.visite || '';
    let cadre = r.vue;
    if (r.panneau === 'fiche' && r.suivi) {
      // La mission suivie peut avoir changé de poste pendant la visite : recadrer sur son poste actuel.
      const hote = posteDeRef(r.suivi);
      cadre = hote ? cadrePoste(hote) : ensemble();
    }
    placer(cadre);
    if (r.suivi && r.suiviTitre && !titresParRef[r.suivi]) titresParRef[r.suivi] = r.suiviTitre;
    if (suivi !== r.suivi) { suivre(r.suivi); actualiserResume(); }
    afficher(r.panneau, r.suivi, r.selection, r.panneau === 'liste' ? panneauFiltre : null, true);
    fiche.scrollTop = r.scroll;
    dessiner();
    (r.focus?.isConnected && r.focus !== document.body ? r.focus : $('retour')).focus();
    return true;
  }
  function allerA(s) {
    entrerVisite();
    pause();
    prise(s);
  }
  function rejouer() {
    entrerVisite();
    pause();
    prise(0);
    mode='guide';
    const depart=performance.now();
    function boucle() {
      const ecoule=(performance.now()-depart)/1000;
      prise(ecoule);
      if (ecoule<20) animation=requestAnimationFrame(boucle);
      else quitterVisite();
    }
    animation=requestAnimationFrame(boucle);
  }
  function memoriser() {
    pause();
    historique.push({vue:actuel(),selection,panneau,suivi,suiviTitre,visite,t,focus:document.activeElement,
      scroll:fiche.scrollTop});
  }
  function cadrePoste(id) {
    const [x,z]=postes[id];
    return id==='poste-1' ? poste() : vue(vec(x+1.35,2.6,z+3.1),vec(x,1,z),1);
  }
  // Un clic, un lieu, une mission : courte approche vers le bon terminal, puis la fiche à l'arrivée.
  function localiser(id) {
    const ref = parId[id].mission.ref || '';
    if (suivi !== ref) { suivre(ref); actualiserResume(); }
    const but = cadrePoste(id);
    approcher(id, ref, but, ()=>{ placer(but); afficher('fiche',ref,id); dessiner(); });
  }
  function accompagner() {
    mode='suivi';
    visite='';
    afficher('agent',suivi,'agent');
    const depart=performance.now();
    function avancer() {
      t=reduit.matches ? 8 : Math.min(8,2+(performance.now()-depart)/1000);
      personnages(t);
      if (t===8) {
        mode='manuel';
        visite='poste-1';
        localiser('poste-1');
        return;
      }
      const point=agent.parent.position.clone().add(vec(0,1,0));
      const fin=poste(), u=doux(t,6.6,8);
      // Rester sous le linteau, dans l’axe des vantaux pendant le franchissement.
      const sousLinteau=doux(t,3,4.5);
      const position=point.clone().add(vec(.7,3,4));
      position.x*=1-sousLinteau;
      position.y-=2.1*sousLinteau;
      placer(vue(position.lerp(fin.position,u),point.lerp(fin.point,u),1));
      dessiner();
      animation=requestAnimationFrame(avancer);
    }
    avancer();
  }
  function montrerActif(cle) {
    const a = actifs.find(x=>x.id===cle.slice(6));
    if (!a) return;
    const enVisite=visiteActive;
    oublierVisite();
    if (!enVisite && panneau!=='liste' && panneau!=='active' && (selection!==cle || !panneau)) memoriser();
    else pause();
    visite='';
    const t = terminaux.get(a.id);
    const x = t ? t.parent.position.x : 0, z = t ? t.parent.position.z : .9;
    placer(vue(vec(x+.85,1.95,z+2.35),vec(x,.95,z),1));
    afficher('actif',suivi,cle,null,true);
    dessiner();
    $('fermer').focus();
  }
  function selectionner(id) {
    if (id.startsWith('actif:')) return montrerActif(id);
    if (!Object.hasOwn(parId,id) && !Object.hasOwn(noms,id)) return;
    const enVisite=visiteActive;
    oublierVisite();
    // Une approche en cours est remplacée par la nouvelle cible : son point de retour est déjà pris.
    if (approche) pause();
    // La liste sert de raccourci vers la cible depuis le panneau courant.
    else if (!enVisite && panneau!=='liste' && panneau!=='active' && (selection!==id || !panneau)) memoriser();
    else pause();
    visite='';
    if (id==='agent') accompagner();
    else if (id==='gona') {
      placer(cadrage(15.5));
      afficher('fil',suivi,'gona');
      gona.rotation.y=faceCamera;
      const depart=performance.now();
      function saluer() {
        const u=reduit.matches ? 1 : doux(performance.now()-depart,0,640);
        direction.poser(t,u);
        dessiner();
        if (u<1) animation=requestAnimationFrame(saluer);
      }
      saluer();
    } else localiser(id);
    $('fermer').focus();
  }
  // Ouvrir une mission par sa référence : sur un poste (approche), hors scène (direct), ou absente.
  function selectionnerRef(ref) {
    if (!ref) return;
    const hote=posteDeRef(ref);
    if (hote) return selectionner(hote);
    const enVisite=visiteActive;
    oublierVisite();
    if (approche) pause();
    else if (!enVisite && panneau!=='liste' && panneau!=='active') memoriser();
    else pause();
    visite='';
    if (suivi !== ref) { suivre(ref); actualiserResume(); }
    // Hors scène ou absente : aucun trajet de caméra, la fiche s'ouvre directement.
    afficher('fiche',ref,'',null,true);
    dessiner();
    $('fermer').focus();
  }
  function fermer() {
    // Sortie de visite (Retour, Échap, croix) : rendre le contexte de travail, pas un arrêt à vide.
    if (quitterVisite()) return;
    // Approche en cours : Échap ou Retour l'interrompt et rend le cadrage d'avant l'approche.
    if (approche) {
      const point = historique[historique.length-1];
      const aRendre = point && point.panneau === panneau && point.selection === selection ? point : null;
      if (aRendre) historique.pop();
      pause();
      if (aRendre) { placer(aRendre.vue); fiche.scrollTop = aRendre.scroll; }
      dessiner();
      if (panneau) $('fermer').focus();
      return;
    }
    pause();
    const avant=historique.pop();
    if (avant) {
      t=avant.t;
      personnages(t);
      if (avant.panneau==='fil') {
        gona.rotation.y=faceCamera;
        direction.poser(t,1);
      }
      visite=avant.visite || '';
      let cadre=avant.vue;
      if (avant.panneau==='fiche' && avant.suivi) {
        // Retour sur la mission A par sa référence : jamais la mission qui occupe désormais le poste.
        const hote=posteDeRef(avant.suivi);
        if (!hote) cadre=ensemble();
        else if (hote!==avant.selection) cadre=cadrePoste(hote);
      }
      placer(cadre);
      // Titre mémorisé avec la référence : secours si l’instantané ne la connaît plus.
      if (avant.suivi && avant.suiviTitre && !titresParRef[avant.suivi])
        titresParRef[avant.suivi] = avant.suiviTitre;
      if (suivi !== avant.suivi) { suivre(avant.suivi); actualiserResume(); }
      afficher(avant.panneau,avant.suivi,avant.selection);
      fiche.scrollTop=avant.scroll;
    } else if (panneau) {
      visite='';
      placer(poste());
      afficher('',suivi,'');
    }
    dessiner();
    (avant?.focus?.isConnected && avant.focus!==document.body ? avant.focus : $('retour')).focus();
  }
  let explicationListe='';
  function liste(type,filtre=null,explication='') {
    quitterVisite();
    if (panneau!=='liste' && panneau!=='active') memoriser();
    explicationListe = filtre ? '' : explication;
    afficher(type,suivi,selection,filtre,true);
    dessiner();
    $('fermer').focus();
  }
  $('liste').onclick=()=>liste('liste');
  const codes={decision:'a_toi',blocage:'bloque',resultat:'termine'};
  const compteurDe={a_toi:'atoi',bloque:'blocages',termine:'resultats'};
  const singulier={a_toi:'décision',bloque:'blocage',termine:'résultat'};
  const pluriel={a_toi:'décisions',bloque:'blocages',termine:'résultats'};
  const vide={a_toi:'Aucune décision',bloque:'Aucun blocage',termine:'Aucun résultat'};
  function texteFiltre(code) {
    const postes=ordonnes.filter(p=>p.mission.etat_code===code).length;
    const hors=source.hors_scene.filter(h=>h.etat_code===code).length;
    const total=source.compteurs[compteurDe[code]] ?? postes+hors;
    if (!postes && !hors) return vide[code]+(total ? ' parmi les postes affichés' : ' dans la source');
    const nombre=total===1 ? '1 '+singulier[code] : total+' '+pluriel[code];
    const detail=hors ? ' · '+(postes ? postes+' sur un poste + '+hors+' hors scène' : hors+' hors scène') : '';
    return nombre+detail+' · choisissez un dossier';
  }
  for (const bouton of document.querySelectorAll('[data-filtre]')) {
    const filtre=bouton.dataset.filtre;
    bouton.onclick=()=>{
      if (indisponible) return;
      if (filtre==='active') return liste('active');
      const code=codes[filtre];
      const choix=ordonnes.filter(p=>p.mission.etat_code===code);
      const hors=source.hors_scene.some(h=>h.etat_code===code);
      const total=source.compteurs[compteurDe[code]] ?? choix.length;
      if (choix.length===1 && !hors && total<=1) return selectionner(choix[0].id);
      if (!choix.length && !hors) return liste('liste',null,texteFiltre(code));
      liste('liste',code);
    };
  }
  function cleSource(d) {
    return JSON.stringify({...d, temps:null});
  }
  let derniereCle = cleSource(source);
  function redessinerPanneau() {
    if (!panneau) return;
    afficher(panneau,refVue,selection,panneau==='liste' ? panneauFiltre : null,true);
  }
  function echecChargement() {
    if (indisponible) { identifier(survol); return false; }
    // Chargement initial réussi puis perte de fraîcheur : on garde le dernier instantané, signalé périmé.
    perime = true;
    majEntete();
    identifier(survol);
    return false;
  }
  async function actualiser() {
    if (!reel || chargement) return false;
    chargement = true;
    let d;
    try { d = await charger('reel'); }
    catch { chargement = false; return echecChargement(); }
    chargement = false;
    const reprise = indisponible;
    indisponible = false;
    perime = false;
    source = d;
    preparer();
    remember(d);
    // Résultat confirmé : éclat seulement sur une transition documentée vers « terminé »
    // d’une même référence. Référence sans état antérieur fiable (premier instantané, reprise) : neutre.
    const etatsCourants = etatsParRef(d);
    if (etatsPrecedents) {
      for (const [ref, code] of etatsCourants) {
        if (code !== 'termine') continue;
        const avant = etatsPrecedents.get(ref);
        if (!avant || avant === 'termine') continue;
        const hote = posteDeRef(ref);
        if (hote) allumerPoste(hote);
      }
    }
    etatsPrecedents = etatsCourants;
    // Changement de poste de la mission ouverte : recadrer sur elle (ou plan large si elle quitte
    // la scène ; recadrer de nouveau si elle y revient). Un autre dossier qui change ne recadre pas.
    let recadrage = null;
    if (panneau === 'fiche' && !visiteActive) {
      // La fiche suit la référence : nouveau poste, hors scène, ou absence explicite.
      if (!suivi && selection && parId[selection]?.mission.ref) suivre(parId[selection].mission.ref);
      const avantSelection = selection;
      selection = cibleFiche(suivi, selection);
      if (selection !== avantSelection) {
        const hote = suivi ? posteDeRef(suivi) : '';
        recadrage = hote ? cadrePoste(hote) : ensemble();
      }
    }
    suiviTitre = suivi ? titreDeRef(suivi) : '';
    const nouvelleCle = cleSource(d);
    const change = nouvelleCle !== derniereCle;
    derniereCle = nouvelleCle;
    majSuivi();
    actualiserResume();
    if (recadrage) placer(recadrage);
    if (change || reprise || recadrage) redessinerPanneau();
    identifier(survol);
    if (reprise || recadrage) dessiner();
    return true;
  }
  async function reessayer() { return actualiser(); }
  $('reessayer').onclick=()=>actualiser();
  if (reel) {
    setInterval(()=>{ if (!document.hidden) actualiser(); },20000);
    document.addEventListener('visibilitychange',()=>{ if (!document.hidden) actualiser(); });
  }
  $('ensemble').onclick=()=>{
    pause();
    placer(ensemble());
    dessiner();
  };
  $('retour').onclick=$('fermer').onclick=fermer;
  $('rejouer').onclick=rejouer;
  window.addEventListener('keydown',e=>{ if (e.key==='Escape') fermer(); });

  const rayon=new T.Raycaster(), doigts=new Map();
  let glisse=false, origine;
  function pointer(e) {
    const r=canvas.getBoundingClientRect();
    rayon.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
    return rayon.intersectObjects(opaques.filter(visibles),false)[0]?.object.userData.id || '';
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
      const angle=new T.Spherical().setFromVector3(camera.position.clone().sub(cible));
      angle.theta+=(avant.clientX-e.clientX)*.008;
      angle.phi=borne(angle.phi+(avant.clientY-e.clientY)*.006,.12,Math.PI/2);
      camera.position.setFromSpherical(angle).add(cible);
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
    if (id) selectionner(id);
    else { pause(); identifier(id); dessiner(); }
  };

  function ecran(id) {
    const r=canvas.getBoundingClientRect();
    const pieces=cibles.filter(m=>m.visible && m.userData.id===id);
    const points=pieces.map(m=>{
      const v=m.getWorldPosition(vec()).project(camera);
      return {x:r.left+(v.x+1)*r.width/2,y:r.top+(1-v.y)*r.height/2};
    });
    return points.find(p=>atteint(p,id)) || points[0];
  }
  function atteint(p,id) {
    return p && document.elementFromPoint(p.x,p.y)===canvas &&
      pointer({clientX:p.x,clientY:p.y})===id;
  }
  const xyz=({x,y,z})=>({x,y,z});
  // ── Agents réellement actifs (télémétrie Atelier) ──────────────────────────
  // Un terminal par exécution active distincte, aucun mouvement inventé, modèle
  // court seulement s'il est observé, progression seulement si des étapes
  // réelles sont déclarées (% des étapes validées, jamais le rang courant).
  const GENRES = {appel_modele:'appel au modèle observé', battement:'battement du worker',
    processus:'processus vivant'};
  const SLOTS_LIBRES = [[-.9,1.15],[0,1.15],[.9,1.15],[-.9,1.72],[0,1.72],[.9,1.72],[-1.75,1.4],[1.75,1.4]];
  const PEREMPTION_MS = 30000, REPLI_MS = 3000, REPLI_SEREIN_MS = 15000, SSE_REPRISE_MS = 30000;
  const bullesZone = $('bulles'), terminaux = new Map(), bulles = new Map();
  let actifs = [], actifsInfo = {total:0, tronque:0, temps:null, seuil:180};
  let actifsCle = '', actifsErreur = false, actifsPret = false, actifsVoie = 'repli';
  let actifsDernierSucces = 0, actifsChargement = false;
  let actifsPerime = false, actifsConnus = new Map();
  let actifEvts = null, actifPoll = null, actifRebond = null, actifReprise = null;

  function actifValide(a) {
    const m = a?.mission, p = a?.progression;
    return typeof a?.id === 'string' && a.id && !/^gona/i.test(a.id) &&
      (a.source === 'worker' || a.source === 'cli') &&
      typeof a.nom === 'string' && a.nom && typeof a.modele_observe === 'boolean' &&
      (m === null || (typeof m?.ref === 'string' && m.ref && typeof m.titre === 'string')) &&
      (a.poste === null || Object.hasOwn(postes, a.poste)) &&
      typeof a.activite?.at === 'string' && Object.hasOwn(GENRES, a.activite.genre) &&
      (a.blocage === null || typeof a.blocage?.cause === 'string') &&
      (a.etat === null || typeof a.etat === 'string') &&
      (p === null || (Number.isInteger(p?.faites) && Number.isInteger(p?.total) && Number.isInteger(p?.pct) &&
        p.total > 0 && p.faites >= 0 && p.faites <= p.total));
  }
  async function chargerActifs() {
    const fictif = !reel;
    const arret = new AbortController();
    const minuteur = setTimeout(()=>arret.abort(), 8000);
    try {
      const res = await fetch('/api/atelier/sunset3d/agents?'+(fictif ? 'monde=demo' : 'monde=reel&board='+board),
        {signal:arret.signal});
      if (res.status !== 200) throw Error();
      const d = await res.json();
      if (d?.ok !== true || d.fictif !== fictif || d.monde !== (fictif ? 'demo' : 'reel') ||
          !Number.isInteger(d.total) || d.total < 0 || !Number.isInteger(d.tronque) || d.tronque < 0 ||
          (!fictif && typeof d.temps !== 'string') ||
          !Array.isArray(d.agents) || d.agents.length > 8 || !d.agents.every(actifValide) ||
          new Set(d.agents.map(a=>a.id)).size !== d.agents.length) throw Error();
      return d;
    } finally { clearTimeout(minuteur); }
  }
  function retirerTerminal(cle) {
    const t = terminaux.get(cle);
    if (!t) return;
    scene.remove(t.parent);
    const dedans = new Set();
    t.parent.traverse(o=>{ if (o.isMesh) dedans.add(o); });
    for (const liste of [opaques, cibles]) {
      for (let i=liste.length-1; i>=0; i--) if (dedans.has(liste[i])) liste.splice(i,1);
    }
    terminaux.delete(cle);
  }
  function placerTerminaux() {
    // Poste lié par identité de mission vérifiée, sinon file centrale « sans attribution ».
    const parPoste = new Map(), libres = [];
    for (const a of actifs) {
      if (a.poste && Object.hasOwn(postes, a.poste)) {
        if (!parPoste.has(a.poste)) parPoste.set(a.poste, []);
        parPoste.get(a.poste).push(a);
      } else libres.push(a);
    }
    for (const [id, groupe] of parPoste) {
      const [x,z] = postes[id], n = groupe.length;
      groupe.forEach((a,i)=>{
        const t = terminaux.get(a.id);
        if (!t) return;
        const dx = (i-(n-1)/2)*.78;
        const base = id==='reception' ? [x+1.9, z+.95] : id==='technique' ? [x, z+1.5] : [x, z+1.15];
        t.parent.position.set(base[0]+dx, 0, base[1]);
        t.parent.rotation.y = id==='reception' ? -.5 : 0;
      });
    }
    libres.forEach((a,i)=>{
      const t = terminaux.get(a.id);
      if (!t) return;
      const [x,z] = SLOTS_LIBRES[Math.min(i, SLOTS_LIBRES.length-1)];
      t.parent.position.set(x, 0, z);
      t.parent.rotation.y = 0;
    });
  }
  function appliquerActifs(liste) {
    actifs = liste;
    for (const a of liste) actifsConnus.set(a.id, {nom:a.nom, titre:a.mission ? a.mission.titre : '', source:a.source});
    const vus = new Set(liste.map(a=>a.id));
    for (const cle of [...terminaux.keys()]) if (!vus.has(cle)) retirerTerminal(cle);
    for (const a of liste) if (!terminaux.has(a.id)) terminaux.set(a.id, terminal('actif:'+a.id));
    placerTerminaux();
    majBulles();
  }
  function titreCourt(t, n=34) {
    const plat = String(t || '').replace(/\s+/g,' ').trim();
    if (plat.length <= n) return plat;
    const coupe = plat.slice(0, n-1);
    const espace = coupe.lastIndexOf(' ');
    return (espace > n*.55 ? coupe.slice(0, espace) : coupe).trimEnd()+'…';
  }
  function texteBulle(a) {
    if (a.progression) return a.progression.pct+' %'+(a.blocage ? ' · Bloqué' : '');
    if (a.blocage) return 'Bloqué';
    return a.etat || '—';
  }
  function majBulles() {
    for (const cle of [...bulles.keys()]) {
      if (!terminaux.has(cle)) { bulles.get(cle).remove(); bulles.delete(cle); }
    }
    const r = canvas.getBoundingClientRect(), zone = bullesZone.getBoundingClientRect();
    if (!r.width || !r.height) return;
    // Le bandeau (reprise et mission suivie) est une zone de lecture : aucune bulle ne s'y pose,
    // sinon un clic sur la bulle tomberait sur le bandeau ou sur son action principale.
    const bandeau = $('suivi').hidden ? null : (q=>({left:q.left-zone.left, top:q.top-zone.top,
      right:q.right-zone.left, bottom:q.bottom-zone.top}))($('suivi').getBoundingClientRect());
    // Une bulle est ancrée par son bas (transform translate(-50%,-100%) : y = bas, y - h = haut).
    const geneBandeau = (o, y=o.y) => !!bandeau &&
      o.x + o.l/2 + 6 > bandeau.left && o.x - o.l/2 - 6 < bandeau.right &&
      y + 6 > bandeau.top && y - o.h - 6 < bandeau.bottom;
    const obstacles = opaques.filter(visibles);
    const candidates = [];
    for (const a of actifs) {
      let b = bulles.get(a.id);
      if (!b) {
        b = document.createElement('button');
        b.type = 'button';
        b.className = 'bulle';
        b.dataset.actif = a.id;
        const pct = document.createElement('span');
        pct.className = 'pct';
        const titre = document.createElement('span');
        titre.className = 'titre';
        b.append(pct, titre);
        b.onclick = ()=>selectionner('actif:'+a.id);
        bullesZone.append(b);
        bulles.set(a.id, b);
      }
      const pct = b.querySelector('.pct'), titre = b.querySelector('.titre');
      const libelle = texteBulle(a);
      const court = a.mission ? titreCourt(a.mission.titre) : 'Sans attribution';
      if (pct.textContent !== libelle) pct.textContent = libelle;
      if (titre.textContent !== court) titre.textContent = court;
      b.title = (a.mission ? a.mission.titre : 'Sans attribution')+' · '+a.nom;
      b.dataset.sans = a.mission ? '0' : '1';
      const t = terminaux.get(a.id);
      if (!t) { b.hidden = true; continue; }
      ancreBulles.set(t.parent.position.x, 1.5, t.parent.position.z);
      const p = ancreBulles.clone().project(camera);
      if (p.z > 1 || p.z < -1 || Math.abs(p.x) > 1.08 || Math.abs(p.y) > 1.08) { b.hidden = true; continue; }
      // Occlusion : un mur ou un meuble opaque devant l'ancre masque la bulle.
      const direction = ancreBulles.clone().sub(camera.position);
      viseurBulles.far = Math.max(.1, direction.length()-.3);
      viseurBulles.set(camera.position, direction.normalize());
      if (viseurBulles.intersectObjects(obstacles, false)[0]) { b.hidden = true; continue; }
      b.hidden = false;
      // Coordonnées relatives à la couche des bulles (superposée au canvas), pas au viewport.
      candidates.push({b, x:r.left-zone.left+(p.x+1)*r.width/2, y:r.top-zone.top+(1-p.y)*r.height/2});
    }
    // Points à ne pas recouvrir : les postes cliquables et GONA. Une bulle les évite,
    // sinon un clic sur le bureau ouvrirait l'agent au lieu de la mission.
    const proteges = [];
    for (const id of [...Object.keys(postes), 'gona']) {
      // Point où un clic sélectionnerait le poste ou GONA (même règle que le clic, bulles ignorées).
      const points = cibles.filter(m=>m.visible && m.userData.id===id).map(m=>{
        const v = m.getWorldPosition(pointProtege).project(camera);
        return {vx:r.left+(v.x+1)*r.width/2, vy:r.top+(1-v.y)*r.height/2,
          x:r.left-zone.left+(v.x+1)*r.width/2, y:r.top-zone.top+(1-v.y)*r.height/2};
      }).filter(p=>p.vx>=r.left && p.vx<=r.right && p.vy>=r.top && p.vy<=r.bottom);
      if (!points.length) continue;
      const q = points.find(p=>pointer({clientX:p.vx, clientY:p.vy})===id) || points[0];
      proteges.push({x:q.x, y:q.y});
    }
    // Placement : chaque bulle part de son ancre et monte par pas de 12 px tant
    // qu'elle recouvre un point protégé (poste, GONA) ou une autre bulle. Détente
    // itérative : on répète tant qu'une bulle bouge.
    const largeur = canvas.clientWidth, hauteur = canvas.clientHeight;
    candidates.sort((u,v)=>v.y-u.y || u.x-v.x);     // ancres les plus basses d'abord
    for (const o of candidates) {
      o.l = o.b.offsetWidth || 150; o.h = o.b.offsetHeight || 26;
      o.plancher = o.h + 6;
      o.x = borne(o.x, o.l/2+4, Math.max(o.l/2+4, largeur-o.l/2-4));
      o.y = borne(o.y, o.plancher, Math.max(o.plancher, hauteur-4));
    }
    const chevauche = (o, p) => Math.abs(p.x-o.x) < (p.l+o.l)/2+4 && Math.abs(p.y-o.y) < (p.h+o.h)/2+2;
    const genePoint = (o, p) => Math.abs(p.x-o.x) <= o.l/2+6 && p.y <= o.y+6 && p.y >= o.y-o.h-6;
    // Placement séquentiel : chaque bulle monte au-dessus des précédentes et des points
    // protégés (jamais toutes ensemble, sinon elles montent en bloc et restent jointives).
    const degage = o => !geneBandeau(o) && !proteges.some(p=>genePoint(o,p)) &&
      !candidates.some(q=>q!==o && chevauche(o,q));
    for (let tour=0; tour<3; tour++) {
      for (let i=0; i<candidates.length; i++) {
        const o = candidates[i];
        for (let pas=0; pas<60; pas++) {
          if (degage(o) || o.y - 12 < o.plancher || geneBandeau(o, o.y - 12)) break;
          o.y -= 12;
        }
      }
    }
    // Le bandeau ferme la montée : passer à côté par pas latéral, puis monter au-dessus.
    for (const o of candidates) {
      if (degage(o)) continue;
      const x0 = o.x, y0 = o.y;
      let placé = false;
      for (let k=1; k<=14 && !placé; k++) {
        for (const signe of [1, -1]) {
          const x = borne(x0 + signe*k*(o.l/2+10), o.l/2+4, Math.max(o.l/2+4, largeur-o.l/2-4));
          if (Math.abs(x - x0) < k*(o.l/2+10) - 2) continue;      // bord atteint
          for (let essai=0; essai<40 && !placé; essai++) {
            o.x = x; o.y = Math.max(o.plancher, y0 - essai*12);
            if (degage(o)) placé = true;
            if (o.y <= o.plancher) break;
          }
          if (!placé) { o.x = x0; o.y = y0; }
        }
      }
    }
    // Écran étroit : plus de place à côté du bandeau → se poser juste sous lui, puis descendre.
    for (let tour=0; tour<2; tour++) {
      for (const o of candidates) {
        if (degage(o)) continue;
        const y0 = o.y, bas = Math.max(o.plancher, hauteur - 6);
        const haut = bandeau ? Math.max(o.plancher, Math.min(y0, bandeau.bottom + o.h + 6)) : o.plancher;
        for (let pas=0; pas<=30; pas++) {
          o.y = Math.min(bas, haut + pas*12);
          if (degage(o) || o.y >= bas) break;
        }
        if (!degage(o)) o.y = y0;
      }
    }
    for (const o of candidates) {
      o.b.style.left = o.x+'px';
      o.b.style.top = o.y+'px';
      Object.assign(o.b.dataset, {x:Math.round(o.x), y:Math.round(o.y)});
    }
  }
  const ancreBulles = vec(), pointProtege = vec(), viseurBulles = new T.Raycaster();
  apresBandeau = () => { if (document.body.dataset.pret === '1') majBulles(); };
  // États du signal : activité confirmée (lecture valide récente), état inconnu (échec ou
  // péremption, jamais une fin), fin confirmée (lecture valide et exhaustive sans l'agent).
  // « attente » = aucune lecture encore aboutie ni en échec : rien à dire, la vue reste muette.
  function etatActifs() {
    if (actifsErreur || actifsPerime) return 'inconnu';
    return actifsPret ? 'confirme' : 'attente';
  }
  function texteInconnu() {
    return 'Activité non vérifiée'+(actifsDernierSucces ? ' · dernière observation '+
      new Date(actifsDernierSucces).toTimeString().slice(0,8) : '')+' · état inconnu';
  }
  function provenanceActifs() {
    if (etatActifs() !== 'confirme') return texteInconnu();
    return 'Télémétrie Atelier · lecture seule'+(actifsInfo.temps ? ' · relevé '+heure(actifsInfo.temps) : '');
  }
  function listerActifs() {
    const etat = etatActifs();
    if (etat === 'attente') return;
    // Lecture valide et exhaustive sans agent : rien à lister, la liste reste lisible.
    if (etat === 'confirme' && !actifs.length) return;
    ajouter('h3', etat === 'confirme' ? 'Agents réellement actifs · '+actifs.length
      : (actifs.length ? 'Dernière observation · '+actifs.length : 'Activité des agents · état inconnu'), '', contenu);
    if (!reel) ajouter('p','Démo fictive : agents d’exemple, aucune activité réelle.','explication');
    if (etat !== 'confirme') {
      ajouter('p', texteInconnu()+' : la lecture des agents a échoué ou n’a pas abouti ; aucune conclusion de fin n’est tirée.','explication');
      if (!actifs.length) return;
    }
    if (!actifs.length) {
      ajouter('p','Aucune exécution active vérifiée : une carte en cours est assignée, sans agent actif confirmé.','explication');
      return;
    }
    for (const a of actifs) {
      const ligne=ajouter('button', a.nom+' · '+(a.mission ? a.mission.titre : 'Sans attribution'));
      ligne.dataset.actif=a.id;
      ajouter('small',[
        a.progression ? a.progression.pct+' % des étapes validées' : (a.etat || 'progression non déclarée'),
        'activité vérifiée '+heure(a.activite.at), GENRES[a.activite.genre],
        a.poste ? parId[a.poste].nom : 'sans poste attribué'].join(' · '),'',ligne);
      ligne.onclick=()=>selectionner('actif:'+a.id);
    }
  }
  function resumeActifs() {
    const el = $('actifs');
    const etat = etatActifs();
    if (!reel || etat === 'attente') { el.hidden = true; return; }
    el.hidden = false;
    el.dataset.etat = etat === 'confirme' ? 'ok' : 'panne';
    if (etat !== 'confirme') { el.textContent = texteInconnu(); return; }
    const n = actifs.length;
    el.textContent = (n ? n+(n===1 ? ' agent actif' : ' agents actifs') : 'Aucun agent actif vérifié')+
      (actifsInfo.temps ? ' · '+heure(actifsInfo.temps) : '')+
      (actifsInfo.tronque ? ' · +'+actifsInfo.tronque : '');
  }
  function rafraichirSurfacesActifs() {
    // En-tête, Liste, Production et fiche agent ensemble, sans rechargement.
    resumeActifs();
    if (panneau==='actif' || panneau==='liste' || panneau==='active') redessinerPanneau();
  }
  async function actualiserActifs() {
    if (!reel || indisponible || actifsChargement || perime) return false;
    actifsChargement = true;
    let d;
    try { d = await chargerActifs(); }
    catch {
      actifsChargement = false;
      actifsErreur = true;
      rafraichirSurfacesActifs();
      return false;
    }
    actifsChargement = false;
    const avant = etatActifs();
    actifsErreur = false;
    actifsPerime = false;
    actifsPret = true;
    actifsDernierSucces = Date.now();
    actifsInfo = {total:d.total, tronque:d.tronque, temps:d.temps || null, seuil:d.seuil};
    if (Number.isInteger(d.curseur)) actifsCurseur = d.curseur;
    const cle = JSON.stringify(d.agents)+'|'+d.total+'|'+d.tronque;
    const change = cle !== actifsCle;
    actifsCle = cle;
    const scene = change || terminaux.size !== d.agents.length;
    if (scene) appliquerActifs(d.agents);
    if (scene || avant !== 'confirme') { rafraichirSurfacesActifs(); if (scene) dessiner(); }
    else resumeActifs();
    return true;
  }
  function horlogeActifs() {
    // Péremption : sans lecture réussie depuis PEREMPTION_MS, plus aucun agent montré comme actif.
    if (!reel || !actifsDernierSucces || actifsPerime) return;
    if (Date.now() - actifsDernierSucces > PEREMPTION_MS) {
      actifsPerime = true;
      actifsCle = '';
      const presents = actifs.length > 0;
      if (presents) appliquerActifs([]);
      rafraichirSurfacesActifs();
      if (presents) dessiner();
    }
  }
  function planifierRepli(delai) {
    clearInterval(actifPoll);
    actifPoll = setInterval(()=>{ if (!document.hidden) actualiserActifs(); }, delai);
  }
  function ouvrirFluxActifs(curseur=0) {
    if (!reel) return;
    if (typeof EventSource === 'undefined') { actifsVoie = 'repli'; planifierRepli(REPLI_MS); return; }
    try {
      actifEvts = new EventSource('/api/atelier/events?monde=reel&board='+board+'&apres='+curseur);
    } catch { actifsVoie = 'repli'; planifierRepli(REPLI_MS); return; }
    actifEvts.addEventListener('open', ()=>{ actifsVoie = 'evenements'; planifierRepli(REPLI_SEREIN_MS); });
    const surSignal = ()=>{
      clearTimeout(actifRebond);
      actifRebond = setTimeout(()=>{ if (!document.hidden) actualiserActifs(); }, 250);
    };
    actifEvts.addEventListener('change', surSignal);
    actifEvts.addEventListener('resync', surSignal);
    actifEvts.addEventListener('error', ()=>{
      if (actifEvts) { actifEvts.close(); actifEvts = null; }
      actifsVoie = 'repli';
      planifierRepli(REPLI_MS);
      clearTimeout(actifReprise);
      actifReprise = setTimeout(()=>{ if (!document.hidden) ouvrirFluxActifs(actifsCurseur); }, SSE_REPRISE_MS);
    });
  }
  let actifsCurseur = 0;
  function demarrerActifs() {
    resumeActifs();
    if (reel) {
      actualiserActifs().then(()=>{ ouvrirFluxActifs(actifsCurseur); });
      setInterval(horlogeActifs, 1000);
    } else {
      chargerActifs().then(d=>{
        if (indisponible) return;
        actifsPret = true;
        actifsInfo = {total:d.total, tronque:d.tronque, temps:d.temps || null, seuil:d.seuil};
        actifsCle = JSON.stringify(d.agents);
        appliquerActifs(d.agents);
        dessiner();
      }).catch(()=>{});
    }
  }
  window.__sunset3d={
    pret:true, ecran, visible:id=>!!atteint(ecran(id),id), collision, detail, allerA, rejouer, selectionner, fermer,
    actualiser, reessayer,
    panorama: panorama ? {figer:panorama.figer, heure:panorama.heure, etat:panorama.etat, projeter:panorama.projeter} : null,
    identite: {etat: identite.etat, allumer: allumerPoste},
    surbrillance:id=>cibles.filter(m=>m.userData.id===id).map(m=>m.material.emissive.getHex()),
    etat:()=>({t,etape,selection,panneau,camera:xyz(camera.position),cible:xyz(cible),
      masque:bandeau.filter(m=>!m.visible).map(m=>m.name),traverseVisible:traverses.every(m=>m.visible),
      suivi,suiviTitre,visite,refVue,visiteActive,historique:historique.length,mode,
      approche:approche ? {id:approche.id, ref:approche.ref} : null,
      reprise:derniereReprise, annonceRef, refAbsente,
      visitePrecedente:visitePrecedente ? {at:visitePrecedente.at, refs:Object.keys(visitePrecedente.refs).length} : null,
      monde:source.monde,fictif:source.fictif,indisponible,perime,
      dernierSucces:source.temps,survol,collision,postes:Object.keys(postes),
      temps:source.temps,horsScene:source.hors_scene.length,
      allumage:pulse ? {poste:pulse.id, fixe:!!pulse.fixe} : null,
      actifs:actifs.map(a=>({id:a.id,nom:a.nom,poste:a.poste,mission:a.mission ? a.mission.ref : null,
        progression:a.progression ? a.progression.pct : null,etat:a.etat,observe:a.modele_observe,
        genre:a.activite.genre,at:a.activite.at,blocage:a.blocage ? a.blocage.cause : null})),
      actifsInfo,actifsVoie,actifsErreur,actifsPret,actifsDernierSucces,
      actifsPerime,actifsEtat:etatActifs(),
      bulles:Array.from(bulles.entries()).map(([id,b])=>({id,texte:b.textContent,
        masquee:b.hidden,x:+b.dataset.x||null,y:+b.dataset.y||null,
        l:b.offsetWidth,h:b.offsetHeight}))})
  };
  personnages(0);
  placer(innerWidth<=660 ? vue(vec(-2.6,10,11),vec(-2.6,1,1.5)) : ensemble());
  identifier('');
  taille();
  new ResizeObserver(taille).observe(canvas);
  if (panorama) {
    // Panorama animé (vagues, nuages, cycle horaire) : boucle légère, coupée si mouvement réduit.
    if (reduit.matches) {
      setInterval(()=>{ if(!document.hidden) dessiner(); },20000);
      document.addEventListener('visibilitychange',()=>{ if(!document.hidden) dessiner(); });
    } else panorama.animer(()=>{ if(mode==='manuel' && !document.hidden) dessiner(); });
  }
  demarrerActifs();
})();
