// Refonte interface (03/12) : bandeau en colonne à droite (bureau) / en-tête compact (mobile), menu Pilotage coloré,
// aucune fonction perdue, aucun débordement horizontal. Lecture seule : aucun message, aucune écriture.
// Usage : BASE=http://127.0.0.1:8742 TOKEN=<jeton> node refonte_ui_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.BASE || "http://127.0.0.1:8742", TOKEN = process.env.TOKEN;
const b = await launch(Number(process.env.CDP_PORT || 9381));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const rect = (p, sel) => p.eval(`(()=>{const e=document.querySelector(${JSON.stringify(sel)}); if(!e) return null; const r=e.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height,r:r.right,b:r.bottom,shown:e.offsetParent!==null||getComputedStyle(e).position==="fixed"};})()`);
const VIEWS = ["chat", "kanban", "reports", "memoire", "pdca", "pilotage", "compta", "relances", "settings"];
try {
  // ---- Bureau 1440 et iMac 1920
  for (const [name, vp] of [["bureau1440", { width: 1440, height: 900 }], ["imac1920", { width: 1920, height: 1000 }]]) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    await p.eval(`document.querySelector('.rail .tab[data-view="chat"]').click()`); await sleep(500);   // la dernière vue est mémorisée par le navigateur
    const bar = await rect(p, "header.bar"), rail = await rect(p, "#nav"), main = await rect(p, "#view-chat");
    check(name + " : le bandeau n'occupe plus le haut (colonne, plus haute que large)", bar.h >= vp.height - 2 && bar.w < 260, `${bar.w}x${bar.h}`);
    check(name + " : le bandeau est à droite du contenu", bar.x >= main.r - 1 && bar.r >= vp.width - 2, `x=${bar.x} contenu.r=${main.r}`);
    check(name + " : le menu Pilotage reste à gauche", rail.x < main.x && rail.r <= main.x + 1);
    check(name + " : le contenu commence tout en haut (pas de bandeau au-dessus)", rail.y < 40 && main.y < 40, `rail.y=${rail.y} chat.y=${main.y}`);
    const items = await p.eval(`({titles:[...document.querySelectorAll(".rail-title")].filter(e=>!e.hidden).length, tabs:[...document.querySelectorAll(".rail .tab")].filter(e=>!e.hidden).length, brand:document.querySelector(".rail-brand").textContent.trim()})`);
    check(name + " : titre PILOTAGE conservé, 2 groupes secondaires (Atelier, Plus)", items.brand === "Pilotage" && items.titles === 2, JSON.stringify(items));
    const grad = await p.eval(`({t:getComputedStyle(document.querySelector(".rail-brand")).backgroundImage, dots:getComputedStyle(document.querySelector(".rail-title"),"::before").content, on:getComputedStyle(document.querySelector(".rail .tab.on")).backgroundColor, ui:document.documentElement.dataset.ui, bandeauTop:getComputedStyle(document.body,"::before").content})`);
    check(name + " : sobre — pas de dégradé vif sur le titre, pas de pastille de groupe, état actif en teinte unie", grad.t === "none" && (grad.dots === "none" || grad.dots === "normal") && /rgba?\(/.test(grad.on), JSON.stringify(grad));
    const bandeau = await p.eval(`({time:document.querySelector("#clock .clock-time").textContent, date:document.querySelector("#clock .clock-date").textContent, who:document.getElementById("who-name").textContent.trim(), logout:!!document.getElementById("logout").offsetParent, logo:!!document.querySelector(".brand-logo img").offsetParent})`);
    check(name + " : heure, date, nom, déconnexion, logo présents", /^\d\d:\d\d$/.test(bandeau.time) && bandeau.date.length > 5 && bandeau.who.length > 2 && bandeau.logout && bandeau.logo, JSON.stringify(bandeau));
    await p.eval(`document.getElementById("composer-menu").hidden=false;1`);
    const fn = await p.eval(`["attachbtn","voicebtn","speakerbtn","modelbtn","send"].map(id=>{const e=document.getElementById(id); if(!e) return id+":absent"; const r=e.getBoundingClientRect(); return (r.width>0&&r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight)?null:id+":hors cadre";}).filter(Boolean)`);
    check(name + " : micro, pièce jointe, voix, modèle, envoyer (menu ＋ ouvert) visibles dans le cadre", fn.length === 0, fn.join(","));
    check(name + " : zone des tâches de fond présente", await p.eval(`!!document.getElementById("tasks-line") && !!document.getElementById("tasks-panel")`));
    await p.shot(`${OUT}/${name}-chat.png`);
    for (const v of VIEWS) {
      const ok = await p.eval(`(()=>{const t=document.querySelector('.rail .tab[data-view="${v}"]'); if(!t||t.hidden) return false; t.click(); return true;})()`);
      if (!ok) { check(name + " " + v + " : onglet accessible", false); continue; }
      await sleep(700);
      const m = await p.eval(`({sw:document.documentElement.scrollWidth, iw:innerWidth})`);
      check(name + " " + v + " : aucun débordement horizontal", m.sw <= m.iw + 1, `${m.sw}/${m.iw}`);
      const pr = await rect(p, "#app-view > .workspace > section:not([hidden])");
      check(name + " " + v + " : contenu entre le menu et la colonne", pr && pr.r <= bar.x + 1 && pr.x >= rail.r - 1, pr ? `x=${pr.x} r=${pr.r}` : "absent");
    }
    // pastille compta + onglet Compta
    check(name + " : Compta et Relances sous la rubrique Comptabilité", await p.eval(`(()=>{const c=document.querySelector('.rail .tab[data-view="compta"]'); const r=document.querySelector('.rail .tab[data-view="relances"]'); return c.dataset.g==="compta"&&r.dataset.g==="compta";})()`));
    p.close();
  }
  // ---- Mobile 390
  {
    const p = await newPage(b.port, { width: 390, height: 844, mobile: true });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    check("mobile : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    await p.eval(`(()=>{if(document.getElementById("nav").offsetParent===null) document.getElementById("nav-toggle").click(); document.querySelector('.rail .tab[data-view="chat"]').click();})()`); await sleep(500);
    const bar = await rect(p, "header.bar");
    check("mobile : en-tête compact (≤ 60 px), pas de colonne", bar.h <= 60 && bar.w >= 380, `${bar.w}x${bar.h}`);
    const w = await p.eval(`({iw:innerWidth, sw:document.documentElement.scrollWidth})`);
    check("mobile : fenêtre = 390 px, aucun débordement", w.iw === 390 && w.sw <= 390, JSON.stringify(w));
    await p.eval(`document.getElementById("composer-menu").hidden=false;1`);
    const fn = await p.eval(`["attachbtn","voicebtn","speakerbtn","modelbtn","send"].map(id=>{const e=document.getElementById(id); if(!e) return id+":absent"; const r=e.getBoundingClientRect(); return (r.width>0&&r.left>=0&&r.right<=innerWidth)?null:id+":hors cadre "+Math.round(r.left)+"→"+Math.round(r.right);}).filter(Boolean)`);
    check("mobile : micro, pièce jointe, voix, modèle, envoyer (menu ＋ ouvert) dans l'écran", fn.length === 0, fn.join(","));
    await p.eval(`document.getElementById("nav-toggle").click()`); await sleep(300);
    const nav = await rect(p, "#nav");
    check("mobile : le menu Pilotage s'ouvre en tiroir sous l'en-tête", nav.shown && nav.y >= bar.b - 1 && nav.r <= 390, JSON.stringify(nav));
    await p.shot(`${OUT}/mobile390-menu.png`);
    for (const v of VIEWS) {
      await p.eval(`(()=>{const t=document.getElementById("nav"); if(t.offsetParent===null) document.getElementById("nav-toggle").click();})()`);
      const ok = await p.eval(`(()=>{const t=document.querySelector('.rail .tab[data-view="${v}"]'); if(!t||t.hidden) return false; t.click(); return true;})()`);
      if (!ok) { check("mobile " + v + " : onglet accessible", false); continue; }
      await sleep(600);
      const m = await p.eval(`({sw:document.documentElement.scrollWidth, iw:innerWidth})`);
      check("mobile " + v + " : aucun débordement horizontal", m.iw === 390 && m.sw <= 390, `${m.sw}/${m.iw}`);
    }
    await p.eval(`document.querySelector('.rail .tab[data-view="chat"]')?.click()`);
    await p.eval(`document.getElementById("user-toggle").click()`); await sleep(300);
    const u = await p.eval(`({who:!!document.getElementById("who-name").offsetParent, logout:!!document.getElementById("logout").offsetParent, clock:!!document.getElementById("clock").offsetParent, exp:document.getElementById("user-toggle").getAttribute("aria-expanded")})`);
    check("mobile : 👤 ouvre nom, heure et déconnexion", u.who && u.logout && u.clock && u.exp === "true", JSON.stringify(u));
    await p.shot(`${OUT}/mobile390-compte.png`);
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `FAIL ${fails}` : "PASS tout");
process.exit(fails ? 1 : 0);
