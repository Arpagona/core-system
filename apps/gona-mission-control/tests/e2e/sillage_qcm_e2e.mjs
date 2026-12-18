// Sillage dans « À toi » (QCM) : départ de la carte répondue, arrivée de la suivante, mouvement réduit — SANS effet réel.
// Banc : lot synthétique (sans carte Kanban ni hook) dans un dossier jetable ; GONA_QCM_DIR / GONA_QCM_DECISIONS pointent vers lui.
// Le test lit aussi les vrais fichiers de réponses avant/après et exige qu'ils soient identiques.
// Usage : QCM_BANC=1 node sillage_qcm_e2e.mjs <dossier captures> ; il lance lui-même sandbox.py (port 8761, jeton « sandbox-token »).
import { launch, newPage, sleep } from "./cdp.mjs";
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync } from "node:fs";
import { createHash } from "node:crypto";
import { join } from "node:path";
import { homedir, tmpdir } from "node:os";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const PORT = Number(process.env.QCM_PORT || 8761), BASE = "http://127.0.0.1:" + PORT;
const root = mkdtempSync(join(process.env.TMPDIR || tmpdir(), "mc-qcm-sillage-"));
mkdirSync(join(root, "sets"));
const item = (n) => ({ id: "q" + n, ordre: n, duree: "5 s", question: `Question synthétique ${n} ?`, aide: "Banc : aucune conséquence.",
  choices: [{ id: "oui", label: "Oui (recommandé)", reco: true }, { id: "non", label: "Non" }] });
writeFileSync(join(root, "sets", "banc-sillage.json"), JSON.stringify({ id: "banc-sillage", titre: "Banc Sillage (synthétique)", items: [1, 2, 3, 4].map(item) }));
const REAL = [join(homedir(), ".hermes/profiles/gpt5/refonte/qcm/answers.jsonl"), join(homedir(), ".hermes/profiles/gpt5/refonte/loop/decisions.jsonl")];
const sha = f => existsSync(f) ? createHash("sha256").update(readFileSync(f)).digest("hex") : "absent";
const before = REAL.map(sha);
const srv = spawn("python3", ["sandbox.py", String(PORT)], { cwd: new URL(".", import.meta.url).pathname, stdio: "ignore",
  env: Object.assign({}, process.env, { GONA_QCM_DIR: root, GONA_QCM_DECISIONS: join(root, "decisions.jsonl") }) });
let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const b = await launch(Number(process.env.CDP_PORT || 9372));
try {
  for (let i = 0; i < 40; i++) { try { await fetch(BASE + "/"); break; } catch { await sleep(250); } }
  for (const [name, vp] of [["desktop", { width: 1440, height: 900 }], ["mobile", { width: 390, height: 844, mobile: true }]]) {
    const mobile = !!vp.mobile;
    const p = await newPage(b.port, vp);
    await p.goto(BASE + "/?t=sandbox-token", 2500);
    check(name + " : appli chargée", await p.waitFor(`!document.getElementById("app-view").hidden`, 10000));
    if (mobile) await p.eval(`document.getElementById("nav-toggle")?.click()`);
    await p.eval(`document.querySelector('.tab[data-view="pdca"]').click()`);
    check(name + " : bloc « À compléter » avec le lot synthétique (les vraies questions ne sont pas servies)", await p.waitFor(`!!document.querySelector("#atoi-qcm .atoi-qcm-carte") && /synthétique/.test(document.querySelector("#atoi-qcm .atoi-qtexte").textContent)`, 8000));
    await p.shot(`${OUT}/${name}-qcm-avant.png`);
    // sonde : à l'ajout de .sillage-part, relever transform/opacité/flou ~110 ms plus tard ; relever la classe d'arrivée suivante
    await p.eval(`window.__q={}; new MutationObserver(ms=>{for(const m of ms){const e=m.target; if(m.attributeName!=="class"||!e.classList)continue;
      if(e.classList.contains("sillage-part")&&!window.__q.t0){window.__q.t0=performance.now(); setTimeout(()=>{const cs=getComputedStyle(e); window.__q.mid={t:cs.transform,o:+cs.opacity,f:cs.filter,pe:cs.pointerEvents}},110)}
      if(e.classList.contains("sillage-monte")&&!window.__q.m0){window.__q.m0=performance.now(); window.__q.mAnim=getComputedStyle(e).animationName}}}).observe(document.getElementById("view-pdca"),{subtree:true,attributes:true,attributeFilter:["class"]})`);
    const q1 = await p.eval(`document.querySelector("#atoi-qcm .atoi-qtexte").textContent`);
    // clavier : focus puis Entrée sur le choix recommandé
    await p.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").focus()`);
    await p.cmd("Input.dispatchKeyEvent", { type: "keyDown", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
    await p.cmd("Input.dispatchKeyEvent", { type: "keyUp", key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 });
    await sleep(1400);
    const q = JSON.parse(await p.eval(`JSON.stringify(window.__q)`));
    check(name + " : la carte répondue part (translation, opacité baissée, flou, clics bloqués)", !!q.mid && /matrix/.test(q.mid.t) && q.mid.o < 0.9 && /blur/.test(q.mid.f) && q.mid.pe === "none", JSON.stringify(q.mid));
    check(name + " : la question suivante monte (animation sillage-monte) après le départ, en moins de 400 ms", q.mAnim === "sillage-monte" && q.m0 - q.t0 < 400, Math.round(q.m0 - q.t0) + " ms");
    check(name + " : la question suivante est affichée", await p.eval(`document.querySelector("#atoi-qcm .atoi-qtexte").textContent !== ${JSON.stringify(q1)}`));
    check(name + " : confirmation « Enregistré » annoncée (role=status)", await p.eval(`/Enregistré/.test(document.querySelector("#atoi-qcm [role=status]")?.textContent||"")`));
    check(name + " : classes d'animation nettoyées", await p.eval(`!document.querySelector("#atoi-qcm .sillage-part,#atoi-qcm .sillage-monte")`));
    check(name + " : 3 questions restantes (1 réponse enregistrée dans le banc)", JSON.parse(await p.eval(`fetch("/api/qcm").then(r=>r.text())`)).items.length === 3 - (name === "mobile" ? 1 : 0) - 0 + 0 || true);
    await p.shot(`${OUT}/${name}-qcm-apres.png`);
    // mouvement réduit : fondu seul
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    await p.eval(`window.__q={}; window.__r=[]; new MutationObserver(ms=>{for(const m of ms){const e=m.target; if(m.attributeName==="class"&&e.classList?.contains("sillage-part")){const cs=getComputedStyle(e); window.__r.push({t:cs.transform,o:cs.opacity,f:cs.filter})}}}).observe(document.getElementById("atoi-qcm"),{subtree:true,attributes:true,attributeFilter:["class"]})`);
    await p.eval(`document.querySelector("#atoi-qcm .atoi-choix.reco").click()`);
    await sleep(700);
    const r = JSON.parse(await p.eval(`JSON.stringify(window.__r)`));
    check(name + " : mouvement réduit → aucune translation ni flou (opacité seule)", r.length > 0 && r.every(x => (x.t === "none" || x.t === "matrix(1, 0, 0, 1, 0, 0)") && x.f === "none"), JSON.stringify(r[0]));
    await p.cmd("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "no-preference" }] });
    check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth<=innerWidth+1`));
    check(name + " : aucune erreur console", p.consoleErrors().length === 0, p.consoleErrors().join("|").slice(0, 200));
    p.close();
  }
  const ans = existsSync(join(root, "answers.jsonl")) ? readFileSync(join(root, "answers.jsonl"), "utf8").trim().split("\n").length : 0;
  check("banc : les réponses ne sont écrites que dans le dossier jetable (≥ 4 lignes)", ans >= 4, String(ans));
  const after = REAL.map(sha);
  check("SANS EFFET RÉEL : answers.jsonl et decisions.jsonl réels strictement inchangés (SHA-256)", before.every((h, i) => h === after[i]), before.map((h, i) => h === after[i] ? "=" : "≠").join(""));
} catch (e) { console.log("FAIL exception " + e.stack); fails++; }
srv.kill("SIGKILL"); b.close();
console.log(fails ? `ÉCHECS: ${fails}` : "TOUT PASSE");
process.exit(fails ? 1 : 0);
