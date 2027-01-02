// Compta : la pastille « 1 » = un devis préparé sans délai. L'écran doit le nommer en tête, y mener, et permettre de saisir le délai sur la carte.
// Cas : mixte (2 validés + 1 bloqué) → un (prêt à valider) → zéro (validé). Usage : TOKEN=… GONA=… VP=desktop|mobile node compta_delai_e2e.mjs <dossier>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN, name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9431 + (name === "mobile" ? 1 : 0));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  const badge = () => p.eval(`(() => { const e = document.getElementById("compta-badge"); return e && !e.hidden ? e.textContent.trim() : "" })()`);
  const server = () => p.eval(`fetch("/api/notifs", {credentials: "same-origin"}).then(r => r.json()).then(j => (j.rub.compta || {}).action || 0)`);
  const ouvrir = async () => { if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`); await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`); await sleep(2500); };
  const visible = (sel) => p.eval(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return false; const r = e.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight && r.width > 0; })()`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : MIXTE — pastille 1", await p.waitFor(`(document.getElementById("compta-badge")||{}).textContent === "1"`, 10000), await badge());
  check(name + " : serveur = 1", (await server()) === 1);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  check(name + " : 3 cartes", await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card").length === 3`, 8000));
  const todo = await p.eval(`(document.querySelector("#compta-root .cp-prep-todo")||{}).innerText||""`);
  check(name + " : bandeau « 1 action attendue » nomme le devis et le motif", /1 action attendue/.test(todo) && /Client Test/.test(todo) && /délai/.test(todo), todo.replace(/\s+/g, " "));
  check(name + " : bandeau visible sans défiler", await visible("#compta-root .cp-prep-todo"));
  check(name + " : la carte à traiter passe avant les devis déjà validés", await p.eval(`document.querySelector("#compta-root .cp-prep-card").dataset.bloque === "1"`));
  check(name + " : champ Délai sur la carte, « Valider » absent tant que bloqué", await p.eval(`(() => { const c = document.querySelector("#compta-root .cp-prep-card"); return !!c.querySelector("input[name=delai]") && ![...c.querySelectorAll("button")].some(x => x.textContent.startsWith("Valider ce devis")); })()`));
  await p.shot(`${OUT}/${name}-delai-1-mixte.png`);
  await p.eval(`document.querySelector("#compta-root .cp-prep-todo button").click()`); await sleep(700);
  check(name + " : « Aller au devis » amène la carte à l'écran", await visible("#compta-root .cp-prep-card[data-bloque='1']"));
  // 1 : enregistrer un délai vide est refusé sur place
  await p.eval(`[...document.querySelectorAll("#compta-root .cp-delai button")].find(x => x.textContent.startsWith("Enregistrer")).click()`); await sleep(300);
  check(name + " : délai vide → message sur la carte", await p.eval(`(() => { const m = document.querySelector("#compta-root .cp-delai .cp-msg"); return !m.hidden && /délai/i.test(m.textContent); })()`));
  check(name + " : pastille inchangée", (await badge()) === "1");
  // 2 : saisir un délai → le devis devient validable, pastille encore 1 (rien n'est validé)
  await p.eval(`(() => { const i = document.querySelector("#compta-root .cp-delai input[name=delai]"); i.value = "3 semaines après acceptation"; i.dispatchEvent(new Event("input", {bubbles: true})); [...document.querySelectorAll("#compta-root .cp-delai button")].find(x => x.textContent.startsWith("Enregistrer")).click(); })()`);
  check(name + " : UN — carte prête à valider (bouton Valider présent)", await p.waitFor(`(() => { const c = document.querySelector("#compta-root .cp-prep-card[data-prep='a_valider']"); return c && c.dataset.bloque === "0" && [...c.querySelectorAll("button")].some(x => x.textContent.startsWith("Valider ce devis")); })()`, 6000));
  check(name + " : bandeau « prêt à valider »", await p.eval(`/prêt à valider/.test(document.querySelector("#compta-root .cp-prep-todo").innerText)`));
  check(name + " : pastille 1", (await badge()) === "1" && (await server()) === 1);
  await p.shot(`${OUT}/${name}-delai-2-pret.png`);
  // 3 : valider → zéro
  await p.eval(`(() => { const c = document.querySelector("#compta-root .cp-prep-card[data-prep='a_valider']"); [...c.querySelectorAll("button")].find(x => x.textContent.startsWith("Valider ce devis")).click(); })()`); await sleep(500);
  await p.eval(`[...document.getElementById("compta-dialog").querySelectorAll("button")].find(x => x.textContent.trim() === "Valider").click()`);
  check(name + " : ZÉRO — pastille masquée", await p.waitFor(`(() => { const e = document.getElementById("compta-badge"); return !e || e.hidden || e.textContent.trim() === "" || e.textContent.trim() === "0"; })()`, 6000), await badge());
  check(name + " : plus de bandeau d'action", await p.eval(`!document.querySelector("#compta-root .cp-prep-todo")`));
  check(name + " : serveur = 0", (await server()) === 0);
  await p.shot(`${OUT}/${name}-delai-3-zero.png`);
  await p.goto(BASE + "/?t=" + TOKEN, 3000);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : après rechargement, pastille 0", await p.waitFor(`(() => { const e = document.getElementById("compta-badge"); return !e || e.hidden || e.textContent.trim() === ""; })()`, 8000) && (await server()) === 0);
} finally { b.close(); }
process.exit(fails ? 1 : 0);
