// Test Android du Live avec le micro NATIF (appli ≥ v0.14, AndroidLiveMic → AudioRecord → PCM vers live.js).
// Émulateur Android 15 ; la parole est injectée dans le micro virtuel de l'émulateur par gRPC (injectAudio, INJECT_PY=<script>).
// Banc : tests/e2e/sandbox_live_real.py 8781 8782 (profil jetable live-bench, JAMAIS la session réelle) ; adb reverse tcp:8781 tcp:8781 ;
//   adb forward tcp:9444 localabstract:webview_devtools_remote_<pid> ; usage : INJECT_PY=<android_inject_audio.py> node android_live_native.mjs <dossier-captures> <wav avec silence avant/après>
import { execFileSync, spawn } from "node:child_process";
import { writeFileSync } from "node:fs";
const ADB = process.env.HOME + "/Android/Sdk/platform-tools/adb", OUT = process.argv[2], WAV = process.argv[3];
const BASE = process.env.BENCH_URL || "http://localhost:8781";
const sleep = ms => new Promise(r => setTimeout(r, ms));
let list = await (await fetch("http://127.0.0.1:9444/json/list")).json();
let t = list.find(x => x.type === "page");
let ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let n = 0; const w = new Map(); const errs = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && w.has(m.id)) { w.get(m.id)(m); w.delete(m.id); } if (m.method === "Runtime.exceptionThrown") errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
const cmd = (method, params = {}) => new Promise(r => { const id = ++n; w.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const ev = async x => { const r = await cmd("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true, userGesture: true }); return r.result?.result?.value ?? r.result?.exceptionDetails?.exception?.description ?? r.result?.exceptionDetails?.text; };
const shot = name => writeFileSync(OUT + "/" + name + ".png", execFileSync(ADB, ["exec-out", "screencap", "-p"], { maxBuffer: 64e6 }));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
await cmd("Runtime.enable"); await cmd("Page.enable");
const cur = await ev("location.href"); if (true) { await cmd("Page.navigate", { url: BASE + "/?t=sandbox-token" }); await sleep(5000); }
console.log("page", await ev("location.href"), "| secure:", await ev("isSecureContext"));
check("interface AndroidLiveMic présente (appli v0.14)", await ev(`typeof window.AndroidLiveMic==="object"||typeof window.AndroidLiveMic==="function"`));
check("interface AndroidMic (dictée) toujours présente", await ev(`!!window.AndroidMic`));
check("icône 📞 visible", await ev(`!document.getElementById("livebtn").hidden`));
shot("native-01-avant");
await ev(`document.getElementById("livebtn").click(); 1`); await sleep(2500);
const info = await ev(`window.MCLive.active()+" / "+window.MCLive.state()+" / "+window.MCLive.nativeMic()`);
console.log("état Live:", info, "|", await ev(`document.getElementById("chat-status").textContent`));
check("Live en écoute avec le micro natif", /^true \/ listening \/ VOICE_|^true \/ listening \/ MIC|^true \/ listening \/ VOICE_RECOGNITION/.test(info), info);
shot("native-02-ecoute");
// parole injectée dans le micro virtuel de l'émulateur
const INJ = process.env.INJECT_PY; // gRPC injectAudio de l'émulateur (micro virtuel) : paquets 20 ms en temps réel
const play = spawn("uv", ["run", "--quiet", "--with", "grpcio", "--with", "grpcio-tools", "python", INJ, WAV], { stdio: "inherit", cwd: INJ.replace(/[^/]*$/, "") });
const seen = new Set(); const t0 = Date.now(); let heard = "";
while (Date.now() - t0 < 60000) {
  const s = await ev(`window.MCLive.state()`); seen.add(s);
  if (s === "hearing" && !seen.has("shot-h")) { seen.add("shot-h"); shot("native-03-entend"); }
  heard = await ev(`document.getElementById("live-heard").textContent`);
  if (heard) break; await sleep(200);
}
check("énoncé injecté transcrit et affiché", /^Toi : /.test(heard), heard);
console.log("états vus:", [...seen].filter(x => !x.startsWith("shot")).join(" → "));
await sleep(1500); shot("native-04-transcrit");
// réponse de l'agent du banc (profil live-bench) lue à voix haute
const t1 = Date.now(); let said = "";
while (Date.now() - t1 < 60000) { said = await ev(`document.getElementById("live-said").textContent`); if (said) break; await sleep(300); }
check("réponse de l'agent du banc reçue (voix)", /^GONA : /.test(said), said.slice(0, 100));
await sleep(1500); shot("native-05-reponse");
const timings = await ev(`JSON.stringify(window.MCLive.timings())`); console.log("timings", timings);
// écho : après la réponse, le Live ne doit pas se transcrire lui-même (pas de 2e énoncé hors parole injectée)
await sleep(8000);
const nUtt = JSON.parse(await ev(`JSON.stringify(window.MCLive.timings())`)).filter(x => x.text).length;
check("pas d'auto-capture de la réponse (1 seul énoncé transcrit)", nUtt === 1, "énoncés=" + nUtt);
await ev(`window.MCLive.active() && document.getElementById("live-end").click(); 1`); await sleep(800);
check("raccrocher libère le micro natif", (await ev(`window.MCLive.active()+"|"+window.MCLive.nativeMic()`)) === "false|");
// cycle de vie : l'appli passe en arrière-plan → le micro natif est libéré et la page termine le Live
await ev(`document.getElementById("livebtn").click(); 1`); await sleep(2000);
check("Live relancé (micro natif)", /^true \/ listening \/ /.test(await ev(`window.MCLive.active()+" / "+window.MCLive.state()+" / "+window.MCLive.nativeMic()`)));
execFileSync(ADB, ["shell", "input", "keyevent", "KEYCODE_HOME"]); await sleep(2500);
const bg = await ev(`window.MCLive.active()+"|"+document.getElementById("chat-status").textContent`);
check("app en arrière-plan : Live terminé, micro libéré", bg.startsWith("false|"), bg);
execFileSync(ADB, ["shell", "am", "start", "-n", "com.arpagona.missioncontrol/.MainActivity"]);
console.log("erreurs page:", errs.length, errs.slice(0, 2));
ws.close(); process.exit(fails ? 1 : 0);
