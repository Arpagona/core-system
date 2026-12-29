// Bandeau blanc (06/12) : le bandeau GONA est blanc comme sur Atlas, texte lisible (contraste AA), logo sur blanc,
// hauteur inchangée (50 px mobile), fixe au défilement dans tous les onglets, bureau = colonne sticky blanche.
// Lecture seule. Usage : BASE=http://127.0.0.1:8742 TOKEN=<jeton> node bandeau_blanc_e2e.mjs <dossier captures> [prefixe]
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "";
const BASE = process.env.BASE || "http://127.0.0.1:8742", TOKEN = process.env.TOKEN;
const b = await launch(Number(process.env.CDP_PORT || 9393));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const J = JSON.stringify;
const VIEWS = ["chat", "reports", "memoire", "pdca", "compta", "relances", "settings"];

// contraste WCAG entre la couleur d'un élément et le fond blanc du bandeau (composé sur le fond réel)
const CONTRASTE = `(()=>{
  const rgb=s=>{const m=s.match(/[\\d.]+/g).map(Number); return {r:m[0],g:m[1],b:m[2],a:m[3]===undefined?1:m[3]}};
  const lum=c=>{const f=v=>{v/=255; return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)}; return .2126*f(c.r)+.7152*f(c.g)+.0722*f(c.b)};
  const ratio=(a,b)=>{const x=lum(a),y=lum(b); return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
  const bar=getComputedStyle(document.querySelector("header.bar")); const bg=rgb(bar.backgroundColor);
  const out={bg:bar.backgroundColor,bgOpaque:bg.a>=0.99};
  const test=(sel)=>{const e=document.querySelector(sel); if(!e||e.offsetParent===null&&getComputedStyle(e).position!=="fixed") return null; const c=rgb(getComputedStyle(e).color); return Math.round(ratio(c,bg)*100)/100;};
  out.h1=test(".bar h1"); out.small=test(".bar small"); out.menu=test("#nav-toggle"); out.user=test("#user-toggle"); out.clock=test("#clock .clock-time"); out.clockDate=test("#clock .clock-date"); out.who=test("#who-name"); out.logout=test("#logout");
  const lg=document.querySelector(".brand-logo"); out.logoBg=getComputedStyle(lg).backgroundColor;
  const r=document.querySelector("header.bar").getBoundingClientRect(); out.bar={t:r.top,l:r.left,w:r.width,h:r.height};
  out.pos=getComputedStyle(document.querySelector("header.bar")).position;
  return out;})()`;
const SCROLL_ALL = (pos) => `(()=>{ window.scrollTo(0,${pos === "bottom" ? "document.documentElement.scrollHeight" : "0"});
  for(const e of document.querySelectorAll("body *")){ const cs=getComputedStyle(e); if(/(auto|scroll)/.test(cs.overflowY)&&e.scrollHeight>e.clientHeight+20) e.scrollTop=${pos === "bottom" ? "e.scrollHeight" : "0"}; } return true;})()`;
const FILL = `(()=>{const body=document.querySelector("main#app-view")||document.body; const d=document.createElement("div"); d.className="filler"; d.style.cssText="height:3000px"; document.body.appendChild(d); return true;})()`;

async function ouvrir(vp, opts = {}) {
  const p = await newPage(b.port, vp);
  if (opts.inset) await p.cmd("Emulation.setSafeAreaInsetsOverride", { insets: { top: opts.inset, left: 0, bottom: 0, right: 0 } });
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
  await sleep(500);
  return p;
}

try {
  // ---- bureau 1440 et iMac 1920 : colonne blanche sticky à droite
  for (const [n, vp] of [["bureau1440", { width: 1440, height: 900 }], ["imac1920", { width: 1920, height: 1000 }]]) {
    const p = await ouvrir(vp);
    const m = await p.eval(CONTRASTE);
    check(`${n} : fond du bandeau blanc opaque`, m.bg === "rgb(255, 255, 255)" && m.bgOpaque, m.bg);
    check(`${n} : logo sur fond blanc`, m.logoBg === "rgb(255, 255, 255)", m.logoBg);
    check(`${n} : colonne de droite pleine hauteur, collée à droite`, Math.abs(m.bar.h - vp.height) < 1 && Math.abs(m.bar.l + m.bar.w - vp.width) < 1 && m.pos === "sticky", J(m));
    for (const k of ["h1", "small", "clock", "clockDate", "who", "logout"]) if (m[k] !== null) check(`${n} : contraste ${k} ≥ 4,5`, m[k] >= 4.5, String(m[k]));
    await p.eval(FILL); await p.eval(SCROLL_ALL("bottom")); await sleep(300);
    const s = await p.eval(CONTRASTE);
    check(`${n} : colonne toujours en haut après défilement`, Math.abs(s.bar.t) < 0.5, J(s.bar));
    await p.shot(`${OUT}/${PRE}${n}.png`);
    p.close();
  }
  // ---- mobile 360 / 390, avec encoche simulée ou non : bandeau blanc 50 px fixe dans chaque onglet
  for (const [w, inset] of [[360, 0], [390, 0], [390, 47]]) {
    const p = await ouvrir({ width: w, height: 844, mobile: true }, { inset });
    await p.eval(`openView('reports',false)`);
    await sleep(600); // mesurer après la transition horizontale de la rubrique
    const hAtt = 50 + inset;
    const m = await p.eval(CONTRASTE);
    const tag = `${w} px${inset ? " + encoche " + inset : ""}`;
    check(`${tag} : fond blanc opaque`, m.bg === "rgb(255, 255, 255)" && m.bgOpaque, m.bg);
    check(`${tag} : hauteur inchangée (${hAtt} px), top 0, fixe`, Math.abs(m.bar.h - hAtt) < 0.5 && Math.abs(m.bar.t) < 0.5 && m.pos === "fixed", J(m.bar));
    for (const k of ["h1", "menu", "user"]) check(`${tag} : contraste ${k} ≥ 4,5`, m[k] !== null && m[k] >= 4.5, String(m[k]));
    const geo = await p.eval(`(()=>{const q=s=>{const r=document.querySelector(s).getBoundingClientRect(); return {t:r.top,b:r.bottom,l:r.left,r:r.right}}; return {menu:q("#nav-toggle"),user:q("#user-toggle"),logo:q(".brand-logo"),iw:innerWidth,sw:document.documentElement.scrollWidth}})()`);
    check(`${tag} : Menu, logo et 👤 dans le bandeau, rien ne sort à droite`, geo.menu.t >= inset - 0.5 && geo.menu.b <= hAtt + 0.5 && geo.logo.b <= hAtt + 0.5 && geo.user.r <= geo.iw + 0.5 && geo.sw <= geo.iw + 1, J(geo));
    for (const v of VIEWS) {
      const ok = await p.eval(`(()=>{if(document.getElementById("nav").offsetParent===null) document.getElementById("nav-toggle").click(); const t=document.querySelector('.rail .tab[data-view="${v}"]'); if(!t||t.hidden) return false; t.click(); return true;})()`);
      if (!ok) continue;
      await sleep(600);
      await p.eval(FILL); await p.eval(SCROLL_ALL("bottom")); await sleep(250);
      const s = await p.eval(CONTRASTE);
      if(v === 'chat') check(`${tag} : seul le menu du chat reste visible`, s.bar.h === 0 && await p.eval(`document.querySelector('#chat-menu').offsetWidth > 0`), J(s.bar));
      else check(`${tag} · ${v} : bandeau blanc fixe en haut après défilement`, Math.abs(s.bar.t) < 0.5 && Math.abs(s.bar.h - hAtt) < 0.5 && s.bg === "rgb(255, 255, 255)", J(s.bar));
      await p.eval(`document.querySelectorAll(".filler").forEach(e=>e.remove())`);
    }
    // panneau compte (👤) : blanc lui aussi, texte lisible
    await p.eval(`window.scrollTo(0,0)`);
    await p.eval(`document.getElementById("user-toggle").click()`); await sleep(400);
    const pan = await p.eval(`(()=>{const e=document.getElementById("bar-right"); const cs=getComputedStyle(e); const nm=document.getElementById("who-name"); return {bg:cs.backgroundColor,vis:e.offsetParent!==null||cs.position==="fixed"||cs.position==="absolute",who:nm?getComputedStyle(nm).color:null}})()`);
    check(`${tag} : panneau compte blanc, texte sombre`, pan.bg === "rgb(255, 255, 255)" && pan.who === "rgb(15, 23, 42)", J(pan));
    await p.shot(`${OUT}/${PRE}mobile${w}${inset ? "-encoche" : ""}-compte.png`);
    await p.eval(`document.getElementById("user-toggle").click()`); await sleep(200);
    await p.eval(`document.getElementById("nav").offsetParent===null && document.getElementById("nav-toggle").click()`); await sleep(300);
    await p.shot(`${OUT}/${PRE}mobile${w}${inset ? "-encoche" : ""}-menu.png`);
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `FAIL ${fails}` : "PASS");
process.exit(fails ? 1 : 0);
