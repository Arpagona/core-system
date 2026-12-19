// Compta : devis « à valider » que l'émetteur non confirmé empêche de valider. La pastille reste (vraie action en attente),
// mais l'écran doit dire pourquoi et offrir le geste qui débloque, sur la carte, sans message caché hors écran.
// Usage : TOKEN=… GONA=http://127.0.0.1:8763 VP=desktop|mobile node compta_bloque_e2e.mjs <dossier>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN, name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9421 + (name === "mobile" ? 1 : 0));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  const badge = () => p.eval(`(() => { const e = document.getElementById("compta-badge"); return e && !e.hidden ? e.textContent.trim() : "" })()`);
  const server = () => p.eval(`fetch("/api/notifs", {credentials: "same-origin"}).then(r => r.json()).then(j => (j.rub.compta || {}).action || 0)`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : pastille 3 au départ (3 devis réellement en attente)", await p.waitFor(`(document.getElementById("compta-badge")||{}).textContent === "3"`, 10000), await badge());
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  check(name + " : 3 cartes à valider", await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card").length === 3`, 8000));
  await p.shot(`${OUT}/${name}-bloque-1-avant.png`);

  // 1. Geste qui échoue : « Valider ce devis » sur un devis bloqué.
  const nVal = await p.eval(`[...document.querySelectorAll("#compta-root .cp-prep-card button")].filter(x => x.textContent.startsWith("Valider ce devis")).length`);
  const nConf = await p.eval(`[...document.querySelectorAll("#compta-root .cp-prep-card button")].filter(x => x.textContent.startsWith("Confirmer l'émetteur")).length`);
  console.log("INFO boutons « Valider ce devis » = " + nVal + ", « Confirmer l'émetteur » = " + nConf);
  if (nVal > 0) {                                                   // ancien comportement : on essaie, le serveur refuse
    await p.eval(`(() => { const c = document.querySelector("#compta-root .cp-prep-card"); c.scrollIntoView(); [...c.querySelectorAll("button")].find(x => x.textContent.startsWith("Valider ce devis")).click(); })()`);
    await sleep(500);
    await p.eval(`(() => { const d = document.getElementById("compta-dialog"); [...d.querySelectorAll("button")].find(x => x.textContent.trim() === "Valider").click(); })()`);
    await sleep(1500);
    const vis = await p.eval(`(() => { const m = document.querySelector("#compta-root > .cp-msg"); if (!m) return "aucun message"; const r = m.getBoundingClientRect(); return (r.bottom > 0 && r.top < innerHeight) ? "visible" : "HORS ÉCRAN (top=" + Math.round(r.top) + ")"; })()`);
    console.log("INFO après clic Valider : message d'erreur " + vis);
    await p.shot(`${OUT}/${name}-bloque-1b-apres-clic-valider.png`);
    check(name + " : le refus de validation est visible à l'écran", vis === "visible", vis);
  }
  check(name + " : plus de bouton « Valider ce devis » qui échoue sur un devis bloqué", nVal === 0, "boutons Valider = " + nVal);
  check(name + " : bouton « Confirmer l'émetteur » proposé", nConf >= 1);
  check(name + " : motif lisible sur la carte et résumé « bloqués »", await p.eval(`/3 bloqués/.test(document.querySelector("#compta-root .cp-prep-t").textContent + (document.querySelector("#compta-root .cp-prep-sum")||{}).textContent)`));
  check(name + " : pastille inchangée = 3 (action réelle non masquée)", (await badge()) === "3" && (await server()) === 3);

  // 2. Le geste qui débloque : confirmer l'émetteur (banc synthétique).
  await p.eval(`[...document.querySelectorAll("#compta-root .cp-prep-card button")].find(x => x.textContent.startsWith("Confirmer l'émetteur")).click()`);
  check(name + " : mène à l'onglet Émetteur", await p.waitFor(`[...document.querySelectorAll("#compta-root button")].some(x => x.textContent.startsWith("Confirmer ce profil"))`, 4000));
  check(name + " : le formulaire Émetteur est amené à l'écran (bouton « Confirmer ce profil » visible)", await p.waitFor(`(() => { const x = [...document.querySelectorAll("#compta-root button")].find(x => x.textContent.startsWith("Confirmer ce profil")); if (!x) return false; const r = x.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight; })()`, 3000) || await p.waitFor(`(() => { const x = document.querySelector("#compta-root .cp-subtabs"); const r = x.getBoundingClientRect(); return r.top >= -2 && r.top < innerHeight * 0.5; })()`, 3000));
  await p.shot(`${OUT}/${name}-bloque-1c-onglet-emetteur.png`);
  await p.eval(`[...document.querySelectorAll("#compta-root button")].find(x => x.textContent.startsWith("Confirmer ce profil")).click()`);
  await sleep(500);
  await p.eval(`[...document.getElementById("compta-dialog").querySelectorAll("button")].find(x => x.textContent.trim() === "Confirmer").click()`);
  check(name + " : profil confirmé", await p.waitFor(`/Profil complet et confirmé/.test(document.getElementById("compta-root").innerText)`, 6000));
  await p.eval(`[...document.querySelectorAll("#compta-root button, #compta-root [role=tab]")].find(x => x.textContent.trim() === "Devis").click()`);
  await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card").length === 3`, 6000);
  check(name + " : 2 devis validables, 1 bloqué (délai)", await p.eval(`document.querySelectorAll("#compta-root .cp-prep-card[data-bloque='0']").length === 2 && document.querySelectorAll("#compta-root .cp-prep-card[data-bloque='1']").length === 1`));
  check(name + " : pastille toujours 3 tant que rien n'est validé", (await badge()) === "3");
  await p.shot(`${OUT}/${name}-bloque-2-emetteur-confirme.png`);

  // 3. Valider les devis validables : la pastille baisse, le devis sans délai reste signalé.
  const valider = async () => {
    await p.eval(`(() => { const c = document.querySelector("#compta-root .cp-prep-card[data-prep='a_valider'][data-bloque='0']"); [...c.querySelectorAll("button")].find(x => x.textContent.startsWith("Valider ce devis")).click(); })()`);
    await sleep(500);
    await p.eval(`[...document.getElementById("compta-dialog").querySelectorAll("button")].find(x => x.textContent.trim() === "Valider").click()`);
  };
  await valider();
  check(name + " : 1 validé → pastille 2", await p.waitFor(`document.getElementById("compta-badge").textContent === "2"`, 6000), await badge());
  await valider();
  check(name + " : 2 validés → pastille 1 (le devis sans délai reste une vraie action)", await p.waitFor(`document.getElementById("compta-badge").textContent === "1"`, 6000), await badge());
  await p.goto(BASE + "/?t=" + TOKEN, 3000);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : après rechargement, pastille 1 = serveur 1", await p.waitFor(`document.getElementById("compta-badge").textContent === "1"`, 8000) && (await server()) === 1);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`); await sleep(2500);
  check(name + " : le devis sans délai propose « Corriger à la voix » et dit pourquoi", await p.eval(`(() => { const c = document.querySelector("#compta-root .cp-prep-card[data-prep='a_valider']"); return !!c && /délai/.test(c.innerText) && [...c.querySelectorAll("button")].some(x => x.textContent.startsWith("Corriger à la voix")); })()`));
  await p.shot(`${OUT}/${name}-bloque-3-apres.png`);
  const errs = p.consoleErrors(); check(name + " : aucune erreur console", errs.length === 0, errs.slice(0, 2).join(" | "));
} finally { b.close(); }
process.exit(fails ? 1 : 0);
