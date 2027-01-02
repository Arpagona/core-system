// Menu ＋ du composeur (04/12) : bureau 1440×900 et mobile 390×844. Vérifie ce qui reste visible, l'ouverture/fermeture
// (clic ＋, clic extérieur, Échap, clavier), les cibles tactiles, et que CHAQUE action d'origine reste déclenchable.
// Usage : BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node menu_saisie_e2e.mjs <dossier captures> [prefixe]
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "apres";
const BASE = process.env.BASE || "http://127.0.0.1:8745", TOKEN = process.env.TOKEN || "sandbox-token";
const b = await launch(Number(process.env.CDP_PORT || 9393));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const R = id => `(()=>{const e=document.getElementById("${id}"); if(!e) return null; const r=e.getBoundingClientRect(); return {w:r.width,h:r.height,x:r.left,y:r.top,r:r.right,b:r.bottom,vis:e.offsetParent!==null&&!e.hidden,hit:(()=>{const t=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2); return !!t&&(t===e||e.contains(t));})()};})()`;
const OPEN = `!document.getElementById("composer-menu").hidden`;
try {
  for (const [w, h, mobile, name] of [[1440, 900, false, "bureau"], [841, 900, true, "pixelfold-ouvert"], [390, 844, true, "mobile"], [360, 800, true, "pixelfold-ferme"]]) {
    const p = await newPage(b.port, { width: w, height: h, mobile });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    await sleep(500);
    await p.eval(`document.getElementById("livebtn").hidden=false;1`);   // le banc n'active pas le Live : on l'affiche comme en production
    const minH = 40;
    // 1. visibles au repos : Envoyer (remplacé par le micro quand vide), Live et ＋ reposent dans le composeur.
    for (const id of ["livebtn", "morebtn", "voicebtn"]) { const r = await p.eval(R(id)); check(`${name} : ${id} visible, cible ≥ ${minH} px, non masqué`, r && r.vis && r.h >= minH && r.w >= minH && r.hit, JSON.stringify(r)); }
    for (const id of ["attachbtn", "modelbtn", "speakerbtn", "send", "voicecancel"]) { const r = await p.eval(R(id)); check(`${name} : ${id} invisible au repos`, r && !r.vis, JSON.stringify(r)); }
    const nvis = await p.eval(`[...document.querySelectorAll(".composer-actions button")].filter(e=>e.offsetParent!==null&&!e.closest("#composer-menu")).length`);
    check(`${name} : 2 boutons visibles dans la saisie vide (＋, micro)`, nvis === 2, String(nvis));
    {
      const mb = await p.eval(R("morebtn")), vb = await p.eval(R("voicebtn"));
      check(name + " : ＋ à gauche et micro à droite", mb.x < vb.x && Math.abs(mb.y - vb.y) < 2, JSON.stringify([mb.x, vb.x]));
      const sd = await p.eval(R("send")); check(name + " : Envoyer masqué au repos", sd && !sd.vis, JSON.stringify(sd));
      await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="a";ta.dispatchEvent(new Event("input"));return 1})()`);
      const s2 = await p.eval(R("send")), m2 = await p.eval(R("voicebtn"));
      check(name + " : flèche ronde visible quand le texte est saisi, micro remplacé", s2 && s2.vis && Math.abs(s2.w - s2.h) < 1 && s2.w >= 40 && !m2.vis, JSON.stringify([s2, m2]));
      await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="";ta.dispatchEvent(new Event("input"));return 1})()`);
    }
    await p.shot(`${OUT}/${PRE}-${name}-ferme.png`);
    // 2. ouverture / fermeture
    await p.eval(`document.getElementById("morebtn").click()`); await sleep(150);
    check(name + " : ＋ ouvre le menu (aria-expanded=true)", await p.eval(OPEN) && await p.eval(`document.getElementById("morebtn").getAttribute("aria-expanded")==="true"`));
    for (const id of ["attachbtn", "modelbtn", "speakerbtn"]) { const r = await p.eval(R(id)); check(`${name} : ${id} dans le menu, cible ≥ ${minH} px, dans l'écran, cliquable`, r && r.vis && r.h >= minH && r.x >= 0 && r.r <= w && r.y >= 0 && r.b <= h && r.hit, JSON.stringify(r)); }
    const lab = await p.eval(`["attachbtn","modelbtn","speakerbtn"].map(id=>{const e=document.getElementById(id); return (e.textContent+getComputedStyle(e,"::after").content).replace(/"/g,"")})`);
    check(name + " : libellés icône + texte", lab.every(t => t.length > 8), JSON.stringify(lab));
    await p.shot(`${OUT}/${PRE}-${name}-ouvert.png`);
    await p.eval(`document.getElementById("morebtn").click()`); await sleep(100);
    check(name + " : ＋ referme le menu", !(await p.eval(OPEN)));
    await p.eval(`document.getElementById("morebtn").click()`); await sleep(100);
    await p.cmd("Input.dispatchMouseEvent", { type: "mousePressed", x: w / 2, y: 120, button: "left", clickCount: 1 });
    await p.cmd("Input.dispatchMouseEvent", { type: "mouseReleased", x: w / 2, y: 120, button: "left", clickCount: 1 }); await sleep(100);
    check(name + " : clic extérieur referme", !(await p.eval(OPEN)));
    await p.eval(`document.getElementById("morebtn").click()`); await sleep(100);
    await p.cmd("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
    await p.cmd("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 }); await sleep(100);
    check(name + " : Échap referme et rend le focus à ＋", !(await p.eval(OPEN)) && await p.eval(`document.activeElement.id==="morebtn"`));
    // 3. clavier : Entrée sur ＋ → premier élément focalisé ; flèches ; Échap
    await p.eval(`document.getElementById("morebtn").focus()`);
    for (const t of ["keyDown", "keyUp"]) await p.cmd("Input.dispatchKeyEvent", { type: t, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" }); await sleep(150);
    check(name + " : Entrée ouvre et focalise le 1er élément", await p.eval(OPEN) && await p.eval(`document.activeElement.id==="attachbtn"`));
    for (const t of ["keyDown", "keyUp"]) await p.cmd("Input.dispatchKeyEvent", { type: t, key: "ArrowDown", code: "ArrowDown", windowsVirtualKeyCode: 40 }); await sleep(80);
    check(name + " : flèche bas → élément suivant", await p.eval(`document.activeElement.id==="modelbtn"`));
    await p.eval(`document.getElementById("morebtn").click(); 1`); await sleep(100);   // referme
    // 4. chaque action reste déclenchable (clic réel au centre du bouton)
    const real = async id => { if (!(await p.eval(OPEN))) await p.eval(`document.getElementById("morebtn").click()`); await sleep(120); const r = await p.eval(R(id)); const x = r.x + r.w / 2, y = r.y + r.h / 2;
      await p.cmd("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 }); await p.cmd("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 }); await sleep(250); };
    // joindre : le sélecteur de fichier est sollicité
    await p.eval(`window.__pick=0; document.getElementById("filepick").addEventListener("click",e=>{window.__pick++; e.preventDefault();}); 1`);
    await real("attachbtn");
    check(name + " : 📎 ouvre le sélecteur de fichier, menu refermé", await p.eval(`window.__pick===1`) && !(await p.eval(OPEN)));
    // modèle et voix : le panneau s'ouvre
    await real("modelbtn");
    check(name + " : ⚙ ouvre le panneau Modèle et voix, menu refermé", await p.waitFor(`!document.getElementById("model-panel").hidden`, 3000) && !(await p.eval(OPEN)));
    await p.eval(`document.getElementById("model-panel").hidden=true; 1`);
    // réponse vocale : bascule
    const s0 = await p.eval(`document.getElementById("speakerbtn").getAttribute("aria-pressed")`);
    await real("speakerbtn");
    const s1 = await p.eval(`document.getElementById("speakerbtn").getAttribute("aria-pressed")`);
    check(name + " : 🔊 bascule la réponse vocale", s0 !== s1, s0 + "→" + s1);
    await real("speakerbtn");
    // Live rapide : s'il est disponible il est dans le menu et son clic arrive au gestionnaire d'origine (sans effet de bord ici)
    await p.eval(`window.__fast=0; document.getElementById("livefast").addEventListener("click",()=>{window.__fast++;}); document.getElementById("livefast").hidden=false; 1`);
    await real("livefast");
    check(name + " : ⚡ Live rapide atteignable dans le menu", await p.eval(`window.__fast===1`) && !(await p.eval(OPEN)));
    await p.eval(`document.getElementById("livefast").hidden=true; 1`);
    // Live 📞 : visible hors menu, un clic atteint le gestionnaire d'origine (intercepté pour ne pas ouvrir le micro)
    await p.eval(`window.__live=0; document.addEventListener("click",e=>{ if(e.target.closest&&e.target.closest("#livebtn")){window.__live++; e.stopImmediatePropagation();} },true); 1`);
    const lr = await p.eval(R("livebtn"));
    await p.cmd("Input.dispatchMouseEvent", { type: "mousePressed", x: lr.x + lr.w / 2, y: lr.y + lr.h / 2, button: "left", clickCount: 1 }); await p.cmd("Input.dispatchMouseEvent", { type: "mouseReleased", x: lr.x + lr.w / 2, y: lr.y + lr.h / 2, button: "left", clickCount: 1 }); await sleep(150);
    check(name + " : 📞 Live atteignable en 1 clic", await p.eval(`window.__live===1`));
    // Envoyer fonctionne : message → réponse
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="menu test";ta.dispatchEvent(new Event("input"));document.getElementById("send").click();return 1})()`);
    check(name + " : Envoyer fonctionne", await p.waitFor(`document.getElementById("log").textContent.includes("Réponse à : menu test")`, 15000));
    // Stop remplace Envoyer pendant un tour (règle existante conservée)
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value="lent test";ta.dispatchEvent(new Event("input"));document.getElementById("send").click();return 1})()`);
    check(name + " : ■ Stop apparaît pendant un tour", await p.waitFor(`!document.getElementById("stop").hidden && document.getElementById("send").offsetParent===null`, 6000));
    await p.shot(`${OUT}/${PRE}-${name}-tour.png`);
    await p.cmd("Runtime.evaluate", { expression: `document.getElementById("stop").click()` });   // le banc partage la session : on termine le tour
    await p.waitFor(`document.getElementById("stop").hidden`, 10000);
    check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join(" | ").slice(0, 200));
    // pas de débordement horizontal
    check(name + " : pas de défilement horizontal", await p.eval(`document.documentElement.scrollWidth<=window.innerWidth+1`));
    p.close();
  }
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT VERT"); process.exit(fails ? 1 : 0);