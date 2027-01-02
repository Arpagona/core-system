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
  const voixAnimee = params.get('voix') !== '0';
  const encadre = window.parent !== window;
  // Un appel peut commencer pendant les imports ou la première lecture.
  // Ne retenir que l'état courant, sans rejouer la file audio au démarrage.
  let prete=false, voixInitiale=null;
  if (encadre) window.addEventListener('message',e=>{
    if (e.source!==window.parent || e.origin!==location.origin || e.data?.type!=='sunset:voix') return;
    if (prete) return recevoirVoix(e.data);
    const {appel,ouverture,etat,seq,consultation,tour,attente}=e.data;
    const paquet={appel,ouverture,etat,seq,consultation,tour,attente};
    if (paquetValide(paquet,voixInitiale || {seq:-1})) voixInitiale=paquet;
  });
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
  // Modules facultatifs chargés pendant la lecture de l'instantané. Ne pas
  // importer le terminal (et son transport) lorsque la TV est désactivée.
  const moduleDirection = import('./sunset-directrice.js').catch(()=>null);
  const moduleTV = params.get('tv') === '0' ? null : import('./sunset-tv.js').catch(()=>null);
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
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  // Ombres recalculées seulement quand un personnage bouge (la boucle du panorama ne les refait pas).
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(1024, 1024);
  Object.assign(soleil.shadow.camera, {left:-15, right:15, top:15, bottom:-15, near:.1, far:40});
  soleil.shadow.normalBias = .025;

  // Une sonde panoramique commune à la villa et aux personnages. Three préfiltre
  // la texture équirectangulaire par rugosité (PMREM) à sa première utilisation.
  // Le verre lit directement la version nette, sans capture de scène supplémentaire.
  function environnement() {
    const c = toile(512,256), g = c.getContext('2d'), rnd = graine(492);
    const ciel = g.createLinearGradient(0,0,0,256);
    for (const [t,couleur] of [[0,'#527aa8'],[.32,'#aad5ec'],[.47,'#fff2d6'],
      [.5,'#ffcb94'],[.502,'#77acc0'],[.56,'#406479'],[.58,'#bda997'],[1,'#64514a']])
      ciel.addColorStop(t,couleur);
    g.fillStyle=ciel;
    g.fillRect(0,0,512,256);
    // Ligne de côte et reflets du portique dans les ouvrants.
    for (let x=0; x<512; x+=9) {
      const h=3+Math.floor(rnd()*18);
      g.fillStyle=rnd()>.5 ? '#556778' : '#8296a3';
      g.fillRect(x,128-h,8,h);
      g.fillStyle='#ffecbf';
      for (let y=131-h;y<128;y+=3) if (rnd()>.5) g.fillRect(x+1,y,4,1);
    }
    for (const x of [18,210,310,452]) {
      g.fillStyle='#353034';
      g.fillRect(x,69,34,91);
      g.fillStyle='#edb577';
      g.fillRect(x+2,71,2,82);
      g.fillStyle='#fff5df';
      g.fillRect(x+7,74,20,69);
    }
    g.fillStyle='#423b3a';
    for (let x=0;x<512;x+=32) g.fillRect(x,81,2,68);
    g.fillRect(0,79,512,4);
    g.fillStyle='#fff0c8';
    g.fillRect(0,83,512,2);
    const carte=new T.CanvasTexture(c);
    carte.colorSpace=T.SRGBColorSpace;
    carte.mapping=T.EquirectangularReflectionMapping;
    carte.wrapS=T.RepeatWrapping;
    return carte;
  }
  const sonde=environnement();
  // Le verre garde la sonde brute même si le moteur ne permet pas le préfiltrage.
  if (renderer.extensions?.has?.('EXT_color_buffer_float') || renderer.extensions?.has?.('EXT_color_buffer_half_float'))
    scene.environment=sonde;
  scene.environmentIntensity=.46;
  const teinteReflet = new T.Color(0xffefdd);

  // Bruit périodique interpolé, y compris au raccord des plaquages.
  function bruit(nx,ny,rnd) {
    const valeurs = Float32Array.from({length:nx*ny},()=>rnd()-.5);
    const lisser = t=>t*t*(3-2*t);
    return (u,v)=>{
      const x=u*nx, y=v*ny, i=Math.floor(x), j=Math.floor(y);
      const a=(i+nx)%nx, b=(a+1)%nx, c=((j+ny)%ny)*nx, d=(c+nx)%(ny*nx);
      const f=lisser(x-i), h=lisser(y-j);
      return (valeurs[c+a]*(1-f)+valeurs[c+b]*f)*(1-h)+(valeurs[d+a]*(1-f)+valeurs[d+b]*f)*h;
    };
  }

  // Coordonnées en mètres. Le canal vert de l'albédo module aussi la
  // rugosité. Dérivées du relief précalculées une fois, normales tangentes.
  function surface(longueur,largeur,taille,relief,roughness,metalness,echantillon) {
    const n=taille, m=n/2, couleur=new Uint8ClampedArray(n*m*4);
    const normales=new Uint8ClampedArray(n*m*4), hauteurs=new Float32Array(n*m);
    for (let y=0;y<m;y++) for (let x=0;x<n;x++) {
      const i=y*n+x, u=(x+.5)/n, v=(y+.5)/m;
      const gris=echantillon(u,v);
      couleur[4*i]=couleur[4*i+1]=couleur[4*i+2]=gris;
      couleur[4*i+3]=255;
      hauteurs[i]=gris/255*relief;
    }
    for (let y=0;y<m;y++) for (let x=0;x<n;x++) {
      const i=y*n+x;
      const dx=(hauteurs[y*n+(x+n-1)%n]-hauteurs[y*n+(x+1)%n])*n/(2*longueur);
      const dy=(hauteurs[((y+m-1)%m)*n+x]-hauteurs[((y+1)%m)*n+x])*m/(2*largeur);
      const k=127/Math.sqrt(1+dx*dx+dy*dy);
      normales[4*i]=128+k*dx;
      normales[4*i+1]=128+k*dy;
      normales[4*i+2]=128+k;
      normales[4*i+3]=255;
    }
    function carte(pixels) {
      const t=new T.DataTexture(new Uint8Array(pixels.buffer),n,m);
      t.wrapS=t.wrapT=T.RepeatWrapping;
      t.magFilter=T.LinearFilter;
      t.minFilter=T.LinearMipmapLinearFilter;
      t.generateMipmaps=true;
      t.anisotropy=2;
      t.needsUpdate=true;
      return t;
    }
    const map=carte(couleur);
    map.colorSpace=T.SRGBColorSpace;
    return {longueur,largeur,options:{map,normalMap:carte(normales),roughnessMap:map,roughness,metalness}};
  }
  function finitionsVilla() {
    const rnd=graine(381), large=bruit(5,4,rnd), fin=bruit(32,25,rnd);
    const veine=bruit(7,94,rnd), fibre=bruit(18,127,rnd);
    const travertin=surface(2.4,1.2,512,.003,.78,0,(u,v)=>{
      const nuage=large(u,v), grain=fin(u,v);
      const fil=v+.095*nuage+.012*grain;
      const pore=veine(u+.08*nuage,fil);
      return 227+25*nuage+15*grain+(15+14*nuage)*pore+9*rnd()-(pore<-.23 && rnd()<.23 ? 38 : 0);
    });
    // Un seul débit de pierre sur l'arc et son retour. Les pores restent mats.
    const comptoir={longueur:4.8,largeur:3.6,options:{...travertin.options,
      roughnessMap:null,roughness:.74,normalScale:new T.Vector2(.5,.4)}};
    const dallage=surface(2.4,1.2,512,.006,.56,0,(u,v)=>{
      const joint=Math.min(Math.abs(u*2-Math.round(2*u))*256,Math.abs(v*2-Math.round(2*v))*128);
      const dalle=(u<.5 ? 7 : 0)+(v<.5 ? 4 : -3);
      return 222+dalle+24*large(u,v)+14*fin(u,v)+15*rnd()-(joint<1 ? 76 : joint<2 ? 13 : 0);
    });
    const noyer=surface(1.8,.9,512,.0016,.61,0,(u,v)=>{
      const ondulation=large(u,v), fil=v+.055*ondulation+.004*fin(u,v);
      return 211+33*ondulation+37*veine(u,fil)+34*fibre(u,fil+.011*ondulation)+11*rnd();
    });
    const brosse=surface(.48,.24,256,.00042,.39,scene.environment ? .72 : .38,(u,v)=>224+27*veine(u,v)+16*rnd());
    const cuir=surface(.24,.12,128,.0011,.64,.02,(u,v)=>212+30*fin(u,v)+29*rnd());
    const vague=bruit(9,24,rnd);
    const rides=surface(2.4,1.2,256,.012,0,0,(u,v)=>128+116*vague(u,v+.08*large(u,v))+24*fin(u,v));
    return {travertin,comptoir,dallage,noyer,brosse,cuir,ondes:rides.options.normalMap};
  }
  const matieres=finitionsVilla();

  // Congé optique sur deux bandes de largeur métrique. Les faces restent
  // dans les plans des boîtes d'origine, y compris pour les rayons de sélection.
  function finition(mesh,matiere,r=0) {
    const {x:w,y:h,z:d}=mesh.scale, origine=mesh.position;
    const geo=mesh.geometry===cube ? new T.BoxGeometry(1,1,1,3,3,3) : mesh.geometry.clone();
    const {position,normal,uv}=geo.attributes;
    const p=vec(), n=vec(), bord=vec();
    for (let i=0;i<position.count;i++) {
      p.fromBufferAttribute(position,i);
      n.fromBufferAttribute(normal,i);
      if (mesh.geometry===cube) {
        bord.set(0,0,0);
        for (const axe of ['x','y','z']) {
          if (Math.abs(p[axe])>.49) bord[axe]=Math.sign(p[axe])*mesh.scale[axe];
          else p[axe]=Math.sign(p[axe])*(.5-Math.min(.28,r/mesh.scale[axe]));
        }
        position.setXYZ(i,p.x,p.y,p.z);
        bord.normalize();
        normal.setXYZ(i,bord.x,bord.y,bord.z);
      }
      if (matiere && geo instanceof T.SphereGeometry) {
        uv.setXY(i,uv.getX(i)*Math.PI*w/matiere.longueur,uv.getY(i)*Math.PI*h*.5/matiere.largeur);
      } else if (matiere && geo instanceof T.CylinderGeometry && !n.y && geo.parameters.thetaLength===2*Math.PI) {
        uv.setXY(i,uv.getX(i)*Math.PI*w/matiere.longueur,p.y*h/matiere.largeur);
      } else if (matiere) {
        const x=p.x*w+origine.x, y=p.y*h+origine.y, z=p.z*d+origine.z;
        const lateral=Math.abs(n.x)>.9 && mesh.geometry===cube;
        uv.setXY(i,(lateral ? -z : x)/matiere.longueur,(Math.abs(n.y)>.9 ? -z : y)/matiere.largeur);
      }
    }
    mesh.geometry=geo;
    if (matiere) Object.assign(mesh.material,matiere.options);
    return mesh;
  }

  const pierre = 0xe6e5e3, sol = 0x99999e, metal = 0x56565e, encre = 0x34343b;
  const laiton = 0xd8aa72;
  const cube = new T.BoxGeometry(), obstacles = [], cibles = [], opaques = [];

  // Réflexion de Fresnel sur la face extérieure, sans passe de transmission.
  // Une seule lecture de la sonde, en coordonnées monde même sur les vantaux.
  function verreClair(densite,eau) {
    return new T.ShaderMaterial({
      transparent:true, depthWrite:false,
      uniforms:{sonde:{value:sonde}, teinte:{value:teinteReflet}, densite:{value:densite},
        eau:{value:eau ? 1 : 0}, ondes:{value:matieres.ondes}},
      vertexShader:`
        varying vec3 vNormale, vVue;
        varying vec2 vSurface;
        void main() {
          vec4 p = modelViewMatrix * vec4(position,1.);
          vNormale = normalMatrix * normal;
          vVue = -p.xyz;
          vSurface = uv * vec2(7.1/2.4,3.3/1.2);
          gl_Position = projectionMatrix * p;
        }`,
      fragmentShader:`
        #include <common>
        uniform sampler2D sonde, ondes;
        uniform vec3 teinte;
        uniform float densite, eau;
        varying vec3 vNormale, vVue;
        varying vec2 vSurface;
        void main() {
          vec3 n = normalize(vNormale), v = normalize(vVue);
          if (eau > .5) {
            vec2 pente = texture2D(ondes,vSurface).xy * 2. - 1.;
            n = normalize(n + mat3(viewMatrix) * vec3(pente.x,0.,-pente.y));
          }
          float f = F_Schlick(.04,1.,saturate(dot(n,v)));
          vec3 r = inverseTransformDirection(reflect(-v,n),viewMatrix);
          vec3 ciel = texture2D(sonde,equirectUv(r)).rgb * teinte;
          vec3 absorption = mix(vec3(.032,.105,.129),vec3(.014,.23,.27),eau);
          float alpha = densite * .26 + .07 + f * .56 + eau * .23;
          gl_FragColor = vec4(mix(absorption,ciel,min(1.,.46+f)),alpha);
          #include <colorspace_fragment>
        }`
    });
  }
  const vitrage=verreClair(.42,false), cloison=verreClair(.22,false), eau=verreClair(.22,true);
  function bloc(x,y,z,w,h,d,c, {id, parent=scene, solide=true, geo=cube, surface, bord=0} = {}) {
    const mat = c instanceof T.Material ? c : new T.MeshStandardMaterial({color:c});
    const verre=mat.transparent;
    const mesh = new T.Mesh(geo, mat);
    mesh.position.set(x,y,z);
    mesh.scale.set(w,h,d);
    if (surface || bord) finition(mesh,surface,bord);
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
  // Occlusion indirecte des appuis fixes. Une carte à un canal par niveau,
  // partagée entre les dalles via un second jeu d'UV, indépendant de leur grain.
  function contacts(x0,z0,w,d,resolution,appuis) {
    const pas=w/resolution, lignes=Math.ceil(d/pas);
    const pixels=new Uint8Array(resolution*lignes).fill(255);
    for (const [x,z,l,p,rayon,force] of appuis) {
      const u=x-x0, v=z-z0;
      const gauche=Math.max(0,Math.floor((u-l/2-rayon)/pas));
      const haut=Math.max(0,Math.floor((v-p/2-rayon)/pas));
      const droite=Math.min(resolution,(u+l/2+rayon)/pas);
      const bas=Math.min(lignes,(v+p/2+rayon)/pas);
      for (let j=haut;j<bas;j++) for (let i=gauche;i<droite;i++) {
        const dx=Math.max(0,Math.abs((i+.5)*pas-u)-l/2);
        const dz=Math.max(0,Math.abs((j+.5)*pas-v)-p/2);
        const t=Math.max(0,1-Math.sqrt(dx*dx+dz*dz)/rayon);
        pixels[j*resolution+i]*=1-force*t*t;
      }
    }
    const carte=new T.DataTexture(pixels,resolution,lignes,T.RedFormat);
    carte.channel=1;
    carte.minFilter=carte.magFilter=T.LinearFilter;
    carte.needsUpdate=true;
    return mesh=>{
      const {position}=mesh.geometry.attributes;
      const uv=new T.BufferAttribute(new Float32Array(position.count*2),2);
      for (let i=0;i<position.count;i++) {
        uv.setXY(i,(mesh.position.x+position.getX(i)*mesh.scale.x-x0)/w,
          (mesh.position.z+position.getZ(i)*mesh.scale.z-z0)/(lignes*pas));
      }
      mesh.geometry.setAttribute('uv1',uv);
      mesh.material.aoMap=carte;
      return mesh;
    };
  }
  const largeur = demiLargeur*2;
  const calcaire=0xf2e5cf, bronze=0x796455;
  const pierreClaire={surface:matieres.travertin,bord:.009};
  const cadre={surface:matieres.brosse,bord:.005};
  const bois={surface:matieres.noyer,bord:.006};
  const solVilla=contacts(-demiLargeur,fond,largeur,avant-fond,1024,[
    [0,fond,largeur,.18,.65,.82],[-11,0,.18,14,.62,.8],[11,-2.5,.18,9,.62,.8],
    [1,-5.5,7.8,2.9,1.75,.53],[-5.7,-5.5,5.4,2,.47,.86],
    [-2.7,-5.5,.35,.35,.44,.88],[4.7,-5.5,.35,.35,.44,.88],
    [6.6,4.6,7.6,3.8,.4,.76],[8.6,-4,2.5,1.3,.57,.88],
    [-7.55,5.14,2.3,.73,.6,.78],[-8.8,3.6,1,1.6,.46,.85],
    ...[-1,1].map(s=>[s*(demiLargeur+passage)/2,seuil,demiLargeur-passage,.11,.24,.68]),
    ...Object.entries(postes).filter(([id])=>id.startsWith('poste-')).map(([, [x,z]])=>[x,z,2.44,1.08,.32,.88])
  ]);
  solVilla(bloc(0,-.2,0,largeur,.4,avant-fond,0xc0b6aa,{solide:false,surface:matieres.dallage,bord:.012}));
  bloc(0,1.35,fond,largeur,2.7,.18,calcaire,pierreClaire);
  bloc(-demiLargeur,1.35,0,.18,2.7,avant-fond,calcaire,pierreClaire);
  bloc(demiLargeur,1.35,(seuil+fond)/2,.18,2.7,seuil-fond,calcaire,pierreClaire);
  // Le portique prolonge l’aile ouest devant la baie, en retour sur le patio.
  bloc(-6.9,2.85,avant,8.2,.15,.25,calcaire,pierreClaire);
  bloc(-2.8,2.85,(avant+seuil)/2,.25,.15,avant-seuil,calcaire,pierreClaire);
  bloc(-2.8,1.4,avant,.18,2.8,.18,bronze,cadre);
  // Dalles de circulation et bassin du patio.
  for (let z=avant-1; z>fond; z-=2) solVilla(bloc(0,.01,z,2.6,.02,1.94,calcaire,{...pierreClaire,solide:false}));
  bloc(6.6,.09,4.6,7.6,.18,3.8,calcaire,pierreClaire);
  bloc(6.6,.19,4.6,7.1,.04,3.3,0x21788a,{surface:matieres.dallage,bord:.005});
  bloc(6.6,.23,4.6,7.1,.04,3.3,eau);
  const vantaux = [];
  bloc(0,.022,seuil,2*passage,.004,.30,metal,{solide:false});
  bloc(0,.028,seuil,2*passage,.012,.25,0xffffff,{solide:false});
  bloc(0,2.525,seuil,2*passage,.55,.07,vitrage);
  // Traverses de baie : une par vitrage fixe, la porte centrale reste libre.
  const traverses=[-1,1].map(signe=>{
    const l = demiLargeur-passage;
    const t=bloc(signe*(passage+l/2),2.25,seuil,l,.1,.12,bronze,cadre);
    t.name='traverse';
    return t;
  });
  for (const signe of [-1,1]) {
    const l = demiLargeur-passage;
    bloc(signe*(passage+l/2),1.4,seuil,l,2.8,.07,vitrage);
    for (let i=0; i<=3; i++) bloc(signe*(passage+l*i/3),1.4,seuil,.12,2.8,.12,bronze,cadre);

    const parent = new T.Group(), w = passage-.06;
    parent.position.set(signe*w,0,seuil);
    parent.rotation.y = signe*T.MathUtils.degToRad(83);
    scene.add(parent);
    const milieu = -signe*w/2;
    bloc(milieu,1.12,0,w-.1,2.06,.035,vitrage,{parent});
    for (const y of [.065,2.175]) bloc(milieu,y,0,w,.05,.06,bronze,{parent,...cadre});
    for (const x of [.025,w-.025]) bloc(-signe*x,1.12,0,.05,2.06,.06,bronze,{parent,...cadre});
    const poignee = -signe*(w-.14);
    for (const y of [.82,1.32]) bloc(poignee,y,.06,.035,.035,.1,bronze,{parent,...cadre});
    bloc(poignee,1.07,.11,.045,.56,.045,laiton,{parent,...cadre});
    // Enveloppe conservatrice après rotation, poignée comprise.
    vantaux.push(new T.Box3().setFromObject(parent));
  }
  const linteau=bloc(0,2.85,seuil,largeur,.15,.25,calcaire,pierreClaire);
  linteau.name='linteau';
  const bandeau=[...traverses,linteau];
  bloc(7,1.4,-4,.09,2.8,6,cloison);
  bloc(9,1.4,-1,4,2.8,.08,cloison);
  bloc(7,1.4,-1,.12,2.8,.12,bronze,cadre);
  bloc(9,2.8,-1,4,.1,.14,bronze,cadre);
  bloc(7,2.8,-4,.14,.1,6,bronze,cadre);
  for (let i=1; i<=15; i++) {
    const h = etage*i/15;
    // Palier libre à gauche de la première marche.
    const x=-8.4+(i-.5)*.36;
    bloc(x,h/2,-5.5,.36,h,2,0x684132,bois);
    bloc(x,h,-5.5,.36,.04,2,calcaire,pierreClaire);
  }
  const parquet=contacts(-3,-7,8,3.2,512,[
    [0,-5.43,2.45,.4,.7,.56],[-1.12,-5.34,.12,.42,.23,.9],[1.12,-5.34,.12,.42,.23,.9],
    [1,-3.85,8,.05,.24,.68]
  ]);
  parquet(bloc(1,etage-.15,-5.4,8,.3,3.2,0xc28b62,bois));
  for (const x of [-2.7,4.7]) bloc(x,1.4,-5.5,.35,2.8,.35,bronze,cadre);
  bloc(1,etage+.45,-3.85,8,.9,.05,cloison);
  for (const x of [-2.96,1,4.96]) bloc(x,etage+.45,-3.85,.08,.9,.08,bronze,cadre);
  bloc(1,etage+.92,-3.85,8,.05,.07,laiton,cadre);
  // Secteurs arrondis (rayon 0,5 sur une base unitaire) : comptoir d’accueil et bureau de la mezzanine.
  // L’arc est centré sur +Z (l’entrée) : la courbe regarde le visiteur et la salle.
  const arcAccueil = new T.CylinderGeometry(.5,.5,1,28,1,false,-1.05,2.1);
  const arcBureau = new T.CylinderGeometry(.5,.5,1,26,1,false,-1,2);
  // Bureau panoramique de la mezzanine : console courbe tournée vers la salle, GONA derrière.
  const placeGona = vec(0, etage, -5.85);
  const meuble = new T.Group(), fauteuil = new T.Group(), moniteur = new T.Group();
  meuble.position.copy(placeGona);
  scene.add(meuble);
  meuble.add(fauteuil, moniteur);
  const poser = (parent, x,y,z,w,h,d,c,geo,finition) => bloc(x,y,z,w,h,d,c,{parent,geo,id:'gona',...finition});
  const ovale = new T.SphereGeometry(.5,32,20);
  const rond = new T.CylinderGeometry(.5,.5,1,24);
  const cuir = 0x602f35;
  const plateau=contacts(-1.8,.27,3.6,.54,512,[
    [.526,.51,.18,.1,.076,.95],[.308,.35,.052,.082,.034,.88]
  ]);
  plateau(poser(meuble,0,.69,.27,3.6,.068,1.08,0xbd8054,arcBureau,bois)).name='mezzanine-bureau';
  for (const x of [-1.12,1.12]) poser(meuble,x,.33,.51,.12,.66,.42,bronze,cube,cadre);
  poser(fauteuil,0,.05,0,.56,.05,.56,encre,rond);
  poser(fauteuil,0,.23,0,.092,.35,.092,laiton,rond,cadre);
  poser(fauteuil,0,.4,.046,.53,.115,.49,cuir,ovale,{surface:matieres.cuir});
  // Laisser passer le dos du blazer quand l’épaule droite recule.
  const dossierFauteuil = poser(fauteuil,0,.71,-.236,.508,.72,.125,cuir,ovale,{surface:matieres.cuir});
  dossierFauteuil.name = 'Dossier · fauteuil';
  dossierFauteuil.rotation.x=-.13;
  poser(fauteuil,0,.72,-.281,.065,.66,.076,laiton,cube,cadre).rotation.x=-.13;
  moniteur.position.set(.526,0,.51);
  moniteur.rotation.y=.62;
  poser(moniteur,0,.737,0,.235,.026,.13,encre,rond);
  poser(moniteur,0,.816,0,.042,.16,.031,laiton,cube,cadre);
  poser(moniteur,0,.962,0,.568,.336,.032,0x495362,cube,cadre).name='Moniteur · bureau';
  const dalleHermes = poser(moniteur,0,.962,-.017,.544,.312,.004,0x153648);
  dalleHermes.name = 'Hermès · dalle';
  dalleHermes.material.emissive.setHex(0x1d5162);
  const lectureMonde = vec(), utilisateurMonde = vec();
  poser(moniteur,0,.824,.017,.48,.006,.003,laiton);
  // Dalle unie. Aucun contenu de conversation ou d'outil n'est projeté.
  poser(meuble,.308,.739,.35,.069,.03,.109,encre,ovale).name='Souris';
  poser(meuble,.308,.752,.373,.007,.004,.024,laiton,ovale);
  const refletEcran = new T.PointLight(0x82dfff,0,.78,1.6);
  refletEcran.position.set(.28,1.075,.29);
  const contreJour = new T.PointLight(0xffdfbb,.52,1.75,1.6);
  contreJour.position.set(-.37,1.55,-.39);
  meuble.add(refletEcran,contreJour);

  const ecrans=new Map(), quais=new Map();
  const cyan = new T.MeshBasicMaterial({color:0x42ebff});
  function liaison(x,z) {
    // Réseau encastré, indépendant du liseré permanent de l'îlot.
    const groupe = new T.Group();
    groupe.name='Circuit · local technique';
    groupe.visible=false;
    scene.add(groupe);
    const canal = -3.09 + .027*x;
    for (const [X,Z,w,d] of [[x,(z+canal)/2,.038,z-canal],
      [(x+8.6)/2,canal,8.64-x,.038],[8.6,(-4+canal)/2,.038,4+canal]]) {
      const trait = new T.Mesh(cube,cyan);
      trait.position.set(X,.032,Z);
      trait.scale.set(w,.012,d);
      groupe.add(trait);
    }
    return groupe;
  }
  for (const [id,[x,z]] of Object.entries(postes)) {
    if (id === 'reception') {
      // Comptoir courbe : corps et plateau en arc, retour droit à l’ouest (identique à la V1).
      bloc(x,.48,z-.55,3.9,.96,2.7,0x996342,{id,geo:arcAccueil,...bois}).name='accueil-courbe';
      const pierreAccueil=0xd4c7b3;
      bloc(x,1,z-.55,4.05,.09,2.85,pierreAccueil,{id,geo:arcAccueil,surface:matieres.comptoir}).name='accueil-plateau';
      bloc(x-1.25,.48,z-1.4,1,.96,1.6,0x996342,{id,...bois});
      bloc(x-1.25,1,z-1.5,1.2,.09,1.65,pierreAccueil,{id,surface:matieres.comptoir,bord:.009});
      continue;
    }
    if (id === 'technique') {
      for (const dx of [-.65,.65]) {
        bloc(x+dx,1.1,z,1.12,2.2,1.3,0x54606b,{id,...cadre});
        for (let i=0; i<6; i++) bloc(x+dx,.4+i*.29,z+.66,.91,.18,.04,encre,{id,bord:.004});
      }
      continue;
    }
    // Deux voies par îlot de travail. Aucun écran fixe devant le petit PC.
    const socle = bloc(x,.045,z,2.44,.09,1.08,encre,{id});
    socle.name = 'DOCK · '+id;
    const temoin = bloc(x,.069,z+.545,2.38,.05,.016,metal,{id});
    temoin.userData.emissive=new T.Color(0x136777);
    ecrans.set(id,temoin);
    const voies = [];
    for (const dx of [-.5,.5]) {
      const X = x+dx;
      for (const bord of [-.344,.344]) {
        bloc(X+bord,.137,z,.067,.095,1.04,metal,{id});
        bloc(X+bord,.187,z+.39,.061,.01,.16,0xffac55,{id});
      }
      bloc(X,.19,z-.48,.44,.2,.11,metal,{id});
      bloc(X,.32,z-.49,.32,.16,.12,0xff9f43,{id});
      bloc(X,.32,z-.422,.236,.102,.018,encre,{id});
      const rampe=bloc(X,.047,z+.685,.65,.028,.32,metal,{id,solide:false});
      rampe.rotation.x=.265;
      voies.push({x:X,z,ligne:liaison(X,z-.48)});
    }
    quais.set(id,voies);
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
  // Léger retour de lumière au bord des parcloses. L'horizon et la côte
  // réfléchis sont fournis par la sonde, jamais imprimés sur les vitres.
  function peindreReflets() {
    const c=toile(256,128), g=c.getContext('2d');
    for (const [x,y] of [[256,0],[0,128]]) {
      const d=g.createLinearGradient(0,0,x,y);
      for (const [t,a] of [[0,.5],[.009,.12],[.054,0],[.94,0],[.993,.09],[1,.38]])
        d.addColorStop(t,'rgba(255,255,255,'+a+')');
      g.fillStyle=d;
      g.fillRect(0,0,256,128);
    }
    return c;
  }

  // Habillages seuls, hors obstacles et cibles. Regrouper les profils répétés
  // par finition et par zone pour conserver le rejet hors champ au bureau.
  function profils(parent,mat,pieces) {
    const lot=new T.InstancedMesh(cube,mat,pieces.length);
    const pose=new T.Matrix4();
    pieces.forEach(([x,y,z,w,h,d,angle=0],i)=>{
      pose.makeRotationY(angle).scale(vec(w,h,d)).setPosition(x,y,z);
      lot.setMatrixAt(i,pose);
    });
    parent.add(lot);
  }
  function menuiserie(groupe) {
    const champagne=new T.MeshStandardMaterial({color:laiton,metalness:scene.environment ? .78 : .4,roughness:.27});
    const joint=new T.MeshStandardMaterial({color:0x211c1c,roughness:.66});
    const ruban=new T.MeshBasicMaterial({color:0xffd69a});
    const listels=[], rainures=[], balisage=[];
    for (const s of [-1,1]) {
      const l=demiLargeur-passage;
      rainures.push([s*(passage+l/2),.036,seuil,l,.072,.15]);
      listels.push([s*(passage+l/2),.065,seuil+.077,l,.009,.005]);
      for (let i=0;i<=3;i++) {
        const x=s*(passage+l*i/3);
        rainures.push([x,1.4,seuil,.15,2.77,.086]);
        listels.push([x-.043,1.4,seuil+.061,.012,2.77,.004]);
      }
      listels.push([s*1.323,.003,0,.014,.005,13.95]);
      // Rebord affleurant à la ligne d'eau, à l'intérieur de la margelle.
      rainures.push([6.6,.215,4.6+s*1.69,7.26,.072,.078],[6.6+s*3.59,.215,4.6,.078,.072,3.302]);
      listels.push([6.6,.253,4.6+s*1.69,7.26,.006,.02],[6.6+s*3.59,.253,4.6,.02,.006,3.36]);
    }
    // Panneaux de pierre, plinthes en retrait et nez de marche éclairés.
    for (let i=1;i<11;i++) rainures.push([-11+2*i,1.36,-6.907,.012,2.66,.009]);
    for (let i=1;i<7;i++) rainures.push([-10.907,1.36,-7+2*i,.009,2.66,.012]);
    rainures.push([0,.058,-6.89,21.82,.116,.045],[-10.89,.058,0,.045,.116,13.85],
      [1,2.82,-3.79,8,.085,.028]);
    listels.push([1,2.87,-3.789,8,.016,.03]);
    balisage.push([1,2.786,-3.77,7.92,.013,.012]);
    for (let i=0;i<15;i++) balisage.push([-8.404+.36*i,.166+.2*i,-5.5,.008,.012,1.86]);
    profils(groupe,joint,rainures);
    profils(groupe,champagne,listels);
    profils(groupe,ruban,balisage);

    // Claustra de fond sous la mezzanine et cannelures du comptoir cintré.
    const lattes=[];
    for (let i=0;i<96;i++) lattes.push([-2.47+i*.073,1.4,-6.852,.056,2.54,.103]);
    for (let i=-29;i<=29;i++) {
      const a=i*.035;
      lattes.push([postes.reception[0]+1.955*Math.sin(a),.483,postes.reception[1]-.55+1.356*Math.cos(a),
        .041,.828,.027,Math.atan(.69*Math.tan(a))]);
    }
    profils(groupe,new T.MeshStandardMaterial({color:0x75442d,roughness:.52}),lattes);

    // Marqueterie du bureau et découpes de ventilation à l'arrière du moniteur.
    const filet=new T.Mesh(new T.CylinderGeometry(.5,.5,1,26,1,true,-1,2),champagne);
    filet.position.set(0,.676,.27);
    filet.scale.set(3.606,.006,1.085);
    meuble.add(filet);
    profils(moniteur,champagne,[[0,1.121,.0166,.55,.002,.0015],
      [-.275,.962,.0166,.002,.32,.0015],[.275,.962,.0166,.002,.32,.0015]]);
    profils(moniteur,joint,Array.from({length:74},(_,i)=>[-.2555+i*.007,1.094,.0166,.003,.017,.0015]));
  }
  const identite = (() => {
    const groupe = new T.Group();
    groupe.name = 'identite';
    scene.add(groupe);
    menuiserie(groupe);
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
    const lumiereAmbre = new T.PointLight(0xffc789, 5.3, 6, 1.7);
    lumiereAmbre.position.set(-7.1, 2.45, 5.1);
    lumiereAmbre.name = 'accueil-lampe-ambre';
    groupe.add(lumiereAmbre);

    // 2 · Production : liseré cyan autour de chaque plateau, deux lampes cyan (une par îlot), LED des armoires.
    const matCyan = new T.MeshStandardMaterial({color: 0x08222b, emissive: 0x1fd8f2, emissiveIntensity: 1.1, roughness: .5});
    const liseres = [];
    for (const id of ['poste-1', 'poste-2', 'poste-3', 'poste-4']) {
      const [x, z] = postes[id];
      const m = decor(matCyan, cube, x, .049, z, 2.48, .027, 1.097);
      m.name = 'ilot-lisere-' + id;
      liseres.push(m);
    }
    const lampesCyan = [[-3.7, 2.5, -1.2], [3.7, 2.5, -.1]].map(([x, y, z], i) => {
      const l = new T.PointLight(0x69daff, 3.6, 5.6, 1.8);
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
    decor(matAmbre, arcBureau, 0, etage + .646, -5.58, 3.62, .018, 1.09).name = 'mezzanine-rampe-bureau';
    decor(matAmbre, cube, 1, etage + .022, -3.9, 7.8, .028, .04).name = 'mezzanine-rampe-garde-corps';
    const lumiereMezzanine = new T.PointLight(0xffdbb0, 3.2, 6, 1.8);
    lumiereMezzanine.position.set(1.68, 5.48, -4.36);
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
      // Garder les reflets lisibles au crépuscule sans éclairer la nuit comme le jour.
      teinteReflet.copy(soleilRasant.color).multiplyScalar(.38+.62*jour);
      scene.environmentIntensity=.19+.27*jour;
      contreJour.color.copy(soleilRasant.color);
      contreJour.intensity=.39+.43*rasance*jour;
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
    const dalle=piece(0,.9,.224,.49,.332,.018,encre);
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
    if (ident==='agent') return {parent,roues};
    const prise = piece(0,.235,-.265,.204,.088,.01,0xffad43);
    prise.name='Prise rétractable';
    const toileCRT=toile(512,352);
    const texture=new T.CanvasTexture(toileCRT);
    texture.colorSpace=T.SRGBColorSpace;
    dalle.material.dispose();
    dalle.material=new T.MeshBasicMaterial({map:texture});
    dalle.name='Dalle · '+ident;
    // Le premier carré de la texture sert aussi de pictogramme incliné,
    // lisible depuis la vue du dessus sans créer une seconde texture.
    const face=new T.PlaneGeometry(.245,.245);
    const uv=face.attributes.uv;
    for (let i=0;i<uv.count;i++) uv.setXY(i,uv.getX(i)*128/512,1-(1-uv.getY(i))*128/352);
    const badge=new T.Mesh(face,dalle.material);
    badge.position.set(0,1.12,-.07);
    badge.rotation.x=-1.05;
    badge.userData.id=ident;
    parent.add(badge);
    cibles.push(badge);
    opaques.push(badge);
    return {parent,roues,dalle,prise,texture,contexte:toileCRT.getContext('2d'),
      voie:null, place:null, trajet:null, fin:null, signature:''};
  }

  function directriceDeRepli() {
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
    const bouche = forme(tete,rond,noir,0,-.077,.135,.064,.013,.011,.09);
    racine.userData.animer = (_, {ouverture})=>{ bouche.scale.y = .013 + .028*ouverture; };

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
    racine.userData.animer = () => {};
    return {racine,poser};
  }
  const agent = terminal();
  function chargerDirection(module) {
    try {
      const racine = module.directrice(T);
      if (!racine.isGroup || typeof racine.userData.animer !== 'function') throw Error();
      racine.traverse(obj=>{
        if (!obj.isMesh) return;
        obj.userData.id = 'gona';
        cibles.push(obj);
        opaques.push(obj);
      });
      scene.add(racine);
      return {racine, repli:false};
    } catch {
      return {...directriceDeRepli(), repli:true};
    }
  }
  const [modele, terminalTV] = await Promise.all([moduleDirection, moduleTV]);
  const direction = chargerDirection(modele), gona = direction.racine;
  gona.position.set(-2.15,etage,-5.85);
  const cameraGona=vec(-.85,4.42,-3.04);
  const faceCamera=Math.atan2(cameraGona.x,cameraGona.z-placeGona.z);
  let entree, installee = false, geste = 0, jeu = {};
  // Une seule horloge d'entrée par page. Ni la visite, ni les instantanés
  // ne remettent le fauteuil en position de départ.
  let rotationSiege = 0, dernierSiege;
  function jouerDirection(ms) {
    entree ??= ms;
    const age = (ms-entree)/1000;
    if (reduit.matches || voix.appel || age >= 4.45) installee = true;
    const s = installee ? 4.45 : age;
    const pas = 10 * fraction(s,.86,3.16);
    const pivot = doux(s,.32,.94) - doux(s,3.08,3.69);
    const assise = doux(s,3.69,4.45);
    fauteuil.position.z = -.57*(1-doux(s,3.24,4.12));
    gona.position.copy(placeGona);
    gona.position.x = -2.15 + .215*pas;
    // Le fauteuil et le bassin partagent le même axe. Le cou vise ensuite
    // la dalle dans ce nouveau repère, sans déplacer la caméra ni le bureau.
    const cibleSiege = voix.attente ? .48 : 0;
    const dtSiege = Math.max(0, ms - (dernierSiege ?? ms));
    dernierSiege = ms;
    rotationSiege += (cibleSiege - rotationSiege) * (reduit.matches ? 1 : 1 - Math.exp(-dtSiege / 105));
    if (Math.abs(cibleSiege - rotationSiege) < .001) rotationSiege = cibleSiege;
    fauteuil.rotation.y = rotationSiege;
    gona.rotation.y = Math.PI/2 * pivot + rotationSiege;
    if (direction.repli) {
      gona.position.y -= .355*assise;
      gona.rotation.y += geste * faceCamera;
    }
    // Face -Z de la boîte unité, côté fauteuil. La pose ne modifie jamais la caméra.
    dalleHermes.localToWorld(lectureMonde.set(0,0,-.5));
    // Après raccrochage, retrouver le visiteur dans le cadrage restauré.
    // Ne pas suivre une visite qui contourne le fauteuil.
    const faceVisiteur = installee && voix.seq >= 0 && !profilDemo && camera.position.z > placeGona.z;
    const utilisateur = faceVisiteur ? camera.getWorldPosition(utilisateurMonde) : null;
    const orientation = profilDemo ? angleProfilDemo
      : geste*faceCamera + .31*(1-doux(s,.38,.91));
    const assisePrecedente=jeu.assise;
    jeu = gona.userData.animer(ms/1000, {...voix, assise, pas, salut:geste, orientation, lectureMonde, utilisateur}) || {};
    jeu.siege = rotationSiege;
    refletEcran.intensity = .21*(jeu.nuque || 0);
    if (!installee || jeu.assise !== assisePrecedente) renderer.shadowMap.needsUpdate = true;
  }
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
  const titresParRef = Object.create(null);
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
      const refs = Object.create(null);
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
      const refs = Object.fromEntries(etatsParRef(s));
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
  // Seul « fin » date la clôture du dossier. Une preuve, une mise à jour et la
  // fin d'une exécution peuvent toutes appartenir à un dossier encore ouvert.
  const etatsOuverts = new Set(['recu','a_toi','en_cours','bloque','reporte','exception']);
  function resultatNouveau(m, comparaison) {
    if (!m || !comparaison) return false;
    const fin = typeof m.fin === 'string' ? Date.parse(m.fin) : NaN;
    if (Number.isFinite(fin)) return fin > Date.parse(comparaison.at) && fin <= Date.parse(source.temps);
    return etatsOuverts.has(comparaison.refs[m.ref]);
  }
  function calculerReprise() {
    const comparaison = indisponible ? null : (visitePrecedente || null);
    const liste = indisponible ? [] : missionsToutes();
    const parCode = c => liste.filter(x=>x.m.etat_code===c).sort(plusRecent);
    const decisions = parCode('a_toi'), resultats = parCode('termine');
    // Un blocage sur lequel on peut agir (action déclarée) passe devant les autres.
    const blocages = parCode('bloque').sort((a,b)=>
      (b.m.blocage?.action ? 1 : 0) - (a.m.blocage?.action ? 1 : 0) || plusRecent(a,b));
    const res = resultats[0] || null;
    const nouveau = resultatNouveau(res?.m, comparaison);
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
    const decision = r.decisions[0]?.m;
    const detail = [];
    if (decision?.preuve?.at) detail.push('Preuve du '+quand(decision.preuve.at, true));
    if (decision?.prochaine_etape) detail.push('Suite · '+titreCourt(decision.prochaine_etape, 64));
    fixeTexte('reprise-detail', detail.join(' · '));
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
  let voix = {appel:false, ouverture:0, etat:'écoute', seq:-1};
  let retourAppel = null;
  let avancePlan = 0;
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
    const suite = prochaineEtape(m);
    ajouter('div','Prochaine étape · '+(suite || 'non annoncée'),'suite');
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
    if (el.id) return '#'+CSS.escape(el.id);
    for (const attr of ['poste','actif','hors','personnage'])
      if (el.dataset && el.dataset[attr]) return '[data-'+attr+'="'+CSS.escape(el.dataset[attr])+'"]';
    return '';
  }
  function afficher(type,ref=refVue,cible='',filtre=null,force=false) {
    if (type==='fiche') cible = cibleFiche(ref, cible);
    if (!force && type!=='liste' && type===panneau && cible===selection && ref===refVue) { majSuivi(); return; }
    if (panneau==='fil' && type!=='fil' && mode==='manuel') {
      geste=0;
      direction.poser?.(t,0);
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
        if (connu?.at) ajouter('small','Dernière observation · '+quand(connu.at));
        if (etat !== 'confirme') {
          ajouter('small','État inconnu · activité non vérifiée');
          ajouter('p','La dernière lecture des agents a échoué ou n’a pas abouti : cette exécution n’est ni confirmée active, ni déclarée terminée.','explication');
        } else if (actifsInfo.tronque > 0) {
          ajouter('small','Hors des '+actifs.length+' affichés · état à confirmer · état inconnu');
          ajouter('p','Cet agent n’est pas parmi les '+actifs.length+' exécutions affichées et la liste est tronquée (total '+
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
          if (resoudreRef(a.mission.ref)) {
            const ouvrir=ajouter('button','Ouvrir le dossier');
            ouvrir.id='ouvrir-dossier';
            ouvrir.onclick=()=>selectionnerRef(a.mission.ref);
          }
        } else {
          ajouter('h3','Sans attribution');
          ajouter('p','Aucune mission vérifiée n’est rattachée à cette exécution : elle est affichée sans attribution.','explication');
        }
        if (actifsInfo.tronque) ajouter('p','Liste tronquée · signal du socle inconnu · dernière observation '+quand(a.activite.at),'explication');
        ajouter('div','Dernière activité vérifiée · '+quand(a.activite.at)+' · '+GENRES[a.activite.genre]);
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
        ajouter('small', posteVerifie(a) ? 'Poste · '+parId[a.poste].nom : (a.mission ? 'Mission hors des postes affichés · affichée sans attribution' : 'Aucun poste attribué'));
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
  const poste=()=>vue(vec(-.55,2.1,1.72),vec(px,1,-.72),1);
  function cadrage(s) {
    const large=ensemble();
    large.position.applyAxisAngle(axe,-Math.PI/6*doux(s,1.2,4));
    if (s<=4) return large;
    const agentVu=marche(s).add(vec(0,1,0));
    const baie=vec(0,1.35,seuil);
    const mission=vue(vec(-1.15,2.02,.25),vec(px,1.24,pz+.28),1);
    const bureau=vue(cameraGona.clone(),vec(0,3.94,-5.74),1);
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
    const maintenant = performance.now();
    jouerDirection(maintenant);
    animerTerminaux(maintenant);
    if (!retourAppel) degagerPoste();
    // Conserver la villa entière sur les écrans étroits, sans éloigner les gros plans.
    const distance=camera.position.distanceTo(cible);
    const normal = Math.max(.425, Math.min(.95,.39/camera.aspect), .53/camera.aspect*doux(distance,6,26));
    // À hauteur d'yeux, conserver la marge des sous-titres en bas et le
    // bord de l'écran à droite, même après rotation de l'appareil.
    const conversation = Math.max(.34, .374/camera.aspect);
    const vertical = retourAppel ? normal + (conversation-normal)*avancePlan : normal;
    camera.fov=2*Math.atan(vertical)*180/Math.PI;
    const w=canvas.width, h=canvas.height;
    const portrait=window.innerWidth<=660;
    // Volet ouvert en paysage (ex. 844 × 390) : réserver sa place, y compris sur le plan large,
    // pour que le local technique reste atteignable au pointeur.
    const marge = Math.max(decalage, (!portrait && !fiche.hidden && !retourAppel) ? 1 : 0);
    camera.setViewOffset(w,h,portrait ? 0 : Math.min(w*.2,205)*marge,
      portrait ? h*.215*decalage : 0,w,h);
    camera.lookAt(cible);
    const reste = pulse ? (pulse.fixe ? 1 : Math.max(0, 1 - (performance.now() - pulse.debut) / pulse.duree)) : 0;
    for (const mesh of cibles.filter(visibles)) {
      const id=mesh.userData.id;
      if (!mesh.material.emissive || (id==='gona' && !direction.repli)) continue;
      mesh.material.emissive.setHex(retourAppel ? 0 : id===survol ? 0x996332 : id===selection ? 0x703423 : 0);
      if (mesh.userData.emissive) mesh.material.emissive.add(mesh.userData.emissive);
      if (reste > 0 && id === pulse.id && ecrans.get(id) === mesh)
        mesh.material.emissive.add(teintePulse.setHex(0x49e9ff).multiplyScalar(.5 + 1.6 * reste));
    }
    if (panorama) {
      panorama.rafraichir(camera);
      // Le panorama vient de poser les intensités absolues de la palette.
      // Compenser le ciel diffus déjà présent dans la sonde, y compris au bureau.
      if (scene.environment) lumiereCiel.intensity*=.66;
    }
    rafraichirIdentite();
    renderer.render(scene,camera);
    Object.assign(document.body.dataset,{etape,selection,panneau,pret:'1'});
    if (!retourAppel) majBulles();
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
    geste=reduit.matches ? Number(t>=14 && t<17) : doux(t,14.7,15.5)*(1-doux(t,17,17.7));
    direction.poser?.(t,geste);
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
    if (fil) { installee=true; afficher('fil', '', 'gona'); }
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
  function approcher(id, ref, destination, fin, duree=APPROCHE_MS) {
    cancelAnimationFrame(animation);
    const depart = actuel();
    const trajet = {id, ref, debut: performance.now()};
    approche = trajet;
    mode = 'approche';
    function pas() {
      if (approche !== trajet) return;
      const u = reduit.matches ? 1 : doux(performance.now() - trajet.debut, 0, duree);
      const but = destination();
      const appel = id==='gona' && retourAppel;
      if (appel) avancePlan = u;
      if (u === 1) {
        approche = null;
        mode = 'manuel';
        placer(but);
        fin?.();
      } else if (appel) {
        // Deux arcs tangents au passage du montant de la mezzanine. La
        // visée précède le travelling et se fixe avant la fin de course.
        const a = depart.position, b = but.position;
        const loin = doux(a.distanceTo(b),1,5);
        const passage = a.clone().lerp(b,.62).lerp(vec(.79,4.045,-2.83),loin);
        const tangente = vec(.34,.04,1.08).multiplyScalar(loin);
        const points = u < .62
          ? [a,a.clone().lerp(passage,.58),passage.clone().add(tangente),passage]
          : [passage,passage.clone().sub(tangente.clone().multiplyScalar(.38/.62)),b.clone().addScaledVector(tangente,.26),b];
        const courbe = new T.CubicBezierCurve3(...points);
        placer(vue(courbe.getPoint(u < .62 ? u/.62 : (u-.62)/.38),
          depart.point.clone().lerp(but.point,1-(1-u)**5),depart.marge*(1-u)));
        animation = requestAnimationFrame(pas);
      } else {
        placer(vue(depart.position.clone().lerp(but.position, u),
          depart.point.clone().lerp(but.point, u), depart.marge + (but.marge - depart.marge) * u));
        animation = requestAnimationFrame(pas);
      }
      dessiner();
    }
    pas();
  }
  function pause() {
    cancelAnimationFrame(animation);
    approche = null;
    if (panneau==='fil') direction.poser?.(t,1);
    mode='manuel';
    identifier('');
  }
  // Contexte de travail : référence suivie, volet, cadrage, lecture. Une visite guidée le met de côté
  // (retourVisite) sans toucher suivi ni le point de retour (historique).
  function contexteTravail() {
    const focus = document.activeElement;
    return {vue:actuel(),selection,panneau,suivi,refVue,visite,t,panneauFiltre,bandeau:$('suivi').scrollTop,
      scroll:fiche.scrollTop,focus,cle:focus && contenu.contains(focus) ? cleFocus(focus) : ''};
  }
  // Historique, visite et appel partagent le même retour par référence. Le
  // cadrage manuel reste intact tant que la mission n'a pas changé de lieu.
  function restaurer(r) {
    t = r.t;
    personnages(t);
    if (r.panneau === 'fil') { geste = 1; direction.poser?.(t,1); }
    visite = r.visite;
    let cadre = r.vue;
    if (r.panneau === 'fiche' && r.refVue) {
      const hote = posteDeRef(r.refVue);
      if (hote !== r.selection) cadre = hote ? cadrePoste(hote) : ensemble();
    }
    placer(cadre);
    if (suivi !== r.suivi) { suivre(r.suivi); actualiserResume(); }
    afficher(r.panneau, r.refVue, r.selection, r.panneau === 'liste' ? r.panneauFiltre : null, true);
    fiche.scrollTop = r.scroll;
    $('suivi').scrollTop = r.bandeau;
    dessiner();
    const focus = r.focus?.isConnected ? r.focus : r.cle && contenu.querySelector(r.cle);
    (focus && focus !== document.body ? focus : $('retour')).focus({preventScroll:true});
  }
  function entrerVisite() {
    if (retourAppel) quitterPlanAppel();
    if (!visiteActive) { retourVisite = contexteTravail(); visiteActive = true; }
  }
  function oublierVisite() { visiteActive = false; retourVisite = null; }
  function quitterVisite() {
    if (!visiteActive || !retourVisite) return false;
    const r = retourVisite;
    oublierVisite();
    pause();
    restaurer(r);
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
    historique.push(contexteTravail());
  }
  function cadrePoste(id) {
    const [x,z]=postes[id];
    return id==='poste-1' ? poste() : vue(vec(x+1.35,2.6,z+3.1),vec(x,1,z),1);
  }
  // Un clic, un lieu, une mission : courte approche vers le bon terminal, puis la fiche à l'arrivée.
  function localiser(id) {
    const ref = parId[id].mission.ref || '';
    // L'instantané peut changer jusque dans la dernière image du trajet. Garder
    // le suivi du volet précédent tant que la nouvelle fiche n'est pas ouverte.
    approcher(id, ref, ()=>{
      const hote = cibleFiche(ref, id);
      return hote ? cadrePoste(hote) : ensemble();
    }, ()=>{
      if (suivi !== ref) { suivre(ref); actualiserResume(); }
      afficher('fiche',ref,id);
      $('fermer').focus({preventScroll:true});
    });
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
    const terminal = terminaux.get(cle.slice(6));
    if (!a && !terminal) return;
    const enVisite=visiteActive;
    oublierVisite();
    if (!enVisite && panneau!=='liste' && panneau!=='active' && (selection!==cle || !panneau)) memoriser();
    else pause();
    visite='';
    // La clé de fiche est celle de l'exécution touchée, y compris si un
    // instantané arrive pendant l'approche. On garde le dossier en contexte.
    afficher('actif',suivi,cle,null,true);
    $('fermer').focus({preventScroll:true});
    if (!terminal) { dessiner(); return; }
    const position=terminal.parent.position;
    approcher(cle,a?.mission?.ref || '',()=>{
      const base = terminal.trajet && terminal.etat!=='inconnu'
        ? vec(terminal.voie.x,.09,terminal.voie.z) : position.clone();
      const point=base.add(vec(0,.84,.17));
      return vue(point.clone().add(vec(.085,.42,1.34)),point,1);
    });
  }
  function selectionner(id) {
    if (retourAppel) quitterPlanAppel();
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
      installee=true;
      const depart=performance.now();
      function saluer() {
        const u=reduit.matches ? 1 : doux(performance.now()-depart,0,640);
        geste=u;
        direction.poser?.(t,u);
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
    if (retourAppel) quitterPlanAppel();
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
    if (retourAppel) return quitterPlanAppel();
    if (quitterVisite()) return;
    pause();
    const avant = historique.pop();
    if (avant) return restaurer(avant);
    if (panneau) {
      visite='';
      placer(poste());
      afficher('',suivi,'');
    }
    dessiner();
    $('retour').focus({preventScroll:true});
  }
  let explicationListe='';
  function liste(type,filtre=null,explication='') {
    if (retourAppel) quitterPlanAppel();
    quitterVisite();
    if (panneau!=='liste' && panneau!=='active') memoriser();
    explicationListe = filtre ? '' : explication;
    afficher(type,suivi,selection,filtre,true);
    dessiner();
    $('fermer').focus();
  }
  $('liste').onclick=()=>liste('liste');
  $('actifs').onclick=()=>{
    liste('liste');
    const premier = contenu.querySelector('[data-actif]');
    if (premier) premier.focus();
  };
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
    signalIncertain();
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
    if (actifsPret) {
      placerTerminaux();
      if (actifsErreur || actifsPerime) actualiserActifs();
    }
    remember(d);
    // Résultat confirmé : éclat seulement sur une transition documentée vers « terminé »
    // d’une même référence. Référence sans état antérieur fiable (premier instantané, reprise) : neutre.
    const etatsCourants = etatsParRef(d);
    if (etatsPrecedents) {
      for (const [ref, code] of etatsCourants) {
        if (code !== 'termine') continue;
        const avant = etatsPrecedents.get(ref);
        if (!etatsOuverts.has(avant)) continue;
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
    if (recadrage && !retourAppel && !approche) placer(recadrage);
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
    if (retourAppel) quitterPlanAppel();
    pause();
    placer(ensemble());
    dessiner();
  };
  $('retour').onclick=$('fermer').onclick=fermer;
  $('rejouer').onclick=rejouer;
  window.addEventListener('keydown',e=>{ if (e.key==='Escape' && !e.defaultPrevented) fermer(); });

  // Le parent possède l'appel et mesure uniquement sa sortie audio. La scène
  // ne reçoit aucun échantillon ni accès au micro. Une séquence par page parent.
  const libellesVoix = new Map([['écoute','Écoute'],['reflexion','Réflexion'],['parole','Parole']]);
  let profilDemo = false;
  const angleProfilDemo = -Math.PI/5;
  function quitterPlanAppel(garderVue=false) {
    const r = retourAppel;
    retourAppel = null;
    profilDemo = false;
    document.body.dataset.appel = '0';
    $('appel-etat').hidden = true;
    pause();
    if (!garderVue) restaurer(r);
  }
  // V1 sans les deux champs reste vocale et attentive. Une fois le
  // protocole enrichi reçu, ne jamais accepter un retour sans tour.
  function paquetValide({appel, ouverture, etat, seq, consultation, tour, attente}, precedent) {
    if (attente !== undefined && typeof attente !== 'boolean') return false;
    const enrichi = tour !== undefined || consultation !== undefined;
    if (enrichi && (typeof consultation !== 'boolean' || !Number.isSafeInteger(tour) || tour < 0)) return false;
    if (precedent.tour !== undefined && (!enrichi || tour < precedent.tour ||
        (appel && !precedent.appel && tour === precedent.tour))) return false;
    return Number.isSafeInteger(seq) && seq > precedent.seq && typeof appel === 'boolean' &&
      ['écoute','reflexion','parole'].includes(etat) && Number.isFinite(ouverture);
  }
  function recevoirVoix(paquet) {
    if (!paquetValide(paquet,voix)) return false;
    const {appel, ouverture, etat, seq, consultation, tour, attente}=paquet;
    const debut = appel && !voix.appel;
    if (appel !== voix.appel) {
      if (encadre) appeler.setAttribute('aria-disabled', String(appel));
      else appeler.textContent = appel ? 'Arrêter la démo' : 'Simuler un appel';
    }
    voix = {appel, etat, seq, tour, attente:appel && attente === true && etat === 'reflexion',
      consultation:appel && consultation === true && etat !== 'parole',
      ouverture:voixAnimee && appel && etat === 'parole' ? borne(ouverture,0,1) : 0};
    if (!appel) {
      if (retourAppel) quitterPlanAppel();
      else dessiner();
      return true;
    }
    if (debut) {
      if (approche && approche.id!==selection) fermer();
      quitterVisite();
      pause();
      retourAppel = contexteTravail();
      // Garder le volet dans le DOM pendant le plan, sans décaler la projection.
      if (innerWidth > 660 && !fiche.hidden) decalage = 1;
      document.body.dataset.appel = '1';
      $('appel-etat').hidden = false;
      direction.poser?.(t,0);
      renderer.shadowMap.needsUpdate = true;
      const plan = vue(vec(.29,4.195,-4.87), vec(0,4.10,-5.83));
      approcher('gona', suivi, ()=>plan, null, 1120);
    } else if (!voix.ouverture || reduit.matches || !panorama) {
      // Une navigation volontaire annule le plan jusqu'au prochain appel.
      // Le repos est immédiat. La parole utilise la boucle de rendu existante.
      dessiner();
    }
    const texte = (reel ? 'GONA' : 'Simulation')+' · '+(voix.consultation ? 'Consultation' : libellesVoix.get(etat));
    if ($('appel-etat').textContent !== texte) $('appel-etat').textContent = texte;
    return true;
  }
  const appeler = $('appeler');
  if (encadre) {
    appeler.hidden = false;
    appeler.onclick = ()=>{
      if (!voix.appel) window.parent.postMessage({type:'sunset:appeler'}, location.origin);
    };
  }
  // Démo autonome et muette. appelDemo() joue la séquence, appelDemo(paquet)
  // permet de tester les interruptions ou les paquets tardifs à la main.
  const scenario = [];
  function appelDemo(paquet) {
    for (const id of scenario) clearTimeout(id);
    scenario.length = 0;
    const tour = (voix.tour ?? 0) + Number(!voix.appel);
    const jouer = p=>recevoirVoix({appel:true, etat:'écoute', ouverture:0, seq:voix.seq+1,
      consultation:false, tour, ...p});
    if (paquet) return jouer(paquet);
    jouer({});
    for (const [ms,etat,ouverture] of [[1600,'reflexion',0],[4600,'parole',.7],[4800,'parole',.2],
      [4930,'parole',.85],[5150,'parole',.35],[5310,'parole',.6],[5520,'écoute',0],[6700,'écoute',0]]) {
      scenario.push(setTimeout(()=>jouer({appel:ms<6700,etat,ouverture,consultation:ms===1600,
        tour:ms>=5520 ? tour+1 : tour}),ms));
    }
  }
  // Console de la scène en démo : __sunset3d.troisQuartsDemo()
  // Attendre la fin de l'approche, puis __sunset3d.appelDemo({appel:false}) pour revenir.
  function troisQuartsDemo() {
    if (voix.appel && !retourAppel) appelDemo({appel:false});
    profilDemo = true;
    return appelDemo({});
  }
  if (!reel && !encadre) {
    appeler.hidden = false;
    appeler.textContent = 'Simuler un appel';
    appeler.onclick = ()=>appelDemo(voix.appel ? {appel:false} : null);
  }

  const rayon=new T.Raycaster(), doigts=new Map();
  let glisse=false, origine, appui;
  function pointer(e) {
    const r=canvas.getBoundingClientRect();
    rayon.setFromCamera({x:2*(e.clientX-r.left)/r.width-1,y:1-2*(e.clientY-r.top)/r.height},camera);
    return rayon.intersectObjects(opaques.filter(visibles),false)[0]?.object.userData.id || '';
  }
  function zoom(facteur) {
    if (retourAppel) quitterPlanAppel(true);
    pause();
    const v=camera.position.clone().sub(cible);
    camera.position.copy(cible).add(v.setLength(borne(v.length()*facteur,Math.min(v.length(),1.8),42)));
    dessiner();
  }
  function orbiter(dx,dy) {
    if (retourAppel) quitterPlanAppel(true);
    pause();
    const angle=new T.Spherical().setFromVector3(camera.position.clone().sub(cible));
    angle.theta+=dx;
    angle.phi=borne(angle.phi+dy,.12,Math.PI/2);
    camera.position.setFromSpherical(angle).add(cible);
    dessiner();
  }
  canvas.onkeydown=e=>{
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const pas={ArrowLeft:[-.12,0],ArrowRight:[.12,0],ArrowUp:[0,-.08],ArrowDown:[0,.08]};
    if (Object.hasOwn(pas,e.key)) orbiter(...pas[e.key]);
    else if (e.key==='+' || e.key==='=') zoom(.9);
    else if (e.key==='-') zoom(1.1);
    else return;
    e.preventDefault();
  };
  canvas.onwheel=e=>{
    e.preventDefault();
    zoom(Math.exp(borne(e.deltaY,-150,150)*.002));
  };
  function ecart() {
    const [a,b]=doigts.values();
    return Math.max(1,Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY));
  }
  canvas.onpointerdown=e=>{
    if (retourAppel && approche) pause();
    canvas.setPointerCapture(e.pointerId);
    doigts.set(e.pointerId,e);
    glisse=doigts.size>1;
    origine=e;
    appui=glisse ? '' : pointer(e);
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
      glisse=true;
      doigts.set(e.pointerId,e);
      orbiter((avant.clientX-e.clientX)*.008,(avant.clientY-e.clientY)*.006);
    }
  };
  canvas.onpointerleave=e=>{
    if (e.pointerType==='mouse') { identifier(''); dessiner(); }
  };
  canvas.onpointercancel=e=>doigts.delete(e.pointerId);
  canvas.onpointerup=e=>{
    doigts.delete(e.pointerId);
    if (glisse) return;
    const id=appui;
    if (id) selectionner(id);
    else if (retourAppel) quitterPlanAppel();
    else { pause(); identifier(id); dessiner(); }
  };

  function ecran(id) {
    const r=canvas.getBoundingClientRect();
    const pieces=cibles.filter(m=>m.visible && m.userData.id===id);
    const dalle = id.startsWith('actif:') && terminaux.get(id.slice(6))?.dalle;
    if (dalle) pieces.unshift(dalle);
    const points=pieces.map(m=>{
      // L'origine du secteur courbe est dans le vide, viser le plateau.
      const v=m.getWorldPosition(vec());
      if (m.name==='accueil-courbe' || m.name==='accueil-plateau') v.z += .9;
      v.project(camera);
      return {x:r.left+(v.x+1)*r.width/2,y:r.top+(1-v.y)*r.height/2};
    }).filter(p=>p.x>=r.left && p.x<r.right && p.y>=r.top && p.y<r.bottom);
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
  // Deux rangées décalées, hors des vantaux et des rampes. Au-delà des
  // places physiques la Liste reste exhaustive pour les données reçues.
  const placesCommunes = [-.78,0,.78,-1.98,-2.84,-3.7,-4.56,-5.42,-6.28,
    1.98,2.84,3.7,4.56,5.42,6.28].map(x=>({x,z:1.26}));
  for (const x of [-7.3,-8.16,-9.02,-9.88]) {
    for (const z of [1.26,.28,-.7]) placesCommunes.push({x,z});
  }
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
        p.total > 0 && p.faites >= 0 && p.faites <= p.total && p.pct>=0 && p.pct<=100 && Math.abs(100*p.faites/p.total-p.pct)<=.5));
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
          !Array.isArray(d.agents) || d.agents.length + d.tronque !== d.total || !d.agents.every(actifValide) ||
          new Set(d.agents.map(a=>a.id)).size !== d.agents.length) throw Error();
      return d;
    } finally { clearTimeout(minuteur); }
  }
  function retirerTerminal(cle) {
    const t = terminaux.get(cle);
    if (!t) return;
    if (t.voie) t.voie.ligne.visible=false;
    scene.remove(t.parent);
    const dedans = new Set(), geometries = new Set(), matieres = new Set();
    t.parent.traverse(o=>{
      if (!o.isMesh) return;
      dedans.add(o);
      if (o.geometry !== cube) geometries.add(o.geometry);
      matieres.add(o.material);
    });
    for (const liste of [opaques, cibles]) {
      for (let i=liste.length-1; i>=0; i--) if (dedans.has(liste[i])) liste.splice(i,1);
    }
    t.texture.dispose();
    for (const objet of [...geometries,...matieres]) objet.dispose();
    terminaux.delete(cle);
    renderer.shadowMap.needsUpdate=true;
  }
  function peindreDalle(t, etat) {
    const a=t.agent;
    const yeux=etat==='yeux', doute=etat==='inconnu', bloque=etat==='bloque';
    const titre=titreCourt(a.mission?.titre || 'Sans attribution',26);
    const operation=GENRES[a.activite.genre];
    const mesure=a.progression ? a.progression.pct+' %' : '';
    const motif=bloque ? titreCourt(a.blocage.cause || 'Blocage confirmé',28) : '';
    const date=quand(a.activite.at);
    const sousTitre=doute ? 'Dernier signal' : mesure || (t.voie ? 'Connecté' : 'Zone commune');
    const signature=yeux ? etat : JSON.stringify([etat,sousTitre,titre,operation,motif || date]);
    if (signature===t.signature) return;
    t.signature=signature;
    t.etat=etat;
    const g=t.contexte, couleur=doute ? '#d2c7ee' : bloque ? '#ffb452' : '#59f5ef';
    g.fillStyle='#061627';
    g.fillRect(0,0,512,352);
    g.fillStyle=couleur;
    if (yeux) {
      for (const x of [180,332]) {
        g.beginPath();
        g.ellipse(x,166,24,51,0,0,Math.PI*2);
        g.fill();
      }
    } else {
      g.fillRect(0,0,128,128);
      g.fillStyle='#061627';
      g.font='900 96px system-ui';
      g.textAlign='center';
      g.fillText(doute ? '?' : bloque ? '!' : '▶',64,98);
      g.textAlign='left';
      g.fillStyle=couleur;
      g.font='bold 39px system-ui';
      g.fillText(doute ? 'INCONNU' : bloque ? 'BLOQUÉ' : 'EN COURS',150,56,350);
      g.font='bold 36px system-ui';
      g.fillText(sousTitre,150,108,344);
      g.fillStyle='#fff9ea';
      g.font='bold 38px system-ui';
      g.fillText(titre,18,190,476);
      g.font='32px system-ui';
      g.fillText(operation,18,250,476);
      g.fillStyle=couleur;
      g.fillText(motif || date,18,310,476);
      if (mesure && !doute) g.fillRect(0,339,512*a.progression.pct/100,13);
    }
    t.texture.needsUpdate=true;
  }
  function brancher(t, fraction) {
    t.branchement=fraction;
    t.prise.scale.z=.01+.163*fraction;
    t.prise.position.z=-.26-t.prise.scale.z/2;
    t.prise.visible=fraction>0;
  }
  function signalDock(t) {
    const doute=etatActifs()!=='confirme' || actifsInfo.tronque>0;
    const pret=!t.trajet && !t.fin;
    if (t.voie) t.voie.ligne.visible=!!(pret && !doute && !t.agent.blocage);
    peindreDalle(t, t.fin ? 'yeux' : doute ? 'inconnu' : !pret ? 'yeux'
      : t.agent.blocage ? 'bloque' : 'actif');
  }
  function animerTerminaux(ms) {
    let libere=false;
    for (const [cle,t] of terminaux) {
      if (t.fin) {
        const u=reduit.matches ? 1 : doux(ms-t.fin.debut,0,340);
        brancher(t,t.fin.extension*(1-u));
        if (u===1) { retirerTerminal(cle); libere=true; }
      } else if (t.trajet && etatActifs()==='confirme' && !actifsInfo.tronque) {
        const temps=reduit.matches ? 1300 : ms-t.trajet.debut;
        const u=doux(temps,0,930);
        const avance=.87*(1-u);
        t.parent.position.set(t.voie.x,.09*doux(u,.12,.58),t.voie.z+avance);
        t.parent.rotation.y=t.trajet.angle*(1-doux(u,0,.5));
        for (const roue of t.roues) roue.rotation.x=avance/rayonRoue;
        brancher(t,doux(temps,930,1240));
        renderer.shadowMap.needsUpdate=true;
        if (temps>=1240) {
          t.trajet=null;
          signalDock(t);
        }
      }
    }
    if (libere) {
      placerTerminaux();
      if (reduit.matches) animerTerminaux(ms);
    }
  }
  function posteVerifie(a) {
    return a.mission?.ref && parId[a.poste]?.mission.ref===a.mission.ref
      ? a.poste : null;
  }
  function placerTerminaux() {
    const occupes = new Set();
    const complet=etatActifs()==='confirme' && !actifsInfo.tronque;
    // Réserver d'abord les emplacements existants, même si le serveur
    // change l'ordre, ou que deux exécutions partagent une référence.
    for (const t of terminaux.values()) {
      if (complet && t.voie && !t.fin && t.poste!==posteVerifie(t.agent)) {
        t.voie.ligne.visible=false;
        t.voie=t.place=t.trajet=null;
      }
      if (t.place) occupes.add(t.place);
    }
    for (const a of actifs) {
      let t=terminaux.get(a.id);
      if (t?.voie) continue;
      const poste=complet && posteVerifie(a);
      const voie=poste && quais.get(poste)?.find(v=>!occupes.has(v));
      const place=voie || t?.place || placesCommunes.find(p=>!occupes.has(p));
      if (!place) {
        if (t) retirerTerminal(a.id);
        continue;
      }
      if (!t) {
        t=terminal('actif:'+a.id);
        terminaux.set(a.id,t);
        t.agent=a;
      }
      if (place===t.place) continue;
      occupes.delete(t.place);
      occupes.add(place);
      t.place=place;
      t.voie=voie || null;
      t.poste=voie ? poste : null;
      t.parent.position.set(place.x,0,place.z);
      t.parent.rotation.y=0;
      brancher(t,0);
      if (voie) t.trajet={debut:performance.now(),angle:place.x>0 ? -.21 : .21};
      renderer.shadowMap.needsUpdate=true;
    }
    for (const t of terminaux.values()) signalDock(t);
  }
  function appliquerActifs(liste) {
    actifs=liste;
    const vus=new Map(liste.map(a=>[a.id,a]));
    const epingles = new Set([selection, retourAppel?.selection, retourVisite?.selection,
      ...historique.map(h=>h.selection)]);
    for (const id of actifsConnus.keys()) {
      if (!vus.has(id) && !terminaux.has(id) && !epingles.has('actif:'+id)) actifsConnus.delete(id);
    }
    for (const a of liste) {
      actifsConnus.set(a.id,{nom:a.nom,titre:a.mission?.titre || '',at:a.activite.at});
    }
    for (const [cle,t] of terminaux) {
      const a=vus.get(cle);
      if (a) {
        t.agent=a;
        if (t.fin) { t.fin=null; brancher(t,t.voie ? 1 : 0); }
      } else if (!t.fin && etatActifs()==='confirme' && !actifsInfo.tronque) {
        // La fin de l'exécution est prouvée, la disponibilité du worker
        // ne l'est pas. Retirer sa représentation sans simuler un départ.
        t.fin={debut:performance.now(),extension:t.branchement};
        t.trajet=null;
        if (t.voie) t.voie.ligne.visible=false;
        if (reduit.matches) retirerTerminal(cle);
      }
    }
    placerTerminaux();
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
      if (!actifs.some(a=>a.id===cle)) { bulles.get(cle).remove(); bulles.delete(cle); }
    }
    const compteur = $('actifs');
    if (!actifs.length) {
      if (compteur.dataset.groupes) compteur.dataset.groupes = '';
      return;
    }
    const r = canvas.getBoundingClientRect(), zone = bullesZone.getBoundingClientRect();
    if (!r.width || !r.height) return;
    // Réserver d'abord les lieux, même si plusieurs terminaux se trouvent au même
    // poste. La mesure ne dépend ni de elementFromPoint ni de la bulle précédente.
    const reserves = [];
    for (const el of [$('suivi'), fiche, status, $('sunset-tv')]) {
      if (!el || el.hidden) continue;
      if (el === status && !el.textContent) continue;
      const q = el.getBoundingClientRect();
      if (q.width && q.height) reserves.push({left:q.left-zone.left, top:q.top-zone.top,
        right:q.right-zone.left, bottom:q.bottom-zone.top});
    }
    const lieux = new Map();
    function reserverPoint(id, point) {
      const v = point.project(camera);
      if (Math.abs(v.z)>1 || Math.abs(v.x)>1 || Math.abs(v.y)>1) return;
      const x = r.left-zone.left+(v.x+1)*r.width/2, y = r.top-zone.top+(1-v.y)*r.height/2;
      const q = lieux.get(id) || {left:x, top:y, right:x, bottom:y};
      q.left = Math.min(q.left, x-22);
      q.right = Math.max(q.right, x+22);
      q.top = Math.min(q.top, y-22);
      q.bottom = Math.max(q.bottom, y+22);
      lieux.set(id, q);
    }
    for (const mesh of cibles) {
      const id = mesh.userData.id;
      if (!mesh.visible) continue;
      if (!id.startsWith('actif:')) reserverPoint(id,mesh.getWorldPosition(pointProtege));
      else if (mesh.name.startsWith('Dalle')) {
        for (const x of [-.5,.5]) for (const y of [-.5,.5])
          reserverPoint(id,pointProtege.set(x,y,.5).applyMatrix4(mesh.matrixWorld));
      }
    }
    for (const coin of coinsTV) reserverPoint('tv',pointProtege.copy(coin));
    reserves.push(...lieux.values());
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
      const doute = etatActifs()!=='confirme' || actifsInfo.tronque;
      const libelle = doute ? '? Inconnu' : texteBulle(a);
      const signal = doute ? 'inconnu' : a.blocage ? 'bloque' : 'actif';
      if (b.dataset.signal!==signal) b.dataset.signal=signal;
      const court = a.mission ? titreCourt(a.mission.titre) : 'Sans attribution';
      if (pct.textContent !== libelle) pct.textContent = libelle;
      if (titre.textContent !== court) titre.textContent = court;
      b.title = (a.mission ? a.mission.titre : 'Sans attribution')+' · '+a.nom;
      b.dataset.sans = a.mission ? '0' : '1';
      const t = terminaux.get(a.id);
      if (!t) { b.hidden = true; continue; }
      if (camera.position.z <= t.parent.position.z) { b.hidden=true; continue; }
      ancreBulles.set(t.parent.position.x, 1.26+t.parent.position.y, t.parent.position.z);
      const p = ancreBulles.clone().project(camera);
      if (p.y>1 && selection==='actif:'+a.id && panneau==='actif') p.y=1;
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
    // Les coordonnées CSS désignent le milieu du bord inférieur de la bulle.
    // Chaque emplacement validé devient une réserve pour les agents suivants.
    const largeur = zone.width, hauteur = zone.height;
    candidates.sort((a,b)=>b.y-a.y || a.x-b.x);
    for (const o of candidates) {
      o.l = o.b.offsetWidth || 150;
      o.h = o.b.offsetHeight || 26;
    }
    function emplacement({x, y, l, h}) {
      if (l+8 > largeur || h+8 > hauteur) return null;
      const y0 = borne(y, h+4, hauteur-4);
      for (const colonne of [0, 1, -1, 2, -2]) {
        const cx = borne(x+colonne*(l*.75+8), l/2+4, largeur-l/2-4);
        const left = cx-l/2, right = cx+l/2;
        const voisins = reserves.filter(q=>left < q.right+5 && right > q.left-5);
        for (const sens of [-1, 1]) {
          let bottom = y0;
          while (bottom >= h+4 && bottom <= hauteur-4) {
            const top = bottom-h;
            const obstacle = voisins.find(q=>top < q.bottom+5 && bottom > q.top-5);
            if (!obstacle) return {left, top, right, bottom};
            bottom = sens < 0 ? obstacle.top-6 : obstacle.bottom+6+h;
          }
        }
      }
      return null;
    }
    for (const o of candidates) {
      const q = emplacement(o);
      if (!q) { o.b.hidden = true; continue; }
      reserves.push(q);
      const x = q.left+o.l/2;
      o.b.style.left = x+'px';
      o.b.style.top = q.bottom+'px';
      Object.assign(o.b.dataset, {x:Math.round(x), y:Math.round(q.bottom)});
    }
    const groupes = actifs.filter(a=>bulles.get(a.id)?.hidden).length;
    const nombre = groupes ? String(groupes) : '';
    if (compteur.dataset.groupes !== nombre) compteur.dataset.groupes = nombre;
  }
  const ancreBulles = vec(), pointProtege = vec(), viseurBulles = new T.Raycaster();
  apresBandeau = () => { if (document.body.dataset.pret === '1') majBulles(); };
  // États du signal : activité confirmée (lecture valide récente), état inconnu (échec ou
  // péremption, jamais une fin), fin confirmée (lecture valide et exhaustive sans l'agent).
  // « attente » = aucune lecture encore aboutie ni en échec : rien à dire, la vue reste muette.
  function etatActifs() {
    if (actifsErreur || actifsPerime || perime) return 'inconnu';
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
    if (etat === 'confirme' && !actifs.length && !actifsInfo.tronque) return;
    ajouter('h3', etat === 'confirme' ? 'Agents réellement actifs · '+actifs.length
      : (actifs.length ? 'Dernière observation · '+actifs.length : 'Activité des agents · état inconnu'), '', contenu);
    if (!reel) ajouter('p','Démo fictive : agents d’exemple, aucune activité réelle.','explication');
    if (actifsInfo.tronque) ajouter('p','Liste tronquée · '+actifsInfo.tronque+' non affichés · signal des socles inconnu.','explication');
    if (actifsInfo.tronque && !actifs.length) return;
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
        'activité vérifiée '+quand(a.activite.at), GENRES[a.activite.genre],
        posteVerifie(a) ? parId[a.poste].nom : 'sans poste attribué'].join(' · '),'',ligne);
      ligne.onclick=()=>selectionner('actif:'+a.id);
    }
  }
  function resumeActifs() {
    const el = $('actifs');
    const etat = etatActifs();
    if (etat === 'attente' || (!reel && !actifs.length)) { el.hidden = true; return; }
    el.hidden = false;
    el.dataset.etat = etat === 'confirme' && !actifsInfo.tronque ? 'ok' : 'panne';
    el.title = actifsInfo.tronque ? 'Liste tronquée · signal des socles inconnu' : '';
    if (etat !== 'confirme') { el.textContent = texteInconnu(); return; }
    const n = actifs.length;
    el.textContent = (!reel ? 'Démo · ' : '')+
      (n ? n+(n===1 ? ' agent actif' : ' agents actifs') : 'Aucun agent actif vérifié')+
      (actifsInfo.temps ? ' · '+heure(actifsInfo.temps) : '')+
      (actifsInfo.tronque ? ' · +'+actifsInfo.tronque : '');
  }
  function rafraichirSurfacesActifs() {
    // En-tête, Liste, Production et fiche agent ensemble, sans rechargement.
    resumeActifs();
    if (panneau==='actif' || panneau==='liste' || panneau==='active') redessinerPanneau();
  }
  function signalIncertain() {
    actifsErreur=true;
    for (const t of terminaux.values()) signalDock(t);
    rafraichirSurfacesActifs();
    dessiner();
  }
  async function actualiserActifs() {
    if (!reel || indisponible || actifsChargement || perime) return false;
    actifsChargement = true;
    let d;
    try { d = await chargerActifs(); }
    catch {
      actifsChargement = false;
      signalIncertain();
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
    if (change || avant!=='confirme') {
      appliquerActifs(d.agents);
      rafraichirSurfacesActifs();
      dessiner();
    } else resumeActifs();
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
      signalIncertain();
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
        resumeActifs();
        dessiner();
      }).catch(()=>{});
    }
  }
  // La TV gère son dialogue et ses gestes. Seule la référence validée
  // par le module emprunte le même parcours que le bandeau et la Liste.
  let tv = null;
  const coinsTV = [];
  if (moduleTV) {
    try {
      tv = terminalTV.installerTV({T, scene, ouvrirRef:selectionnerRef});
      const mur = scene.getObjectByName('sunset-tv');
      if (mur) {
        const {min,max} = new T.Box3().setFromObject(mur);
        for (const x of [min.x,max.x]) for (const y of [min.y,max.y]) coinsTV.push(vec(x,y,max.z));
      }
    } catch { document.body.dataset.tv = 'indisponible'; }
  }
  window.__sunset3d={
    ...(!reel ? {appelDemo, troisQuartsDemo,
      ouvertureLevres:()=>gona.getObjectByName('Lèvres · arc de Cupidon')?.morphTargetInfluences?.[0]
    } : {}),
    pret:true, ecran, visible:id=>!!atteint(ecran(id),id), collision, detail, allerA, rejouer, selectionner, fermer,
    actualiser, reessayer,
    panorama: panorama ? {figer:panorama.figer, heure:panorama.heure, etat:panorama.etat, projeter:panorama.projeter} : null,
    identite: {etat: identite.etat, allumer: allumerPoste},
    surbrillance:id=>cibles.filter(m=>m.userData.id===id).map(m=>m.material.emissive?.getHex() ?? 0),
    etat:()=>({t,etape,selection,panneau,camera:xyz(camera.position),cible:xyz(cible),
      masque:bandeau.filter(m=>!m.visible).map(m=>m.name),traverseVisible:traverses.every(m=>m.visible),
      suivi,suiviTitre,visite,refVue,visiteActive,historique:historique.length,mode,
      voix:{...voix}, jeu:{...jeu}, planAppel:!!retourAppel, voixAnimee, tv:!!tv, directrice:!direction.repli,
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
      docks:Array.from(terminaux,([id,t])=>({id,poste:t.poste,position:xyz(t.parent.position),
        etat:t.etat,prise:t.branchement,trace:t.voie?.ligne.visible || false})),
      actifsInfo,actifsVoie,actifsErreur,actifsPret,actifsDernierSucces,
      actifsPerime,actifsEtat:etatActifs(),
      bulles:Array.from(bulles.entries()).map(([id,b])=>({id,texte:b.textContent,
        masquee:b.hidden,x:+b.dataset.x||null,y:+b.dataset.y||null,
        l:b.offsetWidth,h:b.offsetHeight}))})
  };
  personnages(0);
  placer(innerWidth<=660 ? vue(vec(-3.7,12,14),vec(-3.7,1,1.5)) : ensemble());
  identifier('');
  taille();
  new ResizeObserver(taille).observe(canvas);
  // Le panorama est facultatif. En son absence, garder les animations
  // locales et permettre un changement de préférence sans rechargement.
  let arreterRendu;
  function reglerMouvement() {
    arreterRendu?.();
    let dernierRendu = -Infinity;
    const rendre=()=>{
      if (mode!=='manuel' || document.hidden) return;
      // Pendant l’appel, laisser du temps au micro et au flux du parent.
      // Ne pas suspendre la parole ni attendre une image pour jouer le son.
      const ms = performance.now();
      if (voix.appel && ms - dernierRendu < 40) return;
      dernierRendu = ms;
      dessiner();
    };
    if (panorama && !reduit.matches) arreterRendu=panorama.animer(rendre);
    else {
      const minuteur=setInterval(rendre,reduit.matches ? 20000 : 1000/30);
      arreterRendu=()=>clearInterval(minuteur);
    }
    dessiner();
  }
  reduit.addEventListener('change',reglerMouvement);
  document.addEventListener('visibilitychange',()=>{
    if (!document.hidden) { horlogeActifs(); dessiner(); }
  });
  reglerMouvement();
  prete=true;
  if (voixInitiale) {
    recevoirVoix(voixInitiale);
    voixInitiale=null;
  }
  demarrerActifs();
})();
