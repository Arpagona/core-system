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

// Deux plages d'indices sur les mêmes sommets, normales et morphs. Seuil en
// mètres à 46° de champ vertical, corrigé selon la focale de la caméra.
const demiChamp = Math.tan(23 * PI / 180);
function niveauDetail(mesh, distance, fin, loin) {
  const geo = mesh.geometry;
  geo.setDrawRange(0, fin);
  mesh.onBeforeRender = (renderer, scene, camera) => {
    const p = mesh.matrixWorld.elements, q = camera.matrixWorld.elements;
    const seuil = distance * camera.projectionMatrix.elements[5] * demiChamp;
    const large = (p[12] - q[12]) ** 2 + (p[13] - q[13]) ** 2 + (p[14] - q[14]) ** 2 > seuil ** 2;
    geo.setDrawRange(large ? fin : 0, large ? loin : fin);
  };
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
  function lot(parent, nom, matiere, mouvement, distance = 0) {
    const sommets = [], cible = [], couleurs = [], uv = [], indices = [], lointains = [];
    function grille(nx, ny, point, boucle = false) {
      const pas = boucle ? nx : nx + 1, debut = sommets.length / 3;
      for (let j = 0; j <= ny; j++) {
        for (let i = 0; i < pas; i++) {
          const u = i / nx, v = j / ny;
          const [x, y, z, c, s, t] = point(u, v, 0);
          sommets.push(x, y, z);
          couleurs.push(c.r, c.g, c.b);
          if (s !== undefined) uv.push(s, t);
          // Projection locale au repos, solidaire des morphs (mâchoire, plis).
          else if (matiere.map) uv.push(x + .47 * z, y - .36 * z);
          if (mouvement) {
            const p = point(u, v, 1);
            cible.push(p[0], p[1], p[2]);
          }
        }
      }
      function trianguler(liste, dx, dy) {
        for (let j = 0; j < ny; j += dy) {
          const ligne = debut + j * pas, saut = pas * Math.min(dy, ny - j);
          for (let i = 0; i < nx; i += dx) {
            const a = ligne + i, b = ligne + Math.min(nx, i + dx) % pas;
            liste.push(a, b, a + saut, b, b + saut, a + saut);
          }
        }
      }
      trianguler(indices, 1, 1);
      if (distance) trianguler(lointains, nx >= 12 ? 2 : 1, ny >= 10 ? 2 : 1);
    }

    // Fuseau passant par des sections [x,y,z,demi-largeur,demi-profondeur].
    function fuseau(sections, couleur, nx = 20, ny = sections.length * 2, finition) {
      grille(nx, ny, (u, v) => {
        const [x, y, z, rx, rz] = courbe(sections, v);
        const a = tour * u;
        const [pli, c] = finition ? finition(a, y) : [0, couleur];
        return [x + (rx + pli) * sin(a), y, z + (rz + pli) * cos(a), c];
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
      if (distance) {
        geo.setIndex(indices.concat(lointains));
        niveauDetail(mesh, distance, indices.length, lointains.length);
      }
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
  const peau = lot(tete, 'Visage · mandibule', mats.peau, 'ouverture', 5);
  const carnation = teinte(0xffc7aa), blush = teinte(0xf18179), ombre = teinte(0xa34b46);
  const fard = teinte(0x924759), tempe = teinte(0xbf8079), lumiere = teinte(0xffdfc4);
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
      // Transitions diffuses sous l'orbite, autour de l'aile du nez et au menton.
      c.lerp(tempe, .18 * bosse((a - 26) / 16, (y + 11) / 4)
        + .15 * bosse((a - 14 + .48 * (y + 37)) / 3.8, (y + 42) / 11)
        + .24 * doux((-y - 91) / 19));
      c.lerp(lumiere, .22 * bosse((a - 45) / 15, (y + 14) / 6) + .18 * bosse(x / 5, (y + 15) / 21));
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
    details.ovale(x, y, relief(x, y) + .18, r, r * .8, .26, teinte(0xd38c70).lerp(carnation, .32 + .2 * cos(i)), 5, 2);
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
  const pupille = new T.Color(0x0a101d), nacre = new T.Color(0xc8d4d7);
  for (let j = 0; j < h; j++) {
    for (let i = 0; i < w; i++) {
      const x = (i + .5) / 8 - 24, y = (j + .5) / 8 - 12;
      const r = Math.hypot(x, y), a = Math.atan2(y, x);
      c.copy(blanc).lerp(nacre, .52 * bosse((r - 7.6) / 2.2));
      if (r < 7.7) {
        const fibre = sin(73 * a + .6 * r + sin(15 * a)) + .6 * sin(121 * a - r) + .4 * cos(39 * a);
        c.copy(jade).lerp(argent, borne(.47 - .05 * y + .14 * fibre));
        c.lerp(ambre, .5 * bosse((r - 3.9 - .22 * fibre) / .64));
        c.multiplyScalar(.56 + .13 * fibre - .037 * y + .055 * cos(12 * r + 2 * fibre));
        c.lerp(limbe, doux((r - 5.85) / 1.24)).lerp(nacre, doux((r - 7.24) / .46));
        c.lerp(pupille, doux((3.86 - r) / .4));
        // Reflet diffus de la baie et deux points de brillance sur la cornée.
        c.lerp(nacre, .06 * bosse((x + 2.1) / 3.2, (y - 2.9 + .09 * x * x) / 1.2));
        c.lerp(blanc, doux((1.12 - Math.hypot(x + 2.45, y - 2.52)) / .4));
        c.lerp(blanc, .38 * doux((.64 - Math.hypot(x - 2.47, y + 2.05)) / .37));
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
      const c = teinte(0xfaf5ef).lerp(teinte(0xc17b75), .78 * (2 * u - 1) ** 4 + .16 * (1 - v) ** 6);
      c.multiplyScalar(1 - .55 * v ** 4 - .11 * (1 - v) ** 4);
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
        const c = teinte(dessus ? 0xb36359 : 0xe89984).lerp(teinte(0xffc7aa), .69 * v + .08);
        const pli = bosse((v - .74 + .08 * u) / .115) * arche;
        if (dessus) c.lerp(teinte(0x893f43), .46 * pli);
        else c.lerp(teinte(0xffddbe), .67 * bosse((v - .13) / .12) * arche);
        const z = melange(cornee(x, hauteur) + .55, relief(x, hauteur) - .45, v ** 2);
        // À la fermeture la paupière doit recouvrir toute la cornée.
        const ferme = melange(cornee(x, y + (dessus ? 19 : -8) * v * arche) + .65,
          relief(x, y + (dessus ? 19 : -8) * v * arche) - .35, doux((v - .64) / .36));
        const ourlet = arche * (.52 * sin(PI * v) + .35 * bosse((v - .12) / .12));
        return [x, hauteur + m * (dessus ? 10.6 : -2.7) * v * arche,
          melange(z, ferme, m) + ourlet - (dessus ? .48 * pli : 0), c];
      });
      cils.grille(36, 2, (u, v, m) => {
        const { x, y, arche } = bord(u, m);
        const largeur = dessus ? (1.06 + 1.76 * u) * arche : -(.24 + .54 * u) * arche;
        return [x, y + largeur * (v - .34), cornee(x, y + largeur * (v - .34)) + 1.45 + v * arche,
          teinte(dessus ? 0x321720 : 0x8c4640)];
      });
    }
    // Petits bouquets effilés au ras du bord mobile, dans le même lot.
    for (let i = 0; i < 13; i++) {
      cils.grille(1, 3, (u, v, m) => {
        const t = .25 + .055 * i;
        const { x, haut, bas, arche } = amande(t);
        const y = melange(haut, bas + .23 * (haut - bas), m);
        const l = (2.6 + 2.4 * t + .5 * sin(i * 4)) * arche;
        return [x + s * (v * l * t + (u - .5) * (1 - v)),
          y + l * v * (.86 - 1.33 * m), cornee(x, y) + 1.7 + l * v * (.92 - .32 * v), teinte(0x47272b)];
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
  const cheveux = lot(tete, 'Argent · demi-attache', mats.cheveux, null, 4);
  const fond = teinte(0x565766), perle = teinte(0xdadce5), argent = teinte(0xfffcf6);
  // Calotte sous les mèches. L'implantation descend en pointe aux tempes.
  cheveux.grille(56, 19, (u, v) => {
    const a = u * tour;
    const bord = 1.89 - .88 * cos(a) + .085 * cos(4 * a + .6);
    const b = bord * (1 - v);
    return [85 * sin(a) * sin(b), 16 + 115 * cos(b), -11 + 109 * cos(a) * sin(b), fond,
      85 * sin(a), 128 * v];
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
      const p = centre.clone().addScaledVector(large, sin(a)).addScaledVector(epais, cos(a) * (1 + .026 * rainure));
      const lueur = bosse((v - .38 - .09 * cos(phase + a)) / .17);
      const racine = .2 * (1 - doux(v * 6));
      const c = fond.clone().lerp(perle, borne(ton + .17 * cos(a) + .1 * rainure - .16 * v ** 3 - racine));
      c.lerp(argent, (.08 + .36 * lueur) * borne(.54 + .3 * rainure) * ton);
      // Abscisse constante le long de la mèche, y compris au raccord et à la pointe.
      return [p.x, p.y, p.z, c, phase + 21 * sin(tour * u), 128 * v + phase];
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
      return [88 * sin(b), 16 + 119 * r * cos(b) * cos(a), -10 + 114 * r * cos(b) * sin(a), c,
        144 * v, 108 * u];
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

// Tuiles originales en espace linéaire. Les mipmaps filtrent le grain en plan
// large. Les normales sont précalculées par différences centrées périodiques.
function surface(T, taille, mmX, mmY, echantillon, force = 0) {
  const pixels = new Uint8Array(taille * taille * 4);
  const hauteur = force ? new Float32Array(taille * taille) : null;
  let etat = 328;
  const bruit = () => ((etat = Math.imul(1664525, etat) + 1013904223 >>> 0) / 4294967296) - .5;
  for (let j = 0; j < taille; j++) {
    for (let i = 0; i < taille; i++) {
      const k = j * taille + i;
      const [valeur, relief, rose = 0] = echantillon(tour * i / taille, tour * j / taille, bruit);
      if (hauteur) hauteur[k] = relief;
      pixels[4 * k] = 255 * borne(valeur + rose);
      pixels[4 * k + 1] = 255 * borne(valeur);
      pixels[4 * k + 2] = 255 * borne(valeur - rose * .6);
      pixels[4 * k + 3] = 255;
    }
  }
  function carte(octets) {
    const texture = new T.DataTexture(octets, taille, taille);
    texture.wrapS = texture.wrapT = T.RepeatWrapping;
    texture.repeat.set(1 / mmX, 1 / mmY);
    texture.magFilter = T.LinearFilter;
    texture.minFilter = T.LinearMipmapLinearFilter;
    texture.generateMipmaps = true;
    texture.needsUpdate = true;
    return texture;
  }
  const map = carte(pixels);
  if (!force) return { map };
  const normales = new Uint8Array(pixels.length);
  const h = (x, y) => hauteur[((y + taille) % taille) * taille + (x + taille) % taille];
  for (let j = 0; j < taille; j++) {
    for (let i = 0; i < taille; i++) {
      const k = 4 * (j * taille + i);
      const x = force * (h(i - 1, j) - h(i + 1, j)), y = force * (h(i, j - 1) - h(i, j + 1));
      const n = 127.5 / sqrt(1 + x * x + y * y);
      normales[k] = Math.round(127.5 + n * x);
      normales[k + 1] = Math.round(127.5 + n * y);
      normales[k + 2] = Math.round(127.5 + n);
      normales[k + 3] = 255;
    }
  }
  return { map, normalMap: carte(normales) };
}

function finitions(T) {
  function mat(emissive, emissiveIntensity, roughness, options = {}) {
    return new T.MeshStandardMaterial({
      vertexColors: true, side: T.DoubleSide, emissive, emissiveIntensity, roughness, ...options
    });
  }
  const carte = iris(T);
  const derme = surface(T, 128, 56, 56, (x, y, bruit) => {
    const pore = bruit(), marbrure = sin(3 * x + sin(5 * y)) * cos(4 * y + sin(7 * x));
    return [.97 + .046 * pore + .011 * marbrure, pore, .016 * marbrure + .009 * bruit()];
  }, .074);
  const serge = surface(T, 64, 32, 32, (x, y, bruit) => {
    const fil = .42 * sin(13 * (x + y)) + .29 * cos(25 * y) + .4 * bruit();
    return [.925 + .09 * fil, fil];
  }, .095);
  const meches = surface(T, 256, 45, 154, (x, y, bruit) => {
    const a = x + .01 * sin(2 * y + 3 * x) + .016 * cos(y - x);
    const fibre = .065 * sin(81 * a + sin(11 * x)) + .048 * cos(117 * a + y) + .035 * bruit();
    return [.86 + fibre + .066 * cos(22 * a + sin(y)) + .06 * sin(9 * a - sin(y))];
  });
  return {
    peau: mat(0xffaf8a, .065, .76, derme),
    levres: mat(0xcc4147, .11, .46),
    oeil: mat(0xffffff, .08, .46, { map: carte, emissiveMap: carte }),
    details: mat(0x9c4340, .032, .8),
    cheveux: mat(0x827f91, .105, .52, meches),
    revers: mat(0x415381, .07, .48, serge),
    email: mat(0x794458, .06, .24, { metalness: .25 }),
    or: mat(0xffac47, .12, .29, { metalness: .45 }),
    tissu: mat(0x374989, .07, .82, serge)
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
    appel = false, ouverture = 0, etat, consultation = false, attente = false, tour,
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
    const lit = appel && !parle && (consultation === true || (pense && attente === true)) && Number.isSafeInteger(tour) && tour >= 0;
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
  [-196,181,125,-5],[-155,177,122,-6],[-82,154,107,-5],[-21,134,94,-3],
  [32,125,88,0],[83,132,100,6],[127,145,116,11],[174,153,124,14],
  [213,155,119,9],[270,159,96,-2],[293,158,85,-9],[312,144,76,-12],
  [332,117,68,-12],[351,85,60,-11],[369,60,55,-11]
];
const lignePince = y => 77 - .075 * y + 9 * bosse((y - 145) / 70);
function coupe(x, y, profondeur, devant) {
  const a = abs(x);
  const bord = 1 - doux((a - 88) / 37);
  if (!devant) return profondeur - bord * 5 * bosse((y - 252) / 102);
  // Le drap tendu relie les deux volumes. La pince s'éteint sous le galbe.
  const galbe = 33 * bosse((sqrt(x * x + 144) - 69) / 51, (y - 177) / (y < 177 ? 56 : 78));
  const pince = 3.6 * bosse((a - lignePince(y)) / 7, (y - 19) / 96);
  const pan = 2.4 * sin(x / 19) * doux((-y - 40) / 156);
  return profondeur + bord * (galbe - pince + pan);
}
function devantVeste(x, y) {
  const [rx, rz, z] = profil(veste, y);
  return coupe(x, y, z + rz * sqrt(Math.max(0, 1 - (x / rx) ** 2)), true);
}

// Même patron pour les pans, les poches et leurs coutures. En position assise
// la longueur se répartit sur toute la basque pour ne pas retourner l'ourlet.
function basque(x, y, face, assis) {
  const bas = borne(-y / 196), devant = doux((face + .3) / 1.05);
  const tension = assis * devant * bas;
  const pli = sin((y + .28 * abs(x) + .08 * x) / 12) * bosse((y + 90) / 55);
  return [y + tension * (98 + 24 * bas) - 4 * bas * bas * (2 * face * face - 1),
    tension * (43 * bas + 4 * pli)];
}

function devantBasque(x, y, assis, marge, couleur) {
  const [rx] = profil(veste, y);
  const [hauteur, pli] = basque(x, y, sqrt(Math.max(0, 1 - (x / rx) ** 2)), assis);
  return [x, hauteur, devantVeste(x, y) + pli + marge, couleur, x, y];
}

// Le dos de la main est sur +Z dans le repère du poignet. Les ongles
// épousent la dernière phalange, sans articulation ni matériau supplémentaire.
function sculpterMain(main, s, chair, teinte) {
  const rose = teinte(0xe3907a), ongle = teinte(0xf4bfad), bord = teinte(0xffdfca);
  main.fuseau([[0,-91,-1,18,6],[0,-83,0,28,12],[0,-69,1,31,16],
    [0,-51,1,29,17],[0,-30,0,23,15],[0,-15,0,21,15],[0,6,0,22,18]], chair, 24, 20,
    (a, y) => {
      const tendon = cos(4 * PI * sin(a)) * bosse((y + 60) / 22) * borne(cos(a));
      return [.65 * tendon, chair.clone().lerp(rose, .28 * bosse((y + 78) / 12) + .23 * bosse((y + 17) / 2))];
    });
  for (let i = 0; i < 4; i++) {
    const x = s * (i - 1.5) * 14, l = [139,146,140,126][i], r = [6.8,7,6.6,5.8][i];
    const pli = .42 * (l - 80);
    // Distance au bout du doigt, axe latéral, courbure, rayons.
    const doigt = [[0,.94*x,-22.2,0,0],[2,.94*x,-21.8,.66*r,4.4],[6,.95*x,-20.2,.84*r,5.8],
      [15,.97*x,-15,.88*r,6.1],[pli,x,-9,r,7],[pli+7,x,-5,.94*r,6.6],
      [l-83,x,0,r+1,9],[l-69,.93*x,1,r,10]];
    main.grille(12, 21, (u, v) => {
      const [d, centre, z, rx, rz] = courbe(doigt, v), a = tour * u;
      const joint = bosse((d - pli) / 4) + bosse((d - 14) / 2.5);
      const c = chair.clone().lerp(rose, .44 * joint + .46 * bosse(d / 9) + .28 * sin(a) ** 2);
      return [centre + rx * sin(a), d - l, z + rz * cos(a), c];
    }, true);
    main.grille(8, 6, (u, v) => {
      const d = 2.3 + 10 * v, [centre, z, rx, rz] = profil(doigt, d);
      const q = .72 * (2 * u - 1) * sqrt(1 - (2 * v - 1) ** 4);
      return [centre + q * rx, d - l, z + rz * sqrt(1 - q * q) + .45,
        ongle.clone().lerp(bord, (1 - v) ** 6).lerp(rose, .4 * v ** 4)];
    });
  }
  main.fuseau([[-36*s,-99,-24,0,0],[-37*s,-94,-22,6.6,7],[-37*s,-84,-18,8,8],
    [-34*s,-72,-14,9,10],[-24*s,-54,-6,13,12],[-14*s,-33,0,9,9]], chair, 16, 20,
    (a, y) => [0, chair.clone().lerp(rose, .4 * bosse((y + 84) / 5) + .32 * bosse((y + 97) / 5))]);
  main.grille(8, 6, (u, v) => {
    const a = .62 * (2 * u - 1) * sqrt(1 - (2 * v - 1) ** 4) + .38;
    return [-s * (37 + (6 + 2.7 * v) * cos(a)), -96 + 11 * v, -23 + 5 * v + 8 * sin(a),
      ongle.clone().lerp(bord, (1 - v) ** 5)];
  });
}

function tailleur({ lot, teinte, pivot }, mm, buste, mats) {
  const tissu = lot(buste, 'Blazer · coupe croisée', mats.tissu, 'assise', 3.2);
  const revers = lot(buste, 'Revers satinés', mats.revers);
  const peau = lot(buste, 'Cou', mats.peau);
  const or = lot(buste, 'Laiton', mats.or, 'assise');
  const bas = lot(mm, 'Jupe', mats.tissu, 'assise', 3.2);
  const membres = [];
  const encre = teinte(0x121d38), nuit = teinte(0x20345a), satin = teinte(0x354e74);
  const ivoire = teinte(0xfff0d7), laiton = teinte(0xfec576), cuir = teinte(0x16162a);
  const chair = teinte(0xf0af8d);
  tissu.grille(96, 56, (u, v, assis) => {
    const y = melange(veste[0][0], 369, v), [rx, rz, z] = profil(veste, y);
    const a = u * tour, x = rx * sin(a), face = cos(a);
    const [hauteur, pli] = basque(x, y, face, assis);
    const ombre = bosse((abs(x) - 85) / 54, (y - 108) / 28);
    const c = nuit.clone().lerp(encre, .58 * sin(a) ** 2 + .26 * ombre);
    return [x, hauteur, coupe(x, y, z + rz * face, face > 0) + pli, c, x + .47 * rz * face, y];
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
  tissu.grille(28, 32, (u, v) => {
    const y = melange(52, 363, v);
    const x = (2 * u - 1) * (8 + 68 * doux(v * 1.5) - 25 * doux((v - .83) / .17));
    const pli = (1.7 * cos(9 * u + 2 * v) + .85 * sin(24 * u - 3 * v)) * sin(PI * v);
    const ombre = .16 * (2 * u - 1) ** 4 + .12 * bosse((y - 121) / 25);
    return [x, y, devantVeste(x, y) + 5 + pli, ivoire.clone().multiplyScalar(.99 + .025 * pli - ombre), x, y];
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
    const basRevers = [[-26 * s, -25 * s, 0, 7],[13, 49, 80, 12],[51,109,213,15],
      [63,125,267,15],[66,95,286,13]];
    const col = [[63,96,283,15],[63,117,305,18],[55,90,339,14],[41,66,379,11]];
    for (const panneau of [basRevers, col]) {
      // Rabattre les deux chants contre la veste, y compris vus de profil.
      revers.grille(14, 24, (t, v) => {
        const u = borne((14 * t - 1) / 12);
        const [interne, externe, y, h] = courbe(panneau, v);
        const x = s * melange(interne, externe, u);
        if (t === 0 || t === 1) return [x, y, devantVeste(x, y), encre, x, y - h];
        const z = devantVeste(x, y) + h + 5 * sin(u * PI) + (s === 1 ? 2 : 0);
        const c = satin.clone().lerp(nuit, .18 + .63 * u);
        c.multiplyScalar(1 + .21 * cos(PI * 2 * u) - .22 * bosse((u - .91) / .045));
        return [x, y, z - 1.3 * u ** 7, c, x, y];
      });
    }
    tissu.grille(4, 28, (u, v, assis) => {
      const y = melange(-178, 138, v), x = s * (lignePince(y) + (u - .5) * 5);
      return devantBasque(x, y, assis, 1.6 + .8 * sin(PI * u), nuit.clone().lerp(encre, .74 * u));
    });
    tissu.grille(14, 6, (u, v, assis) => {
      const x = s * (61 + u * 70), y = -67 + u * 21 - v * 28;
      return devantBasque(x, y, assis, 5 + 2 * v, nuit.clone().lerp(encre, .52 * v + .28 * (1 - v) ** 5));
    });
    // Articulations locales. Le bombé du coude reste solidaire de la manche
    // et la main pivote au poignet, indépendamment de la flexion du bras.
    // Les 16 mm repris à l'épaule sont rendus au déport du coude.
    // Même portée jusqu'à la souris, sans élargir la tête de manche.
    const epaule = pivot(buste, 'Épaule', 165*s, 277, -10);
    const coude = pivot(epaule, 'Coude', 46*s, -272, 0);
    const poignet = pivot(coude, 'Poignet', 0, -258, 0);
    const manche = lot(epaule, 'Manche', mats.tissu, null, 3.2);
    // Les deux calottes suivent le même rayon autour du pivot du coude.
    function sergeManche(a, distance) {
      const compression = bosse((distance - 59) / 28) * (.6 + .4 * cos(a));
      const pli = 2.3 * sin(.27 * distance + 2.4 * sin(a)) * compression;
      const couture = bosse((sin(a) - .18 * s) / .16) * borne(-cos(a));
      return [pli - couture, nuit.clone().lerp(encre, .5 * couture + .34 * compression + .12 * (1 - s * sin(a)))];
    }
    manche.fuseau([[46*s,-312,0,0,0],[46*s,-307,0,20,20],[46*s,-292,0,35,35],
      [46*s,-272,0,40,40],[45*s,-236,0,40,42],[42*s,-162,0,41,46],
      [25*s,-91,0,43,51],[6*s,-37,0,46,54],[-5*s,-4,0,44,52],
      [-15*s,18,0,38,47],[-26*s,34,0,30,36],[-41*s,47,0,16,22],
      [-54*s,53,0,0,0]], nuit, 32, 42, (a, y) => sergeManche(a, y + 272));
    const poignetVeste = lot(coude, 'Poignet de veste', mats.tissu, null, 3.2);
    poignetVeste.fuseau([[0,-258,0,26,26],[0,-255,0,29,30],[0,-239,0,29,31],
      [0,-179,0,31,34],[0,-104,0,36,38],[0,-44,0,39,40],[0,0,0,40,40],
      [0,20,0,35,35],[0,35,0,20,20],[0,40,0,0,0]], nuit, 28, 36, (a, y) => sergeManche(a, -y));
    poignetVeste.fuseau([[0,-268,0,25,24],[0,-265,0,27,26],[0,-253,0,29,28]], ivoire, 24, 6);
    for (let i=0; i<3; i++) poignetVeste.ovale(30*s,-226+i*14,0,3,4,4,laiton,10,6);
    const main = lot(poignet, s > 0 ? 'Main · souris' : 'Main · salut', mats.peau, null, 3.2);
    sculpterMain(main, s, chair, teinte);

    const pied = pivot(mm, 'Appui', 84*s, 0, 24*s);
    const jambes = lot(pied, 'Mollet', mats.peau, 'foulée', 3.2);
    const jambe = [[0,54,0,29,39],[0,116,0,28,37],[-s,270,-7,46,55],[-2*s,329,-6,50,61],
      [-3*s,386,0,49,59],[-6*s,454,5,48,54],[-8*s,493,6,49,55],
      [-10*s,533,3,51,57],[-12*s,566,0,51,56],[-12*s,591,0,1,1]];
    const basFin = teinte(0xd7997d);
    jambes.grille(24, 36, (u, v, m) => {
      const [x, y, z, rx, rz] = courbe(jambe, v);
      // Garder le genou sous l'ourlet sans déplacer la cheville ni l'appui.
      return [x + rx * sin(tour * u), y, z + rz * cos(tour * u) - m * 130 * doux((y - 105) / 427),
        basFin.clone().multiplyScalar(1 - .22 * doux((y - 488) / 70))];
    }, true);
    const chaussure = lot(pied, 'Escarpin', mats.tissu);
    chaussure.fuseau([[0,0,89,37,63],[0,12,87,42,90],[0,35,61,43,99],
      [0,70,0,36,51],[0,92,-12,31,37]], cuir);
    chaussure.fuseau([[0,0,-29,9,9],[0,58,-25,17,19]], cuir, 10, 3);
    for (const lot of [manche, poignetVeste, main, chaussure]) lot.terminer();
    const mollet = jambes.terminer();
    mollet.castShadow = true;
    membres.push({s, epaule, coude, poignet, pied, mollet});
  }
  // Même topologie en pied et assise. L'ourlet passe devant le genou,
  // le dos de la jupe repose sur le coussin à 46 cm du sol.
  const debout = [[548,151,104,0],[554,151,104,0],[589,149,102,0],[690,152,103,-2],
    [786,161,107,-4],[848,166,109,-5],[893,159,103,-5],[942,130,86,-6],[956,1,1,-6]];
  // Avancée, demi-largeur, demi-épaisseur, hauteur, retrait sous les genoux.
  const assise = [[438,150,48,484,144],[437,151,56,488,145],[408,153,77,519,124],
    [337,158,84,530,80],[196,163,89,544,24],[65,170,89,552,0],
    [-39,169,87,554,0],[-111,142,69,565,0],[-137,1,1,566,0]];
  bas.grille(56, 40, (u,v,m) => {
    const [y,rx,rz,z] = courbe(debout,v);
    const [Z,R,H,Y,retrait] = courbe(assise,v);
    const a = tour*u, face = cos(a), bord = 1 - doux(v * 2.4);
    const pli = (2.6 * cos(8*a + 1.8*v + .65*sin(3*a)) + 1.2 * sin(13*a - v)) * doux(1-v);
    const tension = 3.2 * sin(41*v + 5*face) * bosse((v - .58) / .16);
    const c = encre.clone().lerp(nuit, .25 + .035 * pli + .21 * face ** 2);
    if (v === 0) c.multiplyScalar(.72);
    const hauteur = Y + (H + pli + tension) * face + 22 * bord * borne(-face);
    return [sin(a)*melange(rx + .5 * pli,R,m),melange(y + .45*bord*pli,hauteur,m),
      melange(z+(rz+pli)*face,Z - .5 * (1 - face) * retrait,m),c,
      155 * sin(a) + 51 * face, y];
  },true);
  for (const y of [0, -89]) {
    or.grille(14, 9, (u, v, assis) => {
      // Le bouton haut chevauche la pointe du revers, le bas touche le drap.
      const p = devantBasque(-25, y, assis, y === 0 ? 8 : 3.4, laiton);
      const r = 9 * sin(PI * v);
      return [p[0] + r * sin(tour*u), p[1] - 9 * cos(PI*v), p[2] + .5 * r * cos(tour*u), laiton];
    }, true);
  }
  // Pied du bouton haut, pris dans la veste sous le revers.
  or.grille(10, 1, (u, v, assis) => {
    const [x, y, z] = devantBasque(-25, 0, assis, -1.5 + 8*v, laiton);
    return [x + 2*sin(tour*u), y + 2*cos(tour*u), z, laiton];
  }, true);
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
        return [x, y, devantVeste(x, y) + 25 + profondeur + 5 * v, couleur];
      });
    }
    triangle(or, 1.17, laiton, 0);
    triangle(broche, 1, teinte(facettes[i]), 1.7);
  }
  for (const piece of [peau, revers, broche]) piece.terminer();
  const drapes = [tissu.terminer(), bas.terminer(), or.terminer()];
  return (assis, pas, salut, souris, voix, souffle, cap) => {
    for (const piece of drapes) piece.morphTargetInfluences[0] = assis;
    for (const {s, epaule, coude, poignet, pied, mollet} of membres) {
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
      mollet.morphTargetInfluences[0] = (pied.position.z - 356 * assis) / 130;
      // Compenser le recul de l’épaule côté souris sans entraîner le poignet.
      const correction = cap - .15 * vise;
      const avanceBras = s * .48 * sin(cap);
      epaule.rotation.set(-avanceBras + .05 - .22*assis + .31*sin(PI*flexion) + .14*marche - .08*levee, -correction,
        s*(.04 + .14*levee + .085*vise + .003*souffle), 'YXZ');
      // Au repos debout, laisser passer la basque entre les avant-bras.
      coude.rotation.set(avanceBras - .37 - 1.33*flexion - .31*sin(PI*flexion) - .92*levee - geste - .0345*vise - .055*mainGauche
        - .05*sin(PI*vise),
        s*(-.085 + .21*vise), -s*(.055*(1-assis) - .28*levee));
      poignet.rotation.set(.18 + .19*flexion - .35*levee, s*.07, s*(.18*(1-assis) - .13*levee));
    }
  };
}
