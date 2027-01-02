// GONA Phone — onglet privé de Mission Control : affichage réel de l'écran de l'émulateur, commandes tactiles,
// prise en main exclusive. Banc local avec adb réel (AVD GONA_Phone) :
//   BASE=http://127.0.0.1:8799 TOKEN=<jeton du banc> node tests/e2e/gonaphone_e2e.mjs <captures>
// Jamais la production (8710/8790/8711).
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { launch, newPage, sleep } from "./cdp.mjs";

const { BASE, TOKEN } = process.env;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(BASE || ""), "Banc local obligatoire");
assert.ok(!["8710", "8790", "8711"].includes(String(BASE).split(":").pop()), "Jamais la production");
assert.ok(TOKEN, "Jeton du banc requis");
const [dossier = "."] = process.argv.slice(2);
mkdirSync(dossier, { recursive: true });

const ETAT = `(() => {
  const b = document.querySelector('.tab[data-view="gonaphone"]');
  const f = document.getElementById("gonaphone-frame");
  const r = b ? b.getBoundingClientRect() : null;
  const groupe = b ? b.closest("#nav").querySelector('.px-gt[data-pxg="travail"]') : null;
  return {
    vue: document.getElementById("app-view").dataset.view,
    onglet: !!b, cache: b ? b.hidden : null, texte: b ? b.innerText.trim() : "",
    pxg: b ? b.dataset.pxg : "", plie: b ? b.classList.contains("px-plie") : null,
    haut: r ? Math.round(r.top) : 0, bas: r ? Math.round(r.bottom) : 0,
    px: r ? Math.round(r.width) : 0, py: r ? Math.round(r.height) : 0,
    groupeHaut: groupe ? Math.round(groupe.getBoundingClientRect().top) : null,
    src: f ? (f.getAttribute("src") || "") : "",
    vueCachee: document.getElementById("view-gonaphone").hidden,
  };
})()`;
const DANS_CADRE = `(() => {
  const f = document.getElementById("gonaphone-frame");
  const w = f && f.contentWindow, d = w && w.document;
  if (!d) return null;
  const img = d.getElementById("ecran");
  const r = img ? img.getBoundingClientRect() : null;
  return {
    pret: !!img && img.complete && img.naturalWidth > 0, lw: img ? img.naturalWidth : 0, lh: img ? img.naturalHeight : 0,
    puceAppareil: d.getElementById("p-appareil").textContent, puceMain: d.getElementById("p-main").textContent,
    voile: d.getElementById("voile").hidden ? "" : d.getElementById("voile").textContent,
    msg: d.getElementById("msg").textContent,
    rect: r ? { x: r.left, y: r.top, w: r.width, h: r.height } : null,
  };
})()`;
const priseEtat = async (p) => p.eval(`fetch("/api/gonaphone/etat", {cache:"no-store"}).then(r => r.json())`);

async function parcours(mobile) {
  const format = mobile ? "mobile" : "bureau";
  const navigateur = await launch(9841 + (mobile ? 1 : 0));
  try { await deroule(mobile, format, navigateur); } finally { navigateur.close(); }
}

async function deroule(mobile, format, navigateur) {
  const p = await newPage(navigateur.port, mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 });
  let n = 0;
  const ok = (nom, cond) => { assert.ok(cond, format + " — " + nom); n++; console.log("✓", format, nom); };
  const shot = nom => p.shot(join(dossier, "gonaphone-" + format + "-" + nom + ".png"));
  const cadre = () => p.eval(DANS_CADRE);

  await p.goto(BASE + "/?t=" + encodeURIComponent(TOKEN), 1200);
  await p.goto(BASE + "/", 2000);
  ok("l'onglet GONA Phone existe", await p.waitFor(`!!document.querySelector('.tab[data-view="gonaphone"]')`, 8000));
  const e0 = await p.eval(ETAT);
  ok("onglet visible pour Thibaud", e0.onglet && e0.cache === false && e0.texte.includes("GONA Phone"));
  ok("rangé dans le groupe Travail", e0.pxg === "travail");

  // Ordre du menu : titre du groupe au-dessus, onglet en dessous (groupe déplié)
  if (!mobile) {
    ok("onglet sous le titre Travail", e0.groupeHaut !== null && e0.groupeHaut < e0.haut);
    // Replier le groupe masque l'onglet
    await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`);
    await sleep(300);
    ok("groupe replié : onglet masqué", await p.eval(`document.querySelector('.tab[data-view="gonaphone"]').classList.contains("px-plie")`));
    await p.eval(`document.querySelector('.px-gt[data-pxg="travail"]').click()`);
    await sleep(300);
  } else {
    await p.eval(`document.getElementById("nav-toggle").click()`);
    await sleep(400);
  }
  await shot("menu");

  // Ouverture de l'onglet : vue + iframe chargée à la demande
  await p.eval(`document.querySelector('.tab[data-view="gonaphone"]').click()`);
  await sleep(600);
  const e1 = await p.eval(ETAT);
  ok("vue GONA Phone ouverte", e1.vue === "gonaphone" && e1.vueCachee === false);
  ok("iframe chargée sur /gonaphone", e1.src.endsWith("/gonaphone"));
  await sleep(2500);
  // Une prise en main laissée par un onglet précédent (fermé sans libérer) se reprend explicitement.
  const avant = await cadre();
  if (!avant.pret && /autre session/i.test(avant.voile || "")) {
    await p.eval(`(() => { const d=document.getElementById("gonaphone-frame").contentWindow.document;
      d.getElementById("b-prendre").click(); })()`);
    await sleep(2000);
  }
  ok("écran réel affiché", await p.waitFor(`(() => { const f=document.getElementById("gonaphone-frame");
      const d=f&&f.contentWindow&&f.contentWindow.document; const i=d&&d.getElementById("ecran");
      return !!(i && i.complete && i.naturalWidth > 0); })()`, 15000));
  const c1 = await cadre();
  ok("appareil prêt", c1.puceAppareil === "Appareil prêt");
  ok("écran 1080x2400", c1.lw === 1080 && c1.lh === 2400);
  ok("prise en main annoncée", /Tu tiens le téléphone/.test(c1.puceMain));
  ok("aucun message d'erreur", c1.msg === "");
  const ajuste = await p.eval(`(() => { const d=document.getElementById("gonaphone-frame").contentWindow.document;
      return { h: d.documentElement.scrollHeight, v: d.documentElement.clientHeight }; })()`);
  ok("écran et commandes tiennent sans défiler (" + ajuste.h + "/" + ajuste.v + ")", ajuste.h <= ajuste.v + 4);
  await shot("ecran");

  // Appui réel sur l'écran de l'appareil, à travers l'iframe
  const cadreAbs = await p.eval(`(() => { const f=document.getElementById("gonaphone-frame").getBoundingClientRect(); return {x:f.left,y:f.top}; })()`);
  const cible = { x: cadreAbs.x + c1.rect.x + c1.rect.w / 2, y: cadreAbs.y + c1.rect.y + c1.rect.h * 0.5 };
  if (mobile) {
    await p.cmd("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: cible.x, y: cible.y }] });
    await p.cmd("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  } else {
    for (const type of ["mousePressed", "mouseReleased"])
      await p.cmd("Input.dispatchMouseEvent", { type, x: cible.x, y: cible.y, button: "left", clickCount: 1 });
  }
  await sleep(2500);
  const etatApres = await priseEtat(p);
  ok("prise en main tenue", !!etatApres.prise && etatApres.prise.reste_s > 0);
  await shot("apres-appui");

  // Un second onglet (autre session) est refusé pendant la prise en main
  const q = await newPage(navigateur.port, { width: 420, height: 900 });
  await q.goto(BASE + "/gonaphone", 2500);
  const c2 = await q.eval(`(() => { const img=document.getElementById("ecran"), v=document.getElementById("voile");
      return { pret: !!(img && img.complete && img.naturalWidth > 0), voile: v.hidden ? "" : v.textContent }; })()`);
  ok("autre session refusée", /autre session/i.test(c2.voile || ""));
  ok("aucune image servie à l'autre session", c2.pret === false);
  await q.shot(join(dossier, "gonaphone-" + format + "-refus-autre-session.png"));
  await q.goto("about:blank", 600);   // l'autre onglet fermé ne reprend pas la main pendant le contrôle suivant

  // Libérer depuis la première session
  await p.eval(`(() => { const f=document.getElementById("gonaphone-frame").contentWindow.document; f.getElementById("b-liberer").click(); })()`);
  await sleep(1500);
  const etatLibre = await priseEtat(p);
  ok("prise libérée (" + JSON.stringify(etatLibre.prise) + ")", !etatLibre.prise);

  const e2 = await p.eval(ETAT);
  ok("aucune erreur console", p.consoleErrors().length === 0);

  p.close();
  console.log(format + " : " + n + " contrôles OK");
}

await parcours(false);
await parcours(true);
console.log("GONA Phone : tous les contrôles passent");
