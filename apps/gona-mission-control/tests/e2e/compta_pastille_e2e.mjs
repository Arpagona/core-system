// Pastille Compta : un devis validé ne compte plus (tout de suite, puis après rechargement), les devis en attente restent signalés.
// Banc jetable (compta synthétique non [DEMO], aucune pièce réelle, rien n'est envoyé).
// Usage : TOKEN=… GONA=http://127.0.0.1:8762 VP=desktop|mobile node compta_pastille_e2e.mjs <dossier>
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN, name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9391 + (name === "mobile" ? 1 : 0));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  const badge = (id) => p.eval(`(() => { const e = document.getElementById(${JSON.stringify(id)}); return e && !e.hidden ? e.textContent.trim() : "" })()`);
  const server = () => p.eval(`fetch("/api/notifs", {credentials: "same-origin"}).then(r => r.json()).then(j => (j.rub.compta || {}).action || 0)`);
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : pastille Compta = 3 au départ (serveur et écran)", await p.waitFor(`(document.getElementById("compta-badge")||{}).textContent === "3"`, 10000), await badge("compta-badge"));
  check(name + " : serveur = 3", (await server()) === 3);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  check(name + " : 3 devis préparés affichés", await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card").length === 3`, 8000));
  await p.shot(`${OUT}/${name}-pastille-1-avant.png`);
  const valider = async () => {
    await p.eval(`(() => { const c = [...document.querySelectorAll("#compta-root .cp-prep-card")].find(x => x.dataset.prep === "a_valider"); [...c.querySelectorAll("button")].find(x => x.textContent.startsWith("Valider ce devis")).click(); })()`);
    await sleep(500);
    await p.eval(`(() => { const d = document.getElementById("compta-dialog"); [...d.querySelectorAll("button")].find(x => x.textContent.trim() === "Valider").click(); })()`);
  };
  await valider();
  check(name + " : 1 validé → pastille 2 sans recharger", await p.waitFor(`document.getElementById("compta-badge").textContent === "2"`, 6000), await badge("compta-badge"));
  check(name + " : le devis validé reste listé « prêt à envoyer »", await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card[data-prep='valide']").length === 1`, 4000));
  await valider();
  check(name + " : 2 validés → pastille 1", await p.waitFor(`document.getElementById("compta-badge").textContent === "1"`, 6000), await badge("compta-badge"));
  await p.goto(BASE + "/?t=" + TOKEN, 3000);                      // rechargement
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  check(name + " : après rechargement la pastille vaut toujours 1", await p.waitFor(`document.getElementById("compta-badge").textContent === "1"`, 8000), await badge("compta-badge"));
  check(name + " : serveur = 1", (await server()) === 1);
  await p.eval(`document.querySelector('.tab[data-view="compta"]').click()`);
  await p.waitFor(`document.querySelectorAll("#compta-root .cp-prep-card").length === 3`, 8000);
  await valider();
  check(name + " : tout validé → plus de pastille Compta", await p.waitFor(`document.getElementById("compta-badge").hidden`, 6000), await badge("compta-badge"));
  await p.goto(BASE + "/?t=" + TOKEN, 3000);
  check(name + " : après rechargement, toujours aucune pastille Compta", await p.eval(`document.getElementById("compta-badge").hidden`) && (await server()) === 0);
  await p.shot(`${OUT}/${name}-pastille-2-apres.png`);
  const errs = p.consoleErrors(); check(name + " : aucune erreur console", errs.length === 0, errs.slice(0, 2).join(" | "));
} finally { b.close(); }
process.exit(fails ? 1 : 0);
