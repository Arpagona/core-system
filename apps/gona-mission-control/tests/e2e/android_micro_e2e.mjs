// Micro Android en HTTPS : la WebView expose getUserMedia mais refuse la capture (pas d'onPermissionRequest).
// Simulation : getUserMedia rejette NotAllowedError, AndroidMic (pont natif) rend un vrai m4a base64.
// Le chemin natif doit être pris, le m4a transcrit par le vrai STT, et le texte envoyé dans le chat.
// Usage : M4A_B64=fichier.b64 GONA=http://127.0.0.1:8719 node android_micro_e2e.mjs  (banc sandbox_real_stt.py)
import { launch, newPage, sleep } from "./cdp.mjs";
import { readFileSync } from "node:fs";
const BASE = process.env.GONA || "http://127.0.0.1:8719", TOKEN = process.env.MC_TOKEN || "sandbox-token";
const B64 = readFileSync(process.env.M4A_B64, "utf8").trim();
const HOOK = `(() => {
  window.__mic = { start: 0, stop: 0 }; window.__gum = 0; window.__tr = [];
  navigator.mediaDevices.getUserMedia = async () => { window.__gum++; throw new DOMException("Permission denied", "NotAllowedError"); };
  window.AndroidMic = { start() { window.__mic.start++; return true; }, stop() { window.__mic.stop++; return "${B64}"; } };
  const real = window.fetch.bind(window);
  window.fetch = async (u, o) => { const r = await real(u, o); if (String(u).includes("/api/voice/transcribe")) window.__tr.push(r.status + " " + (await r.clone().text())); return r; };
})();`;
const b = await launch(9335);
let fails = 0;
const check = (n, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + n + (x ? " · " + x : "")); if (!ok) fails++; };
try {
  const p = await newPage(b.port, { width: 390, height: 844, mobile: true });
  await p.cmd("Page.addScriptToEvaluateOnNewDocument", { source: HOOK });
  await p.goto(BASE + "/?t=" + TOKEN, 4000);
  await p.waitFor(`document.getElementById("voicebtn") && !!window.MC && !!MC.session()`, 15000);
  await p.eval(`(()=>{const b=document.getElementById("voicebtn"); b.dispatchEvent(new PointerEvent("pointerdown",{bubbles:true,button:0,pointerType:"touch"})); return 1})()`);
  await sleep(1200);
  check("micro natif démarré", (await p.eval("window.__mic.start")) === 1);
  check("getUserMedia jamais appelé", (await p.eval("window.__gum")) === 0);
  await p.eval(`(()=>{document.getElementById("voicebtn").dispatchEvent(new PointerEvent("pointerup",{bubbles:true})); return 1})()`);
  await p.waitFor(`window.__tr.length>0`, 20000);
  const tr = await p.eval("window.__tr[0]");
  check("transcription HTTP 200 avec texte", /^200 .*"text": "[^"]+"/.test(tr), tr);
  await sleep(4000);
  const status = await p.eval(`document.getElementById("chat-status").textContent`);
  const log = await p.eval(`document.getElementById("log").innerText`);
  check("pas de « Micro refusé »", !/refus/i.test(status), status);
  check("texte transcrit envoyé dans le chat", /micro/i.test(log), log.slice(-120).replace(/\n/g, " | "));
  await p.shot?.(process.env.SHOT || "/tmp/android-micro.png");
  check("aucune erreur JavaScript", p.consoleErrors().length === 0, JSON.stringify(p.consoleErrors().slice(0, 3)));
  p.close();
} finally { b.close(); }
console.log(fails ? `ÉCHEC : ${fails}` : "TOUT OK");
process.exit(fails ? 1 : 0);
