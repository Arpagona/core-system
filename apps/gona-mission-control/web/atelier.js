'use strict';
/* L'Atelier V2 — scène 2D isométrique (PixiJS servi localement, aucun CDN).
   - Deux mondes : DÉMO (simulation locale, aucun agent réel) et RÉEL (Kanban Hermès, lecture +
     commandes par mécanismes Hermes).
   - Le serveur envoie un état initial (snapshot) puis des événements réels (SSE, curseur).
     Le client ignore tout événement déjà vu, reprend au curseur après reconnexion, et signale
     toute coupure de flux comme « données peut-être périmées ».
   - Zéro appel de modèle ici : positions et états du serveur, sauf relais local explicite. */

const ZONES = ['reception', 'production', 'atoi', 'reporte', 'termine'];
// Coupe nocturne (plan v2, direction arrêtée) : joints #24334B, ardoise #455873, arêtes #8195AC,
// bois #BF7946, lampes #FFD58B. Les accents de zone restent portés par `couleur`.
const PAL = {
  joint: 0x24334b, ardoise: 0x455873, ardoiseSombre: 0x3d4f68, ardoiseClaire: 0x506482,
  arete: 0x8195ac, bois: 0xbf7946, boisSombre: 0x8a5a34, boisClair: 0xd9a067,
  lampe: 0xffd58b, socle: 0x1d2e48, socleDroit: 0x14233a, socleGauche: 0x0c1728,
  nuit: 0x071120, solCour: 0x081422,
  villeLointaine: 0x0c1b30, villeMoyenne: 0x12253e, villeProche: 0x1a3050,
};
const SLAB = 10;            // épaisseur visible du socle continu, en pixels monde
const MARGE_SOCLE = 0.32;   // débord du socle autour des pièces et des couloirs (unités de grille)
// Les ouvertures des murs correspondent exactement aux quatre passages (aucune baie ouverte sur
// le vide) : `porte` liste les fractions du mur ouvertes, une ou plusieurs par mur.
// Les dépôts de Réception et À toi sont à gauche du trajet d’Astra.
// À droite dans les autres salles, après les portes. En Production le coin
// est (242,290) laisse la palette à gauche et le couloir vers Terminé en bas.
const ROOMS = {
  reception: { etagere:[.7,10.4], x0: 0, y0: 8, x1: 4, y1: 11, label: 'Réception', couleur: 0x9abeff, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  production: { etagere:[12.84,5.28], x0: 6, y0: 5, x1: 13, y1: 11, label: 'Production', couleur: 0x59e7f3, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: { ab: [[0.043, 0.186], [0.657, 0.8]], ad: [0.7, 0.867] } },
  atoi: { etagere:[5.75,2.25], x0: 5, y0: 0, x1: 8, y1: 3, label: 'À toi', couleur: 0xffb564, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  reporte: { etagere:[12.65,1.3], x0: 10, y0: 0, x1: 13, y1: 3, label: 'Reporté', couleur: 0xc5a6ff, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  termine: { etagere:[18.25,3.75], x0: 15, y0: 3, x1: 19, y1: 7, label: 'Terminé', couleur: 0x72e9b4, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: { ad: [0.4, 0.65] } },
};
const COULOIRS = [
  { x0: 4, y0: 9.2, x1: 6, y1: 10.2 },
  { x0: 6.3, y0: 3, x1: 7.3, y1: 5 },
  { x0: 10.6, y0: 3, x1: 11.6, y1: 5 },
  { x0: 13, y0: 4.6, x1: 15, y1: 5.6 },
];
const TEINTE = { reception: 0x9abeff, production: 0x59e7f3, atoi: 0xffb564, reporte: 0xc5a6ff, termine: 0x72e9b4, exception: 0xff9d7a, archive: 0x8fa3b8 };
const WALL = 26;
const TW = 32, TH = 16;

// Arbres et buissons en périphérie du bâtiment (textures partagées ArtAtelier, jamais une par objet).
// Positions choisies hors des couloirs, des seuils et des enseignes.
const PERIPHERIE = [
  [-0.8, 11.0, 'arbre', 0.95], [1.2, 13.4, 'buisson', 1], [-1.2, 5.2, 'arbre', 0.9],
  [3.4, 4.2, 'buisson', 1], [3.2, 15.0, 'arbre', 1], [8.3, 14.0, 'buisson', 1],
  [16.4, 12.0, 'arbre', 1], [21.4, 7.0, 'buisson', 1], [18.4, 2.4, 'arbre', 0.95],
  [15.2, -1.2, 'arbre', 0.9], [9.0, -1.4, 'buisson', 1], [-0.6, 6.8, 'buisson', 0.9],
  [12.0, -2.5, 'arbre', 0.85],
];

const $ = q => document.querySelector(q);
const el = (tag, cls, txt) => { const n = document.createElement(tag); if (cls) n.className = cls; if (txt !== undefined && txt !== null) n.textContent = String(txt); return n; };
const iso = (gx, gy, z) => ({ x: (gx - gy) * TW, y: (gx + gy) * TH - (z || 0) });
const arrondi = (v, d) => Math.round(v * 10 ** d) / 10 ** d;

// -- état client ------------------------------------------------------------------------------------
const PARAMS = new URLSearchParams(location.search);
const M = {
  monde: PARAMS.get('monde') === 'reel' ? 'reel' : 'demo', board: PARAMS.get('board') || 'gona', snap: null,
  taches: new Map(), agents: new Map(), tachesListe: [], agentsListe: [],
  dernierEvent: 0, flux: null, fluxEtat: '', fluxOk: true, derniereSynchro: 0, dernierSignal: 0,
  selection: null, salle: null, suivi: null, commande: null, chats: [], journalFlux: [], rattrapage: false,
  token: PARAMS.get('t') || localStorage.getItem('atelier-token') || '',
};
if (M.token) localStorage.setItem('atelier-token', M.token);

// -- Pixi -------------------------------------------------------------------------------------------
const app = new PIXI.Application();
let world, dyn, fond, decor, salles = {}, etiquettes = {}, hits = {}, enseignes = {}, compteurs = {}, coucheEnseignes = null;
let trajet;
let flechesCouloir = [];
let cam = { x: 0, y: 0, z: 1 };
let camAnim = null;
let recadrageDemande = false;
let dragDist = 0;
const pointeurs = new Map();
let pinch = null;
let horloge = 0;
let scReady = false;

function poly(g, pts, couleur, alpha) {
  g.poly(pts.flatMap(p => [p.x, p.y])).fill({ color: couleur, alpha: alpha === undefined ? 1 : alpha });
}
function trait(g, a, b, couleur, largeur, alpha) {
  g.moveTo(a.x, a.y).lineTo(b.x, b.y).stroke({ width: largeur || 1, color: couleur, alpha: alpha === undefined ? 0.8 : alpha });
}
function quadMur(g, a, b, h, couleur) {
  poly(g, [a, b, { x: b.x, y: b.y - h }, { x: a.x, y: a.y - h }], couleur);
  // arête claire du haut du mur (#8195AC) et base sombre : le mur se lit comme un volume.
  trait(g, { x: a.x, y: a.y - h }, { x: b.x, y: b.y - h }, PAL.arete, 2, 0.5);
  trait(g, a, b, 0x16283c, 1.5, 0.75);
}

const enRelais = PARAMS.get('monde')==='demo' && PARAMS.get('relais')==='1';
// Démo locale opt-in. Une seule clé issue du banc, une seule entité physique.
// Aucun appel de commande ni écriture de scénario dans le monde serveur.
function ouvrirRelais(){
  if (M.monde!=='demo' || !M.snap?.demo) return;
  const agents = M.snap.agents.filter(a=>['ds','astra'].includes(a.id)).map(a=>({
    ...a, zone:'production', etat:'travail', etat_label:'Simulation locale', consigne:null, tache:null
  }));
  const source=M.snap.taches.find(t=>t.key==='demo/of-1');
  if(!source || agents.length!==2)throw Error('Scénario de démonstration absent');
  // Réutiliser l'identité seule, sans reprendre la progression ni les alertes du serveur.
  const t = {
    key:source.key, id:source.id, board:source.board, origine:'Simulation locale',
    zone:'production', titre:'Gabarit de coupe', disparue:false, porteur:null, actions:[]
  };
  const route=trajet;
  for(let i=0;i<32;i++){
    const x=-168+i*10,y=114-Math.abs(x)*.15;
    route.circle(48+x/2,280+y/2,2.6).fill(0x084165).circle(48+x/2,280+y/2,1.8).fill(0x82ffff);
  }
  for(const x of [-124,0,124]){
    const y=280+(114-Math.abs(x)*.15)/2,c=48+x/2;
    route.moveTo(c-3,y-3).lineTo(c+1,y).lineTo(c-3,y+3).stroke({color:0x8affff,width:1.6});
  }
  M.relais={debut:performance.now(),route,t,agents};
  for(const z of ZONES)if(z!=='production')salles[z].cont.visible=enseignes[z].cont.visible=false;
  enseignes.production.cont.y-=10;
  fond.visible=decor.visible=false;
  $('#board').disabled=true;
  M.salle='production';camAnim=null;recadrageDemande=false;
  Object.assign(cam,cadre({minX:-184,maxX:280,minY:113,maxY:436},.97));appliquerCam();
  avancerRelais();
  appliquerSnapshot({...M.snap,taches:[t],agents,etiquette:'Production',bandeau:'DÉMO LOCALE  ·  Gabarit de coupe  /  Codage → Revue'});
  $('#etat-flux').textContent='Simulation locale';
  $('#retour').onclick=()=>location.assign('/atelier');
  for(const m of ['demo','reel'])$('#mode-'+m).onclick=()=>location.assign('/atelier?monde='+m);
}
function avancerRelais(){
  const r=M.relais,sec=((performance.now()-r.debut)/1000)%16;
  const phase=sec<2?'codage':sec<8?'transport':sec<11?'revue':'reprise';
  function glisse(start,duration){
    const k=Math.max(0,Math.min(1,(sec-start)/duration));return mouvementReduit.matches?Math.round(k):k*k*(3-2*k);
  }
  function sol(x,y){return [9.5+y/64+x/128,8+y/64-x/128];}
  const x=-188+300*glisse(2,6)-268*glisse(8,2.4);
  const ax=243-21*glisse(8.7,2.3)+21*glisse(11,2.8);
  const ds=r.agents.find(a=>a.id==='ds'),astra=r.agents.find(a=>a.id==='astra');
  ds.pos=sol(x,114-Math.abs(x)*.15);astra.pos=sol(ax,56+21*glisse(9,2)-30*glisse(11,3));
  const changement = phase!==r.phase;
  r.phase = r.t.etat = phase;
  r.route.visible = phase==='transport' && !mouvementReduit.matches;
  r.t.porteur=phase==='transport'?'ds':phase==='reprise'?'astra':null;
  r.t.pos=phase==='codage'?sol(-131,89):r.t.porteur==='ds'?ds.pos:r.t.porteur==='astra'?astra.pos:sol(166,96);
  r.t.agent_id = phase==='codage' || phase==='transport' ? ds.id : astra.id;
  for (const a of r.agents) {
    a.cible = a.pos;
    a.tache = r.t.agent_id===a.id ? r.t.key : null;
  }
  if (changement && M.snap.taches.includes(r.t)) {
    synchroniser();
    if (M.selection) dessinerPanneau();
  }
}

// -- textures Canvas 2D partagées (contrat commun : ArtAtelier.sprite) -----------------------------
// Un seul cache par couple fini type/variante, jamais par tâche. Chaque appel rend une nouvelle
// instance (pivot bas-centre, marge transparente symétrique pour l'ombre). Canvas à 2× (GONA à 3×), dimensions
// logiques rétablies. Les enfants retirés se détruisent sans libérer la texture partagée ; le cache
// ne se vide qu'à la destruction de l'application.
const ArtAtelier = (() => {
  const RESOLUTION = 2;
  const MARGE = 6;                       // marge logique transparente autour du dessin (ombre au sol)
  const textures = new Map();            // cle "type|variante" -> PIXI.Texture
  // Les dessins sont cotés en pixels monde depuis le milieu du bord inférieur.
  const encre = '#10152b', creme = '#ffedc5', bois = '#bd7045';
  const accents = { DeepSeek: '#35baff', Astra: '#ff795e', Qwen: '#50edbc', Opus: '#ac85ff' };
  function dessin(largeur, hauteur, tracer) {
    return { largeur, hauteur, peindre(c) {
      c.translate(largeur / 2, hauteur);
      c.lineJoin = 'round';
      const finir = (fond, bord) => {
        if (fond) { c.fillStyle = fond; c.fill(); }
        if (bord) { c.lineWidth = 1.15; c.strokeStyle = bord; c.stroke(); }
      };
      function rect(x,y,w,h,fond,bord,rayon = 0) {
        c.beginPath(); c.roundRect(x,y,w,h,rayon); finir(fond,bord);
      }
      function forme(fond,bord,...points) {
        c.beginPath();
        for (let i=0; i<points.length; i+=2) c.lineTo(points[i],points[i+1]);
        c.closePath(); finir(fond,bord);
      }
      function ovale(x,y,w,h,fond,bord) {
        c.beginPath(); c.ellipse(x,y,w,h,0,0,Math.PI*2); finir(fond,bord);
      }
      function degrade(y,h,...tons) {
        const d = c.createLinearGradient(0,y,0,y+h);
        tons.forEach((v,i) => d.addColorStop(i/(tons.length-1),v));
        return d;
      }
      function trame(x,y,w,h) {
        for (let j=0; j<h; j+=2) for (let i=j%4; i<w; i+=4) rect(x+i,y+j,1,1,'#22163828');
      }
      function livres(x,y) {
        for (const [i,ton] of ['#4c7197','#ea7052','#ffcf81','#577da4'].entries()) {
          const h = [12,10,13,11][i], u=x+i*4;
          rect(u,y-h,4,h,ton,encre);
          rect(u+.6,y-h+1,2.7,1,creme);
          rect(u+1,y-4,2,2,'#303453');
        }
      }
      tracer({ c,rect,forme,ovale,degrade,trame,livres });
    } };
  }
  function ordinateur(variante) {
    const [modele, lueur] = variante.split(':');
    const couleur = accents[modele] || '#7891aa';
    return dessin(48,44,({c,rect,forme,ovale,degrade,trame}) => {
      for (const x of [-16,15]) {
        ovale(x,-4,3.5,3.5,'#182338',encre);
        ovale(x,-4,1.8,2,couleur);
      }
      forme('#885635',encre,-21,-14,20,-13,20,-6,-12,-5,-21,-9);
      forme(degrade(-43,32,creme,'#c38963','#95624e'),encre,
        -22,-34,-19,-39,-10,-43,16,-43,21,-40,18,-13,-14,-11,-22,-16);
      for (let x=-20;x<=-16;x+=2) rect(x,-31,1,9,'#4c3541');
      c.transform(1,-.04,0,1,0,0);
      rect(-14,-41,36,29,degrade(-41,29,creme,'#f9d29e','#c38e6c'),encre,5);
      rect(-12,-39,32,24,degrade(-39,24,'#02151d','#10333c','#061a29'),encre,5);
      trame(-10,-36,28,18);
      forme('#98fffb1c',null,-11,-34,-8,-38,9,-38,-10,-23);
      rect(-7,-37,11,1,'#bfffff38');
      if (lueur) rect(-12,-39,32,24,'#61ffcf'+lueur,null,5);
      rect(-11,-14,22,1.4,couleur,null,.7);
      rect(13,-14.5,5,2.4,'#314450',null,1);
      rect(-12,-9,34,3,couleur,encre,1);
      forme('#ffe3b5',encre,-14,-11,17,-11,22,-7,-12,-7);
      for (let i=0;i<9;i++) rect(-11+i*3.2,-10.5,2.4,1,'#524557');
      for (const [x,w] of [[-9,3],[-5,3],[-1,12],[12,3],[16,2]]) rect(x,-9,w,1,'#856254');
    });
  }
  function etagere(variante) {
    return dessin(52,56,({c,forme,rect,degrade}) => {
      forme('#553534',encre,-25,-43,-15,-38,-15,-1,-25,-6);
      forme('#d9a067',encre,-25,-43,14,-55,25,-50,-15,-38);
      c.transform(1,-.3,0,1,0,-6);
      rect(-15,-37,40,37,'#24334b',encre);
      for (const y of [-37,-20,-3]) {
        rect(-15,y,40,3,bois,encre);
        rect(-14,y,38,1,'#ffc075');
      }
      if (variante==='pleine') {
        for (const [x,y,h] of [[-10,-20,12],[-3,-20,10],[9,-20,13],[-8,-3,11]]) {
          rect(x,y-h,6,h,degrade(y-h,h,'#ffedc5','#ffc075','#bf7946'),encre,1);
          rect(x+1,y-h+2,4,3,'#ffffff');
          rect(x+2,y-3,2,1.5,encre);
        }
      }
      for (const x of [-15,22]) rect(x,-36,3,36,'#965136',encre);
    });
  }
  function dossier() {
    return dessin(31,26,({c,rect,forme,ovale,degrade,trame}) => {
      ovale(0,-1,15,4,'#07112a80');
      c.transform(1,-.16,0,1,0,-3);
      forme('#e48a18',encre,-13,0,-13,-22,-4,-22,-2,-19,12,-19,12,0);
      rect(-10,-17,21,15,'#f6fcff','#63412b',1);
      rect(-8,-15,15,1,'#7185ab');
      forme(degrade(-13,14,'#fff479','#ffbe1d','#ed8316'),encre,-13,1,-10,-13,15,-13,12,1);
      rect(-9,-12,22,1,creme);
      trame(-10,-4,21,4);
      rect(-6,-9,13,6,'#fff8dd',bois);
      rect(-4,-7,9,1,'#567299');
    });
  }
  function poste(v) {
    const gauche = v==='A' || v==='B';
    return dessin(96,74,({c,rect,forme,ovale,degrade,trame,livres}) => {
      if (!gauche) c.scale(-1,1);
      forme('#07142c77',null,-46,-15,19,-34,47,-20,42,-10,-20,4);
      // Caissons métalliques, pieds et plateau de hêtre biseauté.
      c.save(); c.transform(1,-.28,0,1,0,-10);
      rect(-29,-25,67,13,'#19233c',encre);
      for (const x of [-27,24]) {
        forme('#222d46',encre,x-12,-32,x,-23,x,-1,x-12,-10);
        rect(x,-24,14,24,degrade(-24,24,'#1d283c','#445779','#273450'),encre);
        for (const y of [-17,-10]) {
          rect(x,y,14,1,encre);
          rect(x+4,y-4,6,1,'#9babc7');
        }
        rect(x+1,-22,1,20,'#667698');
      }
      forme(bois,encre,-44,-38,24,-38,42,-27,42,-23,-27,-23,-44,-34);
      forme(degrade(-41,15,'#ae6043','#edac63','#ffe09a'),encre,-44,-38,24,-38,42,-27,-27,-27);
      rect(-26,-27,67,1.4,creme);
      trame(-27,-26,66,2);
      forme('#23273c',encre,-10,-31,10,-31,15,-28,-5,-28);
      rect(-6,-30,15,.8,'#94a2be');
      ovale(19,-30,2.4,1.4,'#29364c',encre);
      rect(-14,-35,17,2.5,'#182033',encre,1);
      rect(-7,-41,4,7,'#3f4b65',encre);
      rect(-23,-63,36,24,'#696881',encre,2);
      rect(-21,-62,35,23,'#202441',encre,1);
      rect(-20,-62,33,1,'#ffe9b5');
      rect(-19,-60,31,18,degrade(-60,18,'#111937','#284a76'));
      rect(7,-41,3,1,'#68ffef');
      if (v==='C') {
        rect(-19,-60,31,18,degrade(-60,18,'#6350c8','#f49cc8'));
        ovale(5,-55,2,2,creme);
        forme('#afa1ff',null,-19,-42,-8,-56,6,-42);
        forme('#fffaff',null,-14,-42,0,-53,12,-42);
        forme('#7069e0',null,-14,-42,0,-53,-5,-42);
      } else if (v==='D') {
        rect(-19,-60,31,18,'#e1edff');
        for (const y of [-58,-53,-48]) {
          rect(5,y,3,3,null,'#319798');
          rect(-15,y+1,17,1.4,'#5274ac');
          rect(-10,y+3,12,.7,'#879ac5');
        }
      } else if (v==='B') {
        rect(-19,-60,31,18,degrade(-60,18,'#385ada','#71cfff'));
        rect(-18,-59,7,16,'#283f89');
        for (let i=0;i<4;i++) {
          rect(-17,-57+i*4,4,1,'#91d5ff');
          rect(-9,-57+i*4,18-i*3,1.4,'#bef7ff');
        }
      } else {
        for (let i=0;i<6;i++) {
          const y=-59+i*2.8, x=-14+i%3*2;
          rect(-18,y,1,1.5,'#748eaf');
          rect(x,y,6,1.4,i%2?'#ff917c':'#56ebff');
          rect(x+7,y,9+i%3*3,1.4,'#a8cdff');
        }
      }
      forme('#ffffff20',null,-19,-60,0,-60,-19,-46);
      if (v==='C' || v==='B') livres(16,-34);
      else {
        for (let i=0;i<3;i++) {
          rect(16+i,-35-i*3,14,3,['#3d9ba4','#e05e4a','#ffc460'][i],encre);
          rect(17+i,-34-i*3,11,1,creme);
        }
      }
      ovale(-29,-33,6,2,'#432f4866');
      ovale(-35,-37,2.5,3,creme,encre);
      rect(-33,-41,8,9,degrade(-41,9,'#fff','#e0eafa','#aaa7bc'),encre,1);
      rect(-31,-39,1.5,6,'#fff');
      ovale(-29,-41,4,1.5,creme,encre);
      ovale(-29,-41,3,1,'#72493b');
      c.restore();
      // Siège à roulettes, dossier capitonné et passepoil éclairé.
      ovale(7,-4,15,4,'#0e122c77');
      rect(5,-18,3,15,'#667893',encre);
      for (const x of [-4,16]) {
        forme('#334460',encre,6,-7,x,-4,x,-2,7,-5);
        ovale(x,-2,1.6,2,encre);
      }
      forme('#697999',encre,-7,-19,8,-24,20,-18,20,-15,3,-11,-7,-16);
      c.transform(1,-.22,0,1,0,0);
      rect(1,-31,18,19,'#23304a',encre,3);
      rect(3,-31,17,18,degrade(-31,18,'#556686','#2c3754'),encre,3);
      rect(5,-31,12,1,creme);
      trame(4,-20,14,5);
    });
  }
  function plantePot() {
    return dessin(30,40,({rect,forme,ovale,degrade}) => {
      ovale(1,-1,11,4,'#040f2477');
      forme('#a8593a',encre,-8,-14,8,-14,6,-1,0,0,-6,-2);
      forme('#f0a964',null,-7,-12,1,-11,0,-1,-5,-2);
      rect(-9,-15,18,4,'#ffb765',encre,1);
      ovale(0,-15,9,3,'#49302a',encre);
      for (const [x,y] of [[-11,-29],[2,-37],[10,-32],[-3,-29],[11,-23],[-11,-21],[3,-24]]) {
        forme('#567235',encre,0,-14,x,y,1,-16);
        const s=x>0?1:-1;
        forme(degrade(y-4,10,'#c6dc42','#659329','#244d33'),encre,
          x-5*s,y+6,x-6*s,y-1,x-3*s,y-4,x+2*s,y-3,x+4*s,y+2,x,y);
        rect(x-2,y-2,3,1,'#d7e667');
      }
    });
  }
  function suspension() {
    return dessin(98,110,({c,rect,forme,ovale}) => {
      const d=c.createRadialGradient(0,-78,2,0,-70,38);
      d.addColorStop(0,'#fff6b8ee'); d.addColorStop(.4,'#ffb24565'); d.addColorStop(1,'#ffa03100');
      rect(-49,-110,98,110,d);
      forme('#ffd47b22',null,-8,-80,8,-80,32,-21,-32,-21);
      rect(-1,-110,2,24,encre);
      rect(-3,-93,6,8,'#593e3c',encre,1);
      forme('#312637',encre,-11,-81,-7,-87,-2,-89,5,-88,11,-83,11,-81);
      rect(-6,-86,4,1,'#906352');
      ovale(0,-81,11,2.6,'#ffbc51',encre);
      ovale(0,-80,7,2.5,'#ffffce');
    });
  }
  function tableau() {
    return dessin(58,48,({c,rect}) => {
      c.transform(1,.34,0,1,0,-10);
      rect(-27,-37,54,36,'#717793',encre,2);
      rect(-25,-35,50,32,'#fff2dc',encre);
      rect(-17,-22,34,1,'#506180');
      for (const [x,y] of [[-21,-31],[-6,-26],[9,-17]]) {
        rect(x+4,Math.min(y,-22),1,Math.abs(y+22),'#506180');
        rect(x,y,10,6,'#ffd56a',bois);
        rect(x+2,y+2,6,1,'#fffae7');
      }
      for (const [x,y] of [[9,-31],[-20,-15],[-7,-13]]) rect(x,y,9,4,null,'#7789ae');
      rect(8,-5,9,1.5,'#ec6441');
    });
  }
  function rack() {
    return dessin(38,57,({c,forme,rect,livres}) => {
      c.transform(1,-.28,0,1,0,-5);
      forme('#553534',encre,-18,-50,-12,-45,-12,0,-18,-5);
      rect(-12,-47,28,47,'#382538',encre);
      for (const y of [-46,-30,-15,-1]) {
        rect(-12,y,28,3,bois,encre);
        rect(-11,y,26,1,'#ffc075');
        if (y!==-46) livres(y===-15?-3:-10,y);
      }
      rect(13,-46,3,47,'#965136',encre);
    });
  }
  function colis() {
    return dessin(32,30,({forme,rect,trame}) => {
      forme('#b96530',encre,-15,-22,0,-29,15,-22,15,-6,0,0,-15,-6);
      forme('#ffbb55',encre,-15,-22,0,-29,15,-22,0,-15);
      forme('#e08a3d',encre,0,-15,15,-22,15,-6,0,0);
      trame(-14,-14,12,8);
      forme('#ffe29a',null,-10,-25,-6,-26,9,-19,9,-14,6,-13,6,-18);
      rect(3,-14,9,8,creme,'#884329');
      rect(5,-11,5,1,encre);
      rect(5,-9,4,1,encre);
    });
  }
  function palette() {
    return dessin(42,23,({c,rect}) => {
      c.transform(1,-.3,1,.4,-20,-12);
      for (const x of [0,12,24]) rect(x,0,4,12,bois,encre);
      for (const y of [0,5,10]) rect(0,y,28,4,'#ffbc74',encre);
    });
  }
  function imprimante() {
    return dessin(30,27,({c,rect,forme}) => {
      c.transform(1,.18,0,1,0,-3);
      rect(-14,-14,28,13,'#545d79',encre,2);
      rect(-10,-23,20,12,'#27324a',encre);
      rect(-8,-21,16,10,'#fff5dc',encre);
      for (const y of [-19,-17,-15]) rect(-6,y,10,1,'#74829e');
      rect(-13,-12,26,5,'#8e9bb8',encre,1);
      forme(creme,encre,-8,-7,8,-7,4,0,-12,0);
      rect(-6,-5,10,1,bois);
    });
  }
  function salon() {
    return dessin(118,86,({c,rect,forme,ovale,degrade,trame}) => {
      forme('#19283c',encre,-57,-28,3,-54,57,-30,57,-24,-3,3,-57,-22);
      forme('#85443e','#f2a266',-57,-28,3,-54,57,-30,-3,-3);
      forme('#642f37','#bb7355',-49,-28,3,-50,49,-30,-3,-7);
      ovale(-45,-31,7,3,encre);
      rect(-46,-71,2,40,bois,encre);
      forme('#ffda83',encre,-53,-60,-50,-74,-40,-74,-37,-60);
      ovale(-45,-60,8,2,creme);
      c.save();
      c.translate(-6,-19);
      c.transform(1,-.3,0,1,0,-11);
      rect(-34,-26,57,25,'#703933',encre,4);
      for (let x=-32;x<20;x+=13) {
        rect(x,-28,13,16,degrade(-28,16,'#ffae65','#a94e37'),encre,3);
        rect(x+4,-13,14,10,'#dc7946',encre,2);
        trame(x+6,-10,10,5);
      }
      for (const x of [-34,22]) rect(x,-17,10,19,'#b25534',encre,3);
      c.restore();
      for (const x of [6,24]) rect(x,-23,3,13,bois,encre);
      ovale(16,-23,19,9,'#774335',encre);
      ovale(16,-26,19,9,'#eb9951',encre);
      rect(7,-31,16,5,creme,encre);
      rect(7,-33,16,2,'#456084',encre);
      rect(11,-37,13,4,'#e4784b',encre);
    });
  }

  let imageGona;
  async function precharger() {
    const image = new Image();
    image.src = '/gona-source.svg';
    try {
      await image.decode();
      imageGona = image;
    } catch {
      imageGona = null;
    }
  }
  function personnageGona() {
    return dessin(32,50,({c,rect,ovale}) => {
      if (imageGona) return c.drawImage(imageGona,-16,-50,32,50);
      ovale(0,-38,11,11,'#0b0c11','#ffffff');
      ovale(2,-37,7,7,'#ffffff');
      rect(-8,-27,16,17,'#171922','#ffffff',4);
      for (const x of [-7,1]) rect(x,-11,6,10,'#0b0c11','#ffffff',2);
    });
  }

  const PEINTRES = {
    gona: personnageGona, etagere,
    palette, rack, salon, bureau: poste, imprimante, poste, dossier, colis, ordi: ordinateur,
    suspension, tableau,
    // Végétation de périphérie (lot 1) et plante en pot (réutilisable par le mobilier du lot 2).
    plante(variante) {
      if (variante === 'arbre') {
        return {
          largeur: 46, hauteur: 74,
          peindre(ctx, L, H) {
            ctx.fillStyle = 'rgba(0,0,0,0.32)';
            ctx.beginPath(); ctx.ellipse(L / 2, H + 2, 19, 7, 0, 0, Math.PI * 2); ctx.fill();
            ctx.fillStyle = '#5a4632'; ctx.fillRect(L / 2 - 3, H - 26, 6, 26);
            ctx.fillStyle = '#4a3826'; ctx.fillRect(L / 2, H - 26, 3, 26);
            const boules = [[L / 2, 30, 21, '#1f4a46'], [L / 2 - 15, 40, 15, '#235650'], [L / 2 + 15, 38, 15, '#235650'], [L / 2 - 8, 18, 14, '#2b655c'], [L / 2 + 9, 22, 13, '#2b655c']];
            for (const [x, y, r, c] of boules) { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); }
            ctx.fillStyle = 'rgba(122,196,170,0.35)';
            ctx.beginPath(); ctx.arc(L / 2 - 7, 15, 8, 0, Math.PI * 2); ctx.fill();
          },
        };
      }
      if (variante === 'buisson') {
        return {
          largeur: 38, hauteur: 34,
          peindre(ctx, L, H) {
            ctx.fillStyle = 'rgba(0,0,0,0.3)';
            ctx.beginPath(); ctx.ellipse(L / 2, H + 1, 16, 6, 0, 0, Math.PI * 2); ctx.fill();
            const boules = [[L / 2 - 9, H - 11, 10, '#1f4a46'], [L / 2 + 9, H - 10, 10, '#235650'], [L / 2, H - 17, 12, '#2b655c']];
            for (const [x, y, r, c] of boules) { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); }
            ctx.fillStyle = 'rgba(122,196,170,0.3)';
            ctx.beginPath(); ctx.arc(L / 2 - 4, H - 21, 5, 0, Math.PI * 2); ctx.fill();
          },
        };
      }
      return plantePot();
    },
  };
  function texture(type, variante) {
    if (type==='ordi') {
      const [nom,ton] = String(variante).split(':');
      variante = Object.hasOwn(accents,nom) ? nom : 'standard';
      if (['08','10','18','20'].includes(ton)) variante += ':'+ton;
    } else if (type==='etagere') {
      variante = variante==='pleine' ? 'pleine' : 'vide';
    } else if (type==='plante') {
      if (!['arbre','buisson'].includes(variante)) variante='standard';
    } else if (!['poste','bureau'].includes(type) || !['A','B','C','D'].includes(variante)) variante='standard';
    const cle = type + '|' + variante;
    if (textures.has(cle)) return textures.get(cle);
    const peintre = PEINTRES[type];
    if (!peintre) throw new Error('ArtAtelier : aucune texture déclarée pour le type « ' + type + ' »');
    const dessin = peintre(variante);
    const resolution = type==='gona' ? 3 : RESOLUTION;
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.ceil((dessin.largeur + 2 * MARGE) * resolution));
    canvas.height = Math.max(1, Math.ceil((dessin.hauteur + 2 * MARGE) * resolution));
    const ctx = canvas.getContext('2d');
    ctx.scale(resolution, resolution);
    ctx.translate(MARGE, MARGE);
    dessin.peindre(ctx, dessin.largeur, dessin.hauteur);
    const source = new PIXI.CanvasSource({ resource: canvas, resolution });
    const tex = new PIXI.Texture({ source });
    textures.set(cle, tex);
    return tex;
  }
  function sprite(type, variante) {
    const s = new PIXI.Sprite(texture(type, variante === undefined ? 'standard' : variante));
    s.anchor.set(0.5, 1);                 // pivot bas-centre
    return s;
  }
  function viderCache() {
    for (const [, tex] of textures) { try { tex.destroy(true); } catch (e) { /* déjà détruite */ } }
    textures.clear();
  }
  function tailleCache() { return textures.size; }
  return { precharger, get gonaSource() { return imageGona ? 'svg' : 'secours'; }, sprite, texture, accents, viderCache, tailleCache, MARGE, RESOLUTION };
})();

// -- décor fixe : ville, cour, socle continu, dalles, couloirs, flèches ---------------------------
function alea(graine) {
  let a = graine >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function peindreVille(g) {
  // Ciel de nuit en bandes (aucun filtre, aucun dégradé dépendant du GPU).
  const bandes = [[-760, 0x050b15], [-460, 0x07111f], [-280, 0x091625], [-140, 0x0b1a2c], [-30, 0x0d1f33]];
  for (let i = 0; i < bandes.length; i++) {
    const y0 = bandes[i][0], coul = bandes[i][1], y1 = i + 1 < bandes.length ? bandes[i + 1][0] : 70;
    g.rect(-1700, y0, 3400, y1 - y0).fill({ color: coul });
  }
  const r = alea(20261230);
  for (let i = 0; i < 70; i++) {
    const x = -1000 + r() * 2100, y = -640 + r() * 560;
    g.circle(x, y, r() < 0.25 ? 1.4 : 0.9).fill({ color: 0xcfe2ff, alpha: 0.2 + r() * 0.35 });
  }
  // Trois plans de toits : lointain, moyen, proche. Fenêtres allumées #FFD58B.
  const plans = [
    { couleur: PAL.villeLointaine, haut: [-250, -120], largeur: [50, 110], fenetres: 0.15, lum: 0.3, graine: 11 },
    { couleur: PAL.villeMoyenne, haut: [-150, -20], largeur: [46, 96], fenetres: 0.3, lum: 0.42, graine: 23 },
    { couleur: PAL.villeProche, haut: [-60, 45], largeur: [40, 84], fenetres: 0.42, lum: 0.55, graine: 37 },
  ];
  for (const p of plans) {
    const ra = alea(p.graine);
    let x = -1200;
    while (x < 1600) {
      const l = p.largeur[0] + ra() * (p.largeur[1] - p.largeur[0]);
      const h = p.haut[0] + ra() * (p.haut[1] - p.haut[0]);
      g.rect(x, h, l, 70 - h).fill({ color: p.couleur });
      g.rect(x, h, l, 3).fill({ color: PAL.arete, alpha: 0.16 });
      const cols = Math.max(2, Math.floor(l / 14)), rangees = Math.max(1, Math.floor((70 - h - 12) / 16));
      for (let cx = 0; cx < cols; cx++) for (let cy = 0; cy < rangees; cy++) {
        if (ra() > p.fenetres) continue;
        const fx = x + 5 + cx * ((l - 10) / cols), fy = h + 10 + cy * 15;
        if (fy + 7 > 66) continue;
        g.rect(fx, fy, 5, 7).fill({ color: PAL.lampe, alpha: p.lum });
      }
      x += l + 4 + ra() * 14;
    }
  }
  g.rect(-1700, 68, 3400, 4).fill({ color: 0x16304e, alpha: 0.6 });
}

function peindreCour(g) {
  g.rect(-1700, 70, 3400, 1200).fill({ color: PAL.solCour });
  for (let gx = -28; gx <= 40; gx += 2) for (let gy = -28; gy <= 30; gy += 2) {
    const p = iso(gx, gy);
    if (p.y < 74) continue;
    g.circle(p.x, p.y, 1).fill({ color: 0x1c3450, alpha: 0.5 });
  }
}

function rectSocle(r) { return { x0: r.x0 - MARGE_SOCLE, y0: r.y0 - MARGE_SOCLE, x1: r.x1 + MARGE_SOCLE, y1: r.y1 + MARGE_SOCLE }; }
function coinsRect(b) { return [iso(b.x0, b.y0), iso(b.x1, b.y0), iso(b.x1, b.y1), iso(b.x0, b.y1)]; }

function peindreSocle(g) {
  // Un seul soubassement continu sous les pièces ET les couloirs : la silhouette est calculée sur
  // une grille fine. Chants et arêtes ne sont dessinés que sur le contour extérieur : aucun mur
  // sombre interne aux jonctions, les seuils se lisent comme un même plateau.
  const blocs = [...ZONES.map(z => rectSocle(ROOMS[z])), ...COULOIRS.map(c => rectSocle(c))];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const b of blocs) { x0 = Math.min(x0, b.x0); y0 = Math.min(y0, b.y0); x1 = Math.max(x1, b.x1); y1 = Math.max(y1, b.y1); }
  const pas = 0.08;
  const nx = Math.ceil((x1 - x0) / pas), ny = Math.ceil((y1 - y0) / pas);
  const grille = new Uint8Array(nx * ny);
  const dedans = (gx, gy) => blocs.some(b => gx >= b.x0 && gx <= b.x1 && gy >= b.y0 && gy <= b.y1);
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) {
    if (dedans(x0 + (i + 0.5) * pas, y0 + (j + 0.5) * pas)) grille[j * nx + i] = 1;
  }
  const est = (i, j) => (i >= 0 && j >= 0 && i < nx && j < ny) ? grille[j * nx + i] : 0;
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) {
    if (!est(i, j)) continue;
    const ga = x0 + i * pas, gb = ga + pas, ha = y0 + j * pas, hb = ha + pas;
    if (!est(i + 1, j)) {
      const A = iso(gb, ha), B = iso(gb, hb);
      poly(g, [A, B, { x: B.x, y: B.y + SLAB }, { x: A.x, y: A.y + SLAB }], PAL.socleDroit);
    }
    if (!est(i, j + 1)) {
      const A = iso(ga, hb), B = iso(gb, hb);
      poly(g, [A, B, { x: B.x, y: B.y + SLAB }, { x: A.x, y: A.y + SLAB }], PAL.socleGauche);
    }
  }
  for (const b of blocs) { const [A, B, C, D] = coinsRect(b); poly(g, [A, B, C, D], PAL.socle); }
  for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) {
    if (!est(i, j)) continue;
    const ga = x0 + i * pas, gb = ga + pas, ha = y0 + j * pas, hb = ha + pas;
    if (!est(i + 1, j)) {
      const A = iso(gb, ha), B = iso(gb, hb);
      trait(g, A, B, PAL.arete, 1.6, 0.5);
      trait(g, { x: A.x, y: A.y + SLAB }, { x: B.x, y: B.y + SLAB }, 0x04090f, 2, 0.95);
    }
    if (!est(i, j + 1)) {
      const A = iso(ga, hb), B = iso(gb, hb);
      trait(g, A, B, PAL.arete, 1.6, 0.4);
      trait(g, { x: A.x, y: A.y + SLAB }, { x: B.x, y: B.y + SLAB }, 0x04090f, 2, 0.95);
    }
  }
}

function peindreFleche(g, gx, gy, dx, dy) {
  // Chevron peint au sol dans l'axe d'une circulation : pointe vers (dx, dy), queue courte.
  const pointe = iso(gx + dx * 0.34, gy + dy * 0.34);
  const perpX = -dy, perpY = dx;
  const a = iso(gx + dx * 0.02 + perpX * 0.2, gy + dy * 0.02 + perpY * 0.2);
  const b = iso(gx + dx * 0.02 - perpX * 0.2, gy + dy * 0.02 - perpY * 0.2);
  const q = iso(gx - dx * 0.32, gy - dy * 0.32);
  const p = iso(gx, gy);
  g.moveTo(q.x, q.y).lineTo(p.x, p.y).stroke({ width: 3.2, color: PAL.lampe, alpha: 0.55, cap: 'round' });
  g.moveTo(a.x, a.y).lineTo(pointe.x, pointe.y).lineTo(b.x, b.y)
    .stroke({ width: 3.2, color: PAL.lampe, alpha: 0.78, cap: 'round', join: 'round' });
}

function peindreCouloir(g, c, index) {
  const nx = Math.max(1, Math.round(c.x1 - c.x0)), ny = Math.max(1, Math.round(c.y1 - c.y0));
  for (let ix = 0; ix < nx; ix++) for (let iy = 0; iy < ny; iy++) {
    const ax = c.x0 + (c.x1 - c.x0) * ix / nx, bx = c.x0 + (c.x1 - c.x0) * (ix + 1) / nx;
    const ay = c.y0 + (c.y1 - c.y0) * iy / ny, by = c.y0 + (c.y1 - c.y0) * (iy + 1) / ny;
    poly(g, [iso(ax, ay), iso(bx, ay), iso(bx, by), iso(ax, by)], ((ix + iy) % 2 === 0) ? PAL.ardoise : PAL.ardoiseSombre);
  }
  for (let ix = 0; ix <= nx; ix++) { const x = c.x0 + (c.x1 - c.x0) * ix / nx; trait(g, iso(x, c.y0), iso(x, c.y1), PAL.joint, 1.3, 0.85); }
  for (let iy = 0; iy <= ny; iy++) { const y = c.y0 + (c.y1 - c.y0) * iy / ny; trait(g, iso(c.x0, y), iso(c.x1, y), PAL.joint, 1.3, 0.85); }
  g.poly([iso(c.x0, c.y1), iso(c.x1, c.y1), iso(c.x1, c.y0), iso(c.x0, c.y0), iso(c.x0, c.y1)])
    .stroke({ width: 1.2, color: PAL.arete, alpha: 0.3 });
  // Deux flèches opposées = passage praticable dans les deux sens, jamais un trajet de dossier.
  const longX = (c.x1 - c.x0) >= (c.y1 - c.y0);
  const cx = (c.x0 + c.x1) / 2, cy = (c.y0 + c.y1) / 2;
  if (longX) { peindreFleche(g, cx - 0.34, cy, -1, 0); peindreFleche(g, cx + 0.34, cy, 1, 0); }
  else { peindreFleche(g, cx, cy - 0.34, 0, -1); peindreFleche(g, cx, cy + 0.34, 0, 1); }
  flechesCouloir[index] = 2;
}

function construireFond() {
  fond = new PIXI.Graphics();
  peindreVille(fond);
  peindreCour(fond);
  peindreSocle(fond);
  COULOIRS.forEach((c, i) => peindreCouloir(fond, c, i));
  fond.zIndex = -100;
  world.addChild(fond);

  // Végétation de périphérie : deux textures partagées (arbre, buisson) pour douze instances.
  decor = new PIXI.Container();
  decor.sortableChildren = true;
  decor.zIndex = 5;
  for (const [gx, gy, variante, echelle] of PERIPHERIE) {
    const s = ArtAtelier.sprite('plante', variante);
    const p = iso(gx, gy, 0);
    s.position.set(p.x, p.y);
    s.scale.set(echelle);
    s.zIndex = Math.round(p.y);
    s.eventMode = 'none';
    decor.addChild(s);
  }
  world.addChild(decor);
}

// -- murs, portes, fenêtres, lumières fixes --------------------------------------------------------
function ouvertures(trou) {
  // trou : [a, b] ou [[a, b], ...] en fractions du mur. Rend les ouvertures et les segments pleins.
  const trous = !trou ? [] : (Array.isArray(trou[0]) ? trou : [trou]);
  let segments = [[0, 1]];
  for (const [t0, t1] of trous) {
    const out = [];
    for (const [s0, s1] of segments) {
      if (t1 <= s0 || t0 >= s1) { out.push([s0, s1]); continue; }
      if (t0 > s0) out.push([s0, t0]);
      if (t1 < s1) out.push([t1, s1]);
    }
    segments = out;
  }
  return { trous, segments };
}

function pointMur(zone, cote, t, z) {
  const r = ROOMS[zone];
  return cote === 'ab' ? iso(r.x0 + (r.x1 - r.x0) * t, r.y0, z || 0)
    : iso(r.x0, r.y0 + (r.y1 - r.y0) * t, z || 0);
}

function porte(g, zone, cote, t0, t1, hauteur = WALL) {
  const a = pointMur(zone, cote, t0), b = pointMur(zone, cote, t1);
  const longueur = Math.hypot(b.x - a.x, b.y - a.y);
  const ux = (b.x - a.x) / longueur, uy = (b.y - a.y) / longueur;
  // Épaisseur du mur dans l'embrasure : deux retours clairs qui encadrent le passage.
  const r = ROOMS[zone], ep = 3.2, prof = 0.14;
  for (const t of [t0, t1]) {
    let p0, p1;
    if (cote === 'ab') {
      const gx = r.x0 + (r.x1 - r.x0) * t;
      p0 = iso(gx, r.y0); p1 = iso(gx, r.y0 + prof);
    } else {
      const gy = r.y0 + (r.y1 - r.y0) * t;
      p0 = iso(r.x0, gy); p1 = iso(r.x0 + prof, gy);
    }
    poly(g, [p0, p1, { x: p1.x, y: p1.y - hauteur + 8 }, { x: p0.x, y: p0.y - hauteur + 8 }], 0x5e7592);
  }
  for (const [p, s] of [[a, 1], [b, -1]]) {
    const q = { x: p.x + ux * ep * s, y: p.y + uy * ep * s };
    poly(g, [p, q, { x: q.x, y: q.y - hauteur }, { x: p.x, y: p.y - hauteur }], PAL.boisSombre);
  }
  const hL = hauteur - 8;                            // hauteur libre sous le linteau
  poly(g, [{ x: a.x, y: a.y - hL }, { x: b.x, y: b.y - hL }, { x: b.x, y: b.y - hauteur }, { x: a.x, y: a.y - hauteur }], PAL.bois);
  trait(g, { x: a.x, y: a.y - hauteur }, { x: b.x, y: b.y - hauteur }, PAL.boisClair, 2, 0.9);
  // ombre sous le linteau : donne la profondeur du passage
  poly(g, [{ x: a.x, y: a.y - hL }, { x: b.x, y: b.y - hL }, { x: b.x, y: b.y - hL + 4 }, { x: a.x, y: a.y - hL + 4 }], 0x060d18, 0.55);
  // Seuil bois qui traverse l'épaisseur du mur : la porte se lit comme un passage praticable.
  const av = 0.08, ap = 0.18;
  let coins;
  if (cote === 'ab') {
    const g1 = r.x0 + (r.x1 - r.x0) * t0, g2 = r.x0 + (r.x1 - r.x0) * t1;
    coins = [iso(g1, r.y0 - av), iso(g2, r.y0 - av), iso(g2, r.y0 + ap), iso(g1, r.y0 + ap)];
  } else {
    const g1 = r.y0 + (r.y1 - r.y0) * t0, g2 = r.y0 + (r.y1 - r.y0) * t1;
    coins = [iso(r.x0 - av, g1), iso(r.x0 - av, g2), iso(r.x0 + ap, g2), iso(r.x0 + ap, g1)];
  }
  poly(g, coins, PAL.bois, 0.82);
  g.poly(coins.flatMap(p => [p.x, p.y])).stroke({ width: 1.2, color: PAL.boisSombre, alpha: 0.95 });
}

function fenetre(g, zone, cote, tc, lt, z0, z1) {
  const q = (t, z) => pointMur(zone, cote, t, z);
  const coin = [q(tc - lt / 2, z1), q(tc + lt / 2, z1), q(tc + lt / 2, z0), q(tc - lt / 2, z0)];
  // halo doux autour de la fenêtre (lampe fixe, aucune lumière dynamique)
  const halo = [q(tc - lt / 2 - 0.05, z1 + 4), q(tc + lt / 2 + 0.05, z1 + 4), q(tc + lt / 2 + 0.05, z0 - 3), q(tc - lt / 2 - 0.05, z0 - 3)];
  poly(g, halo, PAL.lampe, 0.1);
  poly(g, coin, PAL.lampe, 0.78);
  trait(g, q(tc, z1), q(tc, z0), PAL.joint, 1.3, 0.9);            // croisillon vertical
  trait(g, q(tc - lt / 2, (z0 + z1) / 2), q(tc + lt / 2, (z0 + z1) / 2), PAL.joint, 1.3, 0.9);
  g.poly(coin.flatMap(p => [p.x, p.y])).stroke({ width: 1.6, color: PAL.joint, alpha: 0.95 });
  // appui de fenêtre bois
  poly(g, [q(tc - lt / 2 - 0.02, z0), q(tc + lt / 2 + 0.02, z0), q(tc + lt / 2 + 0.02, z0 - 3), q(tc - lt / 2 - 0.02, z0 - 3)], PAL.boisSombre);
}

function halo(g, centre, rx, ry, couleur, force) {
  // Plage ambrée précalculée (plusieurs ellipses cumulées), aucun filtre plein écran.
  const f = force === undefined ? 1 : force;
  for (const [k, a] of [[1, 0.03], [0.8, 0.035], [0.6, 0.04], [0.4, 0.045], [0.22, 0.05]]) {
    g.ellipse(centre.x, centre.y, rx * k, ry * k).fill({ color: couleur, alpha: a * f });
  }
}

function construireSalle(zone) {
  const r = ROOMS[zone];
  const cont = new PIXI.Container();
  const sol = new PIXI.Graphics();
  // dalles ardoise + joints #24334B + liseré d'arête #8195AC + teinte d'identité de la pièce
  for (let ix = r.x0; ix < r.x1; ix++) for (let iy = r.y0; iy < r.y1; iy++) {
    const c = ((ix + iy) % 2 === 0) ? r.sol : r.sol2;
    poly(sol, [iso(ix, iy), iso(ix + 1, iy), iso(ix + 1, iy + 1), iso(ix, iy + 1)], c);
  }
  poly(sol, [iso(r.x0, r.y0), iso(r.x1, r.y0), iso(r.x1, r.y1), iso(r.x0, r.y1)], r.couleur, 0.08);
  for (let ix = r.x0; ix <= r.x1; ix++) trait(sol, iso(ix, r.y0), iso(ix, r.y1), PAL.joint, 1.4, 0.85);
  for (let iy = r.y0; iy <= r.y1; iy++) trait(sol, iso(r.x0, iy), iso(r.x1, iy), PAL.joint, 1.4, 0.85);
  sol.poly([iso(r.x0, r.y1), iso(r.x1, r.y1), iso(r.x1, r.y0), iso(r.x0, r.y0), iso(r.x0, r.y1)])
    .stroke({ width: 1.6, color: r.couleur, alpha: 0.42 });
  cont.addChild(sol);

  if (zone === 'production') {
    // Trois flèches jaunes seulement, dans les allées libres : circulation, jamais un transfert.
    const reperes = new PIXI.Graphics();
    // Joints fins et arêtes éclairées des demi-dalles.
    for (let x=r.x0+.5; x<r.x1; x++) {
      trait(reperes,iso(x,r.y0),iso(x,r.y1),0x152744,.7,.42);
      trait(reperes,iso(x+.035,r.y0),iso(x+.035,r.y1),0xa7c2d8,.75,.32);
    }
    for (let y=r.y0+.5; y<r.y1; y++) {
      trait(reperes,iso(r.x0,y),iso(r.x1,y),0x152744,.7,.42);
      trait(reperes,iso(r.x0,y+.035),iso(r.x1,y+.035),0xa7c2d8,.75,.32);
    }
    trait(reperes,iso(6,11),iso(13,11),0x9fe5f5,3);
    trait(reperes,iso(13,11),iso(13,5.6),0x6aeee8,3);
    for (const [gx, gy, dx, dy] of [[9.8, 8.6, 1, 0], [12.4, 6.1, 1, 0], [9.6, 10.3, -1, 0]]) {
      peindreFleche(reperes, gx, gy, dx, dy);
    }
    cont.addChild(reperes);
  }

  const lumiere = new PIXI.Graphics();
  const centre = iso((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, 0);
  const ampleur = (r.x1 - r.x0) + (r.y1 - r.y0);
  halo(lumiere, centre, ampleur * 9, ampleur * 5, PAL.lampe, 1);
  cont.addChild(lumiere);

  const murs = new PIXI.Graphics();
  for (const cote of ['ab', 'ad']) {
    const couleur = cote === 'ab' ? r.murG : r.murD;
    const { trous, segments } = ouvertures(r.porte && r.porte[cote]);
    if (zone === 'production') {
      const q = (t,z) => pointMur(zone,cote,t,z);
      for (const [a,b] of segments) {
        quadMur(murs,q(a,0),q(b,0),62,cote==='ab'?0x335570:0x244864);
        for (let t=a; t<b; t+=.11) trait(murs,q(t,0),q(t,62),0x122840,1,.65);
        for (const [z,c,w] of [[4,0x10243d,8],[6,0x53e6eb,2],[31,0x152f49,1],
          [59,0x162643,6],[62,0x839bbf,4],[64,0xd1e4ff,1]]) trait(murs,q(a,z),q(b,z),c,w);
      }
      for (const [a,b] of trous) porte(murs,zone,cote,a,b,62);
      continue;
    }
    for (const [t0, t1] of segments) quadMur(murs, pointMur(zone, cote, t0), pointMur(zone, cote, t1), WALL, couleur);
    for (const [t0, t1] of trous) porte(murs, zone, cote, t0, t1);
    // fenêtres allumées (#FFD58B) sur les portions pleines du mur, jamais dans une ouverture
    for (const [t0, t1] of segments) {
      const nb = Math.floor((t1 - t0) / 0.26);
      for (let k = 0; k < nb; k++) fenetre(murs, zone, cote, t0 + (k + 0.5) * (t1 - t0) / nb, 0.16, 9, 21);
    }
  }
  cont.addChild(murs);

  const interieur = zone === 'production' ? new PIXI.Container() : new PIXI.Graphics();
  interieur.eventMode = 'none';
  dessinerInterieur(zone, interieur);
  cont.addChild(interieur);

  const hit = new PIXI.Graphics();
  poly(hit, [iso(r.x0, r.y0), iso(r.x1, r.y0), iso(r.x1, r.y1), iso(r.x0, r.y1)], 0xffffff, 0.001);
  hit.eventMode = 'static';
  hit.cursor = 'pointer';
  hit.on('pointertap', () => { if (dragDist < 8) entrerSalle(zone); });
  cont.addChild(hit);
  hits[zone] = hit;

  cont.zIndex = 0;
  world.addChild(cont);
  salles[zone] = { cont, sol, murs, interieur, hit, lumiere };
}

// -- cinq enseignes (icône + nom + compteur) au-dessus du décor ------------------------------------
function dessinerIcone(zone, g, couleur) {
  if (zone === 'reception') {                      // colis
    g.rect(-6, -4, 12, 10).fill({ color: couleur, alpha: 0.95 });
    g.rect(-6, -4, 12, 3).fill({ color: 0x0c1a2c, alpha: 0.45 });
    g.rect(-1.2, -4, 2.4, 6).fill({ color: 0x0c1a2c, alpha: 0.5 });
  } else if (zone === 'atoi') {                    // personne
    g.circle(0, -3.6, 3.2).fill({ color: couleur, alpha: 0.95 });
    g.roundRect(-5.5, 0.4, 11, 6, 3).fill({ color: couleur, alpha: 0.9 });
  } else if (zone === 'reporte') {                 // horloge
    g.circle(0, 0, 6).stroke({ width: 2, color: couleur, alpha: 0.95 });
    g.moveTo(0, 0).lineTo(0, -3.6).stroke({ width: 2, color: couleur, alpha: 0.95 });
    g.moveTo(0, 0).lineTo(2.8, 1.4).stroke({ width: 2, color: couleur, alpha: 0.95 });
  } else if (zone === 'production') {              // engrenage
    g.circle(0, 0, 4.2).fill({ color: couleur, alpha: 0.95 });
    for (let i = 0; i < 8; i++) {
      const a = i * Math.PI / 4;
      g.circle(Math.cos(a) * 5.6, Math.sin(a) * 5.6, 1.8).fill({ color: couleur, alpha: 0.95 });
    }
    g.circle(0, 0, 1.8).fill({ color: 0x0c1a2c });
  } else {                                         // boîte scellée (livraisons)
    g.rect(-6, -1, 12, 6).fill({ color: couleur, alpha: 0.9 });
    g.rect(-6, -5.5, 12, 3.5).fill({ color: couleur, alpha: 0.65 });
    g.rect(-1, -1.5, 2, 4).fill({ color: 0x0c1a2c, alpha: 0.6 });
  }
}

function construireEnseignes() {
  coucheEnseignes = new PIXI.Container();
  coucheEnseignes.zIndex = 100;                    // au-dessus des pièces : aucune enseigne masquée
  for (const zone of ZONES) {
    const r = ROOMS[zone];
    const nom = new PIXI.Text({ text: r.label, style: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif', fontSize: 14, fill: '#f1f7ff', fontWeight: '700' } });
    const compte = new PIXI.Text({ text: '· 0', style: { fontFamily: 'ui-monospace, monospace', fontSize: 12, fill: '#9fb9d6', fontWeight: '700' } });
    const largeurIc = 18, pad = 10, ecart = 6;
    const largeur = Math.ceil(largeurIc + ecart + nom.width + 5 + compte.width + pad * 2);
    const hauteur = 28;
    const auDessus = zone === 'atoi' || zone === 'reporte';   // pièces du fond : enseigne au-dessus
    const plaque = new PIXI.Graphics();
    plaque.roundRect(-largeur / 2 + 1, 3, largeur, hauteur, 9).fill({ color: 0x050c16, alpha: 0.5 });
    plaque.roundRect(-largeur / 2, 0, largeur, hauteur, 9).fill({ color: 0x0c1a2c, alpha: 0.95 });
    // pointe vers la pièce (vers le bas si l'enseigne est au-dessus, vers le haut sinon)
    if (auDessus) plaque.poly([-5, hauteur - 1, 5, hauteur - 1, 0, hauteur + 6]).fill({ color: 0x0c1a2c, alpha: 0.95 });
    else plaque.poly([-5, 1, 5, 1, 0, -6]).fill({ color: 0x0c1a2c, alpha: 0.95 });
    plaque.roundRect(-largeur / 2, 0, largeur, hauteur, 9).stroke({ width: 1.5, color: 0x2c4563 });
    plaque.roundRect(-largeur / 2 + 4, hauteur - 4.5, largeur - 8, 2.5, 1.2).fill({ color: r.couleur, alpha: 0.85 });
    const icone = new PIXI.Graphics();
    dessinerIcone(zone, icone, r.couleur);
    const x0 = -largeur / 2 + pad;
    icone.position.set(x0 + largeurIc / 2, hauteur / 2 - 1);
    nom.anchor.set(0, 0.5);
    nom.position.set(x0 + largeurIc + ecart, hauteur / 2 - 1.5);
    compte.anchor.set(0, 0.5);
    compte.position.set(nom.x + nom.width + 5, hauteur / 2 - 1.5);
    const c = new PIXI.Container();
    c.addChild(plaque, icone, nom, compte);
    const centre = iso((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, 0);
    if (auDessus) c.position.set(centre.x, (r.x0 + r.y0) * TH - 12 - hauteur);
    else c.position.set(centre.x, (r.x1 + r.y1) * TH + 12);
    c.eventMode = 'static';                        // le nom de la pièce reste cliquable, même pièce pleine
    c.cursor = 'pointer';
    c.hitArea = auDessus ? new PIXI.Rectangle(-largeur / 2, -2, largeur, hauteur + 8)
      : new PIXI.Rectangle(-largeur / 2, -8, largeur, hauteur + 10);
    c.on('pointertap', () => { if (dragDist < 8) entrerSalle(zone); });
    coucheEnseignes.addChild(c);
    etiquettes[zone] = nom;
    compteurs[zone] = compte;
    enseignes[zone] = { cont: c, plaque, icone, nom, compte, largeur, hauteur };
  }
  world.addChild(coucheEnseignes);
}

function cube(g, gx, gy, w, d, h, cTop, cG, cD) {
  const A = iso(gx, gy, h), B = iso(gx + w, gy, h), C = iso(gx + w, gy + d, h), D = iso(gx, gy + d, h);
  poly(g, [A, B, C, D], cTop);
  poly(g, [B, C, { x: C.x, y: C.y + h }, { x: B.x, y: B.y + h }], cG);
  poly(g, [D, C, { x: C.x, y: C.y + h }, { x: D.x, y: D.y + h }], cD);
}

// Ancres de atelier_reel.POSTS et sièges de MondeDemo. Le décalage place le meuble
// derrière ou à côté du point d'arrêt, en laissant libre la diagonale de remise.
const postes = [
  { lettre:'A', reel:[8,8], demo:[9,8.6], dx:-59, dy:45 },
  { lettre:'B', reel:[9.4,8.7], dx:-20, dy:-68 },
  { lettre:'C', reel:[10.8,8], dx:18, dy:-46 },
  { lettre:'D', reel:[12.2,8.7], demo:[11.4,8.2], dx:39, dy:2 },
].map(p => {
  const centre = iso(...p.reel);
  return {...p,x:Math.round(centre.x)+p.dx,y:Math.round(centre.y)+p.dy};
});
function production(g) {
  function poser(type,x,y,k=1,v) {
    const s = ArtAtelier.sprite(type,v);
    s.position.set(x,y+ArtAtelier.MARGE*k);
    s.scale.set(k);
    g.addChild(s);
    return s;
  }
  const tapis = new PIXI.Graphics();
  g.addChild(tapis);
  for (const {x,y,lettre} of postes) {
    const sens = lettre==='A'||lettre==='B' ? 1 : -1;
    const points = [-57,-17,13,-50,60,-26,-10,8].map((n,i)=>i%2?n+y:n*sens+x);
    tapis.poly(points).fill({color:0x238baf,alpha:.35}).stroke({width:2,color:0x73e2f5,alpha:.68});
    halo(tapis,{x,y:y-22},55,24,0xffbc57,1.3);
  }
  poser('tableau',145,215);
  poser('rack',-51,222,.92);
  poser('rack',-92,239,.86);
  poser('plante',-31,196);
  poser('plante',70,224,.87);
  poser('plante',201,289,.85);
  poser('palette',193,296);
  poser('colis',193,289,.85);
  for (const p of postes) {
    const {x,y,lettre} = p;
    const sx = lettre==='A'||lettre==='B' ? -1 : 1;
    const decalage = { A:-26, B:-36, C:-21, D:34 }[lettre];
    poser('suspension',x+decalage,y-(lettre==='C'?21:3),lettre==='B'?.84:.99);
    p.sprite = poser('poste',x,y,1,lettre);
    // Reflet sur le verre, sans information de progression.
    p.reflet = new PIXI.Graphics().poly([-14,-59,-7,-59,-13,-43,-18,-43])
      .fill(0xf0ffff);
    p.reflet.position.set(x,y-10);
    p.reflet.scale.x = -sx;
    p.reflet.skew.y = -.273;
    g.addChild(p.reflet);
    const plaque = new PIXI.Container();
    const texte = new PIXI.Text({text:enRelais ? {A:'Codage',B:'Recherche',C:'Rendu',D:'Revue'}[lettre] : 'Poste '+lettre,resolution:2,
      style:{fontFamily:'sans-serif',fontWeight:'bold',fontSize:8,fill:'#f0fdff'}});
    texte.anchor.set(.5);
    const w = Math.max(42,texte.width+8);
    plaque.addChild(new PIXI.Graphics().roundRect(-w/2,-6,w,12,5).fill(0x102740)
      .stroke({color:0x87cedf,width:1}),texte);
    plaque.position.set(x,y+10);
    g.addChild(plaque);
    p.plaque = plaque;
  }
  poser('salon',-105,366);
  poser('plante',-115,276,.8);
  poser('plante',-28,263,.76);
  poser('plante',202,314,.74);
}

function dessinerInterieur(zone, g) {
  if (zone === 'production') {
    production(g);
  } else if (zone === 'atoi') {
    cube(g, 5.9, 1.4, 1.2, 0.45, 10, 0x9a6a25, 0x6e4a18, 0x593b13);
    const lampe = iso(6.2, 1.55, 18);
    g.circle(lampe.x, lampe.y, 4).fill({ color: 0xffc46b });
  } else if (zone === 'reception') {
    cube(g, 0.7, 9.1, 1.5, 0.45, 9, 0x3f6a94, 0x2c4f73, 0x24425f);
    cube(g, 2.6, 10.3, 0.9, 0.7, 7, 0x3f6a94, 0x2c4f73, 0x24425f);
  } else if (zone === 'reporte') {
    cube(g, 10.3, 0.35, 1.9, 0.4, 15, 0x3b3566, 0x2a2649, 0x221f3c);
    cube(g, 10.3, 1.6, 1.9, 0.45, 12, 0x3b3566, 0x2a2649, 0x221f3c);
  } else if (zone === 'termine') {
    cube(g, 15.4, 4.2, 1.3, 1.1, 10, 0x2f7a63, 0x1f5646, 0x184639);
    cube(g, 17.4, 5.6, 1.4, 0.9, 8, 0x2f7a63, 0x1f5646, 0x184639);
  }
}

let gona;
function demanderConversation() {
  if (window.parent !== window) {
    window.parent.postMessage({ source:'gona-atelier', type:'conversation:ouvrir' }, location.origin);
  } else toast("La conversation s'ouvre depuis Mission Control.",true);
}

function installerGona() {
  const c = new PIXI.Container();
  c.eventMode = 'static';
  c.cursor = 'pointer';
  c.hitArea = new PIXI.Rectangle(-32,-52,64,74);
  c.on('pointertap', () => { if (dragDist < 8) demanderConversation(); });
  c.zIndex = 9;
  const sol = enRelais ? iso(8.4,6.95) : iso(11.25,10.65);
  c.position.set(sol.x,sol.y);
  const personnage = ArtAtelier.sprite('gona');
  personnage.y = ArtAtelier.MARGE;
  const etiquette = new PIXI.Text({text:'GONA',resolution:2,style:{
    fontFamily:'sans-serif',fontSize:10,fontWeight:'bold',fill:'#ffe0a0'}});
  etiquette.anchor.set(.5);
  etiquette.y = 12;
  const ombre = new PIXI.Graphics().ellipse(0,0,12,3.5).fill({color:0x071329,alpha:.45});
  c.addChild(ombre,personnage,new PIXI.Graphics().roundRect(-20,5,40,14,6)
    .fill(0x381e31).stroke({color:0xffbb60,width:1.3}),etiquette);
  world.addChild(c);
  gona = {c,personnage,etiquette};
}

function construireMonde() {
  world = new PIXI.Container();
  world.sortableChildren = true;
  app.stage.addChild(world);
  construireFond();
  for (const z of ZONES) construireSalle(z);
  trajet = new PIXI.Graphics();
  trajet.zIndex = 8;
  trajet.eventMode = "none";
  world.addChild(trajet);
  dyn = new PIXI.Container();
  dyn.sortableChildren = true;
  dyn.zIndex = 10;
  world.addChild(dyn);
  installerGona();
  for (const zone of ZONES) installerEtagere(zone);
  construireEnseignes();                 // dernier étage : les cinq enseignes restent lisibles
  if (window.AtelierB70) {               // annexe technique B70 (module isolé, mode réel seulement)
    try {
      AtelierB70.integrer({
        world, dyn, iso, poly, trait, quadMur, halo, PAL, WALL, TW, TH, ROOMS,
        mouvementReduit, cam: () => cam, drag: () => dragDist, versEcran,
        entrerSalle, dessinerPanneau, salleActive: () => M.salle === 'b70',
        rafraichirLieu: () => { if (M.salle === 'b70') majLieu(); },
      });
    } catch (e) { console.error('Salle technique B70 indisponible :', e); }
  }
  scReady = true;
}

// -- caméra ---------------------------------------------------------------------------------------
function appliquerCam() {
  world.scale.set(cam.z);
  world.position.set(app.screen.width / 2 - cam.x * cam.z, app.screen.height / 2 - cam.y * cam.z);
}
function bboxSalles(zones) {
  let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
  for (const z of zones) {
    const r = ROOMS[z];
    for (const [gx, gy] of [[r.x0, r.y0], [r.x1, r.y0], [r.x1, r.y1], [r.x0, r.y1]]) {
      const p = iso(gx, gy, 0);
      minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
      minY = Math.min(minY, p.y - WALL - 18); maxY = Math.max(maxY, p.y + 14);
    }
  }
  return { minX: minX - 20, maxX: maxX + 20, minY: minY - 26, maxY: maxY + 26 };
}
function dims() { const e = document.querySelector('#scene'); return { w: (e && e.clientWidth) || app.screen.width, h: (e && e.clientHeight) || app.screen.height }; }
function cadre(bb, marge) {
  const d = dims(); const w = d.w, h = d.h;
  const z = Math.min(w / (bb.maxX - bb.minX), h / (bb.maxY - bb.minY)) * (marge || 0.94);
  return { x: (bb.minX + bb.maxX) / 2, y: (bb.minY + bb.maxY) / 2, z: Math.max(0.2, Math.min(2.6, z)) };
}
function animerCam(cible, duree) {
  camAnim = { debut: performance.now(), t: 0, dur: duree || 0.7, x0: cam.x, y0: cam.y, z0: cam.z, x1: cible.x, y1: cible.y, z1: cible.z };
}
function vueGlobale(anime) {
  M.salle = null;
  majLieu();
  // la salle technique B70 n'existe qu'en mode réel ; en démo elle reste hors caméra
  const zones = ZONES.concat(window.AtelierB70 && AtelierB70.etat().visible && ROOMS.b70 ? ['b70'] : []);
  const c = cadre(bboxSalles(zones), 0.94);
  if (dims().w < 620) { c.z = Math.max(c.z, 0.5); const p = iso(9.5, 8, 0); c.x = p.x; c.y = p.y; }
  if (anime === false) { Object.assign(cam, c); appliquerCam(); } else animerCam(c, 0.7);
  dessinerPanneau();
}
function entrerSalle(zone) {
  M.salle = zone;
  M.selection = null;                       // entrer dans une pièce montre sa liste, pas la fiche précédente
  for (const [, o] of M.taches) o.halo.visible = false;
  majLieu();
  const c = cadrePiece(zone);
  animerCam(c, 0.75);
  $('#panneau').classList.add('ouvert');
  if (zone === 'b70' && window.AtelierB70) AtelierB70.rafraichir();
  dessinerPanneau();   // la pièce montre son panneau (liste des dossiers, formulaire de réception)
}
function cadrePiece(zone) {
  const c = cadre(bboxSalles([zone]), 0.82);
  // Sur téléphone le panneau peut couvrir les 58 % inférieurs de la scène.
  const et = etageres.get(zone);
  if (dims().w<620 && et) c.y = et.c.y + dims().h*.12/c.z;
  return c;
}
function majLieu() {
  const r = M.salle ? ROOMS[M.salle] : null;
  const lieu = $('#lieu');
  if (M.salle === 'b70' && window.AtelierB70) {
    lieu.textContent = AtelierB70.resume();
    $('#retour').hidden = false;
    return;
  }
  if (r) {
    const n = dossiersSalle(M.salle).length;
    lieu.textContent = r.label + ' · ' + n + ' dossier' + (n > 1 ? 's' : '') + (M.salle === 'reception' ? ' · créer un ordre de fabrication dans le panneau' : '');
  } else lieu.textContent = '';
  $('#retour').hidden = !M.salle;
}

// -- suivi caméra ----------------------------------------------------------------------------------
function suivre(id) {
  M.suivi = M.suivi === id ? null : id;
  const o = M.agents.get(id);
  if (o) {
    const p = iso(o.gx, o.gy, 0);
    animerCam({ x: p.x, y: p.y - 12, z: Math.max(1.15, cam.z) }, 0.6);
  }
  dessinerPanneau();
}

// -- objets dynamiques -----------------------------------------------------------------------------
const mouvementReduit = matchMedia('(prefers-reduced-motion: reduce)');
function anneau(rx,ry) {
  const halo = new PIXI.Graphics().ellipse(0,0,rx,ry).fill({color:0x00eeff,alpha:.18})
    .stroke({color:0x30fcff,width:2});
  halo.visible = false;
  return halo;
}
const etageres = new Map();
const dossiersSalle = zone => M.tachesListe.filter(t => t.zone===zone && !t.disparue);
// Les workers gardent accès à leur tâche même quand elle n’a plus de sprite.
const tachesParCle = new Map();

function supportDossier(type, variante) {
  const c = new PIXI.Container();
  const g = ArtAtelier.sprite(type,variante);
  g.y = ArtAtelier.MARGE;
  const etiquette = new PIXI.Text({text:'',resolution:2,style:{
    fontFamily:'sans-serif',fontWeight:'bold',fontSize:8,align:'center',fill:'#192039'}});
  etiquette.anchor.set(.5,1);
  etiquette.y = type==='etagere' ? -61 : -53;
  const halo = type==='etagere' ? anneau(29,10) : anneau(18,7);
  const fondTitre = new PIXI.Graphics();
  c.addChild(halo,g,fondTitre,etiquette);
  c.eventMode = 'static';
  c.cursor = 'pointer';
  return {c,g,halo,fondTitre,etiquette};
}

function installerEtagere(zone) {
  const o = supportDossier('etagere','vide');
  const {c} = o, sol = iso(...ROOMS[zone].etagere);
  c.visible = !enRelais || zone==='production';
  if (zone==='production') o.g.scale.x = -1;
  // Passer au-dessus des enseignes des deux pièces du fond.
  if (zone==='atoi' || zone==='reporte') o.etiquette.y = -110;
  c.position.set(sol.x,sol.y);
  c.zIndex = 1000+sol.y;
  c.hitArea = new PIXI.Rectangle(-32,-61,64,68);
  c.on('pointertap', () => { if (dragDist < 8) entrerSalle(zone); });
  o.compteur = new PIXI.Text({text:'0',resolution:2,style:{
    fontFamily:'monospace',fontSize:10,fill:'#c8d9ed'}});
  o.compteur.anchor.set(.5);
  o.compteur.position.set(zone==='production' ? -9 : 9,-17);
  o.pastille = new PIXI.Graphics();
  c.addChild(o.pastille,o.compteur);
  etageres.set(zone,o);
  dyn.addChild(c);
}

function titreDossier(o,t) {
  const p = t.progression;
  const valide = p && Number.isInteger(p.faites) && Number.isInteger(p.total) &&
    p.total>0 && p.faites>=0 && p.faites<=p.total;
  const titre = String(t.titre || t.id);
  o.etiquette.text = (t.porteur ? '' : t.id+' · ')+(titre.length>24 ? titre.slice(0,22)+'…' : titre) +
    (valide ? '\n'+p.faites+' / '+p.total+' étapes faites' : '');
  const w=o.etiquette.width+10,h=o.etiquette.height+6;
  o.fondTitre.clear().roundRect(-w/2,o.etiquette.y+3-h,w,h,4)
    .fill(0xffefd0).stroke({color:0x13172e,width:1.5});
}

function creerObjetTache(t) {
  const o = supportDossier('dossier');
  o.c.hitArea = new PIXI.Rectangle(-16,-28,32,32);
  o.c.on('pointertap', () => { if (dragDist < 8) selectionner('tache', t.key); });
  return {...o,key:t.key,gx:t.pos[0],gy:t.pos[1]};
}

function creerObjetAgent(a) {
  const c = new PIXI.Container();
  const ombre = new PIXI.Graphics().ellipse(0,0,23,7).fill({color:0x071329,alpha:.52});
  const halo = anneau(26,9);
  const machine = new PIXI.Container();
  const modele = Object.hasOwn(ArtAtelier.accents,a.modele) ? a.modele : 'standard';
  const ordi = ArtAtelier.sprite('ordi',modele);
  ordi.y = ArtAtelier.MARGE;
  const ecran = new PIXI.Text({ text:'', resolution:3, style:{
    fontFamily:'monospace', fontSize:5.8, lineHeight:6.5, fontWeight:'bold',
    fill:a.modele==='Astra'?'#ffcd5d':'#80ff90' } });
  ecran.position.set(-9,-37);
  ecran.skew.y = -.04;
  const led = new PIXI.Graphics().roundRect(14,-14.6,3,1.6,1).fill(0x56ff80);
  led.visible = false;
  machine.addChild(ordi,ecran,led);
  const etiquette = new PIXI.Text({text:a.nom,resolution:2,style:{
    fontFamily:'sans-serif',fontWeight:'bold',fontSize:10,fill:'#fff'}});
  etiquette.anchor.set(.5);
  etiquette.position.set(3,10);
  const plaque = new PIXI.Graphics();
  const bulle = new PIXI.Graphics().circle(19,-41,3.5).fill(0xffc46b);
  c.addChild(ombre,halo,machine,plaque,etiquette,bulle);
  c.eventMode = 'static';
  c.cursor = 'pointer';
  c.hitArea = new PIXI.Rectangle(-32,-50,64,73);
  c.on('pointertap', () => { if (dragDist < 8) selectionner('agent', a.id); });
  return { c,ombre,halo,machine,ordi,accent:modele,ecran,led,etiquette,plaque,bulle,
    gx:a.pos[0],gy:a.pos[1],phase:0,type:'agent',key:a.id,modele:a.modele };
}

function nommer(o,a) {
  o.etiquette.text = a.nom;
  const w = Math.max(40,o.etiquette.width+16);
  const couleur = ArtAtelier.accents[o.accent] || '#83a2c6';
  o.plaque.clear().roundRect(-w/2,3,w,14,7).fill(0x071931).stroke({color:couleur,width:1.5})
    .circle(6-w/2,10,2).fill(couleur);
}

function synchroniser() {
  const snap = M.snap; if (!snap) return;
  const vusT = new Set(), vusA = new Set();
  for (const a of snap.agents || []) {
    vusA.add(a.id);
    let o = M.agents.get(a.id);
    if (o && o.modele !== a.modele) { o.c.destroy({children:true}); o=null; }
    if (!o) { o = creerObjetAgent(a); M.agents.set(a.id, o); dyn.addChild(o.c); }
    const cible = a.cible || a.pos;
    if (!o.but || cible[0]!==o.but[0] || cible[1]!==o.but[1]) {
      o.depart = iso(o.gx,o.gy);
      o.but = cible;
    }
    o.poste = postes.find(p => {
      const ancre = p[M.monde];
      return ancre && ancre[0]===a.pos[0] && ancre[1]===a.pos[1];
    });
    o.donnee = a;
    nommer(o,a);
    o.bulle.visible = !!a.consigne && a.consigne.etat === 'prise_en_compte';

    o.c.zIndex = 1000 + Math.round(iso(o.gx, o.gy).y);
  }
  for (const [id, o] of [...M.agents]) if (!vusA.has(id)) { dyn.removeChild(o.c); o.c.destroy({ children: true }); M.agents.delete(id); if (M.suivi === id) M.suivi = null; }

  tachesParCle.clear();
  for (const t of M.tachesListe) {
    if (t.disparue) continue;
    tachesParCle.set(t.key,t);
    if (!t.porteur) continue;
    vusT.add(t.key);
    let o = M.taches.get(t.key);
    if (!o) { o = creerObjetTache(t); M.taches.set(t.key,o); dyn.addChild(o.c); }
    o.donnee = t;
  }
  for (const [key,o] of M.taches) {
    if (vusT.has(key)) continue;
    o.c.destroy({children:true});
    M.taches.delete(key);
  }
  for (const [zone,o] of etageres) {
    const n = dossiersSalle(zone).length;
    if (o.nombre===n) continue;
    o.nombre = n;
    compteurs[zone].text = '· '+n;
    o.g.texture = ArtAtelier.texture('etagere',n ? 'pleine' : 'vide');
    o.compteur.text = String(n);
    const w = Math.max(17,o.compteur.width+6);
    o.pastille.clear().roundRect(o.compteur.x-w/2,-24,w,14,5).fill(0x102740).stroke({color:0x8195ac,width:1});
  }
  actualiserTitre();
  majLieu();
}

function actualiserTitre() {
  const t = M.selection?.type==='tache' && tachesParCle.get(M.selection.id);
  if (t) titreDossier(M.taches.get(t.key) || etageres.get(t.zone),t);
}

// -- boucle ----------------------------------------------------------------------------------------
function boucle(deltaMS) {
  const dt = Math.min(0.1, deltaMS / 1000); horloge += dt;
  if (window.AtelierB70) AtelierB70.animer(dt, horloge);
  // Chien de garde du flux : sans ping ni événement depuis 30 s, le flux est déclaré coupé (données périmées).
  if (M.flux && M.dernierSignal && Date.now() - M.dernierSignal > 30000) { M.journalFlux.push([Date.now(), 'watchdog']); signalerCoupure(); }
  if (recadrageDemande) { recadrageDemande = false; recentrer(); appliquerCam(); }
  if (camAnim) {
    camAnim.t += mouvementReduit.matches ? camAnim.dur : dt;
    // Le pas physique plafonné ne doit pas rallonger un zoom sur une machine lente.
    const temps = Math.max(camAnim.t, (performance.now()-camAnim.debut)/1000);
    const k = Math.min(1, temps / camAnim.dur);
    const e = k < 0.5 ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k);
    cam.x = camAnim.x0 + (camAnim.x1 - camAnim.x0) * e;
    cam.y = camAnim.y0 + (camAnim.y1 - camAnim.y0) * e;
    cam.z = camAnim.z0 + (camAnim.z1 - camAnim.z0) * e;
    if (k >= 1) camAnim = null;
    appliquerCam();
  }
  const reduit = mouvementReduit.matches;
  if (!enRelais) {
    const sol = M.monde==='reel' ? iso(10.65,10.9) : iso(11.25,10.65);
    gona.c.position.set(sol.x,sol.y);
  }
  gona.personnage.scale.y = reduit ? 1 : 1 + .014*Math.sin(horloge*1.6);
  const silence = Date.now()-M.dernierSignal;
  const frais = M.fluxOk && (!!M.relais || (silence>=0 && silence<=30000));
  if (M.relais) {
    // L'horloge locale ne dépend pas des pings SSE. Suspendre aussi le trajet.
    const r = M.relais;
    if (!frais) {
      r.pause ??= performance.now();
      r.route.visible = false;
    } else {
      if (r.pause != null) { r.debut += performance.now()-r.pause; r.pause = null; }
      avancerRelais();
    }
  }
  for (const p of postes) {
    const phase = reduit ? 0 : Math.sin(horloge*.9+p.x);
    p.reflet.alpha = .12+.07*phase;
    p.reflet.x = p.x+p.reflet.scale.x*(10+9*phase);
    p.reflet.y = p.y-10-.28*(10+9*phase);
    p.plaque.visible = true;
  }
  for (const [id,o] of M.agents) {
    const a = o.donnee;
    const cible = M.monde==='demo' ? a.cible || a.pos : a.pos;
    const direct = reduit || M.monde==='reel';
    if (M.relais) {
      o.bouge = !reduit && frais && (o.gx!==a.pos[0] || o.gy!==a.pos[1]);
      [o.gx,o.gy] = a.pos;
    } else o.bouge = frais && deplacer(o,cible[0],cible[1],dt,2.9,direct);
    o.etat = a.etat;
    if (o.bouge) o.phase += dt*11;
    animerAgent(o,frais,reduit);
    const p = iso(o.gx,o.gy);
    if (M.monde==='reel' && o.poste) {
      // Les ancres réelles sont plus proches que la largeur des tubes.
      // Décaler seulement le dessin dans le dégagement de chaque poste.
      const [dx,dy] = { A:[-34,30], B:[10,-27], C:[10,-21], D:[1,15] }[o.poste.lettre];
      p.x += dx; p.y += dy;
    }
    o.c.position.set(p.x,p.y);
    o.c.zIndex = 1000+p.y;
    o.halo.visible = M.selection?.type==='agent' && M.selection.id===id;
    if (M.suivi === id && !camAnim) {
      cam.x += (p.x - cam.x) * Math.min(1, dt * 6);
      cam.y += ((p.y - 14) - cam.y) * Math.min(1, dt * 6);
      appliquerCam();
    }
  }
  // En projection, les deux points de remise sont à 26 px du second CRT.
  // Réserver la largeur des deux châssis sans toucher à la grille ni au suivi.
  const ds = M.agents.get('ds'), astra = M.agents.get('astra');
  if (!M.relais && M.monde==='demo' && ds && astra) {
    const ecart = astra.c.x-ds.c.x;
    const livraison = ds.but[0]===postes[3].demo[0] || ds.gx>postes[0].demo[0];
    const distance = livraison ? ecart : Math.abs(ecart);
    const marge = Math.max(0,54-distance);
    if (livraison) {
      ds.c.x -= marge*.6;
      astra.c.x += marge*.4;
    } else if (marge>0) {
      // Lors du croisement vers la Réception, passer dans l'allée arrière.
      astra.c.y -= Math.max(0,astra.c.y-ds.c.y+62)*Math.sin(Math.min(1,marge/42)*Math.PI/2);
    }
  }
  if (!M.relais) trajet.clear();
  const choix = M.selection?.type==='tache' && tachesParCle.get(M.selection.id);
  for (const [zone,o] of etageres) {
    o.halo.visible = o.fondTitre.visible = o.etiquette.visible = choix?.zone===zone && !choix.porteur;
    if (o.etiquette.visible) {
      const limite = app.screen.width/(2*cam.z)-o.fondTitre.width/2-4;
      const x = o.c.x-cam.x;
      o.fondTitre.x = o.etiquette.x = Math.min(limite,Math.max(-limite,x))-x;
    }
  }
  for (const [key,o] of M.taches) {
    const t = o.donnee, porteur = M.agents.get(t.porteur);
    o.halo.visible = o.fondTitre.visible = o.etiquette.visible = choix?.key===key;
    o.gx = porteur ? porteur.gx : t.pos[0];
    o.gy = porteur ? porteur.gy : t.pos[1];
    const p = iso(o.gx,o.gy);
    if (porteur) {
      const cote = (porteur===ds ? -1 : 1) * (M.relais ? -1 : 1);
      o.c.position.set(porteur.c.x+33*cote,porteur.c.y-4+porteur.machine.y);
      if (!M.relais && porteur.bouge && porteur.donnee.cible && M.monde==='demo') {
        const a = porteur.donnee;
        const arrivee = iso(...a.cible);
        const depart = porteur.depart;
        if (porteur===astra && Math.abs(porteur.c.y-p.y)>1) {
          const passage = { x:porteur.c.x, y:porteur.c.y };
          pointilles(depart,passage);
          pointilles(passage,arrivee);
        } else pointilles(depart,arrivee);
      }
    } else o.c.position.set(p.x,p.y);
    o.c.zIndex = 1101+o.c.y;
  }
  for (const p of postes) for (const o of dyn.children) {
    if (Math.abs(o.x-p.x)<46 && o.y>p.y-13 && o.y<p.y+61) p.plaque.visible=false;
  }
}

function pointilles(debut,fin) {
  const dx=fin.x-debut.x, dy=fin.y-debut.y;
  const n=Math.ceil(Math.hypot(dx,dy)/10);
  for (let i=0;i<n;i++) {
    trajet.moveTo(debut.x+dx*i/n,debut.y+dy*i/n)
      .lineTo(debut.x+dx*(i+.48)/n,debut.y+dy*(i+.48)/n);
  }
  trajet.stroke({width:3,color:0x2dffff,cap:'round'});
}

function deplacer(o, tx, ty, dt, vitesse, direct) {
  const dx = tx - o.gx, dy = ty - o.gy;
  const dist = Math.hypot(dx, dy);
  if (direct || dist < 0.01) { o.gx = tx; o.gy = ty; return false; }
  const pas = Math.min(dist, vitesse * dt);
  o.gx += (dx / dist) * pas; o.gy += (dy / dist) * pas;
  return dist > pas;
}

function actif(a) {
  if (a.profil==='cli') return a.etat==='travail';
  const t = tachesParCle.get(a.tache);
  if (a.etat!=='travail' || t?.zone==='atoi') return false;
  if (M.monde==='demo') return true;
  if (t?.zone!=='production') return false;
  const tentative = t.brut?.tentative;
  const age = Date.now()-Date.parse(tentative?.dernier_signal);
  // Même seuil que SEUIL_ACTIVITE_S dans atelier_projection.py.
  return tentative?.activite_confirmee===true && age>=0 && age<=180000;
}

// Motifs de terminal décoratifs, sans résultat de commande ni progression.
const lignes = ['> ls','> env','> cd ..','> pwd','> cat','> grep'];
function animerAgent(o,frais,reduit) {
  o.led.visible = frais && actif(o.donnee);
  if (!frais) return;
  if (o.donnee.profil!=='cli' && tachesParCle.get(o.donnee.tache)?.zone==='atoi') {
    o.machine.y = 0;
    return;
  }
  o.machine.y = o.bouge ? -Math.abs(Math.sin(o.phase))*1.3 : 0;
  if (o.etat==='attente' && M.monde==='demo') return;
  // Seul le relais module la lueur du verre. Le terminal reste indépendant du châssis.
  if (M.relais) {
    const ton = o.led.visible && !reduit ? ':'+['08','10','18','20'][Math.floor(horloge*3)%4] : '';
    o.ordi.texture = ArtAtelier.texture('ordi',o.accent+ton);
  }
  if (!o.led.visible) { o.ecran.text=''; return; }
  const i = Math.floor(horloge*.85)%lignes.length;
  o.ecran.text = reduit ? '> ls ▮' : lignes[i]+'\n'+lignes[(i+1)%lignes.length]+'\n> '+
    (Math.floor(horloge*2)%2 ? '▮' : '');
}

// -- sélection et panneau ----------------------------------------------------------------------------
function ouvrirProductionMobile() {
  M.salle = 'production';
  camAnim = null;
  Object.assign(cam, cadre(bboxSalles(['production']), 0.82));
  appliquerCam(); majLieu();
}

function recentrer() {
  if (M.salle) animerCam($('#panneau').classList.contains('ouvert') ?
    cadrePiece(M.salle) : cadre(bboxSalles([M.salle]), 0.82), 0.4);
  else animerCam(cadre(bboxSalles(ZONES), 0.94), 0.4);
}

function selectionner(type, id) {
  const etait = $('#panneau').classList.contains('ouvert');
  M.selection = { type, id };
  $('#panneau').classList.add('ouvert');
  dessinerPanneau();
  if (!etait) setTimeout(recentrer, 30);
  synchroniser();
  if (type === 'agent') dessinerPanneau();
}

function panneauVide() {
  const c = $('#p-corps'); c.replaceChildren();
  c.append(el('p', 'vide', 'Clique une étagère, un dossier en transit ou un agent, ou entre dans une pièce.'));
  $('#p-titre').textContent = 'Sélection';
}

function dessinerPanneau() {
  if (!M.snap) return;
  if (M.salle === 'b70' && !M.selection && window.AtelierB70) {
    $('#p-titre').textContent = 'Salle technique B70';
    return AtelierB70.panneau($('#p-corps'));
  }
  if (!M.selection) {
    if (M.salle) return panneauSalle(M.salle);
    return panneauVide();
  }
  if (M.selection.type === 'tache') return panneauTache(M.selection.id);
  if (M.selection.type === 'agent') return panneauAgent(M.selection.id);
  panneauVide();
}

function panneauSalle(zone) {
  $('#p-titre').textContent = ROOMS[zone].label;
  const c = $('#p-corps');
  c.replaceChildren();
  if (zone === 'reception') {
    c.append(el('p', 'note', M.monde === 'demo'
      ? 'Bureau de réception (démonstration) : un ordre créé ici arrive dans la scène, sans agent réel.'
      : 'Bureau de réception : créer un ordre de fabrication écrit une vraie carte Kanban. Le répartiteur lancera ensuite un agent réel.'));
    c.append(formulaireOrdre());
  }
  if (zone === 'atoi' && M.monde === 'reel') {
    c.append(el('p', 'note', 'La décision humaine se prend dans l’onglet « À toi » de Mission Control.'));
  }
  const liste = el('div','dossiers');
  liste.dataset.zone = zone;
  c.append(liste);
  remplirListe(liste,zone);
}

function remplirListe(c,zone) {
  const taches = dossiersSalle(zone);
  const nb = taches.length;
  c.replaceChildren(el('p','note',ROOMS[zone].label+' — '+nb+' dossier'+(nb>1?'s':'')+' dans cette pièce.'));
  if (!nb) {
    c.append(el('p','vide','Aucun dossier dans cette pièce pour le moment.'));
  } else {
    c.append(el('h3', '', 'Dossiers ici'));
    for (const t of taches) {
      const b = el('button', 'ligne', t.id + ' · ' + t.titre);
      b.style.cssText = 'text-align:left;background:#0f2337;color:#eaf4ff;border:1px solid #2f5477;border-radius:8px;padding:7px 9px;margin:4px 0;width:100%;cursor:pointer;font-size:13px';
      b.onclick = () => selectionner('tache', t.key);
      c.append(b);
    }
  }
}

function panneauTache(key) {
  const t = M.tachesListe.find(x => x.key === key) || (M.taches.get(key) || {}).donnee;
  if (!t) return panneauVide();
  $('#p-titre').textContent = 'Dossier ' + t.id;
  const c = $('#p-corps'); c.replaceChildren();
  c.append(el('div', 'cle', t.key + ' · board ' + t.board));
  c.append(el('p', 'titre', t.titre));
  const badges = el('div');
  badges.append(el('span', 'badge ' + (M.monde === 'demo' ? 'demo' : 'reel'), M.monde === 'demo' ? 'DÉMO' : 'RÉEL'));
  badges.append(el('span', 'badge', ROOMS[t.zone] ? ROOMS[t.zone].label : t.zone));
  badges.append(el('span', 'badge', t.etat_label || t.etat));
  if (t.priorite) badges.append(el('span', 'badge', 'priorité ' + t.priorite));
  for (const b of (t.badges || [])) if (!['démo', 'réel', 'livré'].includes(b)) badges.append(el('span', 'badge alerte', b));
  c.append(badges);
  if (enRelais) {
    c.append(ligne('Simulation locale', t.porteur ? 'Dossier porté par '+agentNom(t.porteur) : 'Dossier déposé'));
    return;
  }
  c.append(ligne('État Kanban', (t.brut && t.brut.status ? t.brut.status : t.etat) + (t.brut && t.brut.qualifier ? ' — ' + t.brut.qualifier : '')));
  if (t.brut && t.brut.raison) c.append(ligne('Motif', t.brut.raison));
  // Le nom de l'agent est déjà le modèle court (ex. « Qwen ») : pas de doublon, aucun numéro de version.
  const nomAgent = agentNom(t.agent_id);
  c.append(ligne('Agent affecté', nomAgent || ('aucun' + (t.modele ? ' · modèle prévu ' + t.modele : ''))));
  c.append(ligne('Origine', t.origine || '—'));
  if (t.lot) {
    c.append(ligne('Lot À toi', 'lot ouvert (' + t.lot.categorie + ', ' + t.lot.repondus + '/' + t.lot.items + ') — la question vit uniquement dans « À toi », jamais ici'));
    if (M.monde === 'reel' && M.snap && M.snap.info && M.snap.info.atoi_url) {
      const a = el('a', 'ligne', 'Ouvrir l’onglet « À toi » de Mission Control');
      a.href = M.snap.info.atoi_url; a.target = '_blank'; a.rel = 'noopener';
      // Intégré dans Mission Control (iframe) : on ouvre l'onglet « À toi » de la même page, sans rechargement.
      a.addEventListener('click', ev => {
        try {
          if (window.parent && window.parent !== window && typeof window.parent.openView === 'function') {
            ev.preventDefault(); window.parent.openView('pdca');
          }
        } catch (e) { /* iframe d'une autre origine : le lien s'ouvre normalement */ }
      });
      a.style.cssText = 'color:#ffc46b;text-decoration:underline;display:inline-block;margin:4px 0 8px';
      c.append(a);
    }
  }
  for (const dd of (t.decisions || []).slice(-3)) {
    c.append(ligne('Décision prise dans À toi', (dd.label || dd.choix) + (dd.at ? ' · ' + heure(dd.at) : '') + ' (lot ' + dd.lot + ')'));
  }

  c.append(el('h3', '', 'Étapes et progression réelle'));
  if (t.progression) {
    const p = el('div', 'progression'); const i = el('i'); i.style.width = Math.round(100 * t.progression.faites / Math.max(1, t.progression.total)) + '%'; p.append(i); c.append(p);
    c.append(el('p', 'ligne', t.progression.faites + ' / ' + t.progression.total + ' étapes faites (plan annoncé par le worker)'));
  } else if (M.monde === 'reel') {
    c.append(el('p', 'ligne', 'Progression indisponible : aucun plan MC_PLAN_V1 publié sur le run.'));
  }
  const ul = el('ul', 'etapes');
  for (const e of t.etapes || []) {
    const li = el('li', e.fait ? 'fait' : '');
    li.append(el('span', 'marque', e.fait ? '✔' : '○'));
    li.append(el('span', '', e.label));
    ul.append(li);
  }
  c.append(ul);

  if (t.brut && t.brut.tentative) {
    const te = t.brut.tentative;
    c.append(ligne('Run', '#' + te.run + (te.debut ? ' · début ' + heure(te.debut) : '') + (te.dernier_signal ? ' · dernier signal ' + heure(te.dernier_signal) : '') + (te.activite_confirmee ? ' · activité confirmée' : ' · activité non confirmée')));
  }
  if (t.brut && t.brut.resultat && t.brut.resultat.present) c.append(ligne('Résultat', t.brut.resultat.resume + (t.brut.resultat.verifie ? '' : ' (clôture non vérifiée)')));

  c.append(el('h3', '', 'Historique'));
  const h = el('ul', 'hist');
  for (const e of (t.historique || []).slice(-8)) {
    const li = el('li'); li.append(el('span', '', heure(e.at))); li.append(document.createTextNode(e.texte || e.kind)); h.append(li);
  }
  if (!(t.historique || []).length) h.append(el('li', '', 'aucun événement enregistré'));
  c.append(h);

  const actions = t.actions || [];
  c.append(el('h3', '', 'Actions réelles'));
  const zone = el('div', 'actions');
  if (actions.includes('valider') || actions.includes('refuser')) {
    const bv = el('button', 'validation', 'Valider (démo)');
    bv.onclick = () => executer({ commande: 'valider', tache: t.id }, bv);
    const br = el('button', 'refus', 'Refuser (démo)');
    br.onclick = () => executer({ commande: 'refuser', tache: t.id }, br);
    zone.append(bv, br);
  }
  if (actions.includes('reporter')) {
    // deux temps : un report réel change le statut Kanban de la carte
    const br = el('button', 'refus', 'Reporter (mise en attente)');
    let arme = false;
    br.onclick = () => {
      if (!arme) {
        arme = true; br.textContent = 'Confirmer le report';
        setTimeout(() => { arme = false; br.textContent = 'Reporter (mise en attente)'; }, 5000);
        return;
      }
      arme = false;
      executer({ commande: 'reporter', tache: t.id }, br);
    };
    zone.append(br);
  }
  if (actions.includes('reprendre')) {
    const bp = el('button', '', 'Reprendre (remettre en file)');
    let arme = false;
    bp.onclick = () => {
      if (!arme) {
        arme = true; bp.textContent = 'Confirmer la reprise';
        setTimeout(() => { arme = false; bp.textContent = 'Reprendre (remettre en file)'; }, 5000);
        return;
      }
      arme = false;
      executer({ commande: 'reprendre', tache: t.id }, bp);
    };
    zone.append(bp);
  }
  if (actions.includes('ouvrir_atoi')) {
    c.append(el('p', 'note', 'Décision humaine ouverte : elle se prend dans l’onglet « À toi » de Mission Control (session humaine). Le banc ne valide ni ne refuse à ta place, et n’affiche jamais la question.'));
  }
  c.append(zone);
  if (actions.includes('consigne') && M.monde === 'reel') c.append(formulaireConsigne({ tache: t.id, agent_id: t.agent_id, agent_nom: agentNom(t.agent_id) || t.id }));
  if (actions.includes('consigne') && M.monde === 'demo') c.append(formulaireConsigne({ tache: t.id, agent_id: t.agent_id, agent_nom: agentNom(t.agent_id) || '' }));
  if (actions.includes('priorite')) c.append(formulairePriorite(t));
  if (M.commande && M.commande.tache === t.key) c.append(el('p', 'note ' + (M.commande.ok ? 'ok' : 'ko'), M.commande.texte));
}

function panneauAgent(id) {
  const a = M.agentsListe.find(x => x.id === id);
  if (!a) return panneauVide();
  $('#p-titre').textContent = 'Agent ' + a.nom;
  const c = $('#p-corps'); c.replaceChildren();
  c.append(el('div', 'cle', id));
  c.append(ligne('Rôle', a.role));
  // Affichage seul : le libellé court. `modele_id` reste dans le JSON, jamais montré (numéro de version interdit ici).
  c.append(ligne('Modèle sur l’exécution', a.modele));
  if (a.modele_source) c.append(ligne('Source du modèle', a.modele_source === 'defaut' ? 'défaut des cartes (aucun choix sur la carte)' : 'choix explicite sur la carte'));
  if (a.profil) c.append(ligne('Profil de la carte (information technique)', a.profil));
  c.append(ligne('État', (a.etat_label || a.etat) + ' — l’animation n’est jamais une preuve d’activité'));
  if (a.dernier_signal) c.append(ligne('Dernier signal', heure(a.dernier_signal)));
  if (a.mission) {
    const {board,carte,titre} = a.mission;
    c.append(ligne('Mission', board+'/'+carte+(titre ? ' · '+titre : '')));
  } else c.append(ligne('Tâche associée', a.tache || 'aucune'));
  if (a.consigne) c.append(ligne('Dernière consigne', a.consigne.texte + ' — ' + (a.consigne.etat === 'prise_en_compte' ? 'prise en compte' : 'déposée')));
  const zone = el('div', 'actions');
  const bs = el('button', 'suivi', M.suivi === id ? 'Arrêter le suivi caméra' : 'Suivre avec la caméra');
  bs.onclick = () => suivre(id);
  zone.append(bs);
  if (a.tache) {
    const bt = el('button', '', 'Ouvrir la tâche');
    bt.onclick = () => selectionner('tache', a.tache);   // clé (board/id), jamais l'id court
    zone.append(bt);
  }
  if (a.profil === 'cli' && window.AtelierTerminal) {
    const bt = el('button', '', 'Ouvrir le terminal en direct');
    bt.onclick = () => AtelierTerminal.ouvrir();
    zone.append(bt);
  }
  c.append(zone);
  if (enRelais || a.profil === 'cli') return;
  c.append(formulaireConsigne({ tache: a.tache ? idDepuisCle(a.tache) : null, agent_id: a.id, agent_nom: a.nom }));
  if (M.monde === 'reel') {
    c.append(formulaireChat({ tache_id: a.tache ? idDepuisCle(a.tache) : null, agent: a.id, agent_nom: a.nom }));
    c.append(el('h3', '', 'Conversation (fil Mission Control)'));
    const tid = a.tache ? idDepuisCle(a.tache) : null;
    const listeC = tousChats().filter(x => x.agent === a.id || (tid && String(x.tache || '').includes(tid)));
    if (!listeC.length) c.append(el('p', 'vide', 'aucun message de conversation'));
    for (const x of listeC.slice(-5).reverse()) {
      const d = el('div', 'consigne');
      d.append(el('b', '', 'message · ' + (x.agent_nom || x.agent || 'GONA') + ' · ' + heure(x.at)));
      d.append(el('div', '', x.texte));
      d.append(el('span', 'etat' + (x.etat === 'repondue' ? ' prise' : ''), x.etat_label || x.etat || ''));
      if (x.reponse) d.append(el('div', 'note ok', 'Réponse de l’agent' + (x.reponse_at ? ' (' + heure(x.reponse_at) + ')' : '') + ' : ' + String(x.reponse).slice(0, 900)));
      c.append(d);
    }
  }
  c.append(el('h3', '', 'Consignes de ce run'));
  const liste = (M.snap.consignes || []).filter(x => !x.agent || x.agent === a.id || x.agent_nom === a.nom);
  if (!liste.length) c.append(el('p', 'vide', 'aucune consigne déposée'));
  for (const x of liste.slice(-6).reverse()) c.append(carteConsigne(x));
  if (M.commande && (M.commande.agent === id || M.commande.commande === 'consigne')) c.append(el('p', 'note ' + (M.commande.ok ? 'ok' : 'ko'), M.commande.texte));
}

function formulaireOrdre() {
  const f = el('form', 'cmd');
  const titre = el('input'); titre.type = 'text'; titre.placeholder = 'Titre de l’ordre de fabrication'; titre.maxLength = 160;
  const corps = el('textarea'); corps.placeholder = 'Consigne de l’ordre (facultatif)'; corps.maxLength = 1500;
  const b = el('button', '', M.monde === 'demo' ? 'Créer l’ordre (démo)' : 'Créer l’ordre réel');
  f.append(el('label', 'ligne', 'Créer un ordre de fabrication'), titre, corps);
  if (M.monde === 'reel') {
    const lab = el('label', 'ligne');
    const chk = el('input'); chk.type = 'checkbox';
    lab.append(chk, document.createTextNode(' Je confirme : cela crée une vraie carte Kanban et lance un agent réel.'));
    f.append(lab);
    b.onclick = ev => {
      ev.preventDefault();
      if (!chk.checked) return toast('Coche la confirmation : un ordre réel lance un agent réel.', false);
      executer({ commande: 'ordre', titre: titre.value, corps: corps.value, confirmation: true }, b);
    };
  } else {
    b.onclick = ev => { ev.preventDefault(); executer({ commande: 'ordre', titre: titre.value }, b); };
  }
  f.append(b);
  f.onsubmit = ev => ev.preventDefault();
  return f;
}

function formulaireConsigne(ctx) {
  const f = el('form', 'cmd');
  const ta = el('textarea');
  ta.placeholder = M.monde === 'demo'
    ? 'Consigne pour l’agent (simulation locale)'
    : 'Consigne réelle : elle sera déposée en commentaire Kanban sur la carte';
  ta.maxLength = 3500;
  const b = el('button', '', 'Donner la consigne');
  f.append(el('label', 'ligne', 'Consigne' + (ctx.agent_nom ? ' à ' + ctx.agent_nom : '')), ta, b);
  if (M.monde === 'reel' && !ctx.tache) {
    ta.disabled = true; b.disabled = true;
    f.append(el('p', 'note ko', 'Aucune tâche associée à cet agent : aucun canal de consigne réel n’est disponible.'));
  }
  b.onclick = ev => {
    ev.preventDefault();
    const texte = ta.value.trim();
    if (!texte) return toast('Écris une consigne avant d’envoyer.', false);
    const p = { commande: 'consigne', texte, agent: ctx.agent_id || '', agent_nom: ctx.agent_nom || '' };
    if (ctx.tache) p.tache = ctx.tache;
    executer(p, b).then(r => { if (r && r.ok && M.monde === 'demo') { setTimeout(() => rafraichir(true), 2200); } });
  };
  f.onsubmit = ev => ev.preventDefault();
  return f;
}

function tousChats() {
  // Fusionne les messages de conversation connus du serveur (snapshot) et ceux envoyés depuis cette page.
  const out = new Map();
  for (const x of ((M.snap && M.snap.chats) || [])) if (x.submission) out.set(x.submission, Object.assign({}, x));
  for (const x of (M.chats || [])) if (x.submission) out.set(x.submission, Object.assign(out.get(x.submission) || {}, x));
  return [...out.values()].sort((a, b) => String(a.at || '').localeCompare(String(b.at || '')));
}

function suivreChat(submission, essais) {
  // La réponse de l'agent arrive dans le fil Mission Control (inférence réelle, délai variable).
  const entree = (M.chats || []).find(x => x.submission === submission);
  const etat = () => fetch('/api/atelier/chat?submission=' + encodeURIComponent(submission),
    { headers: M.token ? { 'X-Atelier-Token': M.token } : {}, cache: 'no-store' });
  etat().then(r => r.json()).then(d => {
    if (d && d.ok && d.reponse) {
      if (entree) { entree.reponse = d.reponse; entree.reponse_at = d.reponse_at; entree.etat = 'repondue'; entree.etat_label = d.etat_label; }
      if (M.selection && M.selection.type === 'agent') dessinerPanneau();
      return;
    }
    if ((essais || 0) < 40) setTimeout(() => suivreChat(submission, (essais || 0) + 1), 2500);
  }).catch(() => { if ((essais || 0) < 40) setTimeout(() => suivreChat(submission, (essais || 0) + 1), 3000); });
}

function formulaireChat(ctx) {
  const f = el('form', 'cmd');
  const ta = el('textarea');
  ta.placeholder = 'Message à GONA sur cette mission (fil Mission Control — réponse réelle de l’agent)';
  ta.maxLength = 1800;
  const b = el('button', 'validation', 'Envoyer dans la conversation');
  f.append(el('label', 'ligne', 'Conversation contextualisée' + (ctx.agent_nom ? ' avec ' + ctx.agent_nom : '')), ta, b);
  f.append(el('p', 'note', 'Passe par le pont de conversation Mission Control (/api/chat). La réponse de l’agent arrive dans le fil et consomme une inférence réelle. Ce n’est pas un commentaire Kanban.'));
  b.onclick = ev => {
    ev.preventDefault();
    const texte = ta.value.trim();
    if (!texte) return toast('Écris un message avant d’envoyer.', false);
    const p = { commande: 'chat', texte, agent: ctx.agent || '', agent_nom: ctx.agent_nom || '' };
    if (ctx.tache_id) p.tache = ctx.tache_id;
    executer(p, b).then(rep => {
      if (!rep || !rep.ok) return;
      M.chats.push({ agent: ctx.agent || '', agent_nom: ctx.agent_nom || '', tache: p.tache || null, texte,
        at: new Date().toISOString(), etat: rep.etat, etat_label: rep.etat_label, submission: rep.submission,
        reponse: null, reponse_at: null });
      ta.value = '';
      if (M.selection && M.selection.type === 'agent') dessinerPanneau();
      if (rep.submission) suivreChat(rep.submission, 0);
    });
  };
  f.onsubmit = ev => ev.preventDefault();
  return f;
}

function formulairePriorite(t) {
  const f = el('form', 'cmd');
  const n = el('input'); n.type = 'number'; n.min = '0'; n.max = '100'; n.value = String(t.priorite || 0);
  const b = el('button', '', 'Changer la priorité');
  f.append(el('label', 'ligne', M.monde === 'demo' ? 'Priorité (simulation)' : 'Priorité réelle (hermes kanban edit)'), n, b);
  b.onclick = ev => { ev.preventDefault(); executer({ commande: 'priorite', tache: t.id, priorite: Number(n.value) }, b); };
  f.onsubmit = ev => ev.preventDefault();
  return f;
}

function carteConsigne(x) {
  const d = el('div', 'consigne');
  const t = el('b', '', 'consigne #' + x.id + ' · ' + (x.agent_nom || x.agent || '—') + (x.tache ? ' → ' + x.tache : '') + ' · ' + heure(x.at));
  d.append(t, el('div', '', x.texte));
  d.append(el('span', 'etat' + (x.etat === 'prise_en_compte' ? ' prise' : ''), x.etat_label || x.etat));
  return d;
}

function ligne(nom, valeur) {
  const p = el('p', 'ligne'); p.append(el('b', '', nom + ' : '), document.createTextNode(String(valeur)));
  return p;
}
function heure(iso) {
  if (!iso) return '—';
  const d = new Date(iso); if (isNaN(d)) return String(iso);
  return d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}
function agentNom(id) { const a = M.agentsListe.find(x => x.id === id); return a ? a.nom : (id || ''); }
function idDepuisCle(cle) { return String(cle).split('/').pop(); }

// -- commandes ---------------------------------------------------------------------------------------
let envoiEnCours = false;
function nouvelId() {
  return 'c' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
}
async function executer(payload, bouton) {
  if (enRelais) { toast('Relais en lecture seule',false); return {ok:false}; }
  // Un seul envoi à la fois : un double clic pendant l'envoi est ignoré (aucune commande en double).
  if (envoiEnCours) { toast('Commande déjà en cours — patiente un instant.', false); return { ok: false, en_cours: true }; }
  envoiEnCours = true;
  // Identifiant de la commande (cid) : le serveur le garde 10 min et renvoie la même réponse si le réseau rejoue.
  const cid = nouvelId();
  if (bouton) bouton.disabled = true;
  let rep;
  try {
    const entetes = { 'Content-Type': 'application/json', 'X-Gona': '1' };
    if (M.token) entetes['X-Atelier-Token'] = M.token;
    const r = await fetch('/api/atelier/cmd', {
      method: 'POST', headers: entetes,
      body: JSON.stringify(Object.assign({ monde: M.monde, board: M.board, cid }, payload)),
    });
    rep = await r.json().catch(() => ({ ok: false, erreur: 'réponse illisible (HTTP ' + r.status + ')' }));
    if (r.status === 401) rep = { ok: false, erreur: 'Session Mission Control expirée : reconnecte-toi à Mission Control, puis rouvre L’Atelier.' };
    else if (r.status === 403) rep = { ok: false, erreur: 'Commande refusée : elle exige la session humaine de Thibaud dans Mission Control (ou le jeton du banc).' };
  } catch (e) {
    rep = { ok: false, erreur: 'banc injoignable : ' + e, cid };
  }
  envoiEnCours = false;
  if (bouton) bouton.disabled = false;
  const texte = rep.ok ? '✔ ' + (rep.confirmation || rep.etat_label || 'commande acceptée')
    : '✖ ' + (rep.erreur || rep.raison || 'commande refusée');
  toast(texte, !!rep.ok);
  M.commande = { ok: !!rep.ok, texte, tache: payload.tache ? M.board + '/' + payload.tache : null, agent: payload.agent || null,
    commande: payload.commande, cid, rejoue: !!rep.rejoue };
  dessinerPanneau();
  if (rep.ok) setTimeout(() => rafraichir(true), 400);
  return rep;
}

let toastMinuteur = null;
function toast(texte, ok) {
  const t = $('#toast');
  t.textContent = texte; t.classList.toggle('ko', !ok); t.classList.add('visible');
  clearTimeout(toastMinuteur); toastMinuteur = setTimeout(() => t.classList.remove('visible'), 7000);
}

// -- données -----------------------------------------------------------------------------------------
let minuteurReel, requete = 0;
function arreterLecture() {
  clearInterval(minuteurReel);
  minuteurReel = null;
}
function reglerLecture() {
  arreterLecture();
  if (M.monde==='reel' && !document.hidden && !enRelais) {
    minuteurReel = setInterval(() => rafraichir(false, true), 2500);
  }
}
async function rafraichir(force, periodique=false) {
  const numero = ++requete;
  const u = new URL('/api/atelier/snapshot', location.origin);
  u.searchParams.set('monde', M.monde); u.searchParams.set('board', M.board);
  try {
    const r = await fetch(u, { cache: 'no-store' });
    const d = await r.json();
    if (numero !== requete) return;
    if (!d.ok) throw new Error(d.erreur || ('HTTP ' + r.status));
    appliquerSnapshot(d, periodique);
    // un instantané réussi rétablit le bandeau d'état du flux (jamais l'inverse)
    if (M.fluxOk) majFlux(M.rattrapage ? 'flux connecté — rattrapage effectué jusqu’au curseur ' + M.dernierEvent : 'flux connecté', true);
  } catch (e) {
    if (numero !== requete) return;
    if (!M.fluxOk) majFlux('flux interrompu — données peut-être périmées (dernière synchro ' + heure(new Date(M.derniereSynchro).toISOString()) + ')', false);
    else majFlux('instantané indisponible — ' + e.message, false);
  }
}

function appliquerSnapshot(d, periodique=false) {
  M.snap = d; M.derniereSynchro = Date.now();
  M.tachesListe = d.taches || []; M.agentsListe = d.agents || [];
  $('#etiquette').textContent = d.etiquette || '';
  const bandeau = $('#bandeau');
  bandeau.className = d.demo ? 'demo' : 'reel';
  $('#bandeau-texte').textContent = d.bandeau || '';
  $('#board-lbl').hidden = M.monde !== 'reel';
  if (typeof d.curseur === 'number') {
    if (d.curseur < M.dernierEvent) {
      // Serveur redémarré (compteur d'événements réinitialisé en démo) : on repart de son curseur.
      M.dernierEvent = d.curseur;
      if (M.flux) ouvrirFlux();
    } else if (!M.flux && d.curseur > M.dernierEvent) M.dernierEvent = d.curseur;
  }
  synchroniser();
  if (M.selection?.type==='agent' && M.selection.id==='astra-cli' && !M.agents.has('astra-cli')) {
    M.selection = null;
    $('#panneau').classList.remove('ouvert');
    panneauVide();
  }
  // Actualiser la liste sans retirer le formulaire de Réception en cours de saisie.
  if (!M.selection && M.salle==='reception' && $('.dossiers[data-zone="reception"]')) {
    remplirListe($('.dossiers'),M.salle);
    return;
  }
  if (periodique && $('#p-corps form')) return;
  if (!M.selection && !M.salle && M.monde === 'reel' && d.info && d.info.vedette) {
    M.selection = { type: 'tache', id: d.info.vedette };
    $('#panneau').classList.add('ouvert');
    actualiserTitre();
  }
  dessinerPanneau();
}

// -- flux SSE ----------------------------------------------------------------------------------------
let fluxReconnectMinuteur = null;
function fermerFlux() {
  if (fluxReconnectMinuteur) { clearTimeout(fluxReconnectMinuteur); fluxReconnectMinuteur = null; }
  if (M.flux) { try { M.flux.close(); } catch (e) {} M.flux = null; }
}
function ouvrirFlux() {
  fermerFlux();
  const u = new URL('/api/atelier/events', location.origin);
  u.searchParams.set('monde', M.monde); u.searchParams.set('board', M.board);
  u.searchParams.set('apres', String(M.dernierEvent));
  const flux = new EventSource(u);
  M.flux = flux;
  const noter = quoi => { M.journalFlux.push([Date.now(), quoi]); if (M.journalFlux.length > 60) M.journalFlux.shift(); };
  flux.onopen = () => {
    if (M.flux !== flux) return;
    noter('open');
    const rattrapage = !M.fluxOk;
    M.fluxOk = true;
    M.rattrapage = rattrapage;
    M.dernierSignal = Date.now();
    majFlux(rattrapage ? 'flux reconnecté — rattrapage depuis le curseur ' + M.dernierEvent : 'flux connecté', true);
    if (rattrapage) rafraichir(true);   // resynchronise l'état complet après une coupure
  };
  flux.addEventListener('ping', () => { if (M.flux === flux) { M.dernierSignal = Date.now(); noter('ping'); } });
  flux.addEventListener('change', ev => {
    let d; try { d = JSON.parse(ev.data); } catch (e) { return; }
    M.dernierSignal = Date.now(); noter('change ' + d.id);
    if (typeof d.id !== 'number' || d.id <= M.dernierEvent) return; // doublon déjà appliqué
    M.dernierEvent = d.id;
    planifierRefresh();
  });
  flux.addEventListener('resync', () => rafraichir(true));
  flux.onerror = () => {
    if (M.flux !== flux) return;
    noter('error');
    signalerCoupure();
  };
}

function signalerCoupure() {
  // Coupure réelle (réseau, serveur arrêté) ou silence anormal du flux : on le dit, sans inventer d'état.
  M.fluxOk = false; M.rattrapage = false;
  majFlux('flux interrompu — données peut-être périmées (dernière synchro ' + heure(new Date(M.derniereSynchro).toISOString()) + ')', false);
  fermerFlux();
  if (!fluxReconnectMinuteur) {
    fluxReconnectMinuteur = setTimeout(() => { fluxReconnectMinuteur = null; ouvrirFlux(); }, 2000);
  }
}

let refreshMinuteur = null;
function planifierRefresh() {
  if (refreshMinuteur) return;
  refreshMinuteur = setTimeout(() => { refreshMinuteur = null; rafraichir(true); }, 250);
}

function majFlux(texte, ok) {
  const p = $('#etat-flux');
  p.textContent = texte; p.classList.toggle('ko', !ok);
  $('#etat-flux-scene').textContent = 'dernière synchro ' + heure(new Date(M.derniereSynchro).toISOString());
  $('#etat-flux-scene').style.color = ok ? '#9db9d6' : '#ffb08a';
}

// -- interactions scène ------------------------------------------------------------------------------
function brancherScene() {
  const canvas = app.canvas;
  canvas.addEventListener('wheel', ev => {
    ev.preventDefault();
    camAnim = null;
    const rect = canvas.getBoundingClientRect();
    const sx = ev.clientX - rect.left, sy = ev.clientY - rect.top;
    const avant = versMonde(sx, sy);
    const facteur = Math.exp(-ev.deltaY * 0.0015);
    cam.z = Math.max(0.25, Math.min(3, cam.z * facteur));
    const apres = versMonde(sx, sy);
    cam.x += avant.x - apres.x; cam.y += avant.y - apres.y;
    appliquerCam();
  }, { passive: false });

  canvas.addEventListener('pointerdown', ev => {
    canvas.setPointerCapture(ev.pointerId);
    pointeurs.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (pointeurs.size === 1) dragDist = 0;
    if (pointeurs.size === 2) {
      const [a, b] = [...pointeurs.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), z: cam.z };
    }
  });
  canvas.addEventListener('pointermove', ev => {
    const p = pointeurs.get(ev.pointerId);
    if (!p) return;
    const dx = ev.clientX - p.x, dy = ev.clientY - p.y;
    p.x = ev.clientX; p.y = ev.clientY;
    if (pointeurs.size === 1) {
      dragDist += Math.hypot(dx, dy);
      cam.x -= dx / cam.z; cam.y -= dy / cam.z;
      appliquerCam();
    } else if (pointeurs.size === 2 && pinch) {
      const [a, b] = [...pointeurs.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      const rect = canvas.getBoundingClientRect();
      const cx = (a.x + b.x) / 2 - rect.left, cy = (a.y + b.y) / 2 - rect.top;
      const avant = versMonde(cx, cy);
      cam.z = Math.max(0.25, Math.min(3, pinch.z * (d / Math.max(10, pinch.d))));
      const apres = versMonde(cx, cy);
      cam.x += avant.x - apres.x; cam.y += avant.y - apres.y;
      dragDist += 20;
      appliquerCam();
    }
  });
  const fin = ev => { pointeurs.delete(ev.pointerId); if (pointeurs.size < 2) pinch = null; };
  canvas.addEventListener('pointerup', fin);
  canvas.addEventListener('pointercancel', fin);
}

function versMonde(sx, sy) {
  return { x: cam.x + (sx - app.screen.width / 2) / cam.z, y: cam.y + (sy - app.screen.height / 2) / cam.z };
}
function versEcran(wx, wy) {
  const rect = app.canvas.getBoundingClientRect();
  return { x: (wx - cam.x) * cam.z + app.screen.width / 2 + rect.left, y: (wy - cam.y) * cam.z + app.screen.height / 2 + rect.top };
}

// -- démarrage ----------------------------------------------------------------------------------------
async function demarrer() {
  const canvas = $('#canvas');
  await app.init({ canvas, background: '#071120', antialias: false, resolution: 2, autoDensity: true, resizeTo: $('#scene') });
  app.stage.on('destroyed', () => ArtAtelier.viderCache());   // les textures partagées vivent jusqu'à la fin de l'application
  await ArtAtelier.precharger();
  construireMonde();
  document.addEventListener('visibilitychange', reglerLecture);
  window.addEventListener('pagehide', arreterLecture);
  window.addEventListener('pageshow', reglerLecture);
  app.stage.on('destroyed', () => {
    arreterLecture();
    document.removeEventListener('visibilitychange', reglerLecture);
    window.removeEventListener('pagehide', arreterLecture);
    window.removeEventListener('pageshow', reglerLecture);
  });
  // Le panneau change la largeur de la scène sans redimensionner la fenêtre.
  const tailleScene = new ResizeObserver(() => { app.resize(); appliquerCam(); });
  tailleScene.observe($('#scene'));
  app.stage.on('destroyed', () => tailleScene.disconnect());
  appliquerCam();
  brancherScene();
  app.ticker.add(ticker => boucle(ticker.deltaMS));
  window.addEventListener('resize', () => { recadrageDemande = true; });
  window.addEventListener('online', () => { if (!M.flux && !enRelais) ouvrirFlux(); });

  $('#mode-demo').onclick = () => changerMonde('demo');
  $('#mode-reel').onclick = () => changerMonde('reel');
  $('#retour').onclick = () => vueGlobale(true);
  $('#z-plus').onclick = () => { camAnim = null; cam.z = Math.min(3, cam.z * 1.25); appliquerCam(); };
  $('#z-moins').onclick = () => { camAnim = null; cam.z = Math.max(0.25, cam.z / 1.25); appliquerCam(); };
  $('#p-fermer').onclick = () => { $('#panneau').classList.remove('ouvert'); M.selection = null; for (const [, o] of M.taches) o.halo.visible = false; };
  const board = $('#board');
  board.onchange = () => { M.board = board.value; changerMonde('reel'); };
  // Boards réellement lisibles sur cette installation (mêmes bases que la vue Kanban de Mission Control).
  let sante = { boards: [] };
  try { const hr = await fetch('/api/atelier/health', { cache: 'no-store' }); sante = await hr.json(); } catch (e) {}
  const boards = (sante && Array.isArray(sante.boards)) ? sante.boards : [];
  for (const b of boards) { const o = el('option', '', b); o.value = b; board.append(o); }
  if (!boards.includes(M.board)) M.board = boards[0] || 'gona';
  if (!boards.length) M.monde = 'demo';   // aucune base Kanban lisible : jamais de mode réel vide
  board.value = M.board;

  if (PARAMS.get('monde') === 'reel' && boards.length) M.monde = 'reel';
  if (window.AtelierB70) AtelierB70.mode(M.monde);
  vueGlobale(false);
  await rafraichir(true);
  if (enRelais) { ouvrirRelais(); majBoutons(); return; }
  if (M.monde === 'reel' && M.snap && M.snap.curseur) M.dernierEvent = Math.max(M.dernierEvent, M.snap.curseur);
  if (dims().w < 620) ouvrirProductionMobile();
  ouvrirFlux();
  majBoutons();
}

async function changerMonde(monde) {
  M.monde = monde;
  M.selection = null; M.salle = null; M.suivi = null; M.commande = null; M.dernierEvent = 0;
  if (window.AtelierB70) AtelierB70.mode(monde);
  $('#panneau').classList.remove('ouvert');
  majBoutons();
  const board = $('#board');
  if (monde === 'demo') { const o = [...board.options].find(x => x.value === 'gona'); if (o) board.value = 'gona'; }
  vueGlobale(false);
  await rafraichir(true);
  if (M.snap && typeof M.snap.curseur === 'number') M.dernierEvent = M.snap.curseur;
  if (dims().w < 620) ouvrirProductionMobile();
  ouvrirFlux();
}

function majBoutons() {
  reglerLecture();
  $('#mode-demo').setAttribute('aria-pressed', String(M.monde === 'demo'));
  $('#mode-reel').setAttribute('aria-pressed', String(M.monde === 'reel'));
}

// point d'entrée de test (CDP) : coordonnées écran d'un objet pour un clic réel
window.__atelier = {
  etat: M,
  art: ArtAtelier,
  coordsPoint(gx, gy) { const p = iso(gx, gy, 0); return versEcran(p.x, p.y - 4); },
  coordsEtiquette(zone) {
    const e = etiquettes[zone]; if (!e) return null;
    const b = e.getBounds(), rect = app.canvas.getBoundingClientRect();
    return { x: b.x + b.width / 2 + rect.left, y: b.y + b.height / 2 + rect.top };
  },
  coordsObjet(type, id) {
    if (type === 'zone') { const r = ROOMS[id]; const p = iso(r.x0 + 0.5, r.y1 - 0.5); return versEcran(p.x, p.y - 4); }
    if (type==='gona') return versEcran(gona.c.x,gona.c.y-25);
    const t = type==='tache' && (tachesParCle.get(id) || M.tachesListe.find(t=>!t.disparue && t.id===id));
    if (type==='etagere' || (t && !t.porteur)) {
      const o = etageres.get(t ? t.zone : id);
      return o ? versEcran(o.c.x,o.c.y-28) : null;
    }
    let o = type === 'agent' ? M.agents.get(id) : M.taches.get(t?.key);
    if (!o && type === 'agent') o = [...M.agents.values()].find(x => x.donnee && (x.donnee.id === id || x.donnee.nom === id));
    if (!o) return null;
    return versEcran(o.c.x, o.c.y - (type === 'agent' ? 20 : 12));
  },
  get cam() { return JSON.parse(JSON.stringify(cam)); },
  // -- coupe nocturne (refonte LBW, lot 1) : points de contrôle du contrôle ciblé ------------------
  enseignes() {
    return ZONES.map(zone => {
      const e = enseignes[zone];
      if (!e) return { zone, absente: true };
      const lb = e.cont.getLocalBounds();
      const x0 = e.cont.x + lb.x, y0 = e.cont.y + lb.y;
      const p1 = versEcran(x0, y0), p2 = versEcran(x0 + lb.width, y0 + lb.height);
      const ic = e.icone.getLocalBounds();
      return {
        zone, label: ROOMS[zone].label, nom: e.nom.text, compte: e.compte.text,
        boite: { x0: p1.x, y0: p1.y, x1: p2.x, y1: p2.y },
        centre: { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 },
        icone: ic.width > 0 && ic.height > 0,
        visible: e.cont.visible && e.cont.alpha > 0,
        couche: coucheEnseignes ? coucheEnseignes.zIndex : -1,
        salleMax: Math.max(...ZONES.map(z => salles[z] ? salles[z].cont.zIndex : -1)),
        rang: world ? world.children.indexOf(coucheEnseignes) : -1,
        rangSalleMax: world ? Math.max(...ZONES.map(z => world.children.indexOf(salles[z].cont))) : -1,
      };
    });
  },
  cadreGlobal() { return cadre(bboxSalles(ZONES), 0.94); },
  cadreSalle: cadrePiece,
  passages() {
    return COULOIRS.map((c, i) => {
      const cotes = [];
      for (const z of ZONES) {
        const r = ROOMS[z];
        const ox = Math.min(c.x1, r.x1) - Math.max(c.x0, r.x0);
        const oy = Math.min(c.y1, r.y1) - Math.max(c.y0, r.y0);
        const touche = (Math.abs(c.x0 - r.x1) < 0.02 && oy > 0.3) || (Math.abs(c.x1 - r.x0) < 0.02 && oy > 0.3)
          || (Math.abs(c.y0 - r.y1) < 0.02 && ox > 0.3) || (Math.abs(c.y1 - r.y0) < 0.02 && ox > 0.3);
        if (touche) cotes.push(z);
      }
      const longX = (c.x1 - c.x0) >= (c.y1 - c.y0);
      const cx = (c.x0 + c.x1) / 2, cy = (c.y0 + c.y1) / 2;
      const points = [];
      for (let k = 1; k <= 9; k++) {
        const t = k / 10;
        const gx = longX ? c.x0 + (c.x1 - c.x0) * t : cx;
        const gy = longX ? cy : c.y0 + (c.y1 - c.y0) * t;
        const p = iso(gx, gy, 0);
        points.push(versEcran(p.x, p.y));
      }
      return {
        index: i, de: cotes[0] || null, vers: cotes[1] || null,
        jointures: { de: cotes.length > 0, vers: cotes.length > 1 },
        fleches: flechesCouloir[i] || 0,
        boite: { x0: c.x0, y0: c.y0, x1: c.x1, y1: c.y1 }, points,
      };
    });
  },
  objets() {
    return { monde:M.monde, board:M.board, agents:M.agents.size, taches:M.taches.size,
      dynamiques:dyn ? dyn.children.length : 0, etageres:etageres.size,
      etageresParZone:Object.fromEntries([...etageres].map(([z,o])=>[z,Number(o.compteur.text)])) };
  },
  etageres() {
    return [...etageres].map(([zone,o])=>{
      // Hors panneau, rendre la même liste dans un fragment détaché.
      let liste = $('.dossiers[data-zone="'+zone+'"]');
      if (!liste) {
        liste = document.createDocumentFragment();
        remplirListe(liste,zone);
      }
      return { zone, compteurAffiche:Number(o.compteur.text), compteurLigne:Number(compteurs[zone].text.slice(2)),
        nbListe:liste.querySelectorAll('button.ligne').length, nbSource:dossiersSalle(zone).length };
    });
  },
  geometrie() {
    const mesurer = ({c},sprite) => {
      const {width:w,height:h} = c.hitArea;
      return {x:c.x,y:c.y,w:sprite.texture.width-2*ArtAtelier.MARGE,h:sprite.texture.height-2*ArtAtelier.MARGE,
        cible:[w,h],css:[w*cam.z,h*cam.z]};
    };
    return {
      gona:mesurer(gona,gona.personnage),
      agents:[...M.agents.values()].map(o=>({...mesurer(o,o.ordi),nom:o.etiquette.text,
        complet:o.etiquette.text===o.donnee.nom && o.plaque.width>=o.etiquette.width+16})),
      etageres:[...etageres].map(([zone,o])=>({...mesurer(o,o.g),zone,ancre:ROOMS[zone].etagere})),
      postes:postes.map(({x,y,sprite})=>({x,y,w:sprite.width-2*ArtAtelier.MARGE,h:sprite.height-2*ArtAtelier.MARGE})),
      portes:ZONES.flatMap(z=>Object.entries(ROOMS[z].porte).flatMap(([c,trou])=>
        ouvertures(trou).trous.map(([a,b])=>{
          const p=pointMur(z,c,a), q=pointMur(z,c,b);
          return {x:(p.x+q.x)/2,y:Math.max(p.y,q.y),w:Math.abs(p.x-q.x)+6,h:Math.abs(p.y-q.y)+(z==='production'?62:WALL)};
        }))),
      dossiers:[...M.taches.values()].map(o=>mesurer(o,o.g)),
    };
  },
  // salle technique B70 : état réel affiché (pour les contrôles source ↔ écran)
  b70() { return window.AtelierB70 ? AtelierB70.etat() : null; },
  coordsB70() { return window.AtelierB70 ? AtelierB70.boiteEcran() : null; },
  entrerB70() { entrerSalle('b70'); },
  zones: ZONES, rooms: ROOMS, couloirs: COULOIRS,
};

demarrer().catch(e => {
  document.body.insertAdjacent = null;
  const b = document.createElement('pre');
  b.style.cssText = 'position:fixed;inset:0;z-index:99;background:#200;color:#fdd;padding:16px;white-space:pre-wrap';
  b.textContent = 'Erreur de démarrage de la scène : ' + (e && e.stack || e);
  document.body.append(b);
});
