// Boutons « Lire sur Ryzen » / « Arrêter » sur la carte « Voix des Shorts » : bureau 1440×900 et mobile 390×844.
// Usage : GONA=http://127.0.0.1:8746 [TASK=t_8799b6bf] node ryzen_audio_e2e.mjs <dossier captures>
// Banc : GONA_MC_RYZEN_TARGET=<sortie jetable> python3 sandbox_ryzen.py 8746. Preuve = processus pw-play relié au nœud, jamais « entendu ».
import { launch, newPage, sleep } from "./cdp.mjs";
import { mkdirSync } from "node:fs";
import { execSync } from "node:child_process";
const OUT = process.argv[2] || "."; mkdirSync(OUT, { recursive: true });
const BASE = process.env.GONA, TASK = process.env.TASK || "t_8799b6bf", TOKEN = process.env.TOKEN || "sandbox-token";
const b = await launch(Number(process.env.CDP_PORT || 9395)); let fails = 0;
const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const pw = () => { try { return execSync("pgrep -af '^pw-play'").toString(); } catch { return ""; } };
try {
  for (const [w, h, mobile, name] of [[1440, 900, false, "bureau"], [390, 844, true, "mobile"]]) {
    const p = await newPage(b.port, { width: w, height: h, mobile });
    await p.goto(BASE + "/?t=" + TOKEN, 2500);
    await p.waitFor(`!document.getElementById("app-view").hidden`, 10000);
    await p.eval(`openCard("${TASK}")`);
    await p.waitFor(`document.querySelectorAll("#card-detail .msg-audio[data-audio-path]").length>0`, 10000); await sleep(1500);
    const n = await p.eval(`document.querySelectorAll("#card-detail .msg-audio[data-audio-path]").length`);
    check(name + " : 4 extraits audio sur la carte", n === 4, String(n));
    check(name + " : boutons visibles", await p.eval(`[...document.querySelectorAll("#card-detail .msg-ryzen")].every(e=>e.offsetParent!==null)`));
    check(name + " : lecteur local conservé", await p.eval(`document.querySelectorAll("#card-detail .msg-audio audio").length`) === 4);
    const labels = await p.eval(`[...document.querySelectorAll("#card-detail .msg-audio-name")].map(e=>e.textContent.replace("🔊 ","")).join("|")`);
    check(name + " : noms clairs", /A — Qwen3-TTS/.test(labels) && /B — Parler-TTS/.test(labels) && /Estelle standard/.test(labels) && /Estelle travaillée/.test(labels), labels);
    check(name + " : pas de débordement horizontal", await p.eval(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
    check(name + " : boutons ≥ 44 px", await p.eval(`[...document.querySelectorAll("#card-detail .msg-ryzen button")].every(e=>e.getBoundingClientRect().height>=44)`));
    check(name + " : Arrêter grisé au repos", await p.eval(`[...document.querySelectorAll("#card-detail .ryzen-stop")].every(e=>e.disabled)`));
    await p.eval(`document.querySelectorAll("#card-detail .msg-audio")[3].scrollIntoView({block:"center"})`); await sleep(400);
    await p.shot(`${OUT}/${name}-boutons-repos.png`);
    // lecture de « Estelle travaillée » (4e)
    await p.eval(`document.querySelectorAll("#card-detail .ryzen-play")[3].click()`); await sleep(1500);
    const run = pw();
    check(name + " : lecture lancée sur le Ryzen (processus pw-play, volume 0.5, bon fichier)", /pw-play --volume 0.5/.test(run) && /estelle_travaillee\.wav/.test(run), run.trim().slice(-120));
    check(name + " : un seul son", run.trim().split("\n").filter(Boolean).length === 1);
    check(name + " : autres Lire grisés, Arrêter actif sur l'extrait", await p.eval(`(()=>{const P=[...document.querySelectorAll("#card-detail .ryzen-play")],S=[...document.querySelectorAll("#card-detail .ryzen-stop")];return P.every(e=>e.disabled)&&S.map(e=>e.disabled).join()==="true,true,true,false"})()`));
    await p.shot(`${OUT}/${name}-boutons-lecture.png`);
    await p.eval(`document.querySelectorAll("#card-detail .ryzen-stop")[3].click()`); await sleep(1500);
    check(name + " : arrêt : plus de pw-play", pw().trim() === "");
    check(name + " : Lire de nouveau actif", await p.eval(`[...document.querySelectorAll("#card-detail .ryzen-play")].every(e=>!e.disabled)`));
    await p.shot(`${OUT}/${name}-boutons-arret.png`);
  }
} finally { b.close?.(); }
console.log(fails ? "ÉCHECS " + fails : "TOUT PASSE"); process.exit(fails ? 1 : 0);
