// Mode vocal Live dans un VRAI navigateur (Chrome) avec un micro simulé par un fichier audio :
//   LIVE_WAV=<wav 48 kHz mono> GONA=http://127.0.0.1:8741 node live_e2e.mjs <dossier-captures> [barge]
// Mesure : fin de parole → début de réponse audio (et les étapes), interruption (barge-in), historique dans la session.
// ROTATE=1 : le banc doit avoir été amorcé avec un ancien message (> MC_SESSION_IDLE_MINUTES) ; le Live doit alors parler malgré la rotation de session au 1er envoi.
// Banc : MC_VOICE_PYTHON=<python Hermes> python3 sandbox_feed.py 8741 8742  (faux moteur, vraie voix locale Whisper+Piper).
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { newPage, sleep } from "./cdp.mjs";

const BASE = process.env.GONA || "http://127.0.0.1:8741", TOKEN = process.env.MC_TOKEN || "sandbox-token";
const WAV = process.env.LIVE_WAV, OUT = process.argv[2] || ".", BARGE = process.argv[3] === "barge", PORT = 9341;
const MOBILE = process.env.VP === "mobile", ROTATE = process.env.ROTATE === "1";
mkdirSync(OUT, { recursive: true });
const dir = mkdtempSync(join(process.env.TMPDIR || tmpdir(), "mc-live-"));
const chrome = spawn("google-chrome", ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${dir}`, "--no-first-run",
  "--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
  `--use-file-for-fake-audio-capture=${WAV}`, "--mute-audio", ...(process.env.INSECURE_TLS ? ["--ignore-certificate-errors"] : []), "about:blank"], { stdio: "ignore" });
for (let i = 0; i < 50; i++) { try { await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); break; } catch { await sleep(200); } }
let fails = 0; const log = {};
const check = (name, ok, extra = "") => { console.log((ok ? "PASS " : "FAIL ") + name + (extra ? " · " + extra : "")); if (!ok) fails++; };
try {
  const p = await newPage(PORT, MOBILE ? { width: 390, height: 844, mobile: true } : { width: 1280, height: 900 });
  await p.goto(BASE + "/?t=" + TOKEN, 3500);
  await p.waitFor(`document.querySelectorAll("#log .msg").length>=0 && window.MC && MC.session()`, 15000);
  const sess0 = await p.eval(`MC.session()`);
  check("icône 📞 visible", await p.waitFor(`!document.getElementById("livebtn").hidden`, 8000));
  check("dictée 🎙 et lecture 🔊 toujours présentes (mode standard)", await p.eval(`!!document.getElementById("voicebtn") && !!document.getElementById("speakerbtn")`));
  await p.shot(join(OUT, "01-avant.png"));
  await p.eval(`document.getElementById("livebtn").click(); 1`);
  check("Live démarré (micro simulé ouvert)", await p.waitFor(`window.MCLive.active() && ["listening","hearing"].includes(window.MCLive.state())`, 10000), await p.eval(`window.MCLive.state()`));
  // états observés + captures
  const seen = new Set(); const t0 = Date.now(); let shots = new Set();
  const want = BARGE ? 2 : 1;
  while (Date.now() - t0 < 60000) {
    const s = await p.eval(`window.MCLive.state()`); seen.add(s);
    if (["hearing", "thinking", "speaking"].includes(s) && !shots.has(s)) { shots.add(s); await p.shot(join(OUT, `02-${s}.png`)); }
    const tm = await p.eval(`JSON.stringify(window.MCLive.timings())`); const arr = JSON.parse(tm);
    const answered = arr.filter(x => x.firstAudio).length, barged = arr.some(x => x.bargeIn);
    if (answered >= 1 && (!BARGE || (barged && arr.filter(x => x.text).length >= 2 && arr.filter(x => x.firstAudio).length >= 2))) break;
    await sleep(150);
  }
  await sleep(BARGE ? 3000 : 1500);
  const arr = JSON.parse(await p.eval(`JSON.stringify(window.MCLive.timings())`)); log.timings = arr;
  const turns = arr.filter(x => x.text);
  console.log("états vus :", [...seen].join(" → "));
  check("parole détectée puis transcrite (STT local)", turns.length >= 1, JSON.stringify(turns[0]?.text));
  check("transcription correcte", /heure|expliquer|horloge/i.test(turns[0]?.text || ""), turns[0]?.text);
  const t = turns[0] || {};
  check("réponse audio démarrée", !!t.firstAudio);
  if (t.firstAudio) {
    const r = x => Math.round(x);
    console.log(`LATENCE fin de parole → premier son : ${r(t.firstAudio - t.speechEnd)} ms  [VAD ${r(t.vadEnd - t.speechEnd)} · STT ${r(t.stt - t.vadEnd)} · envoi ${r(t.sent - t.stt)} · moteur→1er texte ${r((t.firstDelta || t.sent) - t.sent)} · TTS+lecture ${r(t.firstAudio - (t.firstDelta || t.sent))}]`);
    log.latency_ms = r(t.firstAudio - t.speechEnd);
  }
  check("états écoute → réflexion → parole traversés", ["hearing", "thinking", "speaking"].every(s => seen.has(s)), [...seen].join(","));
  if (BARGE) {
    const b = arr.find(x => x.bargeIn);
    check("barge-in détecté pendant que GONA parle", !!b && b.wasPlaying > 0, JSON.stringify(b));
    check("son coupé net par le barge-in", !!b && b.afterStop === 0);
    const i = arr.indexOf(b), after = arr.slice(i + 1).find(x => x.text);
    check("la phrase d'interruption est transcrite et envoyée", !!after && !!after.sent, after?.text);
    if (b && t.firstAudio) console.log(`BARGE-IN : parole utilisateur détectée ${Math.round(b.bargeIn - t.firstAudio)} ms après le début de la réponse ; sources audio coupées : ${b.wasPlaying} → ${b.afterStop} ; tour moteur arrêté : ${b.interrupted}`);
    check("la réponse à la 2ᵉ phrase est lue", !!after?.firstAudio, JSON.stringify(after && { ttfa: Math.round((after.firstAudio || 0) - after.speechEnd) }));
  }
  // la conversation est dans le fil de la session (donc dans la mémoire de Hermes)
  // session active lue côté serveur (après une rotation, MC.session() peut encore montrer l'ancienne une fraction de seconde)
  const msgs = await p.eval(`fetch("/api/channels",{headers:{"X-Gona":"1"}}).then(r=>r.json()).then(c=>fetch("/api/channel/messages?id="+encodeURIComponent(c.channels[0].session),{headers:{"X-Gona":"1"}})).then(r=>r.json()).then(d=>JSON.stringify(d.messages.map(m=>[m.role,m.text.slice(0,80)])))`);
  const m = JSON.parse(msgs); log.messages = m;
  if (ROTATE) { const s1 = await p.eval(`fetch("/api/channels",{headers:{"X-Gona":"1"}}).then(r=>r.json()).then(c=>c.channels[0].session)`); check("la session a tourné au 1er envoi (cas du matin)", s1 !== sess0, sess0 + " → " + s1); }
  check("transcription écrite dans la session (rôle user)", m.some(x => x[0] === "user" && /heure/i.test(x[1])), JSON.stringify(m.filter(x => x[0] === "user")));
  check("réponse de l'agent écrite dans la session", m.some(x => x[0] === "assistant"));
  await p.shot(join(OUT, "03-fin.png"));
  await p.eval(`document.getElementById("live-end").click(); 1`);
  check("raccrocher ferme le Live", await p.waitFor(`!window.MCLive.active() && document.getElementById("live-bar").hidden`, 5000));
  check("mode standard intact après le Live (🎙 actif, lecture 🔊 réactivée)", await p.eval(`!document.getElementById("voicebtn").disabled && window.MCVoice.say("Test de lecture standard après le Live.")===true`));
  const errs = p.consoleErrors().filter(e => !/favicon|Failed to load resource/i.test(e)); check("aucune erreur console", errs.length === 0, errs.join(" | ").slice(0, 200));
  writeFileSync(join(OUT, "resultats.json"), JSON.stringify(log, null, 1));
  p.close();
} catch (e) { console.log("ERREUR", e.message); fails++; }
chrome.kill("SIGKILL"); try { rmSync(dir, { recursive: true, force: true }); } catch {}
console.log(fails ? `${fails} ÉCHEC(S)` : "TOUT PASSE"); process.exit(fails ? 1 : 0);
