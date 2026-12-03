// Captures de chaque onglet (1440, iMac 1920, mobile 390) + contrôle de débordement horizontal. Lecture seule.
// Usage : BASE=http://127.0.0.1:8741 TOKEN=<jeton> node ui_shots.mjs <dossier de sortie>
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.BASE, TOKEN = process.env.TOKEN;
const VIEWS = ["chat", "kanban", "reports", "memoire", "pdca", "pilotage", "compta", "relances", "drafts", "settings"];
const VPS = { bureau1440: { width: 1440, height: 900 }, imac1920: { width: 1920, height: 1000 }, mobile390: { width: 390, height: 844, mobile: true } };
const b = await launch(Number(process.env.CDP_PORT || 9371));
let fails = 0; const rows = [];
try {
  for (const [vname, vp] of Object.entries(VPS)) {
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    if (!(await p.waitFor(`!document.getElementById("app-view").hidden`, 10000))) { console.log("FAIL app non chargée", vname); fails++; continue; }
    for (const v of VIEWS) {
      await p.eval(`(()=>{const t=document.getElementById("nav-toggle"); if(t && t.offsetParent && !document.body.classList.contains("nav-open") && document.getElementById("nav").offsetParent===null) t.click();})()`);
      const ok = await p.eval(`(()=>{const t=document.querySelector('[data-view="${v}"]'); if(!t||t.hidden) return false; t.click(); return true;})()`);
      if (!ok) { rows.push(`${vname} ${v}: ABSENT`); continue; }
      await sleep(900);
      const m = await p.eval(`({sw:document.documentElement.scrollWidth, iw:window.innerWidth, bw:document.body.scrollWidth})`);
      const over = m.sw > m.iw + 1;
      if (over) fails++;
      rows.push(`${vname} ${v}: scrollWidth=${m.sw} innerWidth=${m.iw} ${over ? "DEBORDEMENT" : "ok"}`);
      await p.shot(`${OUT}/${vname}-${v}.png`);
    }
    p.close();
  }
} finally { b.close(); }
console.log(rows.join("\n")); console.log(fails ? `FAIL ${fails}` : "PASS");
process.exit(fails ? 1 : 0);
