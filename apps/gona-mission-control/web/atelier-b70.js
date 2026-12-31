'use strict';
/* L'Atelier — Salle technique B70 (annexe isométrique du mode RÉEL).

   Petite pièce excentrée, reliée à la Production par un court passage et un câble,
   dans le style de la coupe nocturne (socle, ardoise, arête claire, lampe chaude).
   Elle montre l'état réel du GPU Intel Arc Pro B70 du Ryzen :

     - afficheur : température °C du capteur « pkg » + état (ACTIF / CHARGÉ / ARRÊTÉ / INCONNU) ;
     - ventilateur : tourne à la vitesse mesurée (fan1_input) ; arrêté seulement si 0 tr/min mesuré ;
       capteur absent => ventilateur figé marqué « ? » et voyant de calcul animé selon l'activité ;
     - au clic/toucher : panneau détaillé (services, modèles, charge, VRAM, occupation, sources) ;
     - données relues toutes les 4 s, horodatées ; au-delà de 15 s sans relevé : « PÉRIMÉ » ;
       aucune valeur inventée : une mesure absente s'affiche « — » ou « inconnu ».

   Respecte prefers-reduced-motion : aucun mouvement (ventilateur figé, voyant fixe).
   Aucune écriture, aucun appel de complétion : uniquement GET /api/atelier/b70 (lecture seule). */

window.AtelierB70 = (() => {
  const SALLE = {
    x0: 14.6, y0: 9.3, x1: 17.2, y1: 11.1, label: 'Salle technique B70', couleur: 0x8de0ff,
    sol: 0x455873, sol2: 0x3d4f68, murG: 0x4e6280, murD: 0x3c4f68,
  };
  // Passage court depuis l'arête avant droite de la Production (x = 13), au-dessus de son enseigne.
  const PASSAGE = { x0: 13.0, y0: 9.38, x1: 14.6, y1: 9.98 };
  const PORTE_AD = [0.044, 0.378];         // ouverture du mur gauche de l'annexe vers le passage
  const SLAB = 10;
  const MARGE = 0.32;
  const PERIODE_MS = 4000;
  const FRAICHEUR_MS = 15000;
  const TEINTE_ETAT = { actif: '#8df0a1', charge: '#ffd58b', arrete: '#9fb9d6', inconnu: '#c2ccd8' };
  const MOT_ETAT = { actif: 'ACTIF', charge: 'CHARGÉ', arrete: 'ARRÊTÉ', inconnu: 'INCONNU' };

  let D = null;                 // décor / fonctions de la scène (fournis par atelier.js)
  let cont = null, plaque = null, ecran = null, ecranL1 = null, ecranL2 = null;
  let fanA = null, fanB = null, led = null, marqueVent = null;
  let base = { plaque: null, ecran: null };
  let courbe = null, recu = 0, erreur = null, enVol = false, minuteur = null, actif = false;
  let fond = null;

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const heures = iso => { try { return new Date(iso).toLocaleTimeString('fr-FR', { hour12: false }); } catch (e) { return ''; } };

  // -- état lisible (jamais de valeur inventée) ----------------------------------------------------
  function frais() { return recu > 0 && (Date.now() - recu) <= FRAICHEUR_MS && !erreur; }
  function ageS() { return recu ? Math.round((Date.now() - recu) / 1000) : null; }

  function lecture() {
    const d = courbe;
    if (!d) {
      return { dispo: false, temp: '— °C', etat: 'inconnu', mot: 'DONNÉES INDISPONIBLES', pct: '',
        couleur: TEINTE_ETAT.inconnu, perime: false, age: null, fanRpm: null, fanEtat: 'inconnu' };
    }
    const dispo = d.disponible !== false;
    if (!dispo) {
      return { dispo: false, temp: '— °C', etat: 'inconnu', mot: 'INDISPONIBLE', pct: '',
        couleur: TEINTE_ETAT.inconnu, perime: false, age: ageS(), fanRpm: null, fanEtat: 'inconnu', raison: d.raison || '' };
    }
    const t = d.temperature ? d.temperature.courante_c : null;
    const temp = (typeof t === 'number') ? t.toFixed(1) + ' °C' : '— °C';
    const e = (d.etat in MOT_ETAT) ? d.etat : 'inconnu';
    const pct = (d.activite && typeof d.activite.gpu_pct === 'number') ? Math.round(d.activite.gpu_pct) + ' %' : '';
    const fanRpm = d.ventilateur ? d.ventilateur.rpm : null;
    const fanEtat = d.ventilateur ? d.ventilateur.etat : 'inconnu';
    const perime = !frais();
    const mot = MOT_ETAT[e] + (pct ? ' ' + pct : '');
    return { dispo: true, temp, etat: e, mot, pct, couleur: perime ? '#ffb08a' : (TEINTE_ETAT[e] || TEINTE_ETAT.inconnu),
      perime, age: ageS(), fanRpm, fanEtat };
  }

  // -- construction de l'annexe dans le monde isométrique -------------------------------------------
  function dessiner() {
    const iso = D.iso, poly = D.poly, trait = D.trait, quadMur = D.quadMur, PAL = D.PAL, WALL = D.WALL;
    cont = new PIXI.Container();
    cont.zIndex = 6;                       // au-dessus des pièces (0) et du décor (5), sous les enseignes (100)
    const r = SALLE;

    // -- passage + câble depuis la Production ----------------------------------------------------
    const g = new PIXI.Graphics();
    const nx = 4, ny = 2;
    for (let ix = 0; ix < nx; ix++) for (let iy = 0; iy < ny; iy++) {
      const ax = PASSAGE.x0 + (PASSAGE.x1 - PASSAGE.x0) * ix / nx, bx = PASSAGE.x0 + (PASSAGE.x1 - PASSAGE.x0) * (ix + 1) / nx;
      const ay = PASSAGE.y0 + (PASSAGE.y1 - PASSAGE.y0) * iy / ny, by = PASSAGE.y0 + (PASSAGE.y1 - PASSAGE.y0) * (iy + 1) / ny;
      poly(g, [iso(ax, ay), iso(bx, ay), iso(bx, by), iso(ax, by)], ((ix + iy) % 2 === 0) ? PAL.ardoiseClaire : PAL.ardoise);
    }
    for (let ix = 0; ix <= nx; ix++) { const x = PASSAGE.x0 + (PASSAGE.x1 - PASSAGE.x0) * ix / nx; trait(g, iso(x, PASSAGE.y0), iso(x, PASSAGE.y1), PAL.joint, 1.3, 0.85); }
    trait(g, iso(PASSAGE.x0, PASSAGE.y1), iso(PASSAGE.x1, PASSAGE.y1), SALLE.couleur, 1.5, 0.45);
    trait(g, iso(PASSAGE.x0, PASSAGE.y0), iso(PASSAGE.x1, PASSAGE.y0), SALLE.couleur, 1.5, 0.45);
    // câble d'alimentation / données : tirets cyan posés au sol du passage
    const cable = new PIXI.Graphics();
    const cy = (PASSAGE.y0 + PASSAGE.y1) / 2 + 0.12;
    for (let x = PASSAGE.x0 + 0.06; x < PASSAGE.x1 - 0.06; x += 0.15) {
      trait(cable, iso(x, cy), iso(Math.min(PASSAGE.x1 - 0.04, x + 0.08), cy), 0x8de0ff, 2.6, 0.9);
    }
    g.addChild(cable);
    // deux chevrons discrets de circulation vers l'annexe (comme les couloirs de la scène)
    for (const x of [PASSAGE.x0 + 0.42, PASSAGE.x0 + 0.82]) {
      const s = 0.2;
      trait(g, iso(x, cy - s), iso(x + s, cy), PAL.lampe, 2.2, 0.9);
      trait(g, iso(x, cy + s), iso(x + s, cy), PAL.lampe, 2.2, 0.9);
    }

    // -- dalle + socle de l'annexe (même facture que le socle global) -------------------------------
    const b = { x0: r.x0 - MARGE, y0: r.y0 - MARGE, x1: r.x1 + MARGE, y1: r.y1 + MARGE };
    const [A, B, C, Dd] = [iso(b.x0, b.y0), iso(b.x1, b.y0), iso(b.x1, b.y1), iso(b.x0, b.y1)];
    poly(g, [B, C, { x: C.x, y: C.y + SLAB }, { x: B.x, y: B.y + SLAB }], PAL.socleDroit);
    poly(g, [Dd, C, { x: C.x, y: C.y + SLAB }, { x: Dd.x, y: Dd.y + SLAB }], PAL.socleGauche);
    poly(g, [A, B, C, Dd], PAL.socle);
    trait(g, B, C, PAL.arete, 1.6, 0.5);
    trait(g, Dd, C, PAL.arete, 1.6, 0.4);

    // -- sol : dalles fines ardoise + joints + liseré de zone ----------------------------------------
    const pas = 0.5;
    const nxS = Math.round((r.x1 - r.x0) / pas), nyS = Math.round((r.y1 - r.y0) / pas);
    for (let ix = 0; ix < nxS; ix++) for (let iy = 0; iy < nyS; iy++) {
      const ax = r.x0 + ix * pas, ay = r.y0 + iy * pas;
      poly(g, [iso(ax, ay), iso(ax + pas, ay), iso(ax + pas, ay + pas), iso(ax, ay + pas)],
        ((ix + iy) % 2 === 0) ? r.sol : r.sol2);
    }
    poly(g, [iso(r.x0, r.y0), iso(r.x1, r.y0), iso(r.x1, r.y1), iso(r.x0, r.y1)], r.couleur, 0.08);
    for (let ix = 0; ix <= nxS; ix++) { const x = r.x0 + ix * pas; trait(g, iso(x, r.y0), iso(x, r.y1), PAL.joint, 1.2, 0.8); }
    for (let iy = 0; iy <= nyS; iy++) { const y = r.y0 + iy * pas; trait(g, iso(r.x0, y), iso(r.x1, y), PAL.joint, 1.2, 0.8); }
    g.poly([iso(r.x0, r.y1), iso(r.x1, r.y1), iso(r.x1, r.y0), iso(r.x0, r.y0), iso(r.x0, r.y1)])
      .stroke({ width: 1.6, color: r.couleur, alpha: 0.42 });
    cont.addChild(g);

    // -- murs : « ab » plein, « ad » ouvert sur le passage -------------------------------------------
    const murs = new PIXI.Graphics();
    const mur = (x0, y0, x1, y1, couleur) => quadMur(murs, iso(x0, y0), iso(x1, y1), WALL, couleur);
    mur(r.x0, r.y0, r.x1, r.y0, r.murG);                                    // mur du fond (ab)
    const t = PORTE_AD;
    mur(r.x0, r.y0, r.x0, r.y0 + (r.y1 - r.y0) * t[0], r.murD);            // mur gauche avant l'ouverture
    mur(r.x0, r.y0 + (r.y1 - r.y0) * t[1], r.x0, r.y1, r.murD);            // mur gauche après l'ouverture
    // embrasure et linteau de l'ouverture
    const pa = iso(r.x0, r.y0 + (r.y1 - r.y0) * t[0]), pb = iso(r.x0, r.y0 + (r.y1 - r.y0) * t[1]);
    trait(murs, pa, pb, 0x0a1522, 3, 0.9);
    trait(murs, { x: pa.x, y: pa.y - WALL }, { x: pb.x, y: pb.y - WALL }, 0x8de0ff, 2, 0.75);
    // arête cyan d'identité (comme la Production) sur le mur du fond
    trait(murs, iso(r.x0, r.y0), iso(r.x1, r.y0), r.couleur, 2, 0.75);
    cont.addChild(murs);

    // -- la machine B70 : armoire technique sur la dalle -------------------------------------------------
    const m = { x0: 15.02, y0: 9.55, x1: 16.32, y1: 10.45, h: 64 };
    const mg = new PIXI.Graphics();
    const at = iso(m.x0, m.y0, m.h), bt = iso(m.x1, m.y0, m.h), ct = iso(m.x1, m.y1, m.h), dt = iso(m.x0, m.y1, m.h);
    poly(mg, [dt, ct, { x: ct.x, y: ct.y + m.h }, { x: dt.x, y: dt.y + m.h }], 0x2b3f57);  // face gauche (y = y1)
    poly(mg, [bt, ct, { x: ct.x, y: ct.y + m.h }, { x: bt.x, y: bt.y + m.h }], 0x1f3048);  // face droite (x = x1)
    poly(mg, [at, bt, ct, dt], 0x3a5473);                                                 // dessus
    trait(mg, at, bt, 0x9fc7e8, 1.6, 0.8); trait(mg, bt, ct, 0x9fc7e8, 1.6, 0.8);
    trait(mg, ct, { x: ct.x, y: ct.y + m.h }, 0x0a1522, 1.6, 0.8);
    trait(mg, dt, { x: dt.x, y: dt.y + m.h }, 0x0a1522, 1.8, 0.85);
    trait(mg, bt, { x: bt.x, y: bt.y + m.h }, 0x0a1522, 1.8, 0.85);
    for (let k = 1; k <= 5; k++) {               // grille d'aération sur le dessus
      const f = k / 6;
      trait(mg, iso(m.x0 + (m.x1 - m.x0) * 0.15, m.y0 + (m.y1 - m.y0) * f, m.h),
        iso(m.x0 + (m.x1 - m.x0) * 0.85, m.y0 + (m.y1 - m.y0) * f, m.h), 0x1a2a3f, 1.4, 0.8);
    }
    cont.addChild(mg);

    // nom « B70 » sur la face gauche, sous l'afficheur
    const faceG = iso((m.x0 + m.x1) / 2, m.y1, m.h * 0.26);
    const nomB70 = new PIXI.Text({ text: 'B70', style: {
      fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif', fontSize: 13, fontWeight: '800',
      fill: '#eaf6ff', stroke: { color: '#0a1728', width: 3 }, letterSpacing: 1 } });
    nomB70.anchor.set(0.5); nomB70.position.set(faceG.x, faceG.y); nomB70.eventMode = 'none';
    cont.addChild(nomB70);

    // ventilateurs sur la face droite de l'armoire (rotatifs selon le capteur réel)
    const faireVent = (cx, cy, rayon) => {
      const c = new PIXI.Container(); c.position.set(cx, cy);
      const bague = new PIXI.Graphics();
      bague.circle(0, 0, rayon).fill({ color: 0x0b1626, alpha: 0.92 });
      bague.circle(0, 0, rayon).stroke({ width: 1.5, color: 0x8de0ff, alpha: 0.75 });
      c.addChild(bague);
      const rot = new PIXI.Container();
      const pales = new PIXI.Graphics();
      for (let i = 0; i < 5; i++) {
        const a = (i * 2 * Math.PI) / 5;
        const x1 = Math.cos(a) * rayon * 0.82, y1 = Math.sin(a) * rayon * 0.82;
        pales.moveTo(0, 0).lineTo(x1, y1).stroke({ width: 2, color: 0xbfe6ff, alpha: 0.9, cap: 'round' });
        pales.circle(x1, y1, rayon * 0.16).fill({ color: 0xbfe6ff, alpha: 0.85 });
      }
      pales.circle(0, 0, rayon * 0.22).fill({ color: 0x8de0ff, alpha: 0.95 });
      rot.addChild(pales); c.addChild(rot);
      c.eventMode = 'none';
      return { c, rot };
    };
    const faceD = iso(m.x1, (m.y0 + m.y1) / 2, m.h * 0.70);
    fanA = faireVent(faceD.x, faceD.y, 8);
    fanB = faireVent(faceD.x, faceD.y + 27, 8);
    cont.addChild(fanA.c, fanB.c);

    // marque « ? » du ventilateur quand le capteur manque (jamais un 0 inventé)
    marqueVent = new PIXI.Text({ text: 'vent. ?', style: {
      fontFamily: 'ui-monospace, monospace', fontSize: 7, fontWeight: '700', fill: '#ffb08a',
      stroke: { color: '#0a1728', width: 2.5 } } });
    marqueVent.anchor.set(0.5); marqueVent.position.set(faceD.x, fanB.c.y + 15);
    marqueVent.visible = false; marqueVent.eventMode = 'none';
    cont.addChild(marqueVent);

    // afficheur monté sur l'armoire (lisible une fois la pièce ouverte)
    const posEcran = iso((m.x0 + m.x1) / 2, m.y1, m.h * 0.72);
    const boitier = new PIXI.Graphics();
    boitier.roundRect(-21, -9, 42, 18, 3).fill({ color: 0x07131f, alpha: 0.96 });
    boitier.roundRect(-21, -9, 42, 18, 3).stroke({ width: 1.1, color: 0x2c4563 });
    ecran = new PIXI.Container(); ecran.position.set(posEcran.x, posEcran.y); ecran.eventMode = 'none';
    ecran.addChild(boitier);
    ecranL1 = new PIXI.Text({ text: '— °C', style: { fontFamily: 'ui-monospace, monospace', fontSize: 9, fontWeight: '700', fill: '#eaf6ff' } });
    ecranL2 = new PIXI.Text({ text: 'DONNÉES INDISPONIBLES', style: { fontFamily: 'ui-monospace, monospace', fontSize: 5, fontWeight: '700', fill: '#8fa3b8' } });
    ecranL1.anchor.set(0.5, 0); ecranL1.position.set(0, -8.5); ecranL2.anchor.set(0.5, 0); ecranL2.position.set(0, 1.5);
    ecran.addChild(ecranL1, ecranL2);
    base.ecran = { x: posEcran.x, y: posEcran.y };
    cont.addChild(ecran);

    // voyant de calcul (allumé selon l'activité réelle ; animé si le ventilateur est inconnu)
    led = new PIXI.Graphics();
    led.circle(0, 0, 2.6).fill('#33465c');
    led.position.set(posEcran.x + 26, posEcran.y - 9);
    led.eventMode = 'none';
    cont.addChild(led);

    // -- plaque de lecture en tête d'annexe (taille constante à l'écran) -------------------------------
    plaque = new PIXI.Container();
    const fondPlaque = new PIXI.Graphics();
    fondPlaque.roundRect(-92 + 1, 3, 184, 46, 10).fill({ color: 0x050c16, alpha: 0.5 });
    fondPlaque.roundRect(-92, 0, 184, 46, 10).fill({ color: 0x0c1a2c, alpha: 0.95 });
    fondPlaque.poly([-6, 0, 6, 0, 0, -8]).fill({ color: 0x0c1a2c, alpha: 0.95 });   // queue vers le haut (plaque sous l'annexe)
    fondPlaque.roundRect(-92, 0, 184, 46, 10).stroke({ width: 1.5, color: 0x2c4563 });
    fondPlaque.roundRect(-88, 41.5, 176, 2.5, 1.2).fill({ color: SALLE.couleur, alpha: 0.85 });
    const titre = new PIXI.Text({ text: SALLE.label, style: {
      fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif', fontSize: 12, fontWeight: '700', fill: '#f1f7ff' } });
    titre.anchor.set(0.5, 0); titre.position.set(0, 5);
    base.plaque = new PIXI.Text({ text: '— °C · en attente', style: {
      fontFamily: 'ui-monospace, monospace', fontSize: 15, fontWeight: '800', fill: '#eaf6ff' } });
    base.plaque.anchor.set(0.5, 0); base.plaque.position.set(0, 21);
    plaque.addChild(fondPlaque, titre, base.plaque);
    // sous l'annexe, hors de la zone Production et au-dessus des étiquettes d'agents
    plaque.position.set((r.x0 + r.x1 - r.y0 - r.y1) / 2 * D.TW, (r.x1 + r.y1) * D.TH + 16);
    plaque.eventMode = 'static'; plaque.cursor = 'pointer';
    plaque.hitArea = new PIXI.Rectangle(-92, -10, 184, 60);
    plaque.on('pointertap', () => { if (D.drag() < 8) entrer(); });
    plaque.zIndex = 150;
    if (D.world) D.world.addChild(plaque);

    // -- zone cliquable de la pièce ---------------------------------------------------------------------
    const hit = new PIXI.Graphics();
    poly(hit, [iso(r.x0, r.y0), iso(r.x1, r.y0), iso(r.x1, r.y1), iso(r.x0, r.y1)], 0xffffff, 0.001);
    hit.eventMode = 'static'; hit.cursor = 'pointer';
    hit.on('pointertap', () => { if (D.drag() < 8) entrer(); });
    cont.addChild(hit);

    if (D.world) D.world.addChild(cont);
  }

  function entrer() {
    if (D && typeof D.entrerSalle === 'function') D.entrerSalle('b70');
  }

  // -- données réelles -------------------------------------------------------------------------------
  function majAffichage() {
    const l = lecture();
    if (base.plaque) { base.plaque.text = l.temp + ' · ' + l.mot; base.plaque.style.fill = l.couleur; }
    if (ecranL1) ecranL1.text = l.dispo ? l.temp : '— °C';
    if (ecranL2) {
      ecranL2.text = l.dispo ? (l.mot + (l.perime ? ' · PÉRIMÉ' : '')) : (courbe && courbe.raison ? 'INDISPONIBLE' : 'DONNÉES INDISPONIBLES');
      ecranL2.style.fill = l.couleur;
    }
    if (marqueVent) marqueVent.visible = !!(l.dispo && l.fanEtat === 'inconnu');
    if (led) {
      const actifCalcul = l.dispo && l.etat === 'actif';
      led.clear();
      led.circle(0, 0, 3.4).fill({ color: actifCalcul ? (l.perime ? '#ffb08a' : '#8df0a1') : (l.etat === 'charge' ? '#ffd58b' : '#33465c'),
        alpha: actifCalcul ? 1 : 0.85 });
    }
    if (fanA) {
      const etatCoupe = !l.dispo || l.fanEtat === 'arrete' || l.fanEtat === 'inconnu';
      for (const f of [fanA, fanB]) f.c.alpha = etatCoupe ? 0.55 : 1;
    }
  }

  function planifier() {
    clearTimeout(minuteur); minuteur = null;
    if (!actif) return;
    minuteur = setTimeout(demander, PERIODE_MS);
  }

  async function demander() {
    clearTimeout(minuteur); minuteur = null;
    if (!actif) return;
    if (enVol) return;
    enVol = true;
    const ctrl = new AbortController();
    const garde = setTimeout(() => ctrl.abort(), 3500);
    try {
      const r = await fetch('/api/atelier/b70', { cache: 'no-store', signal: ctrl.signal });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      courbe = d; recu = Date.now(); erreur = null;
    } catch (e) {
      erreur = (e && e.name === 'AbortError') ? 'délai dépassé' : ((e && e.message) || 'échec réseau');
    } finally { clearTimeout(garde); enVol = false; }
    majAffichage();
    if (D && D.salleActive && D.salleActive() && typeof D.dessinerPanneau === 'function') D.dessinerPanneau();
    if (D && D.rafraichirLieu) D.rafraichirLieu();
    planifier();
  }

  async function rafraichir() { if (actif) await demander(); }

  // -- animation (boucle de la scène) ---------------------------------------------------------------
  function animer(dt, temps) {
    if (!cont) return;
    // la plaque reste lisible à tout zoom : taille presque constante à l'écran
    if (D && D.cam && plaque) {
      const z = D.cam().z || 1;
      const k = clamp(0.95 / z, 0.55, 1.9);
      plaque.scale.set(k);
      plaque.position.set((SALLE.x0 + SALLE.x1 - SALLE.y0 - SALLE.y1) / 2 * D.TW,
        (SALLE.x1 + SALLE.y1) * D.TH + 16);
    }
    // ais-je un relevé encore frais ? sinon on fige (aucune animation qui laisse croire à du calcul)
    const l = lecture();
    const reduit = !!(D && D.mouvementReduit && D.mouvementReduit.matches);
    const anime = actif && l.dispo && !l.perime && !reduit;
    if (fanA && fanB) {
      if (anime && l.fanEtat === 'tourne' && l.fanRpm > 0) {
        const tourS = clamp(l.fanRpm / 1050, 0.4, 4.5);      // tours par seconde proportionnels aux tr/min mesurés
        const d = dt * tourS * Math.PI * 2;
        fanA.rot.rotation += d; fanB.rot.rotation += d * 0.94;
      }
    }
    if (led) {
      // voyant de calcul : clignote doucement quand le calcul est actif ET que le ventilateur est inconnu
      const clignote = anime && l.fanEtat === 'inconnu' && l.etat === 'actif';
      led.alpha = clignote ? (0.55 + 0.45 * Math.abs(Math.sin(temps * 2.4))) : 1;
    }
  }

  // -- panneau de détail (clic/toucher) -----------------------------------------------------------------
  function ligne(corps, nom, valeur) {
    const p = document.createElement('p'); p.className = 'ligne';
    const b = document.createElement('b'); b.textContent = nom + ' : ';
    p.append(b, document.createTextNode(valeur === null || valeur === undefined ? '—' : String(valeur)));
    corps.append(p);
  }

  function panneau(corps) {
    corps.replaceChildren();
    const l = lecture();
    const d = courbe;
    const note = (txt) => { const p = document.createElement('p'); p.className = 'note'; p.textContent = txt; corps.append(p); return p; };
    const badge = (txt, couleur) => {
      const s = document.createElement('span'); s.className = 'badge';
      s.textContent = txt; s.style.color = couleur; s.style.borderColor = couleur + '66';
      return s;
    };
    const rangee = document.createElement('div'); rangee.style.cssText = 'display:flex;gap:6px;flex-wrap:wrap;margin:6px 0';
    if (!d) { note('En attente du premier relevé réel de la sonde B70…'); return; }
    if (d.disponible === false) {
      rangee.append(badge('INDISPONIBLE', '#ffb08a'));
      corps.append(rangee);
      note('Sonde : ' + (d.raison || 'raison inconnue'));
      note('Aucune valeur n’est affichée tant que la mesure manque.');
      return;
    }
    const age = l.age;
    const etatTxt = MOT_ETAT[l.etat] + (d.etat_label && l.etat !== 'inconnu' ? ' — ' + String(d.etat_label).replace(/^[^—]+—\s*/, '') : '');
    rangee.append(badge(l.perime ? 'PÉRIMÉ' : etatTxt, l.couleur));
    if (l.fanEtat === 'tourne') rangee.append(badge('ventilateur ' + l.fanRpm + ' tr/min', '#8de0ff'));
    else if (l.fanEtat === 'arrete') rangee.append(badge('ventilateur 0 tr/min (arrêt mesuré)', '#9fb9d6'));
    else rangee.append(badge('ventilateur : capteur absent', '#ffb08a'));
    corps.append(rangee);
    note('Relevé à ' + heures(d.releve_at) + (age !== null ? ' · il y a ' + age + ' s' : '') +
      (l.perime ? ' · PÉRIMÉ (dernier relevé reçu il y a plus de ' + Math.round(FRAICHEUR_MS / 1000) + ' s)' : ' · actualisé toutes les ' + (PERIODE_MS / 1000) + ' s') +
      (erreur ? ' · dernière tentative en échec (' + erreur + ')' : ''));

    const t = d.temperature || {};
    ligne(corps, 'Température du GPU', (typeof t.courante_c === 'number' ? t.courante_c.toFixed(1) + ' °C' : '— (capteur absent)') +
      (typeof t.max_c === 'number' ? ' · seuil critique ' + t.max_c + ' °C' : ''));
    if (typeof t.vram_c === 'number') ligne(corps, 'Température de la VRAM', t.vram_c.toFixed(1) + ' °C');
    if (typeof d.frequence_mhz === 'number') ligne(corps, 'Fréquence GPU', d.frequence_mhz + ' MHz');
    ligne(corps, 'Ventilateur (mesuré)', l.fanEtat === 'inconnu' ? 'inconnu — capteur fan absent : animation remplacée par le voyant de calcul'
      : (l.fanRpm + ' tr/min — ' + (l.fanEtat === 'arrete' ? 'arrêt mesuré' : 'tourne')));
    const v = d.vram || {};
    ligne(corps, 'VRAM occupée', (typeof v.utilisee_mib === 'number' ? Math.round(v.utilisee_mib).toLocaleString('fr-FR') + ' Mio' : '—') +
      (typeof v.totale_mib === 'number' ? ' / ' + Math.round(v.totale_mib).toLocaleString('fr-FR') + ' Mio' : '') +
      (typeof v.pourcentage === 'number' ? ' (' + v.pourcentage.toFixed(1).replace('.', ',') + ' %)' : ''));
    const a = d.activite || {};
    ligne(corps, 'Occupation GPU (intervalle)', typeof a.gpu_pct === 'number' ? a.gpu_pct.toFixed(1).replace('.', ',') + ' % sur ' + (d.intervalle_s || '—') + ' s' : 'premier relevé — mesure en cours');
    ligne(corps, 'Requêtes d’inférence', (a.requetes_en_cours !== null && a.requetes_en_cours !== undefined)
      ? a.requetes_en_cours + ' en cours · ' + (a.requetes_en_attente === null || a.requetes_en_attente === undefined ? '—' : a.requetes_en_attente) + ' en attente' : 'service d’inférence indisponible');

    const h = document.createElement('h3'); h.textContent = 'Ce qui tourne réellement'; corps.append(h);
    const services = (d.services || []).slice();
    if (!services.length) note('Aucun processus n’a le GPU ouvert d’après /proc (lecture réelle).');
    for (const s of services) {
      const det = [];
      if (s.processus && s.processus.length) det.push('processus ' + s.processus.join(', '));
      if (typeof s.vram_mib === 'number') det.push(Math.round(s.vram_mib).toLocaleString('fr-FR') + ' Mio de VRAM');
      if (typeof s.occupation_pct === 'number') det.push(s.occupation_pct.toFixed(0) + ' % du temps GPU');
      if (s.requetes_en_cours !== null && s.requetes_en_cours !== undefined) det.push(s.requetes_en_cours + ' requête(s) en cours');
      if (s.moteur_eveille === false) det.push('moteur en veille');
      if (s.modeles && s.modeles.length) det.push('modèles servis : ' + s.modeles.join(', '));
      ligne(corps, (s.actif ? '● ' : '○ ') + s.nom + (s.role === 'affichage' ? ' — affichage, pas de calcul' : ''), det.join(' · ') || '—');
    }
    const mod = document.createElement('h3'); mod.textContent = 'Chargé et actif : deux choses différentes'; corps.append(mod);
    ligne(corps, 'Chargé', d.charge === true ? 'oui — un modèle est résident en VRAM et le moteur est éveillé'
      : d.charge === false ? 'non — aucun modèle résident détecté' : 'indéterminé');
    ligne(corps, 'Actif', d.actif === true ? 'oui — calcul en cours (requêtes ou occupation GPU ≥ ' + (a.mot_actif || 5) + ' %)'
      : d.actif === false ? 'non — aucun calcul mesuré sur l’intervalle' : 'indéterminé (premier relevé)');

    if ((d.avertissements || []).length) {
      const av = document.createElement('h3'); av.textContent = 'Limites et avertissements'; corps.append(av);
      const ul = document.createElement('ul'); ul.className = 'etapes';
      for (const w of d.avertissements) { const li = document.createElement('li'); li.textContent = w; ul.append(li); }
      corps.append(ul);
    }
    const src = document.createElement('h3'); src.textContent = 'Sources (lecture seule)'; corps.append(src);
    note((d.sources || []).join(' · ') || '—');
    const pp = document.createElement('p'); pp.className = 'note';
    pp.textContent = 'Lecture seule : températures et ventilateur par hwmon, VRAM et occupation par /proc/*/fdinfo (pilote xe), '
      + 'services par l’API locale du moteur d’inférence. Aucune action matérielle ni redémarrage possible depuis cet écran.';
    corps.append(pp);
  }

  function resume() {
    const l = lecture();
    const suffixe = l.perime ? ' · périmé' : '';
    return SALLE.label + ' · ' + l.temp + ' · ' + l.mot + suffixe;
  }

  // -- intégration dans la scène -------------------------------------------------------------------------
  function integrer(deps) {
    D = deps;
    if (D.ROOMS) D.ROOMS.b70 = SALLE;         // la caméra (bboxSalles, entrerSalle, recentrer) sait la cadrer
    dessiner();
    cont.visible = false;
    if (plaque) plaque.visible = false;
    majAffichage();
  }

  function mode(monde) {
    actif = (monde === 'reel');
    if (cont) cont.visible = actif;
    if (plaque) plaque.visible = actif;
    if (actif) { demander(); } else { clearTimeout(minuteur); minuteur = null; }
  }

  function arreter() { actif = false; clearTimeout(minuteur); minuteur = null; if (cont) cont.visible = false; if (plaque) plaque.visible = false; }

  function etat() {
    const l = lecture();
    return {
      visible: !!(cont && cont.visible && plaque && plaque.visible), actif,
      frais: frais(), age_s: ageS(), erreur,
      lecture: l,
      plaques: { texte: base.plaque ? base.plaque.text : '', couleur: base.plaque ? base.plaque.style.fill : '' },
      afficheur: { l1: ecranL1 ? ecranL1.text : '', l2: ecranL2 ? ecranL2.text : '' },
      ventilateur: { rpm: l.fanRpm, etat: l.fanEtat, rotation: fanA ? Number(fanA.rot.rotation.toFixed(3)) : null,
        marqueInconnu: !!(marqueVent && marqueVent.visible), alpha: fanA ? fanA.c.alpha : null },
      voyant: { alpha: led ? Number(led.alpha.toFixed(3)) : null },
      reduit: !!(D && D.mouvementReduit && D.mouvementReduit.matches),
      donnees: courbe, recu, periode_ms: PERIODE_MS, fraicheur_ms: FRAICHEUR_MS,
      boite: boiteEcran(),
    };
  }

  function boiteEcran() {
    if (!plaque || !D || !D.versEcran || !D.cam) return null;
    const p = plaque.position, k = plaque.scale.x;
    const a = D.versEcran(p.x - 92 * k, p.y);
    const b = D.versEcran(p.x + 92 * k, p.y + 46 * k);
    return { x0: a.x, y0: a.y, x1: b.x, y1: b.y };
  }

  return { integrer, mode, arreter, animer, panneau, resume, etat, rafraichir, demander,
    room: SALLE, passage: PASSAGE, lisible: lecture, boiteEcran };
})();