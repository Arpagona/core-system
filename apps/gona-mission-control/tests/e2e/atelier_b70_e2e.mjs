// Contrôle réel de la salle technique B70 dans L'Atelier (annexe isométrique, mode réel).
// Usage : BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node tests/e2e/atelier_b70_e2e.mjs <captures> <préfixe>
//   - compare la source (/api/atelier/b70, mesures réelles) et l'écran (plaque, afficheur, panneau)
//   sur plusieurs relevés, vérifie l'animation du ventilateur selon le capteur réel, l'arrêt en
//     mouvement réduit, l'entrée par clic, le cas démo (annexe masquée) et le rendu mobile.
//   - aucun geste d'écriture : GET uniquement, aucune commande, aucune donnée modifiée.
import { mkdirSync, readFileSync } from "node:fs";
import { inflateSync } from "node:zlib";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const BASE = (process.env.BASE || "http://127.0.0.1:8745").replace(/\/$/, "");
const TOKEN = process.env.TOKEN || "";
const CAPTURES = process.argv[2] || ".";
const PREFIXE = process.argv[3] || "b70";
const PORT_CDP = Number(process.env.CDP_PORT || 9394);
const LARGEUR = 1440, HAUTEUR = 900;
const MOT_ETAT = { actif: "ACTIF", charge: "CHARGÉ", arrete: "ARRÊTÉ", inconnu: "INCONNU" };

const controles = [];
function controle(nom, ok, detail) {
  controles.push({ nom, ok: !!ok, detail: detail === undefined ? "" : String(detail) });
  console.log((ok ? "  ok  " : " FAIL ") + nom + (detail !== undefined ? " — " + detail : ""));
}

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
  if (prof !== 8) throw new Error("PNG 8 bits attendu");
  const canaux = typeCouleur === 6 ? 4 : typeCouleur === 2 ? 3 : 0;
  if (!canaux) throw new Error("type PNG non géré " + typeCouleur);
  const brut = inflateSync(Buffer.concat(idat));
  const lo = w * canaux, pixels = Buffer.alloc(h * lo);
  let p = 0;
  for (let y = 0; y < h; y++) {
    const f = brut[p++], ligne = brut.subarray(p, p + lo); p += lo;
    for (let x = 0; x < lo; x++) {
      const a = x >= canaux ? pixels[y * lo + x - canaux] : 0;
      const b = y > 0 ? pixels[(y - 1) * lo + x] : 0;
      const c = (x >= canaux && y > 0) ? pixels[(y - 1) * lo + x - canaux] : 0;
      let v = ligne[x];
      if (f === 1) v = (v + a) & 255; else if (f === 2) v = (v + b) & 255;
      else if (f === 3) v = (v + ((a + b) >> 1)) & 255;
      else if (f === 4) { const pp = a + b - c, pa = Math.abs(pp - a), pb = Math.abs(pp - b), pc = Math.abs(pp - c);
        v = (v + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c)) & 255; }
      pixels[y * lo + x] = v;
    }
  }
  return { w, h, luminance(x, y) { const i = (Math.max(0, Math.min(h - 1, Math.round(y))) * w + Math.max(0, Math.min(w - 1, Math.round(x)))) * canaux;
    return 0.299 * pixels[i] + 0.587 * pixels[i + 1] + 0.114 * pixels[i + 2]; } };
}

const souris = (p, params) => p.cmd("Input.dispatchMouseEvent", params);
async function cliquer(p, x, y) {
  await souris(p, { type: "mouseMoved", x, y, button: "none", buttons: 0 });
  await souris(p, { type: "mousePressed", x, y, button: "left", buttons: 1, clickCount: 1 });
  await sleep(45);
  await souris(p, { type: "mouseReleased", x, y, button: "left", buttons: 0, clickCount: 1 });
}

function attendu(d) {
  const t = d && d.temperature && typeof d.temperature.courante_c === "number" ? d.temperature.courante_c.toFixed(1) + " °C" : "— °C";
  const e = d && (d.etat in MOT_ETAT) ? d.etat : "inconnu";
  const pct = d && d.activite && typeof d.activite.gpu_pct === "number" ? " " + Math.round(d.activite.gpu_pct) + " %" : "";
  return { temp: t, mot: MOT_ETAT[e] + pct, etat: e };
}

async function photoSourceEcran(p) {
  // Attend le prochain relevé appliqué par l'écran, puis relit la source tout de suite :
  // le serveur garde le relevé 1,5 s en cache, donc l'échantillon comparé est exactement le même.
  return p.eval(`(async () => {
    const avant = window.__atelier.b70().recu;
    const t0 = Date.now();
    while (Date.now() - t0 < 7000) {
      if (window.__atelier.b70().recu !== avant) break;
      await new Promise(r => setTimeout(r, 120));
    }
    // relit la source jusqu'à retomber sur exactement le même échantillon que l'écran
    // (le serveur garde 1,5 s son relevé en cache : on retente quelques fois si besoin)
    let src = null, ec = window.__atelier.b70();
    for (let i = 0; i < 10; i++) {
      src = await (await fetch('/api/atelier/b70', { cache: 'no-store' })).json();
      ec = window.__atelier.b70();
      if (src && ec.donnees && src.releve_at === ec.donnees.releve_at) break;
      await new Promise(r => setTimeout(r, 400));
    }
    const corps = document.querySelector('#p-corps');
    return { src, ec, panneau: corps ? corps.textContent : '', textePanneau: corps ? corps.innerText : '',
      titre: document.querySelector('#p-titre') ? document.querySelector('#p-titre').textContent : '',
      lieu: document.querySelector('#lieu') ? document.querySelector('#lieu').textContent : '', maintenant: Date.now() };
  })()`);
}

function verifierReleve(nom, r) {
  const { src, ec } = r;
  controle(`${nom} : données B70 disponibles à la source`, src && src.ok === true && src.disponible === true, src && src.raison);
  // 1) l'écran affiche exactement le dernier relevé qu'il a reçu (plaque, afficheur, lecture)
  const attEcran = attendu(ec.donnees);
  controle(`${nom} : plaque = dernier relevé reçu`, ec.plaques.texte === attEcran.temp + " · " + attEcran.mot,
    `"${ec.plaques.texte}" attendu "${attEcran.temp + " · " + attEcran.mot}"`);
  controle(`${nom} : afficheur intégré = dernier relevé reçu`, ec.afficheur.l1 === attEcran.temp && ec.afficheur.l2.indexOf(attEcran.mot) === 0,
    `"${ec.afficheur.l1}" / "${ec.afficheur.l2}"`);
  controle(`${nom} : lecture interne cohérente`, ec.lecture.temp === attEcran.temp && ec.lecture.etat === attEcran.etat,
    `${ec.lecture.temp}/${ec.lecture.etat}`);
  // 2) ce relevé reçu est le relevé de la source (mesures réelles), champ par champ
  const meme = src && ec.donnees && src.releve_at === ec.donnees.releve_at;
  controle(`${nom} : même échantillon que la source (${src.releve_at})`, meme === true,
    meme ? "aligné" : `écran ${ec.donnees.releve_at} vs source ${src.releve_at}`);
  if (meme) {
    const attSrc = attendu(src);
    controle(`${nom} : température écran = source`, ec.lecture.temp === attSrc.temp && ec.plaques.texte === attSrc.temp + " · " + attSrc.mot,
      `écran "${ec.plaques.texte}" / source "${attSrc.temp + " · " + attSrc.mot}"`);
    controle(`${nom} : état écran = source`, ec.lecture.etat === attSrc.etat, `${ec.lecture.etat} / ${attSrc.etat}`);
    const rpmSrc = src.ventilateur ? src.ventilateur.rpm : null;
    const etatVentSrc = src.ventilateur ? src.ventilateur.etat : "inconnu";
    controle(`${nom} : ventilateur écran = source`, ec.ventilateur.rpm === rpmSrc && ec.ventilateur.etat === etatVentSrc,
      `écran ${ec.ventilateur.rpm}/${ec.ventilateur.etat} vs source ${rpmSrc}/${etatVentSrc}`);
    controle(`${nom} : occupation GPU écran = source`, ec.donnees.activite && src.activite && ec.donnees.activite.gpu_pct === src.activite.gpu_pct,
      `${ec.donnees.activite && ec.donnees.activite.gpu_pct} % vs ${src.activite && src.activite.gpu_pct} %`);
    controle(`${nom} : requêtes en cours écran = source`, ec.donnees.activite && src.activite && ec.donnees.activite.requetes_en_cours === src.activite.requetes_en_cours,
      `${ec.donnees.activite && ec.donnees.activite.requetes_en_cours} vs ${src.activite && src.activite.requetes_en_cours}`);
  }
  controle(`${nom} : relevé frais (horodaté, < 15 s)`, ec.frais === true && ec.age_s !== null && ec.age_s <= 14,
    `frais=${ec.frais} âge=${ec.age_s}s relevé=${ec.donnees && ec.donnees.releve_at}`);
  return attEcran;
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
  await p.cmd("Page.addScriptToEvaluateOnNewDocument", {
    source: "window.__csp=[];document.addEventListener('securitypolicyviolation',function(e){window.__csp.push(e.violatedDirective+' '+e.blockedURI);});",
  });
  await p.goto(BASE + "/?t=" + TOKEN, 900);
  await p.goto(BASE + "/atelier?monde=reel", 2600);
  const pret = await p.waitFor("!!(window.__atelier && window.__atelier.b70 && window.__atelier.b70().donnees)", 15000);
  controle("scène réelle prête avec un premier relevé B70", pret === true);
  await sleep(1200);
  requetesNonGet.length = 0;

  // -- 1) annexe présente et lisible en vue globale ------------------------------------------------
  const init = await p.eval(`(()=>{const a=window.__atelier; const b=a.b70(); const c=document.querySelector('#canvas').getBoundingClientRect();
    return {monde:a.etat.monde, visible:b.visible, boite:a.coordsB70(), cam:a.cam, canvas:{x:c.left,y:c.top,w:c.width,h:c.height}};})()`);
  controle("mode réel actif", init.monde === "reel", init.monde);
  controle("annexe B70 visible", init.visible === true);
  const bo = init.boite;
  controle("plaque B70 dans le cadre 1440 px", !!bo && bo.x0 >= 0 && bo.x1 <= LARGEUR && bo.y0 >= 0 && bo.y1 <= HAUTEUR, JSON.stringify(bo));
  const wPlaque = bo ? bo.x1 - bo.x0 : 0, hPlaque = bo ? bo.y1 - bo.y0 : 0;
  controle("plaque lisible à l'écran (taille ≥ 150×34 px)", wPlaque >= 150 && hPlaque >= 34, `${Math.round(wPlaque)}×${Math.round(hPlaque)} px`);

  const cap1 = join(CAPTURES, `${PREFIXE}-01-vue-globale.png`);
  await p.shot(cap1);
  const img1 = decoderPng(cap1);
  if (bo) {
    let clairs = 0;
    for (let y = Math.ceil(bo.y0); y <= Math.floor(bo.y1); y++) for (let x = Math.ceil(bo.x0); x <= Math.floor(bo.x1); x++) if (img1.luminance(x, y) > 130) clairs++;
    controle("plaque B70 peinte (texte clair sur la capture)", clairs >= 120, `${clairs} pixels clairs`);
  }

  // -- 2) source ↔ écran sur plusieurs relevés (échantillons alignés) -------------------------------
  const p1 = await photoSourceEcran(p); verifierReleve("relevé 1", p1);
  await sleep(1200);
  const p2 = await photoSourceEcran(p); verifierReleve("relevé 2", p2);
  await sleep(1200);
  const p3 = await photoSourceEcran(p); verifierReleve("relevé 3", p3);
  const horodatages = [p1, p2, p3].map(x => x.ec.donnees.releve_at);
  controle("trois relevés successifs distincts (actualisation automatique)", new Set(horodatages).size === 3, horodatages.join(" → "));

  // -- 3) animation du ventilateur conforme au capteur réel -----------------------------------------
  const v0 = await p.eval("window.__atelier.b70().ventilateur");
  await sleep(750);
  const v1 = await p.eval("window.__atelier.b70().ventilateur");
  const srcVent = await p.eval("(async()=>{const r=await (await fetch('/api/atelier/b70')).json();return r.ventilateur;})()");
  if (srcVent && srcVent.etat === "tourne") {
    controle("ventilateur mesuré en rotation : animation avance", v1.rotation > v0.rotation, `${v0.rotation} → ${v1.rotation} rad (${srcVent.rpm} tr/min)`);
  } else if (srcVent && srcVent.etat === "arrete") {
    controle("ventilateur arrêté (0 tr/min mesuré) : rotation figée", v1.rotation === v0.rotation, `${v0.rotation} → ${v1.rotation}`);
  } else {
    controle("ventilateur inconnu : rotation figée + marque « vent. ? »", v1.rotation === v0.rotation && v1.marqueInconnu === true,
      `rotation ${v0.rotation}→${v1.rotation}, marque=${v1.marqueInconnu}`);
  }

  // -- 4) clic sur la plaque : la pièce s'ouvre, le panneau détaille le réel ------------------------
  const b2 = await p.eval("window.__atelier.coordsB70()");
  await cliquer(p, (b2.x0 + b2.x1) / 2, (b2.y0 + b2.y1) / 2);
  await sleep(1300);
  const dedans = await photoSourceEcran(p);
  controle("clic sur la plaque : salle B70 ouverte", (await p.eval("window.__atelier.etat.salle")) === "b70");
  controle("panneau : titre Salle technique B70", dedans.titre === "Salle technique B70", dedans.titre);
  controle("panneau : détail des services réels", /ce qui tourne réellement/i.test(dedans.textePanneau) && dedans.panneau.indexOf("vLLM") >= 0,
    dedans.panneau.slice(0, 80).replace(/\n/g, " | "));
  controle("panneau : distinguer chargé et actif", /chargé et actif/i.test(dedans.textePanneau) && dedans.panneau.indexOf("Chargé :") >= 0 && dedans.panneau.indexOf("Actif :") >= 0, (dedans.panneau.match(/(Chargé|Actif) :[^\n]{0,60}/g) || []).join(" | "));
  const attD = attendu(dedans.src);
  controle("panneau : température et état = source", dedans.panneau.indexOf(attD.temp) >= 0 && dedans.panneau.indexOf(MOT_ETAT[attD.etat]) >= 0,
    `${attD.temp} / ${MOT_ETAT[attD.etat]}`);
  const vramSrc = dedans.src.vram || {};
  if (typeof vramSrc.utilisee_mib === "number") {
    const attenduVram = Math.round(vramSrc.utilisee_mib).toLocaleString("fr-FR");
    controle("panneau : VRAM occupée = source", dedans.panneau.indexOf(attenduVram) >= 0, `${attenduVram} Mio attendu`);
  }
  controle("panneau : sources et lecture seule annoncées", /sources \(lecture seule\)/i.test(dedans.textePanneau) && dedans.panneau.indexOf("Lecture seule") >= 0);
  controle("panneau : horodatage du relevé", /Relevé à \d{2}:\d{2}:\d{2}/.test(dedans.panneau), (dedans.panneau.match(/Relevé à[^\n]*/) || [""])[0]);
  await p.shot(join(CAPTURES, `${PREFIXE}-02-annexe-ouverte.png`));

  // le panneau se met à jour seul (sans clic) : deux lectures à 4,6 s d'intervalle
  const maj1 = await p.eval("document.querySelector('#p-corps').innerText.match(/Relevé à [^\\n]*/)?.[0] || ''");
  await sleep(4800);
  const maj2 = await p.eval("document.querySelector('#p-corps').innerText.match(/Relevé à [^\\n]*/)?.[0] || ''");
  controle("panneau ouvert : actualisation automatique", maj1 !== "" && maj2 !== "" && maj1 !== maj2, `${maj1} → ${maj2}`);

  // -- 5) retour à la vue globale -------------------------------------------------------------------
  const btn = await p.eval("(()=>{const b=document.querySelector('#retour'); const r=b.getBoundingClientRect(); return {x:r.left+r.width/2,y:r.top+r.height/2};})()");
  await cliquer(p, btn.x, btn.y);
  await sleep(1200);
  controle("retour : vue globale", (await p.eval("window.__atelier.etat.salle")) === null);

  // -- 6) mode démo : l'annexe réelle disparaît (aucune valeur fictive) -----------------------------
  await p.eval("window.__atelier && document.querySelector('#mode-demo').click()");
  await sleep(1400);
  const demo = await p.eval("({monde: window.__atelier.etat.monde, vis: window.__atelier.b70().visible})");
  controle("mode démo : annexe masquée", demo.monde === "demo" && demo.vis === false, JSON.stringify(demo));
  await p.shot(join(CAPTURES, `${PREFIXE}-03-demo-sans-annexe.png`));
  await p.eval("document.querySelector('#mode-reel').click()");
  await sleep(1800);
  const retourReel = await p.eval("({monde: window.__atelier.etat.monde, vis: window.__atelier.b70().visible, frais: window.__atelier.b70().frais})");
  controle("retour mode réel : annexe de nouveau visible et fraîche", retourReel.monde === "reel" && retourReel.vis === true && retourReel.frais === true, JSON.stringify(retourReel));

  // -- 7) aucune écriture, aucune violation CSP, aucune erreur console ----------------------------
  controle("aucune requête non-GET pendant les gestes", requetesNonGet.length === 0, requetesNonGet.join(", "));
  const csp = await p.eval("window.__csp || []");
  controle("aucune violation CSP", Array.isArray(csp) && csp.length === 0, JSON.stringify(csp));
  const errs = p.consoleErrors();
  controle("aucune erreur console", errs.length === 0, errs.slice(0, 3).join(" | "));

  // -- 8) mouvement réduit : ventilateur figé, état toujours lisible -------------------------------
  const pm = await newPage(navigateur.port, { width: 1440, height: 900 });
  await pm.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await pm.goto(BASE + "/atelier?monde=reel", 2600);
  const pretReduit = await pm.waitFor("!!(window.__atelier && window.__atelier.b70 && window.__atelier.b70().donnees && window.__atelier.b70().reduit)", 15000);
  controle("mouvement réduit détecté par la scène", pretReduit === true);
  await sleep(700);
  const redA = await pm.eval("window.__atelier.b70()");
  await sleep(900);
  const redB = await pm.eval("window.__atelier.b70()");
  controle("mouvement réduit : ventilateur figé", redA.ventilateur.rotation === redB.ventilateur.rotation, `${redA.ventilateur.rotation} → ${redB.ventilateur.rotation}`);
  controle("mouvement réduit : état et température restent affichés", /°C · (ACTIF|CHARGÉ|ARRÊTÉ|INCONNU)/.test(redB.plaques.texte), redB.plaques.texte);
  await pm.shot(join(CAPTURES, `${PREFIXE}-04-mouvement-reduit.png`));
  pm.close();

  // -- 9) mobile 390 px : plaque lisible et cliquable ------------------------------------------------
  const pmo = await newPage(navigateur.port, { width: 390, height: 844, mobile: true });
  await pmo.goto(BASE + "/atelier?monde=reel", 2800);
  const pretMob = await pmo.waitFor("!!(window.__atelier && window.__atelier.b70 && window.__atelier.b70().donnees)", 15000);
  controle("mobile : premier relevé B70 reçu", pretMob === true);
  await sleep(1500);
  const mob = await pmo.eval(`(()=>{const a=window.__atelier; const b=a.b70(); const bo=a.coordsB70();
    return {visible:b.visible, boite:bo, salle:a.etat.salle, texte:b.plaques.texte};})()`);
  controle("mobile : annexe visible", mob.visible === true);
  const bm = mob.boite || { x0: 0, x1: 0, y0: 0, y1: 0 };
  const wM = bm.x1 - bm.x0, hM = bm.y1 - bm.y0;
  controle("mobile : plaque lisible (≥ 150×34 px, dans l'écran 390 px)", wM >= 150 && hM >= 34 && bm.x0 >= 0 && bm.x1 <= 392, `${Math.round(wM)}×${Math.round(hM)} @ x=${Math.round(bm.x0)}..${Math.round(bm.x1)}`);
  await pmo.shot(join(CAPTURES, `${PREFIXE}-05-mobile-global.png`));
  await cliquer(pmo, (bm.x0 + bm.x1) / 2, (bm.y0 + bm.y1) / 2);
  await sleep(1400);
  const mob2 = await pmo.eval(`(()=>{const a=window.__atelier; const pn=document.querySelector('#panneau').getBoundingClientRect();
    return {salle:a.etat.salle, titre:document.querySelector('#p-titre').textContent, panneauOuvert:document.querySelector('#panneau').className,
      texte:document.querySelector('#p-corps').innerText, panneau:{x:pn.left,y:pn.top,w:pn.width,h:pn.height}};})()`);
  controle("mobile : clic/toucher ouvre la salle B70", mob2.salle === "b70" && mob2.titre === "Salle technique B70", `${mob2.salle} / ${mob2.titre}`);
  controle("mobile : détail lisible (services, chargé/actif)", /ce qui tourne réellement/i.test(mob2.texte) && /chargé et actif/i.test(mob2.texte));
  await pmo.shot(join(CAPTURES, `${PREFIXE}-06-mobile-detail.png`));
  pmo.close();

  const echecs = controles.filter(c => !c.ok);
  console.log(`\n${controles.length - echecs.length}/${controles.length} contrôles OK`);
  if (echecs.length) { console.log("ÉCHECS :"); echecs.forEach(e => console.log("  - " + e.nom + " — " + e.detail)); process.exitCode = 1; }
} catch (e) {
  console.error("ERREUR e2e B70 :", e && e.stack || e);
  process.exitCode = 1;
} finally {
  p.close();
  navigateur.close();
}