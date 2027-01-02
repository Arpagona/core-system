// Le Sillage (Motion Lab) dans les décisions de compte rendu : départ, arrivée, réponse écrite, mouvement réduit, bureau + mobile.
// Banc : python3 sandbox_decisions.py 8731 → GONA=http://127.0.0.1:8731 WD=<dossier> node sillage_e2e.mjs <sortie>   (VP=desktop|mobile, un banc neuf par viewport)
// Aucune donnée réelle : faux `hermes`, faux Kanban. Option FRAMES=1 : écrit une suite d'images (aperçu animé) dans <sortie>/frames-<vp>/.
import { launch, newPage, sleep } from "./cdp.mjs";
import fs from "node:fs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN || "sandbox-token";
const CTL = new URL(BASE).port * 1 + 1;
const FIX = JSON.parse(fs.readFileSync(new URL("./fixtures_decisions.json", import.meta.url), "utf8"));
const name = process.env.VP || "desktop", mobile = name === "mobile";
const vp = mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9371 + (mobile ? 1 : 0)); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const ctl = (o) => fetch("http://127.0.0.1:" + CTL + "/", { method: "POST", body: JSON.stringify(o) });
try {
  await ctl({ op: "card", id: "t_aaaa0001", title: "Devis pub (banc)", result: FIX.A, summary: "Résumé" });
  await sleep(7000);
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  const openFiche = async () => {
    if (mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
    await p.eval(`document.querySelector('.tab[data-view="reports"]').click()`); await sleep(800);
    await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1200);
    await p.eval(`document.querySelector('#reports-list [data-task="t_aaaa0001"] .report-decide').click()`); await sleep(1500);
  };
  await openFiche();
  check(name + " : Sillage chargé, gain 1,2", await p.eval(`window.Sillage && Sillage.GAIN===1.2 && getComputedStyle(document.documentElement).getPropertyValue("--sillage-gain").trim()==="1.2"`));
  // sonde : à l'ajout de .sillage-part, mesurer le style calculé 100 ms plus tard
  await p.eval(`window.__s={}; new MutationObserver(ms=>{for(const m of ms){const e=m.target; if(m.attributeName==="class"&&e.classList.contains("sillage-part")&&!window.__s.t0){window.__s.t0=performance.now(); setTimeout(()=>{const c=getComputedStyle(e); window.__s.mid={tf:c.transform,op:c.opacity,fl:c.filter,pe:c.pointerEvents,trail:getComputedStyle(e,"::after").width}},110)} if(m.attributeName==="class"&&e.classList.contains("sillage-ecrit")&&!window.__s.e0) window.__s.e0=performance.now();}}).observe(document.getElementById("report-decisions"),{subtree:true,attributes:true,attributeFilter:["class"]})`);
  const frames = process.env.FRAMES ? `${OUT}/frames-${name}` : null; if (frames) fs.mkdirSync(frames, { recursive: true });
  const shotLoop = async () => { if (!frames) return; for (let i = 0; i < 14; i++) { await p.shot(`${frames}/f${String(i).padStart(3, "0")}.png`); await sleep(20); } };
  await p.shot(`${OUT}/${name}-avant.png`);
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[0].querySelector(".gate-yes").click()`);
  await shotLoop();
  check(name + " : la carte part (transform, opacité 0, flou en cours (cible ×1,2 = 3,6 px), clics bloqués)", await p.waitFor(`!!(window.__s.mid)`, 3000) && await p.eval(`(()=>{const m=window.__s.mid; return m.tf!=="none"&&m.tf!=="matrix(1, 0, 0, 1, 0, 0)"&&m.fl.includes("blur")&&m.pe==="none"})()`), JSON.stringify(await p.eval(`window.__s.mid`)));
  check(name + " : traînée lime→cyan présente (largeur 86,4 px)", await p.eval(`Math.abs(parseFloat(window.__s.mid.trail)-86.4)<1.5`), await p.eval(`window.__s.mid.trail`));
  check(name + " : réponse affichée après le départ", await p.waitFor(`/✔ Oui/.test(document.querySelectorAll("#report-decisions .rd-item")[0].textContent)`, 8000));
  check(name + " : la réponse s'écrit (clip-path animé)", await p.eval(`!!window.__s.e0`));
  check(name + " : départ → écriture en moins de 700 ms", await p.eval(`window.__s.e0-window.__s.t0<700`), await p.eval(`Math.round(window.__s.e0-window.__s.t0)+" ms"`));
  await sleep(800);
  check(name + " : classes d'animation nettoyées", await p.eval(`!document.querySelector("#report-decisions .sillage-part, #report-decisions .sillage-monte, #report-decisions .sillage-ecrit")`));
  check(name + " : les autres décisions restent intactes", await p.eval(`document.querySelectorAll("#report-decisions .rd-item").length===4 && !!document.querySelectorAll("#report-decisions .rd-item")[1].querySelector(".gate-yes")`));
  await p.shot(`${OUT}/${name}-apres.png`);
  // mouvement réduit : fondu seul, ni déplacement ni flou
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await p.eval(`window.__s={}; new MutationObserver(ms=>{for(const m of ms){const e=m.target; if(e.classList&&e.classList.contains("sillage-part")&&!window.__s.r){setTimeout(()=>{const c=getComputedStyle(e); window.__s.r={tf:c.transform,fl:c.filter,part:e.classList.contains("sillage-part"),op:c.opacity}},80)}}}).observe(document.getElementById("report-decisions"),{subtree:true,attributes:true,attributeFilter:["class"]}); document.querySelectorAll("#report-decisions .rd-item")[1].querySelector(".gate-no").click()`);
  await p.waitFor(`!!window.__s.r`, 5000);
  check(name + " : mouvement réduit = fondu seul (sans translation ni flou)", await p.eval(`(()=>{const r=window.__s.r; return r&&r.part&&(r.tf==="none"||r.tf==="matrix(1, 0, 0, 1, 0, 0)")&&r.fl==="none"})()`), JSON.stringify(await p.eval(`window.__s.r`)));
  check(name + " : mouvement réduit, réponse quand même affichée", await p.waitFor(`/✖ Non/.test(document.querySelectorAll("#report-decisions .rd-item")[1].textContent)`, 8000));
  await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
  check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join(" | ").slice(0, 200));
  const geo = await p.eval(`(()=>{const w=document.documentElement.clientWidth;return {w,sw:document.documentElement.scrollWidth}})()`);
  check(name + " : pas de débordement horizontal", geo.sw <= geo.w + 1, JSON.stringify(geo));
} catch (e) { console.log("FAIL exception " + e.message); fails++; }
finally { b.close(); console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0); }
