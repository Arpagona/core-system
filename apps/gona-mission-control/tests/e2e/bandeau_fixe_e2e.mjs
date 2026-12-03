// Bandeau fixe (03/12) : sur mobile 390×844, le bandeau (logo, GONA, Menu, 👤) reste en haut pendant TOUT défilement
// (page et conteneurs internes), dans chaque onglet, sans masquer de contenu ni le composeur, clavier ouvert compris.
// Le bureau (colonne à droite) reste inchangé. Lecture seule.
// Usage : BASE=http://127.0.0.1:8742 TOKEN=<jeton> node bandeau_fixe_e2e.mjs <dossier captures> [prefixe]
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "";
const BASE = process.env.BASE || "http://127.0.0.1:8742", TOKEN = process.env.TOKEN;
const b = await launch(Number(process.env.CDP_PORT || 9391));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const VIEWS = ["chat", "kanban", "reports", "memoire", "pdca", "pilotage", "compta", "relances", "drafts", "settings"];

// Remplit la vue de contenu long et renvoie la liste des zones défilantes (page + conteneurs internes).
const FILL = (v) => `(()=>{
  const sec=document.getElementById("view-${v}"); if(!sec||sec.hidden) return null;
  const mk=(t,i)=>{const d=document.createElement("div"); d.className="filler"; d.style.cssText="padding:14px;margin:6px 0;border:1px solid #ffffff22;min-height:60px"; d.textContent=t+" "+i+" — ligne de remplissage pour le défilement long"; return d;};
  document.querySelectorAll(".filler").forEach(e=>e.remove());
  const log=document.getElementById("log");
  if("${v}"==="chat"){ for(let i=0;i<60;i++) log.appendChild(mk("Message",i)); }
  else {
    // la zone qui défile : la section elle-même si elle défile, sinon sa liste interne
    const tgt=sec.querySelector(".board")||sec.querySelector(".cards")||sec;
    for(let i=0;i<60;i++) tgt.appendChild(mk("Élément",i));
    if(tgt.classList&&tgt.classList.contains("board")){ const c=tgt.querySelector(".column"); if(c) for(let i=0;i<60;i++) c.appendChild(mk("Carte",i)); }
  }
  return true;})()`;
const SCROLLERS = `(()=>{const out=[]; for(const e of document.querySelectorAll("body *")){ const cs=getComputedStyle(e); if(e.offsetParent===null&&cs.position!=="fixed") continue; if(/(auto|scroll)/.test(cs.overflowY)&&e.scrollHeight>e.clientHeight+20) out.push(e); } return out.length;})()`;
const SCROLL_ALL = (pos) => `(()=>{ window.scrollTo(0,${pos==="bottom"?"document.documentElement.scrollHeight":"0"});
  for(const e of document.querySelectorAll("body *")){ const cs=getComputedStyle(e); if(/(auto|scroll)/.test(cs.overflowY)&&e.scrollHeight>e.clientHeight+20) e.scrollTop=${pos==="bottom"?"e.scrollHeight":"0"}; } return true;})()`;
const BAR = `(()=>{const h=document.querySelector("header.bar"); const r=h.getBoundingClientRect(); const pt=(id)=>{const e=document.getElementById(id); const q=e.getBoundingClientRect(); const x=q.left+q.width/2,y=q.top+q.height/2; const t=document.elementFromPoint(x,y); return !!t&&(t===e||e.contains(t));};
  const logo=document.querySelector(".brand-logo").getBoundingClientRect(); const lt=document.elementFromPoint(logo.left+logo.width/2,logo.top+logo.height/2);
  return {top:r.top,bottom:r.bottom,w:r.width,pos:getComputedStyle(h).position,menu:pt("nav-toggle"),user:pt("user-toggle"),logo:!!lt&&h.contains(lt),scrollY:window.scrollY};})()`;

try {
  const p = await newPage(b.port, { width: 390, height: 844, mobile: true });
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check("appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
  for (const v of VIEWS) {
    const ok = await p.eval(`(()=>{if(document.getElementById("nav").offsetParent===null) document.getElementById("nav-toggle").click(); const t=document.querySelector('.rail .tab[data-view="${v}"]'); if(!t||t.hidden) return false; t.click(); return true;})()`);
    if (!ok) { console.log("SKIP " + v + " (onglet masqué sur ce banc)"); continue; }
    await sleep(700);
    const filled = await p.eval(FILL(v));
    if (!filled) { console.log("SKIP " + v + " (vue absente)"); continue; }
    await sleep(200);
    const top0 = await p.eval(`(()=>{const h=document.querySelector("header.bar").getBoundingClientRect().bottom; const s=document.querySelector("#view-${v}").getBoundingClientRect().top; return {h,s};})()`);
    check(v + " : contenu au repos non masqué par le bandeau", top0.s >= top0.h - 1, JSON.stringify(top0));
    const n = await p.eval(SCROLLERS);
    for (const pos of ["bottom", "top", "bottom"]) {
      await p.eval(SCROLL_ALL(pos)); await sleep(250);
      const s = await p.eval(BAR);
      check(`${v} (${n} zone(s) défilante(s)) défilé ${pos} : bandeau en haut, Menu/👤/logo touchables`, Math.abs(s.top) < 0.5 && s.bottom <= 64 && s.w >= 388 && s.menu && s.user && s.logo, JSON.stringify(s));
    }
    // vrai geste tactile sur la page
    await p.cmd("Input.synthesizeScrollGesture", { x: 195, y: 500, yDistance: -600, gestureSourceType: "touch", speed: 1200 });
    await sleep(400);
    const g = await p.eval(BAR);
    check(`${v} : après geste tactile, bandeau toujours en haut`, Math.abs(g.top) < 0.5 && g.menu && g.user, JSON.stringify(g));
    if (v === "chat") {
      await p.eval(SCROLL_ALL("bottom")); await sleep(200);
      const c = await p.eval(`(()=>{const r=document.getElementById("chat-form").getBoundingClientRect(); const s=document.getElementById("send").getBoundingClientRect(); return {top:r.top,bottom:r.bottom,sendB:s.bottom,ih:innerHeight}})()`);
      check("chat : composeur et bouton Envoyer entièrement dans l'écran", c.bottom <= c.ih + 1 && c.sendB <= c.ih + 1 && c.top > 56, JSON.stringify(c));
      await p.shot(`${OUT}/${PRE}mobile390-chat-bas.png`);
    }
    await p.eval(`window.scrollTo(0,200)`); await sleep(150);
    await p.shot(`${OUT}/${PRE}mobile390-${v}.png`);
    await p.eval(`document.querySelectorAll(".filler").forEach(e=>e.remove())`);
  }
  // Bandeau mince : hauteur ≤ 32 px (hors encoche) ; Menu et 👤 gardent une cible tactile ≥ 40 px (zone qui déborde du bouton)
  const th = await p.eval(`(()=>{const h=document.querySelector("header.bar").getBoundingClientRect().height; const hit=id=>{const e=document.getElementById(id); const q=e.getBoundingClientRect(); const cx=q.left+q.width/2, cy=q.top+q.height/2; const ok=(x,y)=>{const t=document.elementFromPoint(x,y); return !!t&&(t===e||e.contains(t));}; return {w:q.width,okDown:ok(cx,cy+18),okL:ok(q.left-2,cy),okR:ok(q.right+2,cy)};}; const logo=document.querySelector(".brand-logo").getBoundingClientRect(); return {h,menu:hit("nav-toggle"),user:hit("user-toggle"),logoW:logo.width,fs:parseFloat(getComputedStyle(document.querySelector(".bar h1")).fontSize)}})()`);
  check("bandeau mince : hauteur ≤ 32 px, logo ≥ 22 px, texte ≥ 13 px", th.h <= 32 && th.logoW >= 22 && th.fs >= 13, JSON.stringify(th));
  check("Menu et 👤 : cible tactile ≥ 40 px de haut (zone étendue) et ≥ 40 px de large", th.menu.okDown && th.user.okDown && th.menu.w + 6 >= 40 && th.user.w + 6 >= 40, JSON.stringify(th));
  // Menu : tiroir ouvert sous le bandeau, bandeau toujours là
  await p.eval(`(()=>{document.querySelector('.rail .tab[data-view="chat"]').click(); window.scrollTo(0,0);})()`);
  await p.eval(`(()=>{if(document.getElementById("nav").offsetParent===null) document.getElementById("nav-toggle").click();})()`); await sleep(300);
  const nav = await p.eval(`(()=>{const r=document.getElementById("nav").getBoundingClientRect(); const h=document.querySelector("header.bar").getBoundingClientRect(); return {navTop:r.top,barB:h.bottom,navR:r.right};})()`);
  check("menu ouvert : tiroir sous le bandeau, dans l'écran", nav.navTop >= nav.barB - 1 && nav.navR <= 390, JSON.stringify(nav));
  await p.shot(`${OUT}/${PRE}mobile390-menu.png`);
  await p.eval(`document.getElementById("nav-toggle").click()`);
  // 👤 : panneau sous le bandeau
  await p.eval(`document.getElementById("user-toggle").click()`); await sleep(300);
  const u = await p.eval(`(()=>{const r=document.getElementById("bar-right").getBoundingClientRect(); const h=document.querySelector("header.bar").getBoundingClientRect(); return {t:r.top,b:h.bottom,logout:!!document.getElementById("logout").offsetParent};})()`);
  check("👤 ouvert : panneau compte sous le bandeau", u.t >= u.b - 1 && u.logout, JSON.stringify(u));
  await p.eval(`document.getElementById("user-toggle").click()`);
  // Clavier ouvert (fenêtre réduite 390×440) + focus du composeur
  await p.cmd("Emulation.setDeviceMetricsOverride", { width: 390, height: 440, deviceScaleFactor: 2, mobile: true });
  await p.eval(`(()=>{document.querySelector('.rail .tab[data-view="chat"]').click(); const l=document.getElementById("log"); for(let i=0;i<60;i++){const d=document.createElement("div"); d.className="filler"; d.textContent="msg "+i; d.style.padding="12px"; l.appendChild(d);} document.getElementById("text").focus(); return true;})()`);
  await sleep(500);
  await p.eval(SCROLL_ALL("bottom")); await sleep(300);
  const k = await p.eval(`(()=>{const bar=${BAR}; const r=document.getElementById("chat-form").getBoundingClientRect(); return {bar, form:{top:r.top,bottom:r.bottom,ih:innerHeight}}})()`);
  check("clavier ouvert (440 px) : bandeau en haut, composeur visible", Math.abs(k.bar.top) < 0.5 && k.bar.menu && k.form.bottom <= k.form.ih + 1 && k.form.top > 50, JSON.stringify(k));
  await p.shot(`${OUT}/${PRE}mobile390-clavier.png`);
  check("aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join(" | ").slice(0, 200));
  p.close();

  // Bureau : colonne à droite inchangée
  for (const [name, vp] of [["bureau1440", { width: 1440, height: 900 }], ["imac1920", { width: 1920, height: 1000 }]]) {
    const d = await newPage(b.port, vp);
    await d.goto(BASE + "/?t=" + TOKEN, 2500);
    await d.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    const bar = await d.eval(`(()=>{const r=document.querySelector("header.bar").getBoundingClientRect(); return {x:r.x,w:r.width,h:r.height,pos:getComputedStyle(document.querySelector("header.bar")).position,pt:getComputedStyle(document.body).paddingTop}})()`);
    check(name + " : colonne à droite inchangée (sticky, pleine hauteur, sans décalage du corps)", bar.pos === "sticky" && bar.h >= vp.height - 2 && bar.w < 260 && bar.x > vp.width - 260 && bar.pt === "0px", JSON.stringify(bar));
    await d.shot(`${OUT}/${PRE}${name}.png`); d.close();
  }
} finally { b.close(); }
console.log(fails ? `FAIL ${fails}` : "PASS tout");
process.exit(fails ? 1 : 0);
