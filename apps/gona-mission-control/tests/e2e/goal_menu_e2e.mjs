// /goal dans le menu « / » du chat (26/12/2026) : bureau 1440×900, Pixel Fold ouvert 841×900, mobile 390×844.
// Usage : BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node goal_menu_e2e.mjs <dossier captures> [prefixe]
// Banc : `python3 sandbox.py 8745` (faux moteur + faux objectif en mémoire, aucun appel au vrai gateway).
// Chaque vue commence par /new : fil vierge, aucune attente ne peut être satisfaite par une vue précédente.
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PRE = process.argv[3] || "goal";
const BASE = process.env.BASE || "http://127.0.0.1:8745", TOKEN = process.env.TOKEN || "sandbox-token";
const b = await launch(Number(process.env.CDP_PORT || 9395));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const SEND = t => `(()=>{const ta=document.getElementById("text"); ta.value=${JSON.stringify(t)}; ta.dispatchEvent(new Event("input",{bubbles:true})); document.getElementById("chat-form").requestSubmit(); return 1;})()`;
const HAS = (sel, txt) => `[...document.querySelectorAll(${JSON.stringify(sel)})].some(e=>e.textContent.includes(${JSON.stringify(txt)}))`;
const GEO = (sel, label) => `(()=>{const els=[...document.querySelectorAll(${JSON.stringify(sel)})]; const e=els.find(x=>x.textContent.includes(${JSON.stringify(label)})); if(!e) return null; e.scrollIntoView({block:"center"}); const r=e.getBoundingClientRect(); const t=document.elementFromPoint(r.left+r.width/2, r.top+r.height/2); return {w:Math.round(r.width),h:Math.round(r.height),x:Math.round(r.left),r:Math.round(r.right),b:Math.round(r.bottom),vis:e.offsetParent!==null,hit:!!t&&(t===e||e.contains(t))};})()`;
const CLICK_CARD = (must, label) => `(()=>{const cards=[...document.querySelectorAll("#log .msg.cmd")].filter(e=>${JSON.stringify(must)}.every(t=>e.textContent.includes(t))); const card=cards.pop(); if(!card) return "pas de carte"; const btn=[...card.querySelectorAll(".goal-actions button")].find(x=>x.textContent.includes(${JSON.stringify(label)})); if(!btn) return "pas de bouton"; btn.scrollIntoView({block:"center"}); btn.click(); return "ok";})()`;
try {
  for (const [w, h, mobile, name] of [[1440, 900, false, "bureau"], [841, 900, true, "pixelfold-ouvert"], [390, 844, true, "mobile"]]) {
    const p = await newPage(b.port, { width: w, height: h, mobile });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    await sleep(600);
    // 0. Fil vierge pour cette vue.
    await p.eval(SEND("/new"));
    check(name + " : nouvelle conversation vierge", await p.waitFor(`document.querySelectorAll("#log .msg").length === 0 && !!session`, 15000));
    await sleep(300);
    // 1. Menu : taper « / » montre /goal avec une description simple, le choisir laisse saisir le texte.
    await p.eval(`(()=>{const ta=document.getElementById("text"); ta.value="/"; ta.dispatchEvent(new Event("input",{bubbles:true})); return 1;})()`);
    await sleep(200);
    const items = await p.eval(`[...document.querySelectorAll("#command-menu .command-item")].map(e=>e.textContent)`);
    const goalItem = items.find(x => x.startsWith("/goal"));
    check(name + " : /goal dans le menu /, description en français simple", !!goalItem && /objectif/i.test(goalItem) && /pause|reprendre|efface/i.test(goalItem), goalItem || JSON.stringify(items));
    await p.eval(`(()=>{const e=[...document.querySelectorAll("#command-menu .command-item")].find(x=>x.textContent.startsWith("/goal")); e.dispatchEvent(new MouseEvent("mousedown",{bubbles:true})); return 1;})()`);
    check(name + " : choisir /goal garde le champ ouvert avec « /goal »", (await p.eval(`document.getElementById("text").value`)) === "/goal " && await p.eval(`document.getElementById("command-menu").hidden`));
    await p.shot(`${OUT}/${PRE}-${name}-menu.png`);
    // 2. Définir un objectif : carte d'état, tour lancé, réponse, fin.
    await p.eval(SEND("/goal tondre la pelouse"));
    check(name + " : carte d'objectif actif", await p.waitFor(HAS("#log .msg.cmd", "Objectif actif"), 8000));
    const cardTxt = await p.eval(`(()=>{const c=[...document.querySelectorAll("#log .msg.cmd")].find(e=>e.textContent.includes("Objectif actif")); return c?c.textContent:""})()`);
    check(name + " : objectif et compteur affichés", cardTxt.includes("tondre la pelouse") && cardTxt.includes("0 / 12 tours"), cardTxt);
    check(name + " : dit que GONA s'y met", cardTxt.includes("GONA s'y met"));
    const gPause = await p.eval(GEO("#log .msg.cmd .goal-actions button", "⏸ Pause"));
    check(name + " : bouton Pause ≥ 40 px, dans l'écran, cliquable", gPause && gPause.vis && gPause.h >= 40 && gPause.w >= 40 && gPause.x >= 0 && gPause.r <= w && gPause.b <= h && gPause.hit, JSON.stringify(gPause));
    if (w <= 720) check(name + " : cible tactile téléphone (Pause ≥ 48 px)", gPause && gPause.h >= 48, JSON.stringify(gPause));
    await p.shot(`${OUT}/${PRE}-${name}-actif.png`);
    check(name + " : ligne de départ dans le fil", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "🎯 Objectif : tondre la pelouse · 0 / 12 tours maximum"), 8000));
    check(name + " : réponse du tour d'objectif", await p.waitFor(HAS("#log .msg.assistant", "Réponse à : tondre la pelouse"), 15000));
    check(name + " : fin d'objectif annoncée", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "✓ Objectif atteint (1 / 12 tours) : tondre la pelouse"), 15000));
    // 3. Boucle : deux tours automatiques visibles dans le fil.
    await p.eval(SEND("/goal boucle le rangement"));
    check(name + " : relance automatique affichée dans le fil", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "↻ Objectif en cours (1 / 12 tours) : boucle le rangement"), 20000));
    check(name + " : deux réponses pour un objectif en deux tours", await p.waitFor(`[...document.querySelectorAll("#log .msg.assistant")].filter(e=>e.textContent.includes("Réponse à : boucle le rangement")).length >= 2`, 20000));
    check(name + " : objectif en boucle terminé", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "✓ Objectif atteint (2 / 12 tours) : boucle le rangement"), 20000));
    // 4. Pause en plein tour, reprise, effacement (boutons de la carte).
    await p.eval(SEND("/goal lent test"));
    check(name + " : objectif long actif", await p.waitFor(HAS("#log .msg.cmd", "lent test"), 8000));
    check(name + " : clic Pause", (await p.eval(CLICK_CARD(["Objectif actif", "lent test"], "Pause"))) === "ok");
    check(name + " : pause affichée", await p.waitFor(`[...document.querySelectorAll("#log .msg.cmd")].some(e=>e.textContent.includes("Objectif en pause") && e.textContent.includes("lent test") && e.textContent.includes("Reprendre"))`, 8000));
    await p.shot(`${OUT}/${PRE}-${name}-pause.png`);
    check(name + " : clic Reprendre", (await p.eval(CLICK_CARD(["Objectif en pause", "lent test"], "Reprendre"))) === "ok");
    check(name + " : reprise relance un tour", await p.waitFor(`[...document.querySelectorAll("#log .msg.cmd")].some(e=>e.textContent.includes("Objectif actif") && e.textContent.includes("lent test") && e.textContent.includes("GONA s'y met"))`, 8000));
    check(name + " : objectif repris puis terminé", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "✓ Objectif atteint (1 / 12 tours) : lent test"), 25000));
    await p.eval(SEND("/goal"));
    check(name + " : /goal montre l'état terminé", await p.waitFor(`[...document.querySelectorAll("#log .msg.cmd")].some(e=>e.textContent.includes("Objectif atteint") && e.textContent.includes("lent test"))`, 8000));
    const doneCard = await p.eval(`(()=>{const c=[...document.querySelectorAll("#log .msg.cmd")].find(e=>e.textContent.includes("Objectif atteint") && e.textContent.includes("lent test")); return c?[...c.querySelectorAll(".goal-actions button")].map(x=>x.textContent):[]})()`);
    check(name + " : carte terminée sans Pause ni Reprendre, avec Effacer", doneCard.length === 1 && doneCard[0].includes("Effacer"), JSON.stringify(doneCard));
    check(name + " : clic Effacer", (await p.eval(CLICK_CARD(["Objectif atteint", "lent test"], "Effacer"))) === "ok");
    check(name + " : effacement -> aucun objectif", await p.waitFor(HAS("#log .msg.cmd", "Aucun objectif en cours"), 8000));
    // 5. Relecture : les lignes d'objectif restent dans le fil, sans erreur.
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    check(name + " : lignes d'objectif conservées après rechargement", await p.waitFor(HAS('#log .msg.notice[data-source="goal"]', "✓ Objectif atteint"), 10000));
    check(name + " : aucune erreur console", (await p.consoleErrors()).length === 0, JSON.stringify(await p.consoleErrors()));
    await p.shot(`${OUT}/${PRE}-${name}-fil.png`, false);
    p.close();
  }
} catch (e) { console.log("ERREUR " + (e && e.stack || e)); fails++; }
b.close();
console.log(fails ? `ECHEC ${fails} contrôle(s)` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
