// Bandeau du haut mobile (04/12) : collé en haut (aucune bande vide), Menu et ARPAGONA plus gros, texte du bouton centré.
// Chrome mobile 360 et 390 px ; encoche simulée (Emulation.setSafeAreaInsetsOverride) avec et sans « appli Android » (window.AndroidMic).
// Usage : BASE=http://127.0.0.1:8791 TOKEN=sandbox-token node bandeau_haut_e2e.mjs <dossier captures> [prefixe]
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "";
const BASE = process.env.BASE || "http://127.0.0.1:8742", TOKEN = process.env.TOKEN;
const b = await launch(Number(process.env.CDP_PORT || 9392));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const MESURE = `(()=>{const q=s=>{const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect(); return {t:r.top,b:r.bottom,l:r.left,r:r.right,h:r.height,w:r.width}};
  const menu=document.getElementById("nav-toggle"), mr=menu.getBoundingClientRect();
  const rg=document.createRange(); rg.selectNodeContents(menu); const tr=rg.getBoundingClientRect();
  const hit=(x,y)=>{const t=document.elementFromPoint(x,y); return !!t&&(t===menu||menu.contains(t))};
  const cs=getComputedStyle(document.querySelector(".bar h1"));
  return {bar:q("header.bar"),menu:q("#nav-toggle"),user:q("#user-toggle"),logo:q(".brand-logo"),h1:q(".bar h1"),small:q(".bar small"),
    h1Font:parseFloat(cs.fontSize),menuFont:parseFloat(getComputedStyle(menu).fontSize),
    textCentreDelta:(tr.top+tr.bottom)/2-(mr.top+mr.bottom)/2, hit44:hit(mr.left+mr.width/2,mr.bottom+6)&&hit(mr.left+mr.width/2,mr.top+1),
    scrollW:document.documentElement.scrollWidth,iw:innerWidth,ih:innerHeight,inApp:document.documentElement.classList.contains("in-app"),bodyPT:getComputedStyle(document.body).paddingTop}})()`;
async function page(w, h, { inset = 0, app = false } = {}) {
  const p = await newPage(b.port, { width: w, height: h, mobile: true });
  if (app) await p.cmd("Page.addScriptToEvaluateOnNewDocument", { source: "window.AndroidMic={start(){return true},stop(){}};" });
  if (inset) await p.cmd("Emulation.setSafeAreaInsetsOverride", { insets: { top: inset, left: 0, bottom: 0, right: 0 } });
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
  await sleep(500);
  return p;
}
try {
  for (const w of [360, 390]) {
    const p = await page(w, 844);
    const m = await p.eval(MESURE);
    const J = JSON.stringify;
    check(`${w} px : bandeau à top 0, hauteur 30 px (pas plus haut qu'avant)`, Math.abs(m.bar.t) < 0.5 && Math.abs(m.bar.h - 30) < 0.5, J(m.bar));
    check(`${w} px : aucune bande vide (Menu, logo, 👤 dans les 30 px du haut, collés au bord)`, m.menu.t < 1 && m.logo.t < 2 && m.user.t < 1 && m.menu.b <= 30.5, J({ menu: m.menu.t, logo: m.logo.t, user: m.user.t }));
    check(`${w} px : Menu 30 px de haut (+15 % vs 26), police 15 px (+15 % vs 13)`, Math.abs(m.menu.h - 30) < 0.5 && m.menuFont >= 15, J({ h: m.menu.h, f: m.menuFont }));
    check(`${w} px : zone tactile Menu ≥ 44 px`, m.hit44 === true);
    check(`${w} px : texte du Menu centré verticalement (écart ≤ 1 px)`, Math.abs(m.textCentreDelta) <= 1, "écart " + m.textCentreDelta);
    check(`${w} px : 👤 même hauteur et même ligne que Menu`, Math.abs(m.user.h - m.menu.h) < 0.5 && Math.abs(m.user.t - m.menu.t) < 0.5, J(m.user));
    check(`${w} px : logo 28 px, ARPAGONA 16 px (+14 à +17 %)`, Math.abs(m.logo.w - 28) < 0.5 && m.h1Font >= 16, J({ logo: m.logo.w, font: m.h1Font }));
    check(`${w} px : GONA et 👤 ne débordent pas`, m.small.r <= m.user.l - 4 && m.user.r <= m.iw + 0.5 && m.scrollW <= m.iw + 0.5, J({ gonaR: m.small.r, userL: m.user.l, userR: m.user.r, iw: m.iw }));
    check(`${w} px : corps décalé de 30 px`, m.bodyPT === "30px", m.bodyPT);
    await p.shot(`${OUT}/${PRE}chrome${w}.png`); p.close();
  }
  // Encoche simulée 47 px, Chrome mobile seul (CSS servi seul) : espace sous l'encoche conservé.
  { const p = await page(390, 844, { inset: 47 }); const m = await p.eval(MESURE);
    check("encoche 47 px, hors appli : bandeau = 30 + 47 px, boutons sous l'encoche", Math.abs(m.bar.h - 77) < 0.5 && m.menu.t >= 46.5 && !m.inApp, JSON.stringify({ bar: m.bar.h, menu: m.menu.t }));
    await p.shot(`${OUT}/${PRE}chrome390-encoche.png`); p.close(); }
  // Même WebView décalée par l'appli (window.AndroidMic) : l'encoche n'est pas comptée deux fois, zéro bande vide.
  { const p = await page(390, 844, { inset: 53, app: true }); const m = await p.eval(MESURE);
    check("appli (inset 53 px remonté par la WebView) : bandeau top 0, 30 px, aucune bande vide", m.inApp && Math.abs(m.bar.t) < 0.5 && Math.abs(m.bar.h - 30) < 0.5 && m.menu.t < 1 && m.bodyPT === "30px", JSON.stringify({ bar: m.bar, menu: m.menu.t, pt: m.bodyPT }));
    await p.shot(`${OUT}/${PRE}appli390-inset53.png`); p.close(); }
  // Bureau : inchangé.
  { const d = await newPage(b.port, { width: 1440, height: 900 }); await d.goto(BASE + "/?t=" + TOKEN, 2500);
    await d.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    const bar = await d.eval(`(()=>{const e=document.querySelector("header.bar"),r=e.getBoundingClientRect(); return {pos:getComputedStyle(e).position,h:r.height,w:r.width,pt:getComputedStyle(document.body).paddingTop}})()`);
    check("bureau 1440 : colonne à droite inchangée (sticky, pleine hauteur, corps non décalé)", bar.pos === "sticky" && bar.h >= 898 && bar.w < 260 && bar.pt === "0px", JSON.stringify(bar));
    await d.shot(`${OUT}/${PRE}bureau1440.png`); d.close(); }
} finally { b.close(); }
console.log(fails ? `FAIL ${fails}` : "PASS tout");
process.exit(fails ? 1 : 0);
