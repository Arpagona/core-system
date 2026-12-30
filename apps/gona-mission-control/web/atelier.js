'use strict';
/* L'Atelier V2 — scène 2D isométrique (PixiJS servi localement, aucun CDN).
   - Deux mondes : DÉMO (simulation locale, aucun agent réel) et RÉEL (Kanban Hermès, lecture +
     commandes par mécanismes Hermes).
   - Le serveur envoie un état initial (snapshot) puis des événements réels (SSE, curseur).
     Le client ignore tout événement déjà vu, reprend au curseur après reconnexion, et signale
     toute coupure de flux comme « données peut-être périmées ».
   - Zéro appel de modèle ici : uniquement des positions et des états reçus du serveur. */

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
const ROOMS = {
  reception: { x0: 0, y0: 8, x1: 4, y1: 11, label: 'Réception', couleur: 0x9abeff, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  production: { x0: 6, y0: 5, x1: 13, y1: 11, label: 'Production', couleur: 0x59e7f3, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: { ab: [[0.043, 0.186], [0.657, 0.8]], ad: [0.7, 0.867] } },
  atoi: { x0: 5, y0: 0, x1: 8, y1: 3, label: 'À toi', couleur: 0xffb564, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  reporte: { x0: 10, y0: 0, x1: 13, y1: 3, label: 'Reporté', couleur: 0xc5a6ff, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: {} },
  termine: { x0: 15, y0: 3, x1: 19, y1: 7, label: 'Terminé', couleur: 0x72e9b4, sol: PAL.ardoise, sol2: PAL.ardoiseSombre, murG: 0x4e6280, murD: 0x3c4f68, porte: { ad: [0.4, 0.65] } },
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
  [3.4, 4.2, 'buisson', 1], [3.2, 15.0, 'arbre', 1], [9.2, 13.0, 'buisson', 1],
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
  monde: PARAMS.get('monde') === 'reel' ? 'reel' : 'demo', board: 'gona', snap: null,
  taches: new Map(), agents: new Map(), tachesListe: [], agentsListe: [],
  dernierEvent: 0, flux: null, fluxEtat: '', fluxOk: true, derniereSynchro: 0, dernierSignal: 0,
  selection: null, salle: null, suivi: null, commande: null, chats: [], journalFlux: [], rattrapage: false,
  token: PARAMS.get('t') || localStorage.getItem('atelier-token') || '',
};
if (M.token) localStorage.setItem('atelier-token', M.token);

// -- Pixi -------------------------------------------------------------------------------------------
const app = new PIXI.Application();
let world, dyn, fond, decor, salles = {}, etiquettes = {}, hits = {}, enseignes = {}, compteurs = {}, coucheEnseignes = null;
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

// -- textures Canvas 2D partagées (contrat commun : ArtAtelier.sprite) -----------------------------
// Un seul cache par couple fini type/variante, jamais par tâche. Chaque appel rend une nouvelle
// instance (pivot bas-centre, marge transparente symétrique pour l'ombre). Canvas à 2×, dimensions
// logiques rétablies. Les enfants retirés se détruisent sans libérer la texture partagée ; le cache
// ne se vide qu'à la destruction de l'application.
const ArtAtelier = (() => {
  const RESOLUTION = 2;
  const MARGE = 6;                       // marge logique transparente autour du dessin (ombre au sol)
  const textures = new Map();            // cle "type|variante" -> PIXI.Texture
  const PEINTRES = {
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
      // 'standard' : plante en pot (feuilles vertes, pot terre cuite).
      return {
        largeur: 30, hauteur: 40,
        peindre(ctx, L, H) {
          ctx.fillStyle = 'rgba(0,0,0,0.3)';
          ctx.beginPath(); ctx.ellipse(L / 2, H + 1, 11, 4, 0, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = '#8a5a34'; ctx.beginPath(); ctx.moveTo(L / 2 - 8, H - 12); ctx.lineTo(L / 2 + 8, H - 12); ctx.lineTo(L / 2 + 6, H); ctx.lineTo(L / 2 - 6, H); ctx.closePath(); ctx.fill();
          ctx.fillStyle = '#bf7946'; ctx.fillRect(L / 2 - 9, H - 14, 18, 4);
          ctx.fillStyle = '#2b655c';
          for (const [dx, dy, rx, ry] of [[-7, -22, 6, 11], [7, -23, 6, 11], [0, -28, 6, 13]]) {
            ctx.beginPath(); ctx.ellipse(L / 2 + dx, H + dy, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
          }
        },
      };
    },
  };
  function texture(type, variante) {
    const cle = type + '|' + variante;
    if (textures.has(cle)) return textures.get(cle);
    const peintre = PEINTRES[type];
    if (!peintre) throw new Error('ArtAtelier : aucune texture déclarée pour le type « ' + type + ' »');
    const dessin = peintre(variante);
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.ceil((dessin.largeur + 2 * MARGE) * RESOLUTION));
    canvas.height = Math.max(1, Math.ceil((dessin.hauteur + 2 * MARGE) * RESOLUTION));
    const ctx = canvas.getContext('2d');
    ctx.scale(RESOLUTION, RESOLUTION);
    ctx.translate(MARGE, MARGE);
    dessin.peindre(ctx, dessin.largeur, dessin.hauteur);
    const source = new PIXI.CanvasSource({ resource: canvas, resolution: RESOLUTION });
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
  return { sprite, viderCache, tailleCache, MARGE, RESOLUTION };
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

function porte(g, zone, cote, t0, t1) {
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
    poly(g, [p0, p1, { x: p1.x, y: p1.y - WALL + 8 }, { x: p0.x, y: p0.y - WALL + 8 }], 0x5e7592);
  }
  for (const [p, s] of [[a, 1], [b, -1]]) {
    const q = { x: p.x + ux * ep * s, y: p.y + uy * ep * s };
    poly(g, [p, q, { x: q.x, y: q.y - WALL }, { x: p.x, y: p.y - WALL }], PAL.boisSombre);
  }
  const hL = WALL - 8;                            // hauteur libre sous le linteau
  poly(g, [{ x: a.x, y: a.y - hL }, { x: b.x, y: b.y - hL }, { x: b.x, y: b.y - WALL }, { x: a.x, y: a.y - WALL }], PAL.bois);
  trait(g, { x: a.x, y: a.y - WALL }, { x: b.x, y: b.y - WALL }, PAL.boisClair, 2, 0.9);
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
    for (const [gx, gy, dx, dy] of [[8.3, 6.2, 1, 0], [11.2, 6.2, 1, 0], [9.6, 10.3, -1, 0]]) {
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
    for (const [t0, t1] of segments) quadMur(murs, pointMur(zone, cote, t0), pointMur(zone, cote, t1), WALL, couleur);
    for (const [t0, t1] of trous) porte(murs, zone, cote, t0, t1);
    // fenêtres allumées (#FFD58B) sur les portions pleines du mur, jamais dans une ouverture
    for (const [t0, t1] of segments) {
      const nb = Math.floor((t1 - t0) / 0.26);
      for (let k = 0; k < nb; k++) fenetre(murs, zone, cote, t0 + (k + 0.5) * (t1 - t0) / nb, 0.16, 9, 21);
    }
  }
  cont.addChild(murs);

  const interieur = new PIXI.Graphics();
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

function dessinerInterieur(zone, g) {
  if (zone === 'production') {
    // quatre postes de travail (machines)
    const postes = [[7.7, 7.9], [9.1, 8.6], [10.5, 7.9], [11.9, 8.6]];
    for (const [px, py] of postes) {
      cube(g, px, py, 0.5, 0.42, 9, 0x2c6076, 0x1c4457, 0x163a4b);
      const e = iso(px + 0.25, py + 0.21, 12);
      g.rect(e.x - 6, e.y - 9, 12, 8).fill({ color: 0x7ff0ff, alpha: 0.85 });
    }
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

function construireMonde() {
  world = new PIXI.Container();
  world.sortableChildren = true;
  app.stage.addChild(world);
  construireFond();
  for (const z of ZONES) construireSalle(z);
  dyn = new PIXI.Container();
  dyn.sortableChildren = true;
  dyn.zIndex = 10;
  world.addChild(dyn);
  construireEnseignes();                 // dernier étage : les cinq enseignes restent lisibles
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
  camAnim = { t: 0, dur: duree || 0.7, x0: cam.x, y0: cam.y, z0: cam.z, x1: cible.x, y1: cible.y, z1: cible.z };
}
function vueGlobale(anime) {
  M.salle = null;
  majLieu();
  const c = cadre(bboxSalles(ZONES), 0.94);
  if (dims().w < 620) { c.z = Math.max(c.z, 0.5); const p = iso(9.5, 8, 0); c.x = p.x; c.y = p.y; }
  if (anime === false) { Object.assign(cam, c); appliquerCam(); } else animerCam(c, 0.7);
  dessinerPanneau();
}
function entrerSalle(zone) {
  M.salle = zone;
  M.selection = null;                       // entrer dans une pièce montre sa liste, pas la fiche précédente
  for (const [, o] of M.taches) o.halo.visible = false;
  majLieu();
  const c = cadre(bboxSalles([zone]), 0.82);
  animerCam(c, 0.75);
  $('#panneau').classList.add('ouvert');
  dessinerPanneau();   // la pièce montre son panneau (liste des dossiers, formulaire de réception)
}
function majLieu() {
  const r = M.salle ? ROOMS[M.salle] : null;
  const lieu = $('#lieu');
  if (r) {
    const n = M.tachesListe.filter(t => t.zone === M.salle && !t.disparue).length;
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
function creerObjetTache(t) {
  const c = new PIXI.Container();
  const g = new PIXI.Graphics();
  const teinte = TEINTE[t.zone] || 0x9abeff;
  cube(g, -0.26, -0.26, 0.52, 0.52, 14, teinte, 0x3a516b, 0x2c3f55);
  const reflet = g.rect(-9, -22, 18, 3).fill({ color: 0xffffff, alpha: 0.55 });
  c.addChild(g);
  const etiquette = new PIXI.Text({
    text: t.id, style: { fontFamily: 'ui-monospace, monospace', fontSize: 11, fill: '#eaf4ff', stroke: { color: 0x06101c, width: 3 } },
  });
  etiquette.anchor.set(0.5, 1);
  etiquette.position.set(0, -27);
  etiquette.eventMode = 'none';
  c.addChild(etiquette);
  const halo = new PIXI.Graphics();
  poly(halo, [iso(-0.5, -0.5), iso(0.5, -0.5), iso(0.5, 0.5), iso(-0.5, 0.5)], 0xffffff, 0);
  halo.visible = false;
  c.addChildAt(halo, 0);
  c.eventMode = 'static';
  c.cursor = 'pointer';
  c.hitArea = new PIXI.Rectangle(-26, -38, 52, 44);
  c.on('pointertap', () => { if (dragDist < 8) selectionner('tache', t.key); });
  const o = { c, g, etiquette, halo, gx: t.pos[0], gy: t.pos[1], phase: 0, type: 'tache', key: t.key, apparu: horloge };
  c.scale.set(0.4);
  return o;
}

function creerObjetAgent(a) {
  const c = new PIXI.Container();
  const ombre = new PIXI.Graphics();
  ombre.ellipse(0, 0, 13, 6).fill({ color: 0x000000, alpha: 0.35 });
  c.addChild(ombre);
  const couleur = [0x7fd6ff, 0xffc46b, 0x9df0c8, 0xd7a6ff, 0xff9d7a][Math.abs(hash(a.id)) % 5];
  const jambeG = new PIXI.Graphics();
  jambeG.rect(-5, -10, 4, 10).fill({ color: 0x22364d });
  const jambeD = new PIXI.Graphics();
  jambeD.rect(1, -10, 4, 10).fill({ color: 0x2c4460 });
  const buste = new PIXI.Container();
  const gb = new PIXI.Graphics();
  gb.rect(-7, -25, 14, 16).fill({ color: couleur });
  gb.rect(-7, -25, 14, 4).fill({ color: 0x0a1626, alpha: 0.35 });
  gb.circle(0, -30, 6).fill({ color: 0xf2c49b });
  gb.rect(-6, -37, 12, 5).fill({ color: 0x16324a });
  // pas de bras animés séparés : le buste porte l'outil (visible seulement au travail)
  const outil = new PIXI.Graphics();
  outil.rect(8, -22, 5, 7).fill({ color: 0xffe08a });
  outil.visible = false;
  buste.addChild(gb, outil);
  c.addChild(jambeG, jambeD, buste);
  const etiquette = new PIXI.Text({
    text: a.nom, style: { fontFamily: 'ui-monospace, monospace', fontSize: 10, fill: '#ffffff', align: 'center', stroke: { color: 0x06101c, width: 3 } },
  });
  etiquette.anchor.set(0.5, 1);
  etiquette.position.set(0, -41);
  etiquette.eventMode = 'none';
  c.addChild(etiquette);
  const bulle = new PIXI.Graphics();
  bulle.circle(11, -44, 4).fill({ color: 0xffc46b });
  bulle.visible = false;
  c.addChild(bulle);
  c.eventMode = 'static';
  c.cursor = 'pointer';
  c.hitArea = new PIXI.Rectangle(-18, -46, 36, 52);
  c.on('pointertap', () => { if (dragDist < 8) selectionner('agent', a.id); });
  const o = { c, ombre, jambeG, jambeD, buste, outil, etiquette, bulle, gx: a.pos[0], gy: a.pos[1], phase: 0, type: 'agent', key: a.id, bouge: false, etat: 'attente' };
  return o;
}

function hash(s) { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return h; }

function synchroniser() {
  const snap = M.snap; if (!snap) return;
  const vusT = new Set(), vusA = new Set();
  for (const a of snap.agents || []) {
    vusA.add(a.id);
    let o = M.agents.get(a.id);
    if (!o) { o = creerObjetAgent(a); M.agents.set(a.id, o); dyn.addChild(o.c); }
    o.donnee = a;
    const porte = (snap.taches || []).find(t => t.porteur === a.id && !t.disparue);
    // Thibaud 30/12/2026 : le nom du worker reste court (« DeepSeek ») — aucun id de carte rajouté autour.
    o.etiquette.text = a.nom;
    o.bulle.visible = !!a.consigne && a.consigne.etat === 'prise_en_compte';
    o.outil.visible = a.etat === 'travail';
    o.c.zIndex = 1000 + Math.round(iso(o.gx, o.gy).y);
  }
  for (const [id, o] of [...M.agents]) if (!vusA.has(id)) { dyn.removeChild(o.c); o.c.destroy({ children: true }); M.agents.delete(id); if (M.suivi === id) M.suivi = null; }

  for (const t of snap.taches || []) {
    if (t.disparue) continue;
    vusT.add(t.key);
    let o = M.taches.get(t.key);
    if (!o) { o = creerObjetTache(t); M.taches.set(t.key, o); dyn.addChild(o.c); }
    o.donnee = t;
    o.etiquette.text = t.id;
    const sel = M.selection && M.selection.type === 'tache' && M.selection.id === t.key;
    if (sel) {
      o.halo.clear();
      poly(o.halo, [iso(-0.62, -0.62), iso(0.62, -0.62), iso(0.62, 0.62), iso(-0.62, 0.62)], TEINTE[t.zone] || 0xffffff, 0.35);
      o.halo.poly([iso(-0.62, -0.62), iso(0.62, -0.62), iso(0.62, 0.62), iso(-0.62, 0.62)]).stroke({ width: 2, color: 0xffffff, alpha: 0.9 });
    }
    o.halo.visible = sel;
  }
  for (const [key, o] of [...M.taches]) {
    const t = M.tachesListe.find(x => x.key === key);
    if (!vusT.has(key) || (t && t.disparue)) {
      // expédition vers les archives : sortie de scène, aucun stock visuel
      dyn.removeChild(o.c); o.c.destroy({ children: true }); M.taches.delete(key);
      if (M.selection && M.selection.type === 'tache' && M.selection.id === key) { /* fiche conservée */ }
    }
  }
  for (const z of ZONES) {
    if (!compteurs[z]) continue;
    const n = M.tachesListe.filter(t => t.zone === z && !t.disparue).length;
    compteurs[z].text = '· ' + n;
  }
  majLieu();
}

// -- boucle ----------------------------------------------------------------------------------------
function boucle(deltaMS) {
  const dt = Math.min(0.1, deltaMS / 1000); horloge += dt;
  // Chien de garde du flux : sans ping ni événement depuis 30 s, le flux est déclaré coupé (données périmées).
  if (M.flux && M.dernierSignal && Date.now() - M.dernierSignal > 30000) { M.journalFlux.push([Date.now(), 'watchdog']); signalerCoupure(); }
  if (recadrageDemande) { recadrageDemande = false; recentrer(); appliquerCam(); }
  if (camAnim) {
    camAnim.t += dt;
    const k = Math.min(1, camAnim.t / camAnim.dur);
    const e = k < 0.5 ? 2 * k * k : 1 - 2 * (1 - k) * (1 - k);
    cam.x = camAnim.x0 + (camAnim.x1 - camAnim.x0) * e;
    cam.y = camAnim.y0 + (camAnim.y1 - camAnim.y0) * e;
    cam.z = camAnim.z0 + (camAnim.z1 - camAnim.z0) * e;
    if (k >= 1) camAnim = null;
    appliquerCam();
  }
  // agents : lissage de position vers la cible réelle
  for (const [id, o] of M.agents) {
    const a = o.donnee; if (!a) continue;
    const cible = a.pos || [o.gx, o.gy];
    const d = deplacer(o, cible[0], cible[1], dt, 2.9);
    o.bouge = d;
    o.etat = a.etat || 'attente';
    o.phase += dt * (o.bouge ? 11 : (o.etat === 'travail' ? 7 : 0));
    animerAgent(o);
    const p = iso(o.gx, o.gy, 0);
    o.c.position.set(p.x, p.y);
    o.c.zIndex = 1000 + Math.round(p.y);
    if (M.suivi === id && !camAnim) {
      cam.x += (p.x - cam.x) * Math.min(1, dt * 6);
      cam.y += ((p.y - 14) - cam.y) * Math.min(1, dt * 6);
      appliquerCam();
    }
  }
  // dossiers : suivent leur porteur, sinon leur position
  for (const [key, o] of M.taches) {
    const t = o.donnee; if (!t) continue;
    const sel = M.selection && M.selection.type === 'tache' && M.selection.id === key;
    let procheAgent = false;
    for (const [, ag] of M.agents) {
      if (Math.hypot(ag.gx - o.gx, ag.gy - o.gy) < 0.9) { procheAgent = true; break; }
    }
    o.etiquette.visible = !t.porteur && (sel || ((M.salle === t.zone || M.taches.size <= 6) && !procheAgent));
    let cible = t.pos;
    if (t.porteur && M.agents.has(t.porteur)) { const a = M.agents.get(t.porteur); cible = [a.gx, a.gy]; }
    deplacer(o, cible[0], cible[1], dt, 3.2);
    const p = iso(o.gx, o.gy, t.porteur ? 12 : 0);
    o.c.position.set(p.x, p.y);
    o.c.zIndex = 1000 + Math.round(p.y) + (t.porteur ? 2 : 0);
    const e = Math.min(1, o.c.scale.x + dt * 4);
    o.c.scale.set(e);
  }
}

function deplacer(o, tx, ty, dt, vitesse) {
  const dx = tx - o.gx, dy = ty - o.gy;
  const dist = Math.hypot(dx, dy);
  if (dist < 0.01) { o.gx = tx; o.gy = ty; return false; }
  const pas = Math.min(dist, vitesse * dt);
  o.gx += (dx / dist) * pas; o.gy += (dy / dist) * pas;
  return dist > 0.06;
}

function animerAgent(o) {
  const p = o.phase;
  if (o.bouge) {
    o.jambeG.y = -Math.max(0, Math.sin(p)) * 3;
    o.jambeD.y = -Math.max(0, -Math.sin(p)) * 3;
    o.buste.y = -Math.abs(Math.sin(p)) * 1.2;
  } else if (o.etat === 'travail') {
    o.jambeG.y = 0; o.jambeD.y = 0;
    o.buste.y = -Math.abs(Math.sin(p)) * 2;
  } else {
    // attente : aucune animation de travail
    o.jambeG.y = 0; o.jambeD.y = 0; o.buste.y = 0;
  }
}

// -- sélection et panneau ----------------------------------------------------------------------------
function ouvrirProductionMobile() {
  M.salle = 'production';
  camAnim = null;
  Object.assign(cam, cadre(bboxSalles(['production']), 0.82));
  appliquerCam(); majLieu();
}

function recentrer() {
  if (M.salle) animerCam(cadre(bboxSalles([M.salle]), 0.82), 0.4);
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
  c.append(el('p', 'vide', 'Clique un dossier ou un agent dans la scène, ou entre dans une pièce.'));
  $('#p-titre').textContent = 'Sélection';
}

function dessinerPanneau() {
  const c = $('#p-corps');
  if (!M.snap) return;
  if (M.salle === 'reception' && !M.selection) return panneauReception();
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
  const c = $('#p-corps'); c.replaceChildren();
  const taches = M.tachesListe.filter(t => t.zone === zone && !t.disparue);
  const nb = taches.length;
  c.append(el('p', 'note', ROOMS[zone].label + ' — ' + nb + ' dossier' + (nb > 1 ? 's' : '') + ' dans cette pièce.'));
  if (zone === 'reception') {
    c.append(formulaireOrdre());
  }
  if (zone === 'atoi' && M.monde === 'reel') {
    c.append(el('p', 'note', 'La décision humaine se prend dans l’onglet « À toi » de Mission Control.'));
  }
  if (nb) {
    c.append(el('h3', '', 'Dossiers ici'));
    for (const t of taches.slice(0, 40)) {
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
  c.append(ligne('Tâche associée', a.tache || 'aucune'));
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
  c.append(zone);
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

function panneauReception() {
  $('#p-titre').textContent = 'Réception';
  const c = $('#p-corps'); c.replaceChildren();
  c.append(el('p', 'note', M.monde === 'demo'
    ? 'Bureau de réception (démonstration) : un ordre créé ici arrive dans la scène, sans agent réel.'
    : 'Bureau de réception : créer un ordre de fabrication écrit une vraie carte Kanban. Le répartiteur lancera ensuite un agent réel.'));
  c.append(formulaireOrdre());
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
async function rafraichir(force) {
  const u = new URL('/api/atelier/snapshot', location.origin);
  u.searchParams.set('monde', M.monde); u.searchParams.set('board', M.board);
  try {
    const r = await fetch(u, { cache: 'no-store' });
    const d = await r.json();
    if (!d.ok) throw new Error(d.erreur || ('HTTP ' + r.status));
    appliquerSnapshot(d);
    // un instantané réussi rétablit le bandeau d'état du flux (jamais l'inverse)
    if (M.fluxOk) majFlux(M.rattrapage ? 'flux connecté — rattrapage effectué jusqu’au curseur ' + M.dernierEvent : 'flux connecté', true);
  } catch (e) {
    if (!M.fluxOk) majFlux('flux interrompu — données peut-être périmées (dernière synchro ' + heure(new Date(M.derniereSynchro).toISOString()) + ')', false);
    else majFlux('instantané indisponible — ' + e.message, false);
  }
}

function appliquerSnapshot(d) {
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
  if (!M.selection && !M.salle && M.monde === 'reel' && d.info && d.info.vedette) {
    M.selection = { type: 'tache', id: d.info.vedette };
    $('#panneau').classList.add('ouvert');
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
  construireMonde();
  appliquerCam();
  brancherScene();
  app.ticker.add(ticker => boucle(ticker.deltaMS));
  window.addEventListener('resize', () => { recadrageDemande = true; });
  window.addEventListener('online', () => { if (!M.flux) ouvrirFlux(); });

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
  vueGlobale(false);
  await rafraichir(true);
  if (M.monde === 'reel' && M.snap && M.snap.curseur) M.dernierEvent = Math.max(M.dernierEvent, M.snap.curseur);
  if (dims().w < 620) ouvrirProductionMobile();
  ouvrirFlux();
  majBoutons();
}

async function changerMonde(monde) {
  M.monde = monde;
  M.selection = null; M.salle = null; M.suivi = null; M.commande = null; M.dernierEvent = 0;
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
    let o = type === 'agent' ? M.agents.get(id) : M.taches.get(id);
    if (!o && type === 'agent') o = [...M.agents.values()].find(x => x.donnee && (x.donnee.id === id || x.donnee.nom === id));
    if (!o && type === 'tache') o = [...M.taches.values()].find(x => x.donnee && x.donnee.id === id);
    if (!o) return null;
    const p = iso(o.gx, o.gy, 0);
    return versEcran(p.x, p.y - (type === 'agent' ? 22 : 10));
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
  cadreGlobal() {
    const c = cadre(bboxSalles(ZONES), 0.94);
    if (dims().w < 620) { c.z = Math.max(c.z, 0.5); const p = iso(9.5, 8, 0); c.x = p.x; c.y = p.y; }
    return c;
  },
  cadreSalle(zone) { return cadre(bboxSalles([zone]), 0.82); },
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
    return { monde: M.monde, board: M.board, agents: M.agents.size, taches: M.taches.size, dynamiques: dyn ? dyn.children.length : 0 };
  },
  zones: ZONES, rooms: ROOMS, couloirs: COULOIRS,
};

demarrer().catch(e => {
  document.body.insertAdjacent = null;
  const b = document.createElement('pre');
  b.style.cssText = 'position:fixed;inset:0;z-index:99;background:#200;color:#fdd;padding:16px;white-space:pre-wrap';
  b.textContent = 'Erreur de démarrage de la scène : ' + (e && e.stack || e);
  document.body.append(b);
});
