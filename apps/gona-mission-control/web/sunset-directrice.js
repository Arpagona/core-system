// SUNSET-PROD-01 · sculpture procédurale. Repère de travail en mm, regard sur +Z.
// Aucun chargement d'asset. Les surfaces d'une même articulation sont regroupées
// par finition, y compris les mèches et les détails du visage.
const { abs, sin, cos, sqrt, exp, PI } = Math;
const tour = 2 * PI;
const borne = x => Math.max(0, Math.min(1, x));
const melange = (a, b, t) => a + (b - a) * t;
const doux = t => borne(t) ** 2 * (3 - 2 * borne(t));
const bosse = (x, y = 0) => exp(-x * x - y * y);

// Catmull-Rom sur des sections de dimensions quelconques (position, rayons…).
function courbe(points, t) {
  const fin = points.length - 1, f = borne(t) * fin, i = Math.floor(f), u = f - i;
  const a = points[Math.max(0, i - 1)], b = points[i];
  const c = points[Math.min(fin, i + 1)], d = points[Math.min(fin, i + 2)];
  return b.map((v, k) => {
    const m = (c[k] - a[k]) * .5, n = (d[k] - v) * .5;
    return melange(v, c[k], doux(u)) + u * (1 - u) * (m * (1 - u) - n * u);
  });
}

// Sections repérées par hauteur, avec tangentes tenant compte de leur espacement.
function profil(sections, y) {
  let i = 1;
  while (i < sections.length - 1 && y > sections[i][0]) i++;
  const b = sections[i - 1], c = sections[i], h = c[0] - b[0];
  const a = sections[Math.max(0, i - 2)], d = sections[Math.min(i + 1, sections.length - 1)];
  const u = borne((y - b[0]) / h);
  return b.slice(1).map((v, j) => {
    const k = j + 1;
    const m = (c[k] - a[k]) / (c[0] - a[0]), n = (d[k] - v) / (d[0] - b[0]);
    return melange(v, c[k], doux(u)) + h * u * (1 - u) * ((1 - u) * m - u * n);
  });
}

function atelier(T) {
  const teinte = hex => new T.Color(hex);
  function pivot(parent, nom, x, y, z) {
    const p = new T.Group();
    p.name = nom;
    p.position.set(x, y, z);
    parent.add(p);
    return p;
  }

  // Chaque échantillon renvoie [x,y,z,couleur,u?,v?]. La seconde pose est
  // calculée une seule fois. Three interpole positions et normales sur le GPU.
  function lot(parent, nom, matiere, mouvement) {
    const sommets = [], cible = [], couleurs = [], uv = [], indices = [];
    function grille(nx, ny, point, boucle = false) {
      const pas = boucle ? nx : nx + 1, debut = sommets.length / 3;
      for (let j = 0; j <= ny; j++) {
        for (let i = 0; i < pas; i++) {
          const u = i / nx, v = j / ny;
          const [x, y, z, c, s, t] = point(u, v, 0);
          sommets.push(x, y, z);
          couleurs.push(c.r, c.g, c.b);
          if (s !== undefined) uv.push(s, t);
          if (mouvement) {
            const p = point(u, v, 1);
            cible.push(p[0], p[1], p[2]);
          }
          if (i < nx && j < ny) {
            const a = debut + j * pas + i, b = debut + j * pas + (i + 1) % pas;
            indices.push(a, b, a + pas, b, b + pas, a + pas);
          }
        }
      }
    }

    // Fuseau passant par des sections [x,y,z,demi-largeur,demi-profondeur].
    function fuseau(sections, couleur, nx = 20, ny = sections.length * 2) {
      grille(nx, ny, (u, v) => {
        const [x, y, z, rx, rz] = courbe(sections, v);
        return [x + rx * sin(tour * u), y, z + rz * cos(tour * u), couleur];
      }, true);
    }
    function ovale(x, y, z, rx, ry, rz, couleur, nx = 14, ny = 9) {
      grille(nx, ny, (u, v) => {
        const r = sin(PI * v);
        return [x + rx * r * sin(tour * u), y - ry * cos(PI * v), z + rz * r * cos(tour * u), couleur];
      }, true);
    }
    function terminer() {
      const geo = new T.BufferGeometry();
      geo.setIndex(indices);
      geo.setAttribute('position', new T.Float32BufferAttribute(sommets, 3));
      geo.setAttribute('color', new T.Float32BufferAttribute(couleurs, 3));
      if (uv.length) geo.setAttribute('uv', new T.Float32BufferAttribute(uv, 2));
      geo.computeVertexNormals();
      if (mouvement) {
        const pose = new T.BufferGeometry();
        pose.setIndex(geo.index);
        pose.setAttribute('position', new T.Float32BufferAttribute(cible, 3));
        pose.computeVertexNormals();
        pose.attributes.position.name = mouvement;
        geo.morphAttributes.position = [pose.attributes.position];
        geo.morphAttributes.normal = [pose.attributes.normal];
      }
      const mesh = new T.Mesh(geo, matiere);
      mesh.name = nom;
      mesh.userData.id = 'gona';
      mesh.userData.emissive = matiere.emissive.clone();
      mesh.castShadow = !mouvement;
      parent.add(mesh);
      return mesh;
    }
    return { grille, fuseau, ovale, terminer };
  }
  return { lot, pivot, teinte };
}

// Hauteur relative aux yeux, demi-largeur, avant et arrière du crâne.
const crane = [
  [-111, 1, 62, 60], [-108, 16, 76, 35], [-102, 27, 82, 10],
  [-90, 43, 84, -19], [-73, 56, 86, -48], [-52, 65, 87, -77],
  [-28, 73, 85, -94], [-12, 75, 84, -100], [3, 74, 84, -104],
  [21, 75, 87, -106], [48, 74, 84, -101], [70, 69, 74, -91],
  [90, 57, 55, -78], [108, 34, 30, -55], [116, 1, -8, -10]
];

// Relief continu du front jusqu'au menton, nez inclus. La même surface
// sert d'appui aux lèvres, aux paupières, aux sourcils et aux taches de rousseur.
function relief(x, y, section = profil(crane, y)) {
  const [r, avant, arriere] = section, a = abs(x), q = Math.min(1, a / r);
  const base = (avant - arriere) * .5;
  const z = avant - base * (1 - sqrt(1 - q * q)) * (.63 + .37 * q * q);
  const pommette = bosse((a - 41) / 22, (y + 22) / 19);
  const orbite = bosse((a - 32) / 20, (y - 1) / 12);
  const arcade = bosse((a - 30) / 25, (y - 15) / 9);
  const arete = (6 * bosse((y - 1) / 18) + 15 * bosse((y + 21) / 17)) * bosse(x / 8.5);
  const pointe = 15 * bosse(x / 10, (y + 32) / 8.4) + 4 * bosse(x / 4, (y + 39) / 5);
  const aile = 9 * bosse((a - 10) / 5.4, (y + 36) / 5);
  const levre = 4 * bosse(x / 23, (y + 59) / 14) + 1.4 * bosse((a - 4) / 2.4, (y + 48) / 7);
  const menton = 3.8 * bosse(x / 21, (y + 91) / 10) - 2 * bosse(x / 15, (y + 77) / 5);
  return z + (1 - doux((q - .78) / .22)) *
    (6 * pommette - 5.2 * orbite + 3 * arcade + arete + pointe + aile + levre + menton);
}

function visage({ lot, teinte }, tete, mats) {
  const peau = lot(tete, 'Visage · mandibule', mats.peau, 'ouverture');
  const carnation = teinte(0xffc7aa), blush = teinte(0xf18179), ombre = teinte(0xa34b46);
  const fard = teinte(0x924759);
  // Densité concentrée sur la partie antérieure et le bas du visage.
  peau.grille(104, 88, (u, v, m) => {
    const y = v < .7 ? -111 + 184 * v : 17.8 + (v - .7) * 98.2 / .3;
    const section = profil(crane, y), [r, avant, arriere] = section;
    const phase = (u - .5) * tour;
    const angle = phase - .66 * sin(phase), devant = abs(angle) <= PI / 2;
    const x = r * sin(angle), a = abs(x);
    const z = devant ? relief(x, y, section) : (avant + arriere + (avant - arriere) * cos(angle)) / 2;
    const c = carnation.clone().lerp(ombre, .32 * doux((a - 51) / 23) + .28 * doux((y - 42) / 30));
    if (devant) {
      c.lerp(blush, .47 * bosse((a - 44) / 20, (y + 28) / 14) + .32 * bosse(x / 14, (y + 34) / 11));
      c.lerp(fard, .59 * bosse((a - 34) / 22, (y - 6) / 9) + .17 * bosse((a - 30) / 21, (y + 7) / 5));
      c.lerp(ombre, .48 * bosse(x / 15, (y + 41) / 3.7) + .33 * bosse(x / 18, (y + 74) / 5));
      c.lerp(blush, .42 * bosse(x / 25, (y + 61) / 10));
    }
    const machoire = m * doux((-y - 48) / 40) * doux((z + 32) / 85);
    return [x, y - 10 * machoire, z - 2.5 * machoire, c];
  }, true);
  const details = lot(tete, 'Grain de peau et oreilles', mats.details);
  const or = lot(tete, 'Pendants', mats.or);
  for (const s of [-1, 1]) {
    details.ovale(s * 73, -19, 0, 10, 25, 13, teinte(0xe89780));
    details.ovale(s * 77, -18, 6, 6, 16, 8, teinte(0xba6357));
    or.ovale(s * 77, -39, 10, 3, 3, 3, teinte(0xffdb91));
    or.fuseau([[s * 77,-58,10,0,0],[s * 77,-51,10,3.8,3],[s * 77,-41,10,0,0]], teinte(0xffca74), 6, 2);
    details.grille(16, 4, (u, v) => {
      const x = s * (8.4 + 4.1 * cos(tour * u) * v);
      const y = -39.1 + (1.45 * sin(tour * u) + .76 * cos(tour * u)) * v;
      return [x, y, relief(x, y) + .38, teinte(0x602630).lerp(ombre, v ** 3)];
    }, true);
  }
  // Motif fixe, sans aléa d'une instance à l'autre.
  for (let i = 1; i <= 48; i++) {
    const x = 54 * sin(i * 35.1), y = -16 - abs(x) * .14 + 6 * sin(i * 7.3);
    const r = .28 + .51 * (sin(i * 11) + 1) / 2;
    details.ovale(x, y, relief(x, y) + .18, r, r * .8, .26, teinte(0xd38c70), 5, 2);
  }
  details.terminer();
  or.terminer();
  return peau.terminer();
}

function bouche({ lot, teinte }, tete, mats) {
  const levres = lot(tete, 'Lèvres · arc de Cupidon', mats.levres, 'ouverture');
  const interieur = lot(tete, 'Bouche · arcades', mats.details, 'ouverture');
  const bordeaux = teinte(0x672035), rose = teinte(0xd95867), reflet = teinte(0xff9590);
  // Deux ourlets indépendants autour de la même commissure. Une largeur
  // constante de joint sombre subsiste au repos, sans dents apparentes.
  function contour(u, m) {
    const t = u * 2 - 1, a = abs(t), x = (26 - m * 3.5) * t, r = 1 - t * t;
    const ligne = -61 + 3.45 * t * t - .53 * cos(tour * t) * r + .68 * t;
    const haut = ligne + (1.45 * m + .32) * r;
    const bas = ligne - (10.4 * m + .55) * r ** .8 + m * .72 * cos(tour * t) * r;
    return { x, a, r, haut, bas, z: relief(x, ligne) + 1.24 * m * r };
  }
  interieur.grille(40, 4, (u, v, m) => {
    const { x, r, haut, bas, z } = contour(u, m);
    return [x, melange(bas, haut, v), z + .8 + .6 * r, teinte(0x381524).lerp(bordeaux, (1 - v) ** 3)];
  });
  interieur.grille(36, 3, (u, v, m) => {
    const { x, r, haut, z } = contour(.12 + .76 * u, m);
    return [x, haut - m * (1 - v) * (3.9 * r - .47 * cos(tour * x / 24) + .21 * cos(x * .75)), z + .66 + .61 * r + .95 * m,
      teinte(0xffe6cf).lerp(teinte(0xab625d), .6 * v + .26 * (1 - r))];
  });
  for (const dessus of [false, true]) {
    levres.grille(48, 9, (u, v, m) => {
      const { x, a, r, haut, bas, z } = contour(u, m);
      const arc = 5.3 + 1.6 * bosse((a - .29) / .23) - .74 * bosse(a / .16);
      const y = dessus ? haut + arc * r * v : bas - 7.3 * r * v;
      const bombement = (dessus ? 3.4 : 4.7) * sin(PI * v) + 2.4 * (1 - v);
      const c = rose.clone().lerp(bordeaux, .66 * (1 - v) ** 4 + .24 * a + (dessus ? .16 : 0));
      if (!dessus) c.lerp(reflet, .67 * bosse((v - .45) / .21, (x + 4) / 12));
      const base = melange(z, relief(x, y + (dessus ? 0 : m * 8)) - (dessus ? 0 : 1.7 * m), v);
      return [x, y, base + .95 + r * bombement, c];
    });
  }
  return [levres.terminer(), interieur.terminer()];
}

// Carte commune des deux yeux, en coordonnées millimétriques. Le limbe,
// les fibres radiales et les reflets restent solidaires lors des saccades.
function iris(T) {
  const w = 384, h = 192, pixels = new Uint8Array(w * h * 4);
  const c = new T.Color(), blanc = new T.Color(0xfffaf3), limbe = new T.Color(0x142932);
  const jade = new T.Color(0x599a86), argent = new T.Color(0xa6c8bc), ambre = new T.Color(0xc99c5a);
  const pupille = new T.Color(0x0a101d);
  for (let j = 0; j < h; j++) {
    for (let i = 0; i < w; i++) {
      const x = (i + .5) / 8 - 24, y = (j + .5) / 8 - 12;
      const r = Math.hypot(x, y), a = Math.atan2(y, x);
      c.copy(blanc);
      if (r < 7.7) {
        const fibre = sin(73 * a + r) + .6 * sin(121 * a - r) + .4 * cos(39 * a);
        c.copy(jade).lerp(argent, .47 - .05 * y + .14 * fibre);
        c.lerp(ambre, .5 * bosse((r - 3.9 - .22 * fibre) / .64));
        c.multiplyScalar(.52 + .16 * fibre - .05 * y);
        c.lerp(limbe, doux((r - 5.85) / 1.24)).lerp(blanc, doux((r - 7.38) / .32));
        c.lerp(pupille, doux((3.86 - r) / .4));
        c.lerp(blanc, doux((1.56 - Math.hypot(x + 2.45, y - 2.52)) / .34));
        c.lerp(blanc, .92 * doux((.71 - Math.hypot(x - 2.47, y + 2.05)) / .27));
      }
      c.convertLinearToSRGB();
      const p = 4 * (j * w + i);
      pixels[p] = 255 * c.r;
      pixels[p + 1] = 255 * c.g;
      pixels[p + 2] = 255 * c.b;
      pixels[p + 3] = 255;
    }
  }
  const carte = new T.DataTexture(pixels, w, h);
  carte.colorSpace = T.SRGBColorSpace;
  carte.magFilter = T.LinearFilter;
  carte.minFilter = T.LinearMipmapLinearFilter;
  carte.generateMipmaps = true;
  carte.needsUpdate = true;
  return carte;
}

function regard({ lot, teinte, pivot }, tete, mats) {
  const yeux = lot(tete, 'Yeux · gris-vert', mats.oeil);
  const voiles = lot(tete, 'Paupières', mats.peau, 'clignement');
  const cils = lot(tete, 'Cils', mats.details, 'clignement');
  const sourcils = [];
  for (const s of [-1, 1]) {
    const racine = pivot(tete, 'Arcade', s * 31, 18, 0);
    const poils = lot(racine, 'Sourcil', mats.details);
    poils.grille(32, 5, (u, v) => {
      const x = s * (12 + 45 * u);
      const ligne = 14.4 + 8.6 * sin(PI * u * .91) - 3.2 * u ** 4 + s * .65;
      const y = ligne + (v - .5) * 5.4 * (1 - u ** 2) * (.58 + .42 * doux(u * 6));
      const c = teinte(0x572728).lerp(teinte(0xaa5a40), .44 * v + .44 * (1 - u) ** 9);
      return [x - s * 31, y - 18, relief(x, y) + 1 + .66 * sin(PI * v), c];
    });
    poils.terminer();
    sourcils.push(racine);

    function amande(u) {
      const x = s * (15 + 34 * u), arche = sin(PI * u) ** .72;
      const axe = -1.85 + 3.8 * u;
      return { x, haut: axe + 6.45 * arche, bas: axe - 5.08 * arche, arche };
    }
    function cornee(x, y) {
      return relief(x, y) + .85 + 5.2 * bosse((abs(x) - 32) / 14, y / 12);
    }
    yeux.grille(36, 10, (u, v) => {
      const { x, haut, bas } = amande(u), y = melange(bas, haut, v);
      const c = teinte(0xfff8f2).lerp(teinte(0xbe7870), .76 * (2 * u - 1) ** 4);
      c.multiplyScalar(1 - .52 * v ** 5);
      return [x, y, cornee(x, y), c, .5 + (x - s * 31.2) / 48, .5 + (y - .92) / 24];
    });
    for (const dessus of [false, true]) {
      function bord(u, m) {
        const { x, haut, bas, arche } = amande(u);
        const y = melange(dessus ? haut : bas, bas + .23 * (haut - bas), m);
        return { x, y, arche };
      }
      voiles.grille(36, 8, (u, v, m) => {
        const { x, y, arche } = bord(u, m);
        const hauteur = y + (dessus ? 8.4 : -5.3) * v * arche;
        const c = teinte(dessus ? 0xad4743 : 0xe89984).lerp(teinte(0xffc7aa), .65 * v + .08);
        if (dessus) c.lerp(teinte(0x903d3d), .42 * bosse((v - .72) / .14));
        const z = melange(cornee(x, hauteur) + .55, relief(x, hauteur) - .45, v ** 2);
        // À la fermeture la paupière doit recouvrir toute la cornée.
        const ferme = melange(cornee(x, y + (dessus ? 19 : -8) * v * arche) + .65,
          relief(x, y + (dessus ? 19 : -8) * v * arche) - .35, doux((v - .64) / .36));
        return [x, hauteur + m * (dessus ? 10.6 : -2.7) * v * arche, melange(z, ferme, m), c];
      });
      cils.grille(36, 2, (u, v, m) => {
        const { x, y, arche } = bord(u, m);
        const largeur = dessus ? (1.14 + 2.15 * u) * arche : -(.36 + .78 * u) * arche;
        return [x, y + largeur * (v - .34), cornee(x, y + largeur * (v - .34)) + 1.45 + v * arche,
          teinte(dessus ? 0x321720 : 0x8c4640)];
      });
    }
    cils.grille(16, 2, (u, v, m) => {
      const { x, haut: y } = amande(1);
      const px = x + s * (7.5 * u - 3.5);
      const py = y + 4.8 * u + (2.76 - 4.1 * m + 2.1 * (v - .48)) * (1 - u);
      return [px, py, cornee(px, py) + 1.53, teinte(0x341923)];
    });
  }
  yeux.terminer();
  return { paupieres: [voiles.terminer(), cils.terminer()], sourcils };
}

function coiffure(T, { lot, teinte }, tete, mats) {
  const cheveux = lot(tete, 'Argent · demi-attache', mats.cheveux);
  const fond = teinte(0x515161), perle = teinte(0xc8c8d1), argent = teinte(0xfff8ed);
  // Calotte sous les mèches. L'implantation descend en pointe aux tempes.
  cheveux.grille(56, 19, (u, v) => {
    const a = u * tour;
    const bord = 1.89 - .88 * cos(a) + .085 * cos(4 * a + .6);
    const b = bord * (1 - v);
    return [85 * sin(a) * sin(b), 16 + 115 * cos(b), -11 + 109 * cos(a) * sin(b), fond];
  }, true);

  // Rubans volumétriques. Le repère transversal suit la tangente et la
  // normale de la tête, ou une direction fixe pour les longueurs flottantes.
  function meche(points, ton, normale, n = 14) {
    const pas = points.length * 2 + 2;
    let centre, large, epais;
    const phase = points[0][0] * .7 + points[0][2];
    cheveux.grille(n, pas, (u, v) => {
      if (u === 0) {
        const [x, y, z, w, h] = courbe(points, v);
        centre = new T.Vector3(x, y, z);
        const dir = new T.Vector3().fromArray(courbe(points, v + .005))
          .sub(new T.Vector3().fromArray(courbe(points, v - .005))).normalize();
        const dehors = normale || new T.Vector3(x, y - 10, z + 10);
        large = new T.Vector3().crossVectors(dir, dehors).normalize();
        epais = new T.Vector3().crossVectors(large, dir).multiplyScalar(h);
        large.multiplyScalar(w);
      }
      const a = tour * u + .12 * sin(7 * v + phase);
      const rainure = cos(6 * a + .5 * sin(8 * v)) + .5 * sin(9 * a + phase);
      const p = centre.clone().addScaledVector(large, sin(a)).addScaledVector(epais, cos(a) * (1 + .044 * rainure));
      const lueur = bosse((v - .38 - .09 * cos(phase + a)) / .17);
      const c = fond.clone().lerp(perle, borne(ton + .21 * cos(a) + .18 * rainure - .28 * v ** 3));
      c.lerp(argent, (.09 + .46 * lueur) * borne(.48 + .42 * rainure) * ton);
      return [p.x, p.y, p.z, c];
    }, true);
  }
  const face = new T.Vector3(0, 0, 1), dos = new T.Vector3(0, 0, -1);
  // Départ des mèches le long de la raie, de l'implantation à la couronne.
  for (const s of [-1, 1]) {
    cheveux.grille(24, 28, (u, v) => {
      const a = 1.04 - 1.63 * v - .36 * u * u;
      const b = (s * .97 * u - .155 + .13 * v);
      const vague = sin(27 * v + 3 * u) + .38 * sin(63 * v + u);
      const r = 1 + .071 * sin(PI * u) + .013 * vague;
      const c = fond.clone().lerp(perle, (.61 + .22 * vague) * doux(u * 7));
      return [88 * sin(b), 16 + 119 * r * cos(b) * cos(a), -10 + 114 * r * cos(b) * sin(a), c];
    });
  }
  // Masse souple dans le dos, puis longueurs en S à pointes décalées.
  cheveux.fuseau([[0,-292,-99,1,1],[0,-247,-99,76,29],[0,-160,-87,101,43],
    [0,-57,-68,88,58],[0,20,-66,78,50],[0,97,-55,2,2]], fond, 28, 18);
  for (let i = -4; i <= 4; i++) {
    const x = i * 22, z = -131 + .003 * x * x, d = sin(4 * i);
    meche([[x * .49,39,-90,12,8],[x * .72,-61,z + 8,25,17],[x,-143,z,22,18],
      [x + 9 * d,-215,z - 11,21,14],[x - 6,-278 + i * i * 2,z,12,8],
      [x + 18 * d,-329 + i * i * 2 + 19 * d,z + 19,0,0]], .52 + .16 * d, dos);
  }
  for (const s of [-1, 1]) {
    // De la raie décentrée vers la barrette, en recouvrant la couche précédente.
    for (let i = 4; i >= 0; i--) {
      const t = i / 4, a = 1.08 - 1.45 * t;
      meche([
        [-15 + 6 * t, 12 + 114 * cos(a), -11 + 100 * sin(a), 13, 5],
        [s * 28 - 11, 92 + 35 * t, 74 - 114 * t, 24, 13],
        [s * (59 - 11 * t), 79 + 29 * t, 55 - 127 * t, 24, 15],
        [s * (79 - 20 * t), 45 + 32 * t, 28 - 117 * t, 24, 13],
        [s * (81 - 29 * t), 13 + 19 * t, -21 - 76 * t, 22, 12],
        [s * (56 - 21 * t), -27 + 22 * t, -89 - 25 * t, 20, 12],
        [s * 8,-63,-130,9,7]
      ], .81 - .08 * i, null, 18);
    }
    // Boucle de la couronne et fin liseré en bordure de la raie.
    meche([[-12,122,-10,5,4],[s * 17,121,-50,23,12],[s * 35,83,-96,32,17],
      [s * 27,26,-119,31,12],[s * 14,-25,-130,20,10],[0,-68,-132,8,7]], .63, dos);
    meche([[-14,58,73,3,4],[-14 + s * 9,71,87,8,7],[s * 38 - 9,78,84,7,6],
      [s * 59,58,67,6,5],[s * 71,21,45,2,2]], .89, face);
    meche([[s * 75,13,-13,17,13],[s * 86,-48,-28,23,19],[s * 92,-114,-37,24,16],
      [s * 119,-177,-21,23,16],[s * 131,-226,4,16,12],[s * 119,-273,24,0,0]], .59, face);
    // Deux mèches libres, l'une ramenée plus loin sur le revers.
    const d = s > 0 ? 1 : 0;
    meche([[-15,63,74,4,3],[s * 22 - 14,77,85,14,9],[s * 53,65,68,16,10],
      [s * 70,29,44,12,9],[s * 68,-14,44,8,7],[s * 83,-65,56,10,7],
      [s * 79,-110,67,9,6],[s * 66,-151,80,6,5],[s * 78,-188 - 33 * d,99,0,0]], .89, face, 20);
    // Filets clairs séparés de la masse sur les tempes.
    meche([[-13,69,80,1,1],[s * 19 - 12,82,94,2,1.8],[s * 51,68,79,2.1,1.5],
      [s * 70,37,56,1.4,1.6],[s * 75,13,44,0,0]], .97, face, 8);
    meche([[s * 68,40,44,2,2],[s * 73,1,49,3,3],[s * 86,-55,60,2,2],
      [s * 87,-98,61,1.4,1.4],[s * 70,-140,79,0,0]], .96, face, 9);
  }
  meche([[0,-62,-139,14,10],[4,-94,-149,25,16],[-13,-164,-158,28,14],
    [0,-232,-160,17,10],[-18,-287,-144,0,0]], .78, dos);
  cheveux.terminer();
  const barrette = lot(tete, 'Barrette', mats.or);
  barrette.ovale(0,-62,-141,23,8,11,teinte(0xe4a655));
  barrette.terminer();
}

function finitions(T) {
  function mat(emissive, emissiveIntensity, roughness, options = {}) {
    return new T.MeshStandardMaterial({
      vertexColors: true, side: T.DoubleSide, emissive, emissiveIntensity, roughness, ...options
    });
  }
  const carte = iris(T);
  return {
    peau: mat(0xffaf8a, .15, .81),
    levres: mat(0xcc4147, .11, .46),
    oeil: mat(0xffffff, .26, .48, { map: carte, emissiveMap: carte }),
    details: mat(0x9c4340, .032, .8),
    cheveux: mat(0x827f91, .13, .72),
    revers: mat(0x415381, .07, .47),
    email: mat(0x794458, .06, .24, { metalness: .25 }),
    or: mat(0xffac47, .12, .29, { metalness: .45 }),
    tissu: mat(0x374989, .08, .9)
  };
}

function clignement(t) {
  const phase = t % 18.7;
  for (const debut of [2.74, 6.91, 7.24, 12.62, 16.19]) {
    const d = phase - debut;
    if (d >= 0 && d < .21) return doux(d / .075) * doux((.21 - d) / .12);
  }
  return 0;
}

/**
 * Personnage seul en mètres. L'appelant garde le contrôle de la racine.
 * userData.animer(secondes, {appel, ouverture, etat, consultation, tour, assise, pas, salut, orientation, lectureMonde, utilisateur}) ne lance aucune boucle.
 * ouverture = enveloppe de sortie [0,1], absente ou hors appel = repos immédiat.
 * etat = 'écoute', 'reflexion' ou 'parole'. Sans visèmes, aucun
 * phonème n'est déduit du temps, du mode de conversation ou du microphone.
 */
export function directrice(T) {
  const racine = new T.Group();
  racine.name = 'GONA';
  const outils = atelier(T), mats = finitions(T);
  const mm = outils.pivot(racine, 'Silhouette', 0, 0, 0);
  mm.scale.setScalar(.001);
  const buste = outils.pivot(mm, 'Buste', 0, 1050, 0);
  const tete = outils.pivot(buste, 'Tête', 0, 500, 0);
  tete.rotation.order = 'YXZ';
  const cible = new T.Vector3(), local = new T.Vector3();
  const limite = (angle, max) => Math.max(-max, Math.min(max, angle));
  const mandibule = visage(outils, tete, mats);
  const parole = [mandibule, ...bouche(outils, tete, mats)];
  const { paupieres, sourcils } = regard(outils, tete, mats);
  coiffure(T, outils, tete, mats);
  const habiller = tailleur(outils, mm, buste, mats);
  const reduit = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)');
  let precedent, attention = 0, ecoute = 0;
  let lectureDepuis, dernierTour, nuque = 0, torsion = 0, main = 0;
  // Le temps de lecture est local au tour. Ni le silence, ni « reflexion »
  // ne constituent une preuve de consultation.
  racine.userData.animer = (secondes, {
    appel = false, ouverture = 0, etat, consultation = false, tour,
    assise = 0, pas = 0, salut = 0, orientation = 0, lectureMonde, utilisateur
  } = {}) => {
    const fixe = reduit?.matches;
    const t = !fixe && Number.isFinite(secondes) ? Math.max(0, secondes) : 0;
    const pense = appel && (etat === 'reflexion' || etat === 'réflexion');
    const silence = !appel || pense || etat === 'écoute' || etat === 'ecoute';
    const voix = !silence && Number.isFinite(ouverture) ? borne(ouverture) : 0;
    const parle = appel && (etat === 'parole' || voix > 0);

    // Lissage indépendant de la cadence, réservé au regard et à la posture.
    // Les lèvres suivent l'enveloppe sans ajouter de délai à une interruption.
    const dt = t - precedent;
    const instantane = fixe || precedent === undefined || dt < 0 || dt > .5;
    const suivi = instantane ? 1 : 1 - exp(-dt * 10);
    attention = melange(attention, appel ? 1 : 0, instantane ? 1 : 1 - exp(-dt * 7));
    ecoute = melange(ecoute, appel && !parle ? 1 : 0, suivi);
    const lit = appel && !parle && consultation === true && Number.isSafeInteger(tour) && tour >= 0;
    if (!lit || tour !== dernierTour || dt < 0) lectureDepuis = undefined;
    if (lit) lectureDepuis ??= t;
    dernierTour = tour;
    const age = lit ? t - lectureDepuis : 0;
    const phase = (debut, duree) => fixe ? Number(lit) : doux((age - debut) / duree);
    const yeux = phase(0, .085);
    // Le retour du regard et la fermeture des lèvres sont immédiats,
    // les articulations peuvent finir leur mouvement sans bloquer la voix.
    nuque = lit ? phase(.095, .315) : melange(nuque, 0, suivi);
    torsion = lit ? phase(.205, .42) : melange(torsion, 0, suivi);
    main = lit ? phase(.29, .46) : melange(main, 0, suivi);
    const parcours = fixe ? 0 : sin(age * 8) * phase(.48,.2) * (1 - phase(1.05,.5));
    const reflexion = yeux;
    precedent = t;
    const souffle = sin(1.63 * t);
    const pause = fixe ? 0 : clignement(t);
    const baisse = .24 * (1 - attention) + .15 * reflexion;
    for (const piece of parole) piece.morphTargetInfluences[0] = voix;
    for (const piece of paupieres) piece.morphTargetInfluences[0] = melange(baisse, 1, pause);
    const accent = fixe ? 0 : voix;
    sourcils[0].position.y = 18 + 2.5 * reflexion + .6 * souffle + accent;
    sourcils[1].position.y = 18 + 1.3 * ecoute - reflexion + accent * 1.5;
    const assis = borne(assise);
    const signe = appel ? 0 : borne(salut);
    // Le compteur de pas s'immobilise au pivot. Le multiplier par
    // l'assise rejouerait la marche à l'envers pendant la descente.
    const foulee = pas;
    buste.position.set(17 * (1 - assis) + 7 * sin(PI * foulee),
      1050 - 355 * assis + 9 * sin(PI * foulee) ** 2, 0);
    buste.rotation.x = .003 * souffle + .008 * ecoute + .046 * torsion + .12 * sin(PI * assis);
    // Les épaules suivent le buste. Mesurer le cap dans le repère du bassin
    // avant de résoudre le mouvement restant dans celui du cou (en mm).
    let cap = 0;
    if (lectureMonde && torsion) {
      mm.worldToLocal(local.copy(lectureMonde)).sub(buste.position);
      cap = limite(Math.atan2(local.x, local.z) * .38, .34) * torsion;
    }
    buste.rotation.y = .008 * sin(t * .81) + cap - .035 * signe;
    buste.rotation.z = .024 * (1 - assis) + .004 * souffle;
    let lacet = orientation + .016 * sin(t * 1.04);
    let pente = .092 * (1 - attention) + .012 * sin(t * 1.9) + .018 * accent;
    function viser(point, poids) {
      buste.worldToLocal(local.copy(point)).sub(tete.position);
      lacet = melange(lacet, limite(Math.atan2(local.x, local.z), .85), poids);
      pente = melange(pente, limite(-Math.atan2(local.y, Math.hypot(local.x, local.z)), .48), poids);
    }
    if (utilisateur) viser(utilisateur, 1);
    if (lectureMonde && nuque) viser(lectureMonde, nuque);
    tete.rotation.set(pente, lacet, .021 * ecoute + .013 * sin(t * .88) - .055 * signe);

    // Les iris précèdent le cou et compensent sa rotation pendant le retour.
    let regardX = .43 * Math.tanh(5 * sin(t * 1.77)) + .2 * sin(t * 3);
    let regardY = -2.6 * (1 - attention) + .23 * sin(2.42 * t);
    if (utilisateur || (lectureMonde && yeux)) {
      if (utilisateur) cible.copy(utilisateur);
      else tete.localToWorld(cible.set(0, 0, 1000));
      if (lectureMonde) cible.lerp(lectureMonde, yeux);
      tete.worldToLocal(local.copy(cible));
      local.z -= 80; // plans des cornées
      local.normalize();
      regardX = limite(12 * local.x + 1.2 * parcours, 5.8);
      regardY = limite(12 * local.y - .65 * parcours, 3.5);
    }
    mats.oeil.map.offset.set(-regardX / 48, -regardY / 24);
    habiller(assis, foulee, signe, main, accent, souffle, cap);
    return {lecture: lit, yeux, nuque, torsion, main, assise: assis};
  };
  return racine;
}

// Sections du tailleur dans le repère du buste.
const veste = [
  [-220,190,130,-5],[-161,187,127,-6],[-75,158,108,-5],[8,139,94,-2],
  [89,145,104,4],[166,162,122,10],[214,165,117,6],[272,175,97,-2],
  [301,173,84,-10],[318,152,77,-12],[340,110,66,-12],[369,60,55,-11]
];
function coupe(x, y, profondeur, devant) {
  const a = abs(x);
  const relief = 14 * bosse((a - 69) / 53, (y - 181) / 66);
  const pince = 3.2 * bosse((a - 87 + .09 * y) / 5, (y - 6) / 106);
  const pan = 2.3 * sin(x / 19) * doux((-y - 55) / 165);
  return profondeur + (devant ? relief - pince + pan : -5 * bosse((y - 252) / 102));
}
function devantVeste(x, y) {
  const [rx, rz, z] = profil(veste, y);
  return coupe(x, y, z + rz * sqrt(Math.max(0, 1 - (x / rx) ** 2)), true);
}

function tailleur({ lot, teinte, pivot }, mm, buste, mats) {
  const tissu = lot(buste, 'Blazer · coupe croisée', mats.tissu, 'assise');
  const revers = lot(buste, 'Revers satinés', mats.revers);
  const peau = lot(buste, 'Cou', mats.peau);
  const or = lot(buste, 'Laiton', mats.or);
  const bas = lot(mm, 'Jupe', mats.tissu, 'assise');
  const membres = [];
  const encre = teinte(0x121d38), nuit = teinte(0x20345a), satin = teinte(0x354e74);
  const ivoire = teinte(0xfff0d7), laiton = teinte(0xfec576), cuir = teinte(0x16162a);
  const chair = teinte(0xf0af8d);
  tissu.grille(96, 52, (u, v, assis) => {
    const y = melange(-220, 369, v), [rx, rz, z] = profil(veste, y);
    const a = u * tour, x = rx * sin(a);
    const pli = doux((-65 - y) / 155) * doux((cos(a) + .36) / .95);
    return [x, y + pli * (assis * 139 - 5 * cos(2 * a)), coupe(x, y, z + rz * cos(a), cos(a) > 0) + assis * pli * 24,
      nuit.clone().lerp(encre, .68 * sin(a) ** 2)];
  }, true);
  // Face antérieure du cou continue jusqu'à l'encolure. La nuque
  // rejoint exactement les deux bords de cette surface au-dessus du col.
  function rayonCou(y) {
    return 70 - 28 * doux((y - 332) / 58) + 5 * doux((y - 395) / 50);
  }
  peau.grille(18, 12, (u, v) => {
    const y = 328 + 116 * v;
    return [rayonCou(y) * cos(PI * u), y, -8 - 52 * sin(PI * u), teinte(0xc78265)];
  });

  // Le haut et le décolleté suivent les mêmes sections que les revers.
  tissu.grille(20, 26, (u, v) => {
    const y = melange(52, 363, v);
    const x = (2 * u - 1) * (8 + 68 * doux(v * 1.5) - 25 * doux((v - .83) / .17));
    const pli = 2.8 * cos(7 * u + 2 * v) * sin(PI * v);
    return [x, y, devantVeste(x, y) + 4 + pli, ivoire.clone().multiplyScalar(.91 + .03 * pli)];
  });
  peau.grille(32, 24, (u, v) => {
    const a = sin(PI * (u - .5));
    const y = melange(246 + 62 * a * a, 444, v);
    const x = a * rayonCou(y);
    const clavicule = 3 * bosse((y - 329 - abs(x) * .27) / 7) * doux(abs(x) / 35);
    const z = melange(devantVeste(x, y) + 9 + clavicule, -8 + 53 * sqrt(1 - a * a), doux((y - 355) / 40));
    const c = chair.clone().lerp(teinte(0xbc6c5a), .85 * doux((y - 327) / 66));
    return [x, y, z, c];
  });
  for (const s of [-1, 1]) {
    // Bord intérieur, bord extérieur, hauteur et relief du pli de revers.
    const basRevers = [[-26 * s, -25 * s, -37, 6],[13, 54, 80, 14],[51,114,213,18],
      [63,133,267,17],[66,98,286,14]];
    const col = [[63,96,283,15],[63,124,305,19],[55,93,339,14],[41,66,379,11]];
    for (const panneau of [basRevers, col]) {
      revers.grille(12, 24, (u, v) => {
        const [interne, externe, y, h] = courbe(panneau, v);
        const x = s * melange(interne, externe, u);
        const z = devantVeste(x, y) + h + 5 * sin(u * PI) + (s === 1 ? 2 : 0);
        const c = satin.clone().lerp(nuit, .18 + .63 * u);
        if (u === 0 || u === 1) c.multiplyScalar(1.34);
        return [x, y, z, c];
      });
    }
    tissu.grille(6, 8, (u, v, assis) => {
      const x = s * (68 + u * 77), y = -76 + u * 23 - v * 31;
      return [x, y + assis * 16, devantVeste(x, y) + 8 + 3 * v, nuit.clone().lerp(encre, v)];
    });
    // Articulations locales. Le bombé du coude reste solidaire de la manche
    // et la main pivote au poignet, indépendamment de la flexion du bras.
    const epaule = pivot(buste, 'Épaule', 181*s, 277, -10);
    const coude = pivot(epaule, 'Coude', 30*s, -272, 0);
    const poignet = pivot(coude, 'Poignet', 0, -258, 0);
    const manche = lot(epaule, 'Manche', mats.tissu);
    // Les deux calottes suivent le même rayon autour du pivot du coude.
    manche.fuseau([[30*s,-317,0,0,0],[30*s,-311,0,23,23],[30*s,-295,0,39,39],
      [30*s,-272,0,45,45],[29*s,-236,0,45,47],[23*s,-162,0,47,52],
      [11*s,-85,0,50,59],[-3*s,-24,0,52,63],[-10*s,6,0,49,59],
      [-18*s,25,0,42,51],[-31*s,41,0,31,38],[-46*s,51,0,17,22],
      [-59*s,55,0,0,0]], nuit, 32, 36);
    const poignetVeste = lot(coude, 'Poignet de veste', mats.tissu);
    poignetVeste.fuseau([[0,-258,0,27,27],[0,-255,0,31,32],[0,-239,0,32,34],
      [0,-179,0,35,37],[0,-104,0,40,42],[0,-44,0,44,45],[0,0,0,45,45],
      [0,23,0,39,39],[0,39,0,23,23],[0,45,0,0,0]], nuit, 28, 27);
    poignetVeste.fuseau([[0,-268,0,25,24],[0,-265,0,27,26],[0,-253,0,29,28]], ivoire, 24, 6);
    for (let i=0; i<3; i++) poignetVeste.ovale(34*s,-226+i*14,0,4,5,5,laiton,10,6);
    const main = lot(poignet, s > 0 ? 'Main · souris' : 'Main · salut', mats.peau);
    main.fuseau([[0,-91,-1,18,6],[0,-83,0,28,12],[0,-66,1,31,16],
      [0,-45,1,28,17],[0,-22,0,21,16],[0,6,0,22,18]], chair, 24, 20);
    for (let i=0; i<4; i++) {
      const x = s*(i-1.5)*14, l = [139,146,140,126][i];
      main.fuseau([[.92*x,-l,-19,1,1],[.93*x,5-l,-18,5.6,6],[.98*x,21-l,-10,6.3,7],
        [x,-101,-3,7,8],[x,-85,0,7.6,9],[x,-69,0,7,10]], chair, 12, 15);
    }
    main.fuseau([[-36*s,-99,-24,0,0],[-37*s,-93,-22,7,8],[-35*s,-73,-14,10,10],
      [-23*s,-53,-6,13,12],[-14*s,-33,0,9,9]], chair, 14, 16);

    const pied = pivot(mm, 'Appui', 84*s, 0, 24*s);
    const jambes = lot(pied, 'Mollet', mats.peau);
    jambes.fuseau([[0,54,0,29,39],[0,116,0,29,38],[-s,270,-7,48,57],[-2*s,329,-6,53,64],
      [-3*s,386,0,52,62],[-6*s,454,5,50,56],[-8*s,493,6,51,57],
      [-10*s,533,3,53,59],[-12*s,566,0,53,60],[-12*s,591,0,1,1]], teinte(0xd7997d),24,36);
    const chaussure = lot(pied, 'Escarpin', mats.tissu);
    chaussure.fuseau([[0,0,89,37,63],[0,12,87,42,90],[0,35,61,43,99],
      [0,70,0,36,51],[0,92,-12,31,37]], cuir);
    chaussure.fuseau([[0,0,-29,9,9],[0,58,-25,17,19]], cuir, 10, 3);
    for (const lot of [manche, poignetVeste, main, jambes, chaussure]) lot.terminer();
    membres.push({s, epaule, coude, poignet, pied});
  }
  // Même topologie en pied et assise. L'ourlet passe devant le genou,
  // le dos de la jupe repose sur le coussin à 46 cm du sol.
  const debout = [[515,153,102,0],[538,154,102,0],[705,166,108,-2],
    [808,173,110,-4],[864,170,106,-5],[942,130,86,-6],[956,1,1,-6]];
  const assise = [[387,150,78,516],[367,152,80,518],[204,162,82,534],
    [54,174,88,547],[-36,174,89,553],[-108,153,71,571],[-122,1,1,566]];
  bas.grille(48, 30, (u,v,m) => {
    const [y,rx,rz,z] = courbe(debout,v);
    const [Z,R,H,Y] = courbe(assise,v);
    const a = tour*u, pli = 4*cos(8*a)*doux(1-v);
    return [sin(a)*melange(rx,R,m),melange(y,Y+(H+pli)*cos(a),m),
      melange(z+(rz+pli)*cos(a),Z,m),encre];
  },true);
  for (const y of [-27, -105]) {
    or.ovale(-25,y,devantVeste(-25, y) + 9,10,10,5,laiton);
  }
  // Prisme à trois pans sur le revers.
  const coins = [[-15,-13],[15,-10],[0,18]];
  const facettes = [0xffab5d,0x68e4ed,0xff7162];
  const broche = lot(buste, 'Prisme Arpagona', mats.email);
  for (let i = 0; i < 3; i++) {
    function triangle(lot, taille, couleur, profondeur) {
      lot.grille(1, 1, (u,v) => {
        const a = coins[i], b = coins[(i + 1) % 3];
        const x = 89 + taille * melange(a[0], b[0], u) * (1 - v);
        const y = 243 + taille * melange(a[1], b[1], u) * (1 - v);
        return [x, y, devantVeste(89, 243) + 26.4 - .44 * (x - 89) - .3 * (y - 243) + profondeur + 5 * v, couleur];
      });
    }
    triangle(or, 1.17, laiton, 0);
    triangle(broche, 1, teinte(facettes[i]), 1.7);
  }
  for (const piece of [peau, revers, or, broche]) piece.terminer();
  const drapes = [tissu.terminer(), bas.terminer()];
  return (assis, pas, salut, souris, voix, souffle, cap) => {
    for (const piece of drapes) piece.morphTargetInfluences[0] = assis;
    for (const {s, epaule, coude, poignet, pied} of membres) {
      const levee = s < 0 ? salut : 0, vise = s > 0 ? souris : 0;
      const geste = s < 0 ? voix * .028 : 0, mainGauche = s < 0 ? souris : 0;
      // Fléchir avant la descente du bassin pour passer au-dessus du
      // chant du bureau, puis poser les avant-bras sur le plateau.
      const flexion = doux(assis/.63);
      const phase = (pas + (s > 0 ? 1 : 0)) % 2;
      const avance = (phase < 1 ? 2*doux(phase) - phase - .5 : 1.5 - phase)
        * doux(pas) * doux(10 - pas);
      const marche = sin(PI * pas) * s;
      pied.position.set(84*s, phase < 1 ? 46*sin(PI*phase)**2 : 0,
        16*s + 356*assis + 215*avance*(1-assis));
      // Compenser le recul de l’épaule côté souris sans entraîner le poignet.
      const correction = cap - .15 * vise;
      const avanceBras = s * .48 * sin(cap);
      epaule.rotation.set(-avanceBras + .05 - .22*assis + .31*sin(PI*flexion) + .14*marche - .08*levee, -correction,
        s*(.04 + .14*levee + .085*vise + .003*souffle), 'YXZ');
      coude.rotation.set(avanceBras - .37 - 1.33*flexion - .31*sin(PI*flexion) - .92*levee - geste - .0345*vise - .055*mainGauche
        - .05*sin(PI*vise),
        s*(-.085 + .21*vise), -s*(.13*(1-assis) - .28*levee));
      poignet.rotation.set(.18 + .19*flexion - .35*levee, s*.07, s*(.18*(1-assis) - .13*levee));
    }
  };
}
