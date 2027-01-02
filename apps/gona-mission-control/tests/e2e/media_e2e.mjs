// Images MEDIA: en ligne (03/12) : vignette dans la bulle, clic = plein écran, rechargement de l'historique, pastille pour les autres fichiers.
// Usage : BASE=http://127.0.0.1:8743 TOKEN=sandbox-token IMG=/chemin/a.png DOC=/chemin/r.md node media_e2e.mjs <dossier captures>
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.BASE, TOKEN = process.env.TOKEN, IMG = process.env.IMG, DOC = process.env.DOC;
const b = await launch(Number(process.env.CDP_PORT || 9383));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  for (const [name, vp] of [["bureau", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    await p.eval(`(()=>{const t=document.querySelector('.rail .tab[data-view="chat"]'); if(t) t.click();})()`);
    const msg = `Voici ${name} : MEDIA:${IMG} et MEDIA:${DOC}`;
    await p.eval(`(()=>{const ta=document.getElementById("text");ta.value=${JSON.stringify(msg)};ta.dispatchEvent(new Event("input"));document.getElementById("chat-form").requestSubmit();return 1})()`);
    const sel = `#log .msg.assistant img.msg-media`;
    check(name + " : vignette affichée et chargée", await p.waitFor(`(()=>{const i=document.querySelector(${JSON.stringify(sel)}); return !!i && i.complete && i.naturalWidth>0})()`, 30000));
    await p.waitFor(`!!document.querySelector("#log .msg.assistant a.msg-file")`, 15000); await sleep(800);
    check(name + " : pastille fichier avec nom", await p.eval(`[...document.querySelectorAll("#log .msg.assistant a.msg-file")].some(a=>/📎 .+\\.md/.test(a.textContent) && a.href.includes("/api/file"))`));
        check(name + " : aucune balise MEDIA: visible", await p.eval(`(()=>{const a=[...document.querySelectorAll("#log .msg.assistant")].filter(e=>e.querySelector("img.msg-media")); return a.length>0 && !a[a.length-1].textContent.includes("MEDIA:")})()`));
    await p.shot(`${OUT}/${name}-vignette.png`);
    await p.eval(`document.querySelector(${JSON.stringify(sel)}).click()`); await sleep(500);
    check(name + " : clic = plein écran", await p.eval(`(()=>{const d=document.querySelector("dialog.media-lightbox"); if(!d||!d.open) return false; const i=d.querySelector("img"); const r=i.getBoundingClientRect(); return i.naturalWidth>0 && r.width>innerWidth*0.6;})()`));
    await p.shot(`${OUT}/${name}-plein-ecran.png`);
    await p.eval(`document.querySelector("dialog.media-lightbox").click()`); await sleep(300);
    check(name + " : fermeture", await p.eval(`!document.querySelector("dialog.media-lightbox").open`));
    await p.goto(BASE + "/?t=" + TOKEN, 3500);
    check(name + " : après rechargement, l'image est toujours là", await p.waitFor(`(()=>{const i=document.querySelector(${JSON.stringify(sel)}); if(i) i.scrollIntoView(); return !!i && i.complete && i.naturalWidth>0})()`, 20000));
  }
} finally { await b.close?.(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT OK"); process.exit(fails ? 1 : 0);
