// Contrôle ciblé de la refonte LBW de L'Atelier — lot 1 (coupe nocturne, enseignes, passages).
// Usage : BASE=https://127.0.0.1:8719 TOKEN=<jeton> node tests/e2e/atelier_maquette.mjs <captures> <préfixe>
//   BASE     : url du banc (sandbox.py ou prod locale). Le jeton peut être passé par TOKEN.
//   captures : dossier des captures (créé au besoin). préfixe : lot-1, etc.
// Ce script NE TOUCHE À AUCUNE DONNÉE : uniquement GET + gestes de souris sur la scène.
// Code de sortie : 0 si tous les contrôles passent, 1 sinon (liste imprimée).
import { mkdirSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { inflateSync } from "node:zlib";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const BASE = (process.env.BASE || "http://127.0.0.1:8719").replace(/\/$/, "");
const TOKEN = process.env.TOKEN || "";
const CAPTURES = process.argv[2] || process.env.ATELIER_CAPTURES || ".";
const PREFIXE = process.argv[3] || "lot-1";
const PORT_CDP = Number(process.env.CDP_PORT || 9392);
const LARGEUR = 1440, HAUTEUR = 900;
const ZONES = ["reception", "production", "atoi", "reporte", "termine"];
const LIBELLES = { reception: "Réception", production: "Production", atoi: "À toi", reporte: "Reporté", termine: "Terminé" };

const controles = [];
function controle(nom, ok, detail) {
  controles.push({ nom, ok: !!ok, detail: detail === undefined ? "" : String(detail) });
}

// -- décodage PNG minimal (8 bits RGB/RGBA, filtres 0-4) pour lire les pixels des captures --------
function decoderPng(chemin) {
  const buf = readFileSync(chemin);
  let pos = 8, w = 0, h = 0, prof = 0, typeCouleur = 0;
  const idat = [];
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos);
    const type = buf.toString("ascii", pos + 4, pos + 8);
    const data = buf.subarray(pos + 8, pos + 8 + len);
    if (type === "IHDR") { w = data.readUInt32BE(0); h = data.readUInt32BE(4); prof = data[8]; typeCouleur = data[9]; }
    else if (type === "IDAT") idat.push(data);
    pos += 12 + len;
  }
  if (prof !== 8) throw new Error("PNG 8 bits attendu, reçu " + prof);
  const canaux = typeCouleur === 6 ? 4 : typeCouleur === 2 ? 3 : 0;
  if (!canaux) throw new Error("type de couleur PNG non géré : " + typeCouleur);
  const brut = inflateSync(Buffer.concat(idat));
  const largeurOctets = w * canaux;
  const pixels = Buffer.alloc(h * largeurOctets);
  let p = 0;
  for (let y = 0; y < h; y++) {
    const filtre = brut[p++];
    const ligne = brut.subarray(p, p + largeurOctets); p += largeurOctets;
    for (let x = 0; x < largeurOctets; x++) {
      const a = x >= canaux ? pixels[y * largeurOctets + x - canaux] : 0;
      const b = y > 0 ? pixels[(y - 1) * largeurOctets + x] : 0;
      const c = (x >= canaux && y > 0) ? pixels[(y - 1) * largeurOctets + x - canaux] : 0;
      let v = ligne[x];
      if (filtre === 1) v = (v + a) & 255;
      else if (filtre === 2) v = (v + b) & 255;
      else if (filtre === 3) v = (v + ((a + b) >> 1)) & 255;
      else if (filtre === 4) {
        const pp = a + b - c, pa = Math.abs(pp - a), pb = Math.abs(pp - b), pc = Math.abs(pp - c);
        v = (v + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c)) & 255;
      }
      pixels[y * largeurOctets + x] = v;
    }
  }
  return {
    w, h,
    pixel(x, y) {
      const px = Math.max(0, Math.min(w - 1, Math.round(x))), py = Math.max(0, Math.min(h - 1, Math.round(y)));
      const i = (py * w + px) * canaux;
      return [pixels[i], pixels[i + 1], pixels[i + 2]];
    },
    luminance(x, y) { const c = this.pixel(x, y); return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]; },
  };
}

// -- gestes de souris réels via CDP -----------------------------------------------------------------
const souris = (p, params) => p.cmd("Input.dispatchMouseEvent", params);
async function cliquer(p, x, y) {
  await souris(p, { type: "mouseMoved", x, y, button: "none", buttons: 0 });
  await souris(p, { type: "mousePressed", x, y, button: "left", buttons: 1, clickCount: 1 });
  await sleep(45);
  await souris(p, { type: "mouseReleased", x, y, button: "left", buttons: 0, clickCount: 1 });
}
async function molette(p, x, y, deltaY) {
  await souris(p, { type: "mouseWheel", x, y, deltaX: 0, deltaY, button: "none", buttons: 0 });
}
async function glisser(p, x0, y0, dx, dy, pas = 5) {
  await souris(p, { type: "mousePressed", x: x0, y: y0, button: "left", buttons: 1, clickCount: 1 });
  for (let i = 1; i <= pas; i++) {
    await souris(p, { type: "mouseMoved", x: x0 + dx * i / pas, y: y0 + dy * i / pas, button: "left", buttons: 1 });
    await sleep(25);
  }
  await souris(p, { type: "mouseReleased", x: x0 + dx, y: y0 + dy, button: "left", buttons: 0, clickCount: 1 });
}

const navigateur = await launch(PORT_CDP);
const p = await newPage(navigateur.port, { width: LARGEUR, height: HAUTEUR });
const requetesNonGet = [];
p.on(ev => {
  if (ev.method === "Network.requestWillBeSent") {
    const m = ev.params.request.method;
    if (m !== "GET" && m !== "HEAD" && m !== "OPTIONS") requetesNonGet.push(m + " " + ev.params.request.url);
  }
});

try {
  mkdirSync(CAPTURES, { recursive: true });
  // Journal des violations CSP (aucune ressource externe, aucun style inline).
  await p.cmd("Page.addScriptToEvaluateOnNewDocument", {
    source: "window.__csp=[];document.addEventListener('securitypolicyviolation',function(e){window.__csp.push(e.violatedDirective+' '+e.blockedURI);});",
  });
  await p.goto(BASE + "/?t=" + TOKEN, 900);
  await p.goto(BASE + "/atelier", 2600);
  const pret = await p.waitFor("!!(window.__atelier && window.__atelier.etat && window.__atelier.etat.snap)", 15000);
  controle("scène prête (instantané reçu)", pret === true);
  await p.waitFor("(()=>{const c=document.querySelector('#canvas').getBoundingClientRect(); return c.width>600 && c.height>400;})()", 8000);
  await sleep(1000);                                  // laisse la caméra se stabiliser avant la capture

  const captureInitiale = join(CAPTURES, `${PREFIXE}-01-scene-initiale.png`);
  await p.shot(captureInitiale);
  const image = decoderPng(captureInitiale);
  requetesNonGet.length = 0;                          // on ne juge que les requêtes émises pendant les gestes

  const depart = await p.eval(`(()=>{
    const a = window.__atelier;
    const r = document.querySelector('#canvas').getBoundingClientRect();
    const ens = a.enseignes();
    return {
      cam: a.cam,
      canvas: { x: r.left, y: r.top, w: r.width, h: r.height },
      taches: a.etat.tachesListe.map(t => t.id).sort(),
      agents: [...a.etat.agents.keys()].sort(),
      monde: a.etat.monde, board: a.etat.board,
      enseignes: ens.map(e => ({ ...e, attendu: a.etat.tachesListe.filter(t => t.zone === e.zone && !t.disparue).length })),
      passages: a.passages(),
      zones: a.zones,
    };
  })()`);

  // 1) Cinq enseignes (icône + nom + compteur) séparées dans le cadre 1440 px ----------------------
  const enseignes = depart.enseignes || [];
  controle("cinq enseignes présentes", enseignes.length === 5 && enseignes.every(e => !e.absente), `reçu ${enseignes.length}`);
  for (const e of enseignes) {
    if (e.absente) { controle(`enseigne ${e.zone} : présente`, false); continue; }
    controle(`enseigne ${e.zone} : nom exact`, e.nom === e.label, `${e.nom} / ${e.label}`);
    controle(`enseigne ${e.zone} : icône dessinée`, e.icone === true);
    controle(`enseigne ${e.zone} : visible`, e.visible === true);
    controle(`enseigne ${e.zone} : au-dessus des pièces`, e.rang > e.rangSalleMax && e.couche > e.salleMax,
      `rang ${e.rang} > salles ${e.rangSalleMax}, zIndex ${e.couche} > ${e.salleMax}`);
    controle(`enseigne ${e.zone} : compteur conforme aux données`, e.compte === "· " + e.attendu, `${e.compte} attendu "· ${e.attendu}"`);
    const d = depart.canvas, b = e.boite;
    controle(`enseigne ${e.zone} : dans le cadre 1440 px`,
      b.x0 >= 0 && b.x1 <= LARGEUR && b.y0 >= d.y && b.y1 <= HAUTEUR, JSON.stringify(b));
    let clairs = 0;
    for (let y = Math.max(0, Math.ceil(b.y0)); y <= Math.min(image.h - 1, Math.floor(b.y1)); y++) {
      for (let x = Math.max(0, Math.ceil(b.x0)); x <= Math.min(image.w - 1, Math.floor(b.x1)); x++) {
        if (image.luminance(x, y) > 120) clairs++;
      }
    }
    controle(`enseigne ${e.zone} : peinte sur la capture`, clairs >= 30, `${clairs} pixels clairs dans le cartouche`);
  }
  for (let i = 0; i < enseignes.length; i++) for (let j = i + 1; j < enseignes.length; j++) {
    if (enseignes[i].absente || enseignes[j].absente) continue;
    const a = enseignes[i].boite, b = enseignes[j].boite;
    const separees = (a.x1 + 2 <= b.x0) || (b.x1 + 2 <= a.x0) || (a.y1 + 2 <= b.y0) || (b.y1 + 2 <= a.y0);
    controle(`enseignes ${enseignes[i].zone} / ${enseignes[j].zone} séparées`, separees,
      `${JSON.stringify(a)} vs ${JSON.stringify(b)}`);
  }

  // 2) Quatre passages continus entre Production et les quatre autres pièces -----------------------
  const passages = depart.passages || [];
  controle("quatre passages déclarés", passages.length === 4, `reçu ${passages.length}`);
  for (const pas of passages) {
    controle(`passage ${pas.index} : jointure des deux bouts`, pas.jointures && pas.jointures.de && pas.jointures.vers,
      `${pas.de} → ${pas.vers}`);
    controle(`passage ${pas.index} : deux pièces distinctes`, !!pas.de && !!pas.vers && pas.de !== pas.vers, `${pas.de} → ${pas.vers}`);
    controle(`passage ${pas.index} : flèches au sol`, pas.fleches >= 2, `${pas.fleches} flèches`);
    const lums = pas.points.map(pt => image.luminance(pt.x, pt.y));
    const min = Math.min(...lums), max = Math.max(...lums);
    let ecart = 0;
    for (let k = 1; k < lums.length; k++) ecart = Math.max(ecart, Math.abs(lums[k] - lums[k - 1]));
    // aucun point du vide (#081422, luminance ~20) sur l'axe : le dallage relie les deux pièces
    controle(`passage ${pas.index} : dallage continu`, min >= 38, `luminance min ${min.toFixed(1)} (max ${max.toFixed(1)})`);
    controle(`passage ${pas.index} : teinte régulière`, ecart <= 110, `écart max entre points ${ecart.toFixed(1)}`);
  }

  // 3) Entrées et retours au bon titre --------------------------------------------------------------
  for (const zone of ZONES) {
    // Le centre de l'enseigne est relu juste avant le clic : le cadre change quand le panneau s'ouvre.
    const cible = await p.eval(`(()=>{const a=window.__atelier; const e=a.enseignes().find(x=>x.zone===${JSON.stringify(zone)});
      return e && !e.absente ? {centre:e.centre, cadre:a.cadreSalle(${JSON.stringify(zone)}), global:a.cadreGlobal()} : null;})()`);
    if (!cible) { controle(`entrée ${zone}`, false, "enseigne absente"); continue; }
    await sleep(300);
    await cliquer(p, cible.centre.x, cible.centre.y);
    await sleep(1250);                               // animation de caméra 0,75 s + marge
    const st = await p.eval(`(()=>{const a=window.__atelier; const t=document.querySelector('#p-titre'); const l=document.querySelector('#lieu');
      const pn=document.querySelector('#panneau'); const r=document.querySelector('#retour');
      return { salle:a.etat.salle, titre:t?t.textContent:'', lieu:l?l.textContent:'', panneau:pn?pn.className:'', retour:!!r&&!r.hidden, cam:a.cam };})()`);
    controle(`entrée ${zone} : pièce ouverte`, st.salle === zone, `salle=${st.salle}`);
    controle(`entrée ${zone} : titre du panneau`, st.titre === LIBELLES[zone], `"${st.titre}" / "${LIBELLES[zone]}"`);
    controle(`entrée ${zone} : bandeau lieu`, st.lieu.indexOf(LIBELLES[zone]) === 0, `"${st.lieu}"`);
    controle(`entrée ${zone} : panneau visible`, st.panneau.indexOf("ouvert") >= 0, st.panneau);
    controle(`entrée ${zone} : bouton retour`, st.retour === true);
    controle(`entrée ${zone} : caméra cadrée sur la pièce`,
      Math.abs(st.cam.x - cible.cadre.x) < 2 && Math.abs(st.cam.y - cible.cadre.y) < 2 && Math.abs(st.cam.z - cible.cadre.z) < 0.02,
      `${JSON.stringify(st.cam)} vs ${JSON.stringify(cible.cadre)}`);
    if (zone === "production") await p.shot(join(CAPTURES, `${PREFIXE}-02-salle-production.png`));
    const btn = await p.eval(`(()=>{const b=document.querySelector('#retour'); const r=b.getBoundingClientRect(); return {x:r.left+r.width/2, y:r.top+r.height/2, l:r.width, h:r.height};})()`);
    await cliquer(p, btn.x, btn.y);
    await sleep(1200);
    const rt = await p.eval(`(()=>{const a=window.__atelier; const t=document.querySelector('#p-titre');
      return { salle:a.etat.salle, titre:t?t.textContent:'', retour:document.querySelector('#retour').hidden, cam:a.cam, global:a.cadreGlobal() };})()`);
    controle(`retour ${zone} : vue globale`, rt.salle === null, `salle=${rt.salle}`);
    controle(`retour ${zone} : titre Sélection`, rt.titre === "Sélection", `"${rt.titre}"`);
    controle(`retour ${zone} : bouton retour masqué`, rt.retour === true);
    controle(`retour ${zone} : caméra revenue au cadrage global`,
      Math.abs(rt.cam.x - rt.global.x) < 2 && Math.abs(rt.cam.y - rt.global.y) < 2 && Math.abs(rt.cam.z - rt.global.z) < 0.02,
      `${JSON.stringify(rt.cam)} vs ${JSON.stringify(rt.global)}`);
  }

  // 4) Zoom et glisser sur les seuils ---------------------------------------------------------------
  const seuil = await p.eval("(()=>{const p=(window.__atelier.passages()||[])[0]; return p ? p.points[4] : null;})()");
  if (!seuil) controle("seuil disponible", false);
  else {
    const cam0 = await p.eval("window.__atelier.cam");
    await molette(p, seuil.x, seuil.y, -260);
    await sleep(250);
    const cam1 = await p.eval("window.__atelier.cam");
    controle("molette sur un seuil : zoom avant", cam1.z > cam0.z * 1.2, `${cam0.z.toFixed(3)} → ${cam1.z.toFixed(3)}`);
    await p.shot(join(CAPTURES, `${PREFIXE}-03-zoom-seuil.png`));
    await molette(p, seuil.x, seuil.y, 260);
    await sleep(250);
    const cam2 = await p.eval("window.__atelier.cam");
    controle("molette sur un seuil : retour au zoom initial", Math.abs(cam2.z - cam0.z) < cam0.z * 0.03,
      `${cam2.z.toFixed(3)} vs ${cam0.z.toFixed(3)}`);
    await glisser(p, seuil.x, seuil.y, 90, 45);
    await sleep(250);
    const apres = await p.eval("({cam: window.__atelier.cam, salle: window.__atelier.etat.salle})");
    controle("glisser sur un seuil : caméra déplacée",
      Math.abs(apres.cam.x - cam2.x) > 20 && Math.abs(apres.cam.y - cam2.y) > 10, JSON.stringify(apres.cam));
    controle("glisser sur un seuil : aucune pièce ouverte", apres.salle === null, `salle=${apres.salle}`);
    await p.shot(join(CAPTURES, `${PREFIXE}-04-glisser.png`));
    const dedans = await p.eval("window.__atelier.coordsPoint(9.5, 8)");
    await glisser(p, dedans.x, dedans.y, 80, 40);
    await sleep(250);
    const salleApres = await p.eval("window.__atelier.etat.salle");
    controle("glisser depuis une pièce : pas d'entrée intempestive", salleApres === null, `salle=${salleApres}`);
  }

  // 5) Cache de textures ArtAtelier.sprite ----------------------------------------------------------
  const art = await p.eval(`(()=>{
    const A = window.__atelier.art; if (!A) return { absent: true };
    const avant = A.tailleCache();
    const s1 = A.sprite('plante','arbre'), s2 = A.sprite('plante','arbre'), s3 = A.sprite('plante','buisson');
    const tex = s1.texture;
    let coinTransparent = null;
    try { const cv = tex.source.resource; const d = cv.getContext('2d').getImageData(0, 0, 1, 1).data; coinTransparent = d[3] === 0; } catch (e) { coinTransparent = null; }
    const r = {
      avant, apres: A.tailleCache(),
      instancesDistinctes: s1 !== s2 && s1 !== s3,
      texturePartagee: s1.texture === s2.texture,
      variantesSeparees: s3.texture !== s1.texture,
      ancrage: [s1.anchor.x, s1.anchor.y],
      resolution: tex.source.resolution,
      tailleTexture: [tex.width, tex.height],
      tailleLogique: [tex.width / tex.source.resolution, tex.height / tex.source.resolution],
      marge: A.MARGE,
      coinTransparent,
    };
    let erreurType = null;
    try { A.sprite('type_inexistant'); } catch (e) { erreurType = String(e && e.message || e); }
    r.typeInconnuRefuse = !!erreurType && erreurType.indexOf('type_inexistant') >= 0;
    s1.destroy(); s2.destroy();
    r.apresDestruction = A.tailleCache();
    r.textureToujoursVivante = !!s3.texture && !!s3.texture.source;
    s3.destroy();
    return r;
  })()`);
  if (art.absent) controle("ArtAtelier.sprite disponible", false);
  else {
    controle("cache : aucune nouvelle entrée pour un type/variante déjà vu", art.apres === art.avant, `${art.avant} → ${art.apres}`);
    controle("cache : au moins deux variantes de décor", art.avant >= 2, `${art.avant} entrées`);
    controle("cache : mêmes texture partagée entre instances", art.texturePartagee === true);
    controle("cache : instances distinctes", art.instancesDistinctes === true);
    controle("cache : variantes séparées", art.variantesSeparees === true);
    controle("sprite : pivot bas-centre", art.ancrage[0] === 0.5 && art.ancrage[1] === 1, JSON.stringify(art.ancrage));
    controle("sprite : texture à 2×", art.resolution === 2, `resolution=${art.resolution}`);
    controle("sprite : marge transparente pour l'ombre", art.coinTransparent === true && art.marge > 0, `marge=${art.marge}`);
    controle("cache : vie inchangée après destruction d'instances", art.apresDestruction === art.avant, `${art.apresDestruction} / ${art.avant}`);
    controle("cache : type inconnu refusé explicitement", art.typeInconnuRefuse === true);
  }

  const machines = await p.eval(`(()=>{
    const ds=M.agents.get('ds'), astra=M.agents.get('astra');
    return M.agents.size===2 && !!ds?.ordi && !!astra?.ordi &&
      ds.ordi.texture===ArtAtelier.sprite('ordi','DeepSeek').texture &&
      astra.ordi.texture===ArtAtelier.sprite('ordi','Astra').texture &&
      ds.ordi.texture!==astra.ordi.texture;
  })()`);
  controle("deux CRT distincts, DeepSeek et Astra", machines);

  // 6) Aucune donnée modifiée, aucune erreur --------------------------------------------------------
  const fin = await p.eval(`(()=>{const a=window.__atelier; return {
    taches: a.etat.tachesListe.map(t => t.id).sort(), agents: [...a.etat.agents.keys()].sort(),
    monde: a.etat.monde, board: a.etat.board, csp: window.__csp || [] };})()`);
  // Rejouer le vrai planificateur en mémoire. Aucun POST et aucune attente
  // dépendante de la phase courante du serveur ou de la cadence de Chrome.
  await p.cmd("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"no-preference"}]});
  const snapshots = JSON.parse(execFileSync("python3", ["-B", "-c", `
import json
from atelier_monde import MondeDemo
m = MondeDemo()
now = m.t0
m.horloge = lambda: now
frames = {}
while m._echeances:
    now = min(t for t, _ in m._echeances)
    snap = m.snapshot()
    frames[snap["taches"][0]["etat"]] = snap
print(json.dumps(frames))
`], { cwd:new URL("../../",import.meta.url), encoding:"utf8" }));
  await p.eval(`(()=>{
    app.stop();
    fermerFlux(); M.dernierEvent=0;
    clearTimeout(refreshMinuteur);
    window.rejeu = ${JSON.stringify(snapshots)};
    window.avancer = (n,phase) => {
      if (phase) appliquerSnapshot(rejeu[phase]);
      M.dernierSignal=Date.now();
      for (let i=0;i<n;i++) boucle(100);
      app.render();
    };
    entrerSalle('production');
    avancer(18,'en_production');
    // passe A 31/12 : suivre la clé à travers les dépôts et reprises.
    window.cleDossier = 'demo/of-1';
  })()`);
  const decor = await p.eval(`(()=>{
    const types=['palette','rack','salon','bureau','imprimante','plante','poste','dossier','colis','ordi'];
    return {
      meubles:postes.length===4 && new Set(postes.map(p=>p.sprite.texture)).size===4 &&
        postes.every(p=>p.sprite.parent===salles.production.interieur),
      cache:types.every(t=>{
        const a=ArtAtelier.sprite(t),b=ArtAtelier.sprite(t);
        const ok=a!==b && a.texture===b.texture && a.texture.source.resolution===2;
        a.destroy(); b.destroy(); return ok;
      }),
      sansCorps:['tete','torse'].every(t=>{try { ArtAtelier.sprite(t); return false; } catch { return true; }})
    };
  })()`);
  controle("quatre postes permanents distincts",decor.meubles);
  controle("dix types de sprites partagés à 2×",decor.cache);
  controle("aucun type tete ou torse",decor.sansCorps);
  const crt = await p.eval(`(()=>{
    const ds=M.agents.get('ds'), astra=M.agents.get('astra');
    const actif=ds.ecran.text, veille=astra.ecran.text;
    avancer(13);
    const defile=actif!==ds.ecran.text && ds.ecran.text.split('\\n').length===3 && ds.led.visible;
    const fixe=veille==='' && astra.ecran.text===veille && !astra.led.visible;
    const avant=ds.ecran.text;
    M.fluxOk=false; avancer(15);
    const coupe=ds.ecran.text===avant && !ds.led.visible;
    M.fluxOk=true; avancer(1);
    return {defile,fixe,coupe};
  })()`);
  controle("CRT actif défilant et LED verte",crt.defile);
  controle("CRT en veille fixe",crt.fixe);
  controle("CRT figé à la coupure, LED éteinte",crt.coupe);
  async function choisir(type,id,titre) {
    const pt=await p.eval(`__atelier.coordsObjet('${type}','${id}')`);
    await cliquer(p,pt.x,pt.y);
    // passe A 31/12 : le clic sur le meuble ouvre la liste, puis la ligne ouvre la fiche.
    if (type==='tache') await p.click('#p-corps .dossiers button.ligne');
    controle("sélection "+type+" par clic, anneau et panneau",await p.eval(`(()=>{
      avancer(1);
      const o='${type}'==='agent' ? M.agents.get('${id}') : etageres.get('production');
      return M.selection?.id==='${id}' && M.selection.type==='${type}' &&
        o.halo.visible && document.querySelector('#p-titre').textContent==='${titre}';
    })()`));
  }
  await choisir("agent","ds","Agent DeepSeek");
  await p.shot(join(CAPTURES, `${PREFIXE}-05-prise.png`));
  await choisir("tache","demo/of-1","Dossier of-1");
  const z = await p.eval("cam.z");
  await molette(p,520,490,-150);
  controle("zoom molette avec dossier sélectionné",await p.waitFor(`cam.z>${z} && M.selection?.id==='demo/of-1'`,3000));
  for (const [phase,porteur,nom] of [["livraison","ds","06-transfert"],["controle",null,"07-remise"],["transit","astra","08-reprise"]]) {
    const etape=await p.eval(`(()=>{
      avancer(4,'${phase}');
      // passe A 31/12 : un seul support sélectionné, sans sprite résiduel au dépôt.
      const t=M.tachesListe.find(t=>t.key===cleDossier), a=M.agents.get(t.porteur);
      const chemise=M.taches.get(t.key), meuble=etageres.get(t.zone);
      return {
        unique:M.taches.size===Number(!!a) && dyn.children.length===7+Number(!!a) &&
          M.agents.size===2 && (a ? chemise?.c.parent===dyn && chemise.halo.visible :
          !chemise && meuble.c.parent===dyn && meuble.halo.visible && meuble.compteur.text==='1'),
        porteur:t.porteur,
        position:a ? a.bouge && a.gx===chemise.gx && a.gy===chemise.gy &&
          Math.abs(Math.abs(a.c.x-chemise.c.x)-33)<.01 && trajet.getLocalBounds().width>0 :
          meuble.etiquette.visible && meuble.etiquette.text.includes(t.id) && trajet.getLocalBounds().width===0
      };
    })()`);
    controle(phase+" : dossier unique et porteur conforme",etape.unique && etape.porteur===porteur && etape.position,JSON.stringify(etape));
    await p.shot(join(CAPTURES, `${PREFIXE}-${nom}.png`));
    await p.eval("avancer(45)");
  }
  const repos = await p.eval(`(()=>{
    avancer(40,'attente_decision');
    const g=gona, sprite=ArtAtelier.sprite('gona');
    const avant=g.personnage.scale.y;
    M.fluxOk=false;
    avancer(9);
    const b=g.c.getBounds();
    return {
      visible:M.monde==='demo' && !M.relais && M.agentsListe.every(a=>a.etat==='attente') &&
        g.c.visible && world.visible && b.x>0 && b.y>0 && b.right<app.screen.width && b.bottom<app.screen.height,
      // passe A 31/12 : GONA à 3× et interactive, toujours hors des agents.
      texture:sprite.texture===g.personnage.texture && sprite.texture.source.resolution===3,
      plaque:g.etiquette.visible && g.etiquette.text==='GONA',
      decor:g.c.parent===world && g.c.eventMode==='static' &&
        ![...M.agents.keys(),...M.agentsListe.map(a=>a.nom),...M.snap.agents.map(a=>a.id)].some(v=>/gona/i.test(v)),
      respiration:avant!==g.personnage.scale.y
    };
  })()`);
  for (const [test,ok] of Object.entries(repos)) controle("GONA au repos · "+test,ok);
  await p.shot(join(CAPTURES, PREFIXE+"-repos.png"));
  await p.eval("M.fluxOk=true");
  await p.cmd("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"reduce"}]});
  controle("GONA fixe en mouvement réduit",await p.eval("avancer(2), gona.personnage.scale.y===1"));
  controle("mouvement réduit, ligne fixe et arrivée immédiate",await p.eval(`(()=>{
    avancer(1,'en_production');
    const ds=M.agents.get('ds'), texte=ds.ecran.text;
    avancer(13);
    const fixe=texte && !texte.includes('\\n') && texte===ds.ecran.text;
    avancer(1,'livraison');
    return fixe && !ds.bouge && ds.gx===ds.donnee.cible[0] && ds.gy===ds.donnee.cible[1];
  })()`));
  await p.cmd("Emulation.setEmulatedMedia",{features:[]});
  const reel = await p.eval(`(()=>{
    M.monde='reel';
    const snap=structuredClone(rejeu.en_production), t=snap.taches[0];
    t.brut={tentative:{activite_confirmee:true,dernier_signal:new Date(Date.now()-200000).toISOString()}};
    appliquerSnapshot(snap); avancer(1);
    const ds=M.agents.get('ds');
    const ok=!ds.bouge && !ds.led.visible && !ds.ecran.text && !trajet.getLocalBounds().width;
    t.brut.tentative.dernier_signal=new Date().toISOString();
    avancer(1);
    const confirme=ds.led.visible && ds.ecran.text.length>0;
    t.brut.tentative.activite_confirmee=false;
    avancer(1);
    const sansPreuve=!ds.led.visible && ds.ecran.text==='';
    M.monde='demo';
    return {ok,confirme,sansPreuve};
  })()`);
  controle("réel sans porteur, aucun trajet, signal périmé en veille",reel.ok);
  controle("réel actif sur signal frais confirmé",reel.confirme);
  controle("réel en veille sans confirmation",reel.sansPreuve);

  controle("aucune écriture réseau (GET seulement)", requetesNonGet.length === 0, requetesNonGet.slice(0, 4).join(" | "));
  controle("mêmes dossiers qu'au départ", JSON.stringify(fin.taches) === JSON.stringify(depart.taches),
    `${JSON.stringify(depart.taches)} → ${JSON.stringify(fin.taches)}`);
  controle("mêmes agents qu'au départ", JSON.stringify(fin.agents) === JSON.stringify(depart.agents),
    `${JSON.stringify(depart.agents)} → ${JSON.stringify(fin.agents)}`);
  controle("même monde et même board", fin.monde === depart.monde && fin.board === depart.board, `${fin.monde}/${fin.board}`);
  controle("aucune violation CSP", (fin.csp || []).length === 0, (fin.csp || []).slice(0, 3).join(" | "));
  const erreurs = p.consoleErrors();
  controle("aucune erreur console", erreurs.length === 0, erreurs.slice(0, 3).join(" | "));
} finally {
  p.close();
  navigateur.close();
}

// -- rapport ---------------------------------------------------------------------------------------
let echecs = 0;
for (const c of controles) {
  if (!c.ok) echecs++;
  console.log((c.ok ? "OK   " : "FAIL ") + c.nom + (c.detail ? " — " + c.detail : ""));
}
console.log(`\n${controles.length - echecs}/${controles.length} contrôles passés — captures : ${CAPTURES} (préfixe ${PREFIXE})`);
process.exit(echecs ? 1 : 0);
