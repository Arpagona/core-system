// Comptes rendus : les images de la carte sont visibles DANS la tuile et dans le lecteur (fiche), décodées, sans débordement ni doublon.
// Usage : GONA=https://127.0.0.1:8710 TOKEN=… CDP_INSECURE=1 TASK=t_… TITLE="Croquis de collection" VP=desktop|mobile node comptes_rendus_images_e2e.mjs <dossier>
// Lecture seule : aucun message envoyé, aucune carte modifiée.
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TASK = process.env.TASK, TITLE = process.env.TITLE || TASK;
const name = process.env.VP || "desktop", EXPECT = +(process.env.IMAGES || 2);
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9352); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
// mesure des images d'un conteneur : décodage réel, géométrie, ratio, doublons
const measure = sel => `(async()=>{const box=document.querySelector(${JSON.stringify(sel)}); if(!box) return null;
  const imgs=[...box.querySelectorAll("img")]; const out=[];
  for(const i of imgs){ try{await i.decode();}catch(e){} const r=i.getBoundingClientRect(), cs=getComputedStyle(i);
    out.push({src:i.getAttribute("src"), ok:i.complete&&i.naturalWidth>0, nw:i.naturalWidth, nh:i.naturalHeight, w:Math.round(r.width), h:Math.round(r.height),
      left:Math.round(r.left), right:Math.round(r.right), vis:cs.visibility!=="hidden"&&cs.display!=="none"&&r.width>40&&r.height>40, ratio:(r.width/r.height)/(i.naturalWidth/i.naturalHeight||1)}); }
  return {n:imgs.length, imgs:out, hscroll:document.documentElement.scrollWidth>window.innerWidth+1, iw:window.innerWidth, captions:[...box.querySelectorAll("figcaption")].map(c=>c.textContent)};})()`;
const verdict = (label, m) => {
  check(label + " : " + EXPECT + " images dans le bloc", !!m && m.n === EXPECT, m && String(m.n));
  if (!m) return;
  check(label + " : toutes décodées (naturalWidth > 0)", m.imgs.every(i => i.ok), m.imgs.map(i => i.nw + "x" + i.nh).join(" "));
  check(label + " : toutes visibles (non masquées, taille lisible)", m.imgs.every(i => i.vis), m.imgs.map(i => i.w + "x" + i.h).join(" "));
  check(label + " : dans la largeur de l'écran, sans défilement horizontal", m.imgs.every(i => i.left >= -1 && i.right <= m.iw + 1) && !m.hscroll, "écran " + m.iw);
  check(label + " : proportions respectées (±2 %)", m.imgs.every(i => Math.abs(i.ratio - 1) < 0.02), m.imgs.map(i => i.ratio.toFixed(3)).join(" "));
  check(label + " : aucun doublon", new Set(m.imgs.map(i => i.src)).size === m.imgs.length);
  check(label + " : URL sans chemin de fichier", m.imgs.every(i => /^\/api\/report-image\?task=t_[0-9a-f]+&k=[0-9a-f]{12}$/.test(i.src)));
};
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + process.env.TOKEN, 2500);
  await p.goto(BASE + "/", 2500);   // rechargement complet : cookie posé, page neuve
  const open = async view => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="${view}"]').click()`); await sleep(800); };
  await open("reports");
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1500);
  const tile = `Array.from(document.querySelectorAll("#reports-list .report")).find(e=>e.textContent.includes(${JSON.stringify(TITLE)}))`;
  check(name + " : tuile du rapport présente", await p.waitFor(`!!(${tile})`, 10000));
  await p.eval(`(${tile}).setAttribute("data-e2e","1")`);
  await p.eval(`(${tile}).scrollIntoView({block:"start"})`); await sleep(1200);
  verdict(name + " tuile", await p.eval(measure('#reports-list [data-e2e="1"] .report-images')));
  check(name + " tuile : conclusion toujours lue", await p.eval(`!!(${tile}).querySelector(".report-conclusion-text")`));
  await p.shot(`${OUT}/${name}-tuile-images.png`);
  await p.eval(`(${tile}).querySelector(".report-cta").click()`); await sleep(1800);
  verdict(name + " lecteur", await p.eval(measure("#report-main .report-images")));
  check(name + " lecteur : texte du rapport conservé", await p.eval(`document.querySelector("#report-main .report-full").textContent.length>800`));
  await p.eval(`document.querySelector("#report-main .report-images").scrollIntoView({block:"center"})`); await sleep(700);
  await p.shot(`${OUT}/${name}-lecteur-images.png`);
  await p.eval(`document.getElementById("report-main").scrollIntoView()`); await sleep(300);
  await p.shot(`${OUT}/${name}-lecteur-haut.png`);
  await p.eval(`document.getElementById("close-card").click()`); await sleep(400);
  // rapports sans image : aucun bloc vide, rien de cassé
  const without = await p.eval(`(()=>{const t=Array.from(document.querySelectorAll("#reports-list .report.done")).filter(e=>!e.querySelector(".report-images")); return {n:t.length, empty:t.filter(e=>e.querySelector("img[src*='report-image']")).length, all:document.querySelectorAll("#reports-list .report.done").length}})()`);
  console.log(JSON.stringify(without));
  check(name + " : rapports sans image inchangés (pas de bloc, pas d'image cassée)", without.n >= 3 && without.empty === 0, without.n + " sur " + without.all);
  await p.eval(`(Array.from(document.querySelectorAll("#reports-list .report.done")).find(e=>!e.querySelector(".report-images"))).scrollIntoView({block:"start"})`); await sleep(500);
  await p.shot(`${OUT}/${name}-rapport-sans-image.png`);
  const errs = p.consoleErrors().filter(e => !/favicon|Failed to load resource.*(401|404)/.test(e));
  check(name + " : aucune erreur JS", errs.length === 0, errs.slice(0, 2).join(" | "));
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
