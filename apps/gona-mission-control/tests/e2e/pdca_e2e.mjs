// Onglet PDCA : un onglet par projet, la tâche suivante en grand avec son urgence (couleur + mot), carte cliquable,
// détail P/D/C/A replié, desktop + mobile. Lecture seule : aucun message, aucune écriture.
// Usage : TOKEN=<jeton> node pdca_e2e.mjs <dossier captures> ; env GONA (défaut http://127.0.0.1:8751), VP=desktop|mobile, CDP_INSECURE=1 (HTTPS à certificat local)
import { launch, newPage, sleep } from "./cdp.mjs";
const OUT = process.argv[2] || ".";
const BASE = process.env.GONA || "http://127.0.0.1:8751", TOKEN = process.env.TOKEN;
const name = process.env.VP || "desktop";
const vp = name === "mobile" ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(Number(process.env.CDP_PORT || 9361));
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, vp);
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 8000));
  check(name + " : onglet PDCA visible", await p.eval(`!document.querySelector('.tab[data-view="pdca"]').hidden`));
  if (vp.mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
  check(name + " : vue rendue", await p.waitFor(`document.querySelectorAll("#pdca-root .pdca-next").length === 1`, 8000));
  const tabs = await p.eval(`[...document.querySelectorAll("#pdca-root .pdca-tab")].map(t => t.textContent)`);
  check(name + " : deux onglets LAB3D / ARPAGONA", tabs.join("|") === "LAB3D|ARPAGONA", tabs.join("|"));
  for (const dom of ["lab3d", "arpagona"]) {
    await p.eval(`document.querySelector('#pdca-root .pdca-tab[data-domaine="${dom}"]').click()`);
    await sleep(300);
    const u = await p.eval(`document.querySelector("#pdca-root .pdca-next").dataset.urgence`);
    check(name + " " + dom + " : urgence rouge, orange ou vert", ["rouge", "orange", "vert"].includes(u), u);
    const act = await p.eval(`document.querySelector("#pdca-root .pdca-action").textContent`);
    const meta = await p.eval(`document.querySelector("#pdca-root .pdca-meta").textContent`);
    check(name + " " + dom + " : une action (verbe + objet) et une durée", act.length > 8 && /⏱ \d+ min/.test(meta), act + " / " + meta);
    check(name + " " + dom + " : une seule action en grand", await p.eval(`document.querySelectorAll("#pdca-root .pdca-action").length === 1`));
    const size = await p.eval(`parseFloat(getComputedStyle(document.querySelector("#pdca-root .pdca-action")).fontSize)`);
    check(name + " " + dom + " : texte grand (≥ 24 px)", size >= 24, size + " px");
    check(name + " " + dom + " : détail PDCA replié", await p.eval(`!document.querySelector("#pdca-root .pdca-detail").open`));
    await p.shot(`${OUT}/${name}-pdca-${dom}.png`);
    await p.eval(`document.querySelector("#pdca-root .pdca-detail summary").click()`);
    const txt = await p.eval(`document.querySelector("#pdca-root .pdca-detail").textContent`);
    for (const k of ["Plan", "Do", "Check", "Act"]) check(name + " " + dom + " : détail contient " + k, txt.includes(k));
    await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.mobile ? 2600 : 1500, deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile });
    await sleep(300);
    await p.shot(`${OUT}/${name}-pdca-${dom}-detail.png`);
    await p.cmd("Emulation.setDeviceMetricsOverride", { width: vp.width, height: vp.height, deviceScaleFactor: vp.mobile ? 2 : 1, mobile: !!vp.mobile });
    await p.eval(`document.querySelector("#pdca-root .pdca-detail summary").click()`);
    const hasCard = await p.eval(`!!document.querySelector("#pdca-root .pdca-open")`);
    if (hasCard) {
      await p.eval(`document.querySelector("#pdca-root .pdca-open").click()`);
      check(name + " " + dom + " : clic → ouvre la carte", await p.waitFor(`document.getElementById("card-dialog").open && document.getElementById("card-title").textContent.length > 3`, 8000));
      await p.shot(`${OUT}/${name}-pdca-${dom}-carte.png`);
      await p.eval(`document.getElementById("card-dialog").close()`);
    }
  }
  const errs = p.consoleErrors();
  check(name + " : aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
} finally { b.close(); }
console.log(fails ? "ÉCHECS : " + fails : "TOUT PASSE");
process.exit(fails ? 1 : 0);
