'use strict';
/*
 * Sunset Headquarters — panorama côtier rétro Miami, en Three.js.
 *
 * Reprend le panorama peint de la vue légère (sunset-scene.js) : mêmes palettes (matin, soir, nuit),
 * même principe d’heure locale du navigateur, et un jour clair ajouté pour couvrir les quatre moments
 * demandés (matin, jour, coucher, nuit). Tout est dessiné ici par du code original : aucun asset tiers,
 * aucune image extérieure.
 *
 * La scène 3D reste maître du rendu : ce module ne crée que des objets de fond (dôme de ciel, astre,
 * trois plans de skyline, mer à reflets, palmiers, nuages) et expose rafraichir(camera) pour mettre à
 * jour le cycle horaire sans recharger. Les transitions sont continues (interpolation lissée entre
 * repères horaires) ; rien ne touche la villa, ses meshes, ses clics ni son repli sans WebGL.
 */
window.SunsetPanorama = (function () {
  // ----- Couleurs -----
  // '#rrggbb' ou '#rrggbbaa' → [r, g, b, a] dans 0..1 (sRGB).
  function teinte(hex) {
    const h = hex.charAt(0) === '#' ? hex.slice(1) : hex;
    const n = i => parseInt(h.slice(i, i + 2), 16) / 255;
    return [n(0), n(2), n(4), h.length >= 8 ? n(6) : 1];
  }
  function hexDe(c) {
    const o = v => Math.round(Math.min(1, Math.max(0, v)) * 255).toString(16).padStart(2, '0');
    return '#' + o(c[0]) + o(c[1]) + o(c[2]);
  }
  // Interpolation récursive : nombres, tableaux et objets de même forme.
  function melange(a, b, u) {
    if (typeof a === 'number') return a + (b - a) * u;
    if (Array.isArray(a)) return a.map((v, i) => melange(v, b[i], u));
    const o = {};
    for (const k in a) o[k] = melange(a[k], b[k], u);
    return o;
  }

  // ----- Ambiances d’origine (palettes exactes de sunset-scene.js) -----
  const SOURCES = {
    // Palettes reprises telles quelles de sunset-scene.js (8 arrêts : 4 ciel, 4 mer).
    nuit: {
      ciel: ['#070c22', '#151e49', '#394580', '#874c84'],
      mer: ['#334b83', '#193456', '#101b35', '#080d1a'],
      noyau: ['#98cfff', 0.62], halo: ['#749dff', 0.2],
      astre: '#e7f3ff', rayon: 2.1, lune: 1, etoiles: 1, nuages: ['#ac96ed', 0.07],
      ville: [['#262349', 0.8], ['#191f3a', 0.92], ['#101632', 1]],
      fenetres: ['#ffc487', 0.9], reflet: ['#9ccfff', 0.34],
      azimut: 5, hauteur: 16,
      soleil: ['#b9c8ff', 1.45], lumiere: ['#9fb3e8', '#3c4666', 1.5], palmier: '#0d1124'
    },
    matin: {
      ciel: ['#2b649e', '#65bfdf', '#ffdcac', '#fff4d8'],
      mer: ['#86ddd8', '#3d9bb1', '#245476', '#0e2442'],
      noyau: ['#fffbd9', 0.78], halo: ['#fff3d0', 0.44],
      astre: '#fff9e2', rayon: 2.9, lune: 0, etoiles: 0, nuages: ['#fffbea', 0.22],
      ville: [['#507ca9', 0.3], ['#345a81', 0.47], ['#1b3655', 0.67]],
      fenetres: ['#ffc487', 0.42], reflet: ['#ffdd9e', 0.3],
      azimut: -4, hauteur: 13,
      soleil: ['#fff1dc', 2.0], lumiere: ['#f0f7ff', '#a9b6c9', 1.75], palmier: '#243440'
    },
    jour: {
      ciel: ['#2468b4', '#4ea2d8', '#9ad4ea', '#d9f0f2'],
      mer: ['#5fc0c4', '#2f8ba9', '#1d587c', '#102c47'],
      noyau: ['#fffde8', 0.7], halo: ['#fff2c5', 0.34],
      astre: '#fffbe8', rayon: 2.6, lune: 0, etoiles: 0, nuages: ['#ffffff', 0.36],
      ville: [['#6f9cbf', 0.32], ['#42759a', 0.52], ['#28506f', 0.76]],
      fenetres: ['#ffc487', 0.3], reflet: ['#fff5c8', 0.3],
      azimut: 0, hauteur: 58,
      soleil: ['#fff8ee', 2.35], lumiere: ['#eef8ff', '#c9bba8', 1.9], palmier: '#2c3f45'
    },
    coucher: {
      ciel: ['#593f76', '#e76a82', '#ffc079', '#ffe395'],
      mer: ['#f78675', '#78527b', '#253559', '#101932'],
      noyau: ['#ffd899', 0.85], halo: ['#ff9355', 0.5],
      astre: '#ffe1a0', rayon: 3.7, lune: 0, etoiles: 0, nuages: ['#ffcdad', 0.18],
      ville: [['#a65377', 0.35], ['#633766', 0.45], ['#46365d', 0.73]],
      fenetres: ['#ffc487', 0.55], reflet: ['#ffdd9e', 0.45],
      azimut: 5, hauteur: 10.5,
      soleil: ['#ffdfbf', 2.15], lumiere: ['#ffe9df', '#b39ab7', 1.7], palmier: '#181226'
    }
  };

  function aplatir(s) {
    const couleurs = t => teinte(t);
    const fen = teinte(s.fenetres[0] + 'ff');
    return {
      ciel: s.ciel.map(couleurs),
      mer: s.mer.map(couleurs),
      noyau: [...teinte(s.noyau[0]).slice(0, 3), s.noyau[1]],
      halo: [...teinte(s.halo[0]).slice(0, 3), s.halo[1]],
      astre: teinte(s.astre.slice(0, 7)),
      rayon: s.rayon, lune: s.lune, etoiles: s.etoiles,
      nuages: [...teinte(s.nuages[0]).slice(0, 3), s.nuages[1]],
      ville: s.ville.map(v => [...teinte(v[0]).slice(0, 3), v[1]]),
      fenetres: [fen[0], fen[1], fen[2], s.fenetres[1]],
      reflet: [...teinte(s.reflet[0]).slice(0, 3), s.reflet[1]],
      azimut: s.azimut, hauteur: s.hauteur,
      soleil: [...teinte(s.soleil[0]).slice(0, 3), s.soleil[1]],
      palmier: [...teinte(s.palmier).slice(0, 3)],
      lumiere: [...teinte(s.lumiere[0]).slice(0, 3), ...teinte(s.lumiere[1]).slice(0, 3), s.lumiere[2]]
    };
  }
  const NORMES = {};
  for (const nom in SOURCES) NORMES[nom] = aplatir(SOURCES[nom]);

  // Repères horaires : plateaux de nuit, aube/matin, jour, coucher, retour à la nuit.
  const ANCRES = [
    [0, 'nuit'], [5, 'nuit'], [6.6, 'matin'], [9.8, 'jour'], [16.2, 'jour'],
    [18.6, 'coucher'], [20.6, 'coucher'], [22, 'nuit'], [24, 'nuit']
  ];
  function joursDepuis(h) { return ((h % 24) + 24) % 24; }
  function atmosphere(h) {
    h = joursDepuis(h);
    for (let i = 0; i < ANCRES.length - 1; i++) {
      const [h0, n0] = ANCRES[i], [h1, n1] = ANCRES[i + 1];
      if (h >= h0 && h <= h1) {
        let u = (h - h0) / (h1 - h0);
        u = u * u * (3 - 2 * u);
        const a = NORMES[n0], b = NORMES[n1];
        return u === 0 ? a : u === 1 ? b : melange(a, b, u);
      }
    }
    return NORMES.nuit;
  }
  function periode(h) {
    h = joursDepuis(h);
    if (h < 5.5 || h >= 21) return 'nuit';
    if (h < 10) return 'matin';
    if (h < 17) return 'jour';
    return 'coucher';
  }

  // ----- Textures peintes (canvas) -----
  function graine(fixe) {
    let s = fixe >>> 0 || 1;
    return () => {
      s = (s * 16807) % 2147483647;
      return (s - 1) / 2147483646;
    };
  }

  // Skyline : R = silhouette, G = fenêtre allumée, B = 0, alpha = 1 (masques lus par le shader).
  // Creux de skyline autour des azimuts de l’astre (u du cylindre : 0,5 = -Z ; 0,486 = +5° vers +X).
  const CREUX = [[0.49, 0.06]];
  function hauteurMax(u, maxi) {
    let k = 1;
    for (const [c, d] of CREUX) {
      const t = Math.min(1, Math.abs(u - c) / d);
      k = Math.min(k, 0.24 + 0.76 * t * t * (3 - 2 * t));
    }
    return maxi * k;
  }
  function peindreSkyline(fixe, { largeur = 2048, hauteur = 256, mini = 0.1, maxi = 0.62 } = {}) {
    const c = document.createElement('canvas');
    c.width = largeur; c.height = hauteur;
    const g = c.getContext('2d');
    const rnd = graine(fixe);
    g.fillStyle = 'rgb(0,0,0)';
    g.fillRect(0, 0, largeur, hauteur);
    let x = 0;
    while (x < largeur) {
      const bw = Math.round(16 + rnd() * 46);
      const plafond = hauteurMax((x + bw / 2) / largeur, maxi);
      const f = mini + Math.pow(rnd(), 2.1) * Math.max(0.02, plafond - mini);
      const haut = Math.max(8, Math.round(hauteur * Math.min(1, f)));
      let sommet = hauteur - haut;
      g.fillStyle = 'rgb(255,0,0)';
      g.fillRect(x, sommet, bw, haut);
      // Degrés art déco et antennes, pour une silhouette côtière rétro.
      if (rnd() > 0.5) {
        const bw2 = Math.max(4, Math.round(bw * 0.52));
        const h2 = Math.round(haut * (0.12 + rnd() * 0.18));
        g.fillRect(x + Math.round((bw - bw2) / 2), sommet - h2, bw2, h2);
        sommet -= h2;
      }
      if (rnd() > 0.78) {
        const h3 = Math.round(6 + rnd() * 14);
        g.fillStyle = 'rgb(255,0,0)';
        g.fillRect(x + Math.floor(bw / 2), sommet - h3, 2, h3);
      }
      // Fenêtres : petits traits horizontaux allumés (même motif que la vue légère).
      g.fillStyle = 'rgb(255,255,0)';
      for (let y = hauteur - haut + 6; y < hauteur - 4; y += 9) {
        if (rnd() > 0.42) g.fillRect(x + 3, y, Math.max(2, Math.round(bw * 0.22)), 2);
        if (rnd() > 0.62) g.fillRect(x + Math.round(bw * 0.62), y, Math.max(2, Math.round(bw * 0.22)), 2);
      }
      x += bw + (rnd() > 0.82 ? Math.round(rnd() * 9) : 0);
    }
    return c;
  }

  // Palmier en silhouette (tronc courbe + palmes), tracé original inspiré du palmier de sunset-scene.js.
  function peindrePalmier() {
    const c = document.createElement('canvas');
    c.width = 512; c.height = 512;
    const g = c.getContext('2d');
    const rnd = graine(381);
    g.fillStyle = '#ffffff';
    g.save();
    g.translate(256, 186);
    g.scale(0.72, 0.72);
    // Tronc.
    g.beginPath();
    g.moveTo(-6, 0); g.quadraticCurveTo(-40, 120, -32, 420);
    g.lineTo(-8, 420); g.quadraticCurveTo(-32, 120, 6, 0);
    g.fill();
    // Palmes.
    for (let i = 0; i < 14; i++) {
      g.save();
      g.scale(i % 2 ? -1 : 1, 1);
      g.rotate(-1.3 + rnd() * 2.2);
      const longueur = 75 + rnd() * 126;
      for (let j = 0; j < 38; j++) {
        const t = j / 38, px = t * longueur, py = longueur * (1.17 * t * t - 0.83 * t);
        const f = longueur * 0.21 * Math.sin(Math.PI * t) + 4;
        g.beginPath();
        g.moveTo(px, py - 2); g.lineTo(px + 9, py + 5 * t);
        g.quadraticCurveTo(px + 14, py + f * 0.42, px + f * 0.46, py + f);
        g.fill();
      }
      g.restore();
    }
    g.restore();
    return c;
  }

  // Disque solaire doux.
  function peindreDisque() {
    const c = document.createElement('canvas');
    c.width = c.height = 256;
    const g = c.getContext('2d');
    const d = g.createRadialGradient(128, 128, 0, 128, 128, 128);
    d.addColorStop(0, 'rgba(255,255,255,1)');
    d.addColorStop(0.84, 'rgba(255,255,255,1)');
    d.addColorStop(0.93, 'rgba(255,255,255,0.85)');
    d.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = d;
    g.fillRect(0, 0, 256, 256);
    return c;
  }

  // Croissant de lune : disque plein auquel on retire un disque décalé (comme la nuit d’origine).
  function peindreLune() {
    const c = document.createElement('canvas');
    c.width = c.height = 256;
    const g = c.getContext('2d');
    g.fillStyle = '#ffffff';
    g.beginPath(); g.arc(128, 128, 118, 0, Math.PI * 2); g.fill();
    g.globalCompositeOperation = 'destination-out';
    g.beginPath(); g.arc(128 + 66, 128 - 44, 104, 0, Math.PI * 2); g.fill();
    g.globalCompositeOperation = 'source-over';
    return c;
  }

  // Nuage doux (quelques ellipses floues).
  function peindreNuage() {
    const c = document.createElement('canvas');
    c.width = 256; c.height = 128;
    const g = c.getContext('2d');
    const rnd = graine(97);
    for (let i = 0; i < 16; i++) {
      const x = 30 + rnd() * 196, y = 54 + (rnd() - 0.5) * 34;
      const r = 22 + rnd() * 34;
      const d = g.createRadialGradient(x, y, 0, x, y, r);
      d.addColorStop(0, 'rgba(255,255,255,0.5)');
      d.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = d;
      g.beginPath(); g.ellipse(x, y, r * 1.5, r * 0.62, 0, 0, Math.PI * 2); g.fill();
    }
    return c;
  }

  // ----- Shaders -----
  const SHADER_CIEL = {
    vertex: `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragment: `
      varying vec3 vDir;
      uniform vec3 uCiel0, uCiel1, uCiel2, uCiel3;
      uniform vec4 uNoyau, uHalo;
      uniform vec3 uAstreDir;
      uniform float uEtoiles;
      float hasard(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
      void main() {
        vec3 d = normalize(vDir);
        float u = clamp(1.0 - d.y, 0.0, 1.0);
        vec3 col = uCiel0;
        col = mix(col, uCiel1, smoothstep(0.0, 0.39, u));
        col = mix(col, uCiel2, smoothstep(0.39, 0.854, u));
        col = mix(col, uCiel3, smoothstep(0.854, 1.0, u));
        float ang = acos(clamp(dot(d, uAstreDir), -1.0, 1.0));
        float noyau = exp(-pow(ang / 0.09, 2.0));
        float halo = exp(-pow(ang / 0.36, 2.0));
        col = mix(col, uNoyau.rgb, noyau * uNoyau.a);
        col += uHalo.rgb * halo * uHalo.a;
        if (uEtoiles > 0.01) {
          vec3 q = floor(d * 264.0);
          float h = hasard(q);
          float etoile = step(0.9979, h) * smoothstep(0.03, 0.24, d.y);
          col += vec3(0.86, 0.92, 1.0) * etoile * uEtoiles * (0.55 + 0.45 * hasard(q + 1.7));
        }
        gl_FragColor = vec4(col, 1.0);
      }`
  };

  const SHADER_MER = {
    vertex: `
      varying vec3 vMonde;
      void main() {
        vec4 m = modelMatrix * vec4(position, 1.0);
        vMonde = m.xyz;
        gl_Position = projectionMatrix * viewMatrix * m;
      }`,
    fragment: `
      varying vec3 vMonde;
      uniform vec3 uMer0, uMer1, uMer2, uMer3;
      uniform vec2 uAstreXZ, uCamXZ;
      uniform vec4 uReflet, uHaloMer;
      uniform float uTemps;
      float has(float n) { return fract(sin(n) * 43758.5453); }
      void main() {
        float r = clamp(length(vMonde.xz) / 100.0, 0.0, 1.0);
        vec3 col = uMer3;
        col = mix(col, uMer2, smoothstep(0.0, 0.3, r));
        col = mix(col, uMer1, smoothstep(0.3, 0.6, r));
        col = mix(col, uMer0, smoothstep(0.66, 1.0, r));
        // Rides horizontales douces (deux échelles), comme les stries d’eau de la vue légère.
        float lointaine = smoothstep(0.22, 0.72, r);
        float vague1 = smoothstep(0.55, 1.0, sin(vMonde.z * 3.4 + 1.2 * sin(vMonde.x * 0.31 + uTemps * 0.12) + uTemps * 0.22));
        float vague2 = smoothstep(0.62, 1.0, sin(vMonde.z * 8.6 + 1.9 * sin(vMonde.x * 0.72 + uTemps * 0.18) - uTemps * 0.4));
        float hachure = 0.55 + 0.45 * sin(vMonde.x * 0.41 + vMonde.z * 0.13 + uTemps * 0.09);
        // Colonne de reflet de l’astre, calculée depuis l’observateur.
        vec2 dir = normalize(vMonde.xz - uCamXZ + vec2(1e-5));
        float align = max(0.0, dot(dir, uAstreXZ));
        float colonne = pow(align, 140.0) + 0.12 * pow(align, 16.0) * (1.0 - r);
        float eclat = (vague1 * 0.55 * (1.0 - 0.6 * lointaine) + vague2 * 0.45 * lointaine) * hachure
          * (0.12 + colonne * 1.5) * (0.5 + 0.5 * r);
        col = mix(col, uReflet.rgb, clamp(eclat * uReflet.a, 0.0, 0.85));
        col += uHaloMer.rgb * colonne * uHaloMer.a * (1.0 - r) * 0.45;
        float bord = 1.0 - smoothstep(0.55, 0.98, r);
        gl_FragColor = vec4(col, bord * 0.98);
      }`
  };

  const SHADER_SKYLINE = {
    vertex: `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragment: `
      varying vec2 vUv;
      uniform sampler2D uCarte;
      uniform vec4 uVille, uFenetres;
      void main() {
        vec4 t = texture2D(uCarte, vUv);
        vec3 col = mix(uVille.rgb, uFenetres.rgb, clamp(t.g, 0.0, 1.0) * uFenetres.a);
        gl_FragColor = vec4(col, t.r * uVille.a);
      }`
  };

  // ----- Construction -----
  function creer(T, scene, options) {
    const { camera, reduit, soleil, lumiere } = options || {};
    const groupe = new T.Group();
    groupe.name = 'panorama';
    scene.add(groupe);

    // Dôme de ciel : toujours centré sur la caméra, dessiné avant tout le reste.
    const uCiel = {
      uCiel0: { value: new T.Vector3() }, uCiel1: { value: new T.Vector3() },
      uCiel2: { value: new T.Vector3() }, uCiel3: { value: new T.Vector3() },
      uNoyau: { value: new T.Vector4() }, uHalo: { value: new T.Vector4() },
      uAstreDir: { value: new T.Vector3(0, 0.25, -1).normalize() },
      uEtoiles: { value: 0 }
    };
    const materiauCiel = new T.ShaderMaterial({
      uniforms: uCiel, side: T.BackSide, depthWrite: false, depthTest: false, fog: false,
      vertexShader: SHADER_CIEL.vertex, fragmentShader: SHADER_CIEL.fragment
    });
    const dome = new T.Mesh(new T.SphereGeometry(50, 24, 16), materiauCiel);
    dome.frustumCulled = false;
    dome.renderOrder = -1000;
    dome.name = 'panorama-ciel';
    groupe.add(dome);

    // Mer : disque posé sous la villa, alpha fondu vers l’horizon, sans écriture de profondeur.
    const uMer = {
      uMer0: { value: new T.Vector3() }, uMer1: { value: new T.Vector3() },
      uMer2: { value: new T.Vector3() }, uMer3: { value: new T.Vector3() },
      uAstreXZ: { value: new T.Vector2(0, -1) }, uCamXZ: { value: new T.Vector2() },
      uReflet: { value: new T.Vector4() }, uHaloMer: { value: new T.Vector4() },
      uTemps: { value: 0 }
    };
    const materiauMer = new T.ShaderMaterial({
      uniforms: uMer, transparent: true, depthWrite: false, fog: false,
      vertexShader: SHADER_MER.vertex, fragmentShader: SHADER_MER.fragment
    });
    const mer = new T.Mesh(new T.CircleGeometry(100, 72).rotateX(-Math.PI / 2), materiauMer);
    mer.position.y = -0.35;
    mer.renderOrder = -50;
    mer.name = 'panorama-mer';
    groupe.add(mer);


    // Trois plans de skyline en anneau : proche, moyen, lointain (parallaxe en orbite).
    const texCiel = [peindreSkyline(41, { maxi: 0.58 }), peindreSkyline(97, { maxi: 0.62 }),
      peindreSkyline(173, { maxi: 0.68 })];
    const couches = [
      { rayon: 56, hauteur: 26, ordre: -10 }, { rayon: 74, hauteur: 30, ordre: -20 },
      { rayon: 90, hauteur: 34, ordre: -30 }
    ];
    const skyline = couches.map((c, i) => {
      const texture = new T.CanvasTexture(texCiel[i]);
      texture.colorSpace = T.NoColorSpace;
      texture.wrapS = T.ClampToEdgeWrapping;
      texture.minFilter = T.LinearFilter;
      texture.magFilter = T.LinearFilter;
      texture.generateMipmaps = false;
      const mat = new T.ShaderMaterial({
        uniforms: {
          uCarte: { value: texture }, uVille: { value: new T.Vector4() },
          uFenetres: { value: new T.Vector4() }
        },
        transparent: true, depthWrite: false, side: T.BackSide, fog: false,
        vertexShader: SHADER_SKYLINE.vertex, fragmentShader: SHADER_SKYLINE.fragment
      });
      const mesh = new T.Mesh(new T.CylinderGeometry(c.rayon, c.rayon, c.hauteur, 96, 1, true), mat);
      mesh.position.y = c.hauteur / 2;
      mesh.renderOrder = c.ordre;
      mesh.name = 'panorama-ville-' + i;
      groupe.add(mesh);
      return { mesh, mat };
    });

    // Astre : disque solaire et croissant de lune, croisés selon l’heure.
    const texDisque = new T.CanvasTexture(peindreDisque());
    const texLune = new T.CanvasTexture(peindreLune());
    for (const t of [texDisque, texLune]) t.colorSpace = T.SRGBColorSpace;
    const astre = new T.Sprite(new T.SpriteMaterial({
      map: texDisque, transparent: true, depthWrite: false, fog: false
    }));
    const lune = new T.Sprite(new T.SpriteMaterial({
      map: texLune, transparent: true, depthWrite: false, fog: false
    }));
    for (const s of [astre, lune]) {
      s.renderOrder = -25;
      s.name = 'panorama-astre';
      groupe.add(s);
    }

    // Nuages : quelques sprites doux, dérive très lente.
    const texNuage = new T.CanvasTexture(peindreNuage());
    texNuage.colorSpace = T.SRGBColorSpace;
    const nuages = new T.Group();
    nuages.renderOrder = -40;
    groupe.add(nuages);
    const rndN = graine(29);
    for (let i = 0; i < 12; i++) {
      const s = new T.Sprite(new T.SpriteMaterial({
        map: texNuage, transparent: true, depthWrite: false, fog: false
      }));
      const angle = (i / 12) * Math.PI * 2 + (rndN() - 0.5) * 0.4;
      const rayon = 58 + rndN() * 16;
      s.position.set(Math.sin(angle) * rayon, 26 + rndN() * 20, -Math.cos(angle) * rayon);
      const l = 34 + rndN() * 30;
      s.scale.set(l, l * 0.42, 1);
      s.renderOrder = -40;
      s.userData.opacite = 0.55 + rndN() * 0.6;
      nuages.add(s);
    }

    // Rive : bande de sable en arc du côté de l’astre (les palmiers y sont plantés : rien ne sort
    // de l’eau). Rayon 30–38 m, azimut -62° à +62° depuis -Z.
    const RIVE = { interieur: 29.5, exterieur: 38.5, y: -0.16 };
    const rive = new T.Mesh(
      new T.RingGeometry(RIVE.interieur, RIVE.exterieur, 72, 1, Math.PI / 2 - 1.08, 2.16).rotateX(-Math.PI / 2),
      new T.MeshStandardMaterial({ color: 0x6a5a4d, roughness: 1, metalness: 0, side: T.DoubleSide }));
    rive.position.y = RIVE.y;
    rive.receiveShadow = true;
    rive.renderOrder = -8;
    rive.name = 'panorama-rive';
    groupe.add(rive);

    // Palmiers : silhouettes dressées sur la rive, face caméra (sprites).
    const texPalmier = new T.CanvasTexture(peindrePalmier());
    texPalmier.colorSpace = T.SRGBColorSpace;
    const palmiers = [];
    const PALMIERS = [
      [-56, 33.5, 15.5], [-44, 35.5, 14.5], [-33, 31.5, 15], [-22, 35, 16], [-11, 32.5, 14.5],
      [10, 34.5, 15], [21, 32, 16], [33, 35.5, 14.5], [45, 32.5, 15], [57, 34.5, 15.5]
    ];
    for (const [az, rayon, haut] of PALMIERS) {
      const s = new T.Sprite(new T.SpriteMaterial({
        map: texPalmier, transparent: true, depthWrite: false, fog: false,
        color: new T.Color('#10142a'), alphaTest: 0.3
      }));
      const a = az * Math.PI / 180;
      s.position.set(Math.sin(a) * rayon, haut / 2 - 0.1 + RIVE.y, -Math.cos(a) * rayon);
      s.scale.set(haut, haut, 1);
      s.renderOrder = -7;
      s.name = 'panorama-palmier';
      groupe.add(s);
      palmiers.push(s);
    }

    // ----- État -----
    let figee = null, dernierControle = -1, courante = atmosphere(12), depart = performance.now();
    const duree = () => (reduit && reduit.matches ? 0 : (performance.now() - depart) / 1000);
    function heure() {
      if (figee !== null) return figee;
      const d = new Date();
      return d.getHours() + d.getMinutes() / 60 + d.getSeconds() / 3600;
    }
    function v3(c, cible) { return cible.set(c[0], c[1], c[2]); }
    function v4(c, cible) { return cible.set(c[0], c[1], c[2], c[3]); }

    function rafraichir(cam) {
      const h = heure();
      // Recalcul de l’atmosphère seulement quand l’heure a bougé (1/600 h = 6 s de transition).
      if (dernierControle < 0 || Math.abs(h - dernierControle) > 1 / 600 || figee !== null) {
        courante = atmosphere(h);
        dernierControle = h;
      }
      const A = courante;
      const temps = duree();
      // Direction de l’astre : azimut depuis -Z vers +X, hauteur au-dessus de l’horizon.
      const az = A.azimut * Math.PI / 180, el = A.hauteur * Math.PI / 180;
      const dir = new T.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
      const position = (cam || camera).position;

      dome.position.copy(position);
      v3(A.ciel[0], uCiel.uCiel0.value); v3(A.ciel[1], uCiel.uCiel1.value);
      v3(A.ciel[2], uCiel.uCiel2.value); v3(A.ciel[3], uCiel.uCiel3.value);
      v4(A.noyau, uCiel.uNoyau.value); v4(A.halo, uCiel.uHalo.value);
      uCiel.uAstreDir.value.copy(dir);
      uCiel.uEtoiles.value = A.etoiles;

      v3(A.mer[0], uMer.uMer0.value); v3(A.mer[1], uMer.uMer1.value);
      v3(A.mer[2], uMer.uMer2.value); v3(A.mer[3], uMer.uMer3.value);
      uMer.uAstreXZ.value.set(Math.sin(az), -Math.cos(az)).normalize();
      uMer.uCamXZ.value.set(position.x, position.z);
      v4(A.reflet, uMer.uReflet.value);
      uMer.uHaloMer.value.set(A.halo[0], A.halo[1], A.halo[2], A.halo[3]);
      uMer.uTemps.value = temps;

      for (let i = 0; i < skyline.length; i++) {
        const v = A.ville[i];
        skyline[i].mat.uniforms.uVille.value.set(v[0], v[1], v[2], v[3]);
        v4(A.fenetres, skyline[i].mat.uniforms.uFenetres.value);
      }

      // Astre à 88 m devant la caméra : taille angulaire d’origine, halo porté par le ciel.
      const D = 88;
      astre.position.copy(position).addScaledVector(dir, D);
      lune.position.copy(astre.position);
      const taille = 2 * D * Math.tan(A.rayon * Math.PI / 180);
      astre.scale.set(taille, taille, 1);
      lune.scale.set(taille, taille, 1);
      astre.material.color.setRGB(A.astre[0], A.astre[1], A.astre[2], T.SRGBColorSpace);
      lune.material.color.setRGB(A.astre[0], A.astre[1], A.astre[2], T.SRGBColorSpace);
      astre.material.opacity = 1 - A.lune;
      lune.material.opacity = A.lune;
      astre.visible = A.lune < 0.99;
      lune.visible = A.lune > 0.01;

      nuages.rotation.y = temps * 0.0012;
      for (const s of nuages.children) {
        s.material.color.setRGB(A.nuages[0], A.nuages[1], A.nuages[2], T.SRGBColorSpace);
        s.material.opacity = A.nuages[3] * s.userData.opacite;
      }

      for (const s of palmiers) s.material.color.setRGB(A.palmier[0], A.palmier[1], A.palmier[2], T.SRGBColorSpace);

      // Éclairage de la villa : la palette suit l’heure, l’intérieur reste toujours lisible.
      if (soleil) {
        soleil.color.setRGB(A.soleil[0], A.soleil[1], A.soleil[2], T.SRGBColorSpace);
        soleil.intensity = A.soleil[3];
      }
      if (lumiere) {
        lumiere.color.setRGB(A.lumiere[0], A.lumiere[1], A.lumiere[2], T.SRGBColorSpace);
        lumiere.groundColor.setRGB(A.lumiere[3], A.lumiere[4], A.lumiere[5], T.SRGBColorSpace);
        lumiere.intensity = A.lumiere[6];
      }
      return A;
    }

    function figer(h) {
      figee = (h === null || h === undefined) ? null : Number(h);
      dernierControle = -1;
      return figee;
    }

    function etat() {
      const h = heure();
      const A = atmosphere(h);
      return {
        heure: Number(joursDepuis(h).toFixed(3)), periode: periode(h), figee,
        hauteur: Number(A.hauteur.toFixed(1)), azimut: Number(A.azimut.toFixed(1)),
        lune: Number(A.lune.toFixed(2)), etoiles: Number(A.etoiles.toFixed(2)),
        ciel: A.ciel.map(hexDe), mer: A.mer.map(hexDe),
        ville: A.ville.map(v => [hexDe(v), Number(v[3].toFixed(2))]),
        plans: skyline.length, palmiers: palmiers.length, nuages: nuages.children.length,
        anim: duree() > 0
      };
    }

    // Boucle d’animation légère (30 i/s) : n’appelle le rendu que quand la page est visible.
    function animer(rendu) {
      let raf = 0, dernier = 0;
      function boucle(t) {
        raf = requestAnimationFrame(boucle);
        if (document.hidden || t - dernier < 1000 / 30) return;
        dernier = t;
        rendu(t);
      }
      raf = requestAnimationFrame(boucle);
      return () => cancelAnimationFrame(raf);
    }

    // Position écran (repère NDC -1..1) d’un point de chaque plan de skyline, pour mesurer la parallaxe.
    function projeter(azDeg = 0) {
      const a = (azDeg || 0) * Math.PI / 180;
      return couches.map(c => {
        const p = new T.Vector3(Math.sin(a) * c.rayon, 6, -Math.cos(a) * c.rayon).project(camera);
        return { rayon: c.rayon, x: Number(p.x.toFixed(4)), y: Number(p.y.toFixed(4)) };
      });
    }

    return { groupe, rafraichir, figer, heure, etat, animer, projeter };
  }

  return { creer, atmosphere, periode, SOURCES };
})();
