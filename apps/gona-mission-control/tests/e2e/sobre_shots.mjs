// Captures des variantes sobres A/B : chat + menu ouvert (bureau 1440, iMac 1920, mobile 390). Lecture seule.
// Usage : BASE=... TOKEN=... node sobre_shots.mjs <dossier>
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const b = await launch(Number(process.env.CDP_PORT || 9391));
try {
  for (const ui of ["a", "b"]) for (const [n, vp] of Object.entries({ bureau1440: { width: 1440, height: 900 }, imac1920: { width: 1920, height: 1000 }, mobile390: { width: 390, height: 844, mobile: true } })) {
    const p = await newPage(b.port, vp);
    await p.goto(`${process.env.BASE}/?ui=${ui}&t=${process.env.TOKEN}`, 2500);
    await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    await p.eval(`document.querySelector('.rail .tab[data-view="chat"]')?.click()`); await sleep(600);
    await p.shot(`${OUT}/${ui.toUpperCase()}-${n}-chat.png`);
    if (n === "mobile390") {
      await p.eval(`document.getElementById("nav-toggle").click()`); await sleep(500);
      await p.shot(`${OUT}/${ui.toUpperCase()}-${n}-menu.png`);
      await p.eval(`document.getElementById("nav-toggle").click(); document.getElementById("user-toggle").click()`); await sleep(500);
      await p.shot(`${OUT}/${ui.toUpperCase()}-${n}-compte.png`);
    } else {
      await p.eval(`document.querySelector('.rail .tab[data-view="kanban"]')?.click()`); await sleep(700);
      await p.shot(`${OUT}/${ui.toUpperCase()}-${n}-kanban-menu.png`);
    }
    p.close();
  }
} finally { b.close(); }
