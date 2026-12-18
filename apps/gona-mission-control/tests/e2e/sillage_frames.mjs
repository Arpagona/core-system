// Images déterministes de l'aperçu animé (départ puis arrivée), animations CSS mises en pause et avancées à la main.
// Banc : python3 sandbox_decisions.py 8731 → GONA=... VP=desktop|mobile node sillage_frames.mjs <sortie> → <sortie>/frames-<vp>/f000.png … (25 i/s)
import { launch, newPage, sleep } from "./cdp.mjs";
import fs from "node:fs";
const OUT = process.argv[2] || ".", BASE = process.env.GONA, TOKEN = process.env.TOKEN || "sandbox-token";
const CTL = new URL(BASE).port * 1 + 1;
const FIX = JSON.parse(fs.readFileSync(new URL("./fixtures_decisions.json", import.meta.url), "utf8"));
const name = process.env.VP || "desktop", mobile = name === "mobile", RM = !!process.env.RM;
const vp = mobile ? { width: 390, height: 844, mobile: true } : { width: 1440, height: 900 };
const b = await launch(9381 + (mobile ? 1 : 0));
const ctl = (o) => fetch("http://127.0.0.1:" + CTL + "/", { method: "POST", body: JSON.stringify(o) });
const dir = `${OUT}/frames-${name}${RM ? "-reduit" : ""}`; fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
let n = 0;
try {
  await ctl({ op: "card", id: "t_aaaa0001", title: "Devis pub (banc)", result: FIX.A, summary: "Résumé" }); await sleep(7000);
  const p = await newPage(b.port, vp);
  if (RM) await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await p.goto(BASE + "/?t=" + TOKEN, 2500);
  if (mobile) await p.eval(`document.getElementById("nav-toggle").click()`);
  await p.eval(`document.querySelector('.tab[data-view="reports"]').click()`); await sleep(800);
  await p.eval(`document.querySelector('#reports-filters [data-kind="kanban"]').click()`); await sleep(1200);
  await p.eval(`document.querySelector('#reports-list [data-task="t_aaaa0001"] .report-decide').click()`); await sleep(1500);
  // Enregistrement réel (screencast CDP) : images horodatées, assemblées ensuite en vidéo à 25 i/s.
  const fr = []; p.on(m => { if (m.method === "Page.screencastFrame") { fr.push({ t: m.params.metadata.timestamp, d: m.params.data }); p.cmd("Page.screencastFrameAck", { sessionId: m.params.sessionId }).catch(() => {}); } });
  await p.cmd("Page.startScreencast", { format: "png", everyNthFrame: 1 });
  await sleep(500);
  await p.eval(`document.querySelectorAll("#report-decisions .rd-item")[0].querySelector(".gate-yes").click()`);
  await sleep(1500);
  await p.cmd("Page.stopScreencast");
  const t0 = fr[0].t, tN = fr[fr.length - 1].t, list = [];
  for (let k = 0; k < fr.length; k++) { const f = `${dir}/s${String(k).padStart(4, "0")}.png`; fs.writeFileSync(f, Buffer.from(fr[k].d, "base64")); list.push(`file '${f}'\nduration ${k + 1 < fr.length ? (fr[k + 1].t - fr[k].t).toFixed(4) : 0.2}`); }
  fs.writeFileSync(`${dir}/liste.txt`, list.join("\n") + `\nfile '${dir}/s${String(fr.length - 1).padStart(4, "0")}.png'\n`);
  n = fr.length; console.log("durée réelle", (tN - t0).toFixed(2), "s");
  console.log("images", n, dir);
} catch (e) { console.log("FAIL " + e.message); process.exitCode = 1; }
finally { b.close(); }
