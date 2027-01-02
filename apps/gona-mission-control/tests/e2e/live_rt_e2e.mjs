// Live rapide (voie A) dans un VRAI Chrome (micro simulé par fichier), contre le BANC ISOLÉ live-bench uniquement
// (tests/e2e/sandbox_live_real.py : base MC neuve, profil Hermes jetable, Hindsight coupé). Jamais la session réelle.
//   LIVE_WAV=<wav 48 kHz mono> GONA=http://127.0.0.1:8761 MC_TOKEN=sandbox-token node live_rt_e2e.mjs <dossier> [a|fallback]
//   a        : ⚡ désactivé par défaut → activé → appel en voie A (WebRTC réel) → latences → erreur injectée → repli sur B
//   fallback : banc lancé avec LIVE_RT_AUTH_FILE=/inexistant → l'appel doit basculer tout de suite sur B
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { newPage, sleep } from "./cdp.mjs";

const BASE = process.env.GONA || "http://127.0.0.1:8761", TOKEN = process.env.MC_TOKEN || "sandbox-token";
const WAV = process.env.LIVE_WAV, OUT = process.argv[2] || ".", MODE = process.argv[3] || "a", PORT = 9351;
mkdirSync(OUT, { recursive: true });
const dir = mkdtempSync(join(process.env.TMPDIR || tmpdir(), "mc-livert-"));
const chrome = spawn("google-chrome", ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${dir}`, "--no-first-run",
  "--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  `--use-file-for-fake-audio-capture=${WAV}`, "--mute-audio", "about:blank"], { stdio: "ignore" });
for (let i = 0; i < 50; i++) { try { await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); break; } catch { await sleep(200); } }
let fails = 0; const log = {};
const check = (name, ok, extra = "") => { console.log((ok ? "PASS " : "FAIL ") + name + (extra ? " · " + extra : "")); if (!ok) fails++; };
const r = x => Math.round(x);
try {
  const p = await newPage(PORT, { width: 1280, height: 900 });
  await p.goto(BASE + "/?t=" + TOKEN, 3500);
  await p.waitFor(`window.MC && MC.session()`, 15000);
  check("📞 visible", await p.waitFor(`!document.getElementById("livebtn").hidden`, 8000));
  check("⚡ Live rapide visible et DÉSACTIVÉ par défaut", await p.waitFor(`!document.getElementById("livefast").hidden`, 5000) && await p.eval(`document.getElementById("livefast").getAttribute("aria-pressed")==="false" && !MCLive.fast().enabled`));
  await p.shot(join(OUT, "01-defaut.png"));
  await p.eval(`document.getElementById("livefast").click(); 1`);
  check("réglage activé (persistant côté serveur)", await p.waitFor(`MCLive.fast().enabled`, 5000) && (await p.eval(`fetch("/api/me",{headers:{"X-Gona":"1"}}).then(r=>r.json()).then(m=>m.live_fast.enabled)`)) === true);
  await p.eval(`window.__rtLog=[]; document.getElementById("livebtn").click(); 1`);
  if (MODE === "fallback") {
    check("repli immédiat sur la voie B (jeton absent)", await p.waitFor(`MCLive.mode()==="B" && ["listening","hearing"].includes(MCLive.state())`, 20000), await p.eval(`MCLive.mode()+" "+MCLive.state()`));
    const st = await p.eval(`document.getElementById("chat-status").textContent`); log.status = st;
    check("message de repli lisible", /Live rapide indisponible/.test(st), st);
    check("repli journalisé dans les mesures", await p.eval(`MCLive.timings().some(t=>t.mode==="A"&&t.fallback)`));
    await p.shot(join(OUT, "02-repli-B.png"));
  } else {
    check("appel en voie A (WebRTC réel établi)", await p.waitFor(`MCLive.mode()==="A"`, 25000), await p.eval(`MCLive.mode()+" "+MCLive.state()+" | "+document.getElementById("chat-status").textContent`));
    const t0 = Date.now(); let tt = {}, fa0 = 0;
    while (Date.now() - t0 < 120000) {
      tt = JSON.parse(await p.eval(`JSON.stringify(MCLive.timings().filter(t=>t.mode==="A"&&t.text).slice(-1)[0]||{})`));
      if (tt.firstAudio && !fa0) fa0 = Date.now();
      if (tt.toolEnd ? tt.answerAudio : (tt.firstAudio && !tt.toolStart && Date.now() - fa0 > 9000)) break;
      const s = await p.eval(`MCLive.state()`); if (["hearing", "thinking", "speaking"].includes(s)) await p.shot(join(OUT, `02-A-${s}.png`));
      await sleep(250);
    }
    log.events = JSON.parse(await p.eval(`JSON.stringify((window.__rtLog||[]).map(e=>e.type==="response.done"?{t:e.type,status:e.response.status,out:e.response.output.map(o=>o.type+":"+(o.name||"")),usage:e.response.usage&&e.response.usage.total_tokens}:{t:e.type}))`));
    log.turn = tt; console.log("tour A :", JSON.stringify(tt));
    check("parole transcrite par Realtime", !!tt.text, tt.text);
    check("réponse audio démarrée", !!tt.firstAudio);
    if (tt.firstAudio) console.log(`LATENCE A fin de parole → 1er son : ${r(tt.firstAudio - tt.speechEnd)} ms`);
    check("outil delegate_to_hermes appelé (session Hermes)", !!tt.toolStart && !!tt.toolEnd, tt.toolEnd ? `Hermes ${r(tt.toolEnd - tt.toolStart)} ms` : "");
    if (tt.answerAudio) console.log(`LATENCE A fin de parole → réponse Hermes dite : ${r(tt.answerAudio - tt.speechEnd)} ms (1er son avant outil : ${r(tt.firstAudio - tt.speechEnd)} ms)`);
    const m = JSON.parse(await p.eval(`fetch("/api/channel/messages?id="+encodeURIComponent(MC.session()),{headers:{"X-Gona":"1"}}).then(r=>r.json()).then(d=>JSON.stringify(d.messages.map(m=>[m.role,m.text.slice(0,100)])))`)); log.messages = m;
    check("demande + réponse Hermes écrites dans la session", m.some(x => x[0] === "user") && m.some(x => x[0] === "assistant"), JSON.stringify(m).slice(0, 200));
    await p.shot(join(OUT, "03-A-fin.png"));
    // panne en cours d'appel → repli automatique sur B
    await p.eval(`MCLiveRT._event({type:"error",error:{code:"insufficient_quota",message:"test"}}); 1`);
    check("erreur de quota en cours d'appel → bascule sur B", await p.waitFor(`MCLive.mode()==="B"`, 15000), await p.eval(`MCLive.mode()+" "+MCLive.state()`));
    const st = await p.eval(`document.getElementById("chat-status").textContent`); log.status = st;
    check("message de repli (quota)", /quota Realtime épuisé/.test(st), st);
    await p.shot(join(OUT, "04-repli-B.png"));
  }
  await p.eval(`document.getElementById("live-end").click(); 1`);
  check("raccrocher ferme tout", await p.waitFor(`!MCLive.active() && document.getElementById("live-bar").hidden`, 5000));
  await p.eval(`document.getElementById("livefast").click(); 1`);
  check("réglage remis à désactivé", await p.waitFor(`!MCLive.fast().enabled`, 5000));
  const errs = p.consoleErrors().filter(e => !/favicon|Failed to load resource/i.test(e)); check("aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
  writeFileSync(join(OUT, "resultats.json"), JSON.stringify(log, null, 1));
  p.close();
} catch (e) { console.log("ERREUR", e.message); fails++; }
chrome.kill("SIGKILL"); try { rmSync(dir, { recursive: true, force: true }); } catch {}
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
