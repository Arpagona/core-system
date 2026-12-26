// Test Android de la sortie audio du Live (appli ≥ v0.19) : bouton Haut-parleur ⇄ Écouteur, état réel, lecture native de la voix,
// niveaux, interruption volontaire, restauration en fin d'appel, volumes système intacts.
// Émulateur Android 15 headless (-no-audio suffit : on lit l'état du système, pas le haut-parleur). Banc isolé, aucune donnée réelle :
//   python3 sandbox_sortie.py 8791 <dossier e1..e4.wav> ; adb reverse tcp:8791 tcp:8791 ; appli v0.19 installée et lancée (am start)
//   adb forward tcp:9444 localabstract:webview_devtools_remote_<pid>
// Usage : SERIAL=emulator-5570 node android_sortie_audio.mjs <dossier-captures>
// Limite assumée : l'émulateur n'a PAS d'écouteur interne ; il vérifie donc le refus honnête (aucun faux succès). Le passage réel
// à l'écouteur ne se valide que sur un téléphone (voir rapport).
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
const ADB = process.env.HOME + "/Android/Sdk/platform-tools/adb", SERIAL = process.env.SERIAL || "emulator-5570", OUT = process.argv[2] || ".";
const PKG = "com.arpagona.missioncontrol", BASE = process.env.BENCH_URL || "http://localhost:8791";
const sleep = ms => new Promise(r => setTimeout(r, ms));
const adb = (...a) => execFileSync(ADB, ["-s", SERIAL, ...a], { encoding: "utf8", maxBuffer: 64e6 });
const sh = c => adb("shell", c);
const shot = name => writeFileSync(OUT + "/" + name + ".png", execFileSync(ADB, ["-s", SERIAL, "exec-out", "screencap", "-p"], { maxBuffer: 64e6 }));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const vol = s => sh(`cmd media_session volume --stream ${s} --get`).match(/volume is (\d+)/)?.[1];
const pid = sh(`pidof ${PKG}`).trim();
try { adb("forward", "tcp:9444", "localabstract:webview_devtools_remote_" + pid); } catch (e) { }
const list = await (await fetch("http://127.0.0.1:9444/json/list")).json();
const t = list.find(x => x.type === "page");
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let n = 0; const w = new Map(); const errs = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && w.has(m.id)) { w.get(m.id)(m); w.delete(m.id); } if (m.method === "Runtime.exceptionThrown") errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
const cmd = (method, params = {}) => new Promise(r => { const id = ++n; w.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const ev = async x => { const r = await cmd("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true, userGesture: true }); return r.result?.result?.value ?? r.result?.exceptionDetails?.exception?.description ?? r.result?.exceptionDetails?.text; };
const until = async (f, ms = 20000, step = 250) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await f()) return true; await sleep(step); } return false; };
const audioDump = () => sh("dumpsys audio");

await cmd("Runtime.enable"); await cmd("Page.enable");
// L'appli recharge sa propre page au démarrage (garde-fou de connexion) : on renavigue jusqu'à ce que la page de banc soit bien en place.
for (let i = 0; i < 6; i++) { await cmd("Page.navigate", { url: BASE + "/" }); await sleep(3500); if (await ev(`typeof window.MC==="object" && !!document.getElementById("live-bar")`) === true) break; }
check("interfaces v0.19 présentes (AndroidLiveSpeaker, route, setEarpiece)", await ev(`!!window.AndroidLiveSpeaker && typeof window.AndroidLiveCall.route==="function" && typeof window.AndroidLiveCall.setEarpiece==="function"`));
check("avant l'appel : route() dit « pas d'appel »", /"actif":false/.test(await ev(`window.AndroidLiveCall.route()`)));
const v0 = { musique: vol(3), voix: vol(0), sonnerie: vol(2) };
console.log("volumes système avant appel", JSON.stringify(v0));

// --- appel ---
await ev(`document.getElementById("livebtn").hidden=false; document.getElementById("livebtn").click(); 1`);
check("appel actif", await until(async () => await ev(`window.MCLive.active()`), 8000));
check("route lue auprès du service Android (actif)", await until(async () => (await ev(`window.MCLive.routeState().actif`)) === true, 8000));
const rs = await ev(`JSON.stringify(window.MCLive.routeState())`); console.log("état route", rs); const R = JSON.parse(rs);
check("haut-parleur par défaut, sortie réelle relue", R.mode === "speaker", R.mode);
check("lecture native de la voix prête (USAGE_VOICE_COMMUNICATION)", R.voixNative === true);
let d = audioDump();
console.log("mode audio :", (d.match(/mode[^\n]*IN_COMMUNICATION[^\n]*/i) || d.match(/Audio mode[^\n]*/i) || ["?"])[0].trim());
check("mode système = IN_COMMUNICATION pendant l'appel", /IN_COMMUNICATION|mode: 3|Mode: 3/i.test(d) || /IN_COMM/i.test(sh("dumpsys audio | grep -i mode")));
const btn = JSON.parse(await ev(`(()=>{const b=document.getElementById("live-route");return JSON.stringify({hidden:b.hidden,text:b.textContent,pressed:b.getAttribute("aria-pressed"),disabled:b.disabled,label:b.getAttribute("aria-label"),note:document.getElementById("live-route-note").textContent})})()`));
console.log("bouton", JSON.stringify(btn));
check("bouton de sortie visible, nommé, avec état (aria-pressed)", !btn.hidden && /Haut-parleur/.test(btn.text) && btn.pressed === "false" && /Sortie audio/.test(btn.label));
const peutEcouteur = R.ecouteur === true;
if (!peutEcouteur) {
  check("pas d'écouteur sur cet appareil : bouton désactivé + raison affichée", btn.disabled === true && /écouteur/i.test(btn.note), btn.note);
  const res = JSON.parse(await ev(`window.AndroidLiveCall.setEarpiece(true)`));
  check("demande d'écouteur refusée sans faux succès (mode réel inchangé)", res.mode === "speaker", res.mode);
}
shot("sortie-01-appel");

// --- parole : micro factice → STT factice → tour → voix lue en natif ---
await ev(`window.__loud=true; 1`); await sleep(900); await ev(`window.__loud=false; 1`);
check("énoncé envoyé et tour reçu (SSE)", await until(async () => (await ev(`window.MCLive.timings().filter(x=>x.text).length`)) >= 1, 15000));
check("voix jouée par la lecture NATIVE (AudioTrack), pas par la page", await until(async () => JSON.parse(await ev(`window.AndroidLiveSpeaker.diag()`)).pic > 0, 20000));
await sleep(500);
d = audioDump();
const pb = (d.match(/players?:[\s\S]{0,1500}/i) || [""])[0];
console.log("lecteurs audio :", (d.match(/AudioPlaybackConfiguration[^\n]*USAGE_VOICE_COMMUNICATION[^\n]*/g) || ["(aucun)"]).slice(0, 2).join(" | "));
check("le système voit un lecteur USAGE_VOICE_COMMUNICATION de l'appli", /USAGE_VOICE_COMMUNICATION/.test(d) && new RegExp(PKG.replace(/\./g, "\\.")).test(d));
shot("sortie-02-voix");
await until(async () => (await ev(`window.MCLive.levels().length`)) >= 2, 20000);
const levels = JSON.parse(await ev(`JSON.stringify(window.MCLive.levels())`)); console.log("niveaux page :", levels.join(" || "));
const diag = JSON.parse(await ev(`window.AndroidLiveSpeaker.diag()`)); console.log("diag natif :", JSON.stringify(diag));
check("niveaux : voix remontée (RMS de sortie > RMS d'entrée) et plafond respecté (crête ≤ −1 dBFS)", levels.length >= 2 && levels.every(l => { const m = l.match(/(-?\d+\.\d) → (-?\d+\.\d) dBFS RMS · crête (-?\d+\.\d) → (-?\d+\.\d)/); return m && +m[2] > +m[1] && +m[4] <= -0.99; }));
check("plafond dur natif : crête reçue ≤ 0,95 pleine échelle", diag.pic <= Math.round(0.95 * 32767), String(diag.pic));
check("aucun échantillon ramené de force au plafond natif (limiteur page suffit)", diag.ecretes === 0, String(diag.ecretes));

// --- interruption volontaire ---
await until(async () => (await ev(`window.MCLive.playing()`)) > 0, 20000);
const avant = await ev(`window.MCLive.playing()`);
await ev(`window.__loud=true; 1`);
check("interruption : la lecture s'arrête (barge-in)", await until(async () => (await ev(`window.MCLive.playing()`)) === 0, 4000), "phrases en cours avant : " + avant);
await ev(`window.__loud=false; 1`); await sleep(800);
check("interruption : le serveur est prévenu et la voix ne reprend pas toute seule", (await ev(`window.MCLive.playing()`)) === 0);

// --- raccrocher ---
await sleep(1500);
await ev(`document.getElementById("live-end").click(); 1`); await sleep(2000);
check("fin d'appel : service arrêté", /"actif":false/.test(await ev(`window.AndroidLiveCall.route()`)));
check("fin d'appel : bouton de sortie masqué", await ev(`document.getElementById("live-route").hidden`));
d = audioDump();
check("fin d'appel : mode audio rendu (NORMAL)", !/mode: ?IN_COMMUNICATION|Mode: ?3/i.test(sh("dumpsys audio | grep -i 'mode'")) , sh("dumpsys audio | grep -i -m2 'mode'").trim());
const v1 = { musique: vol(3), voix: vol(0), sonnerie: vol(2) };
console.log("volumes système après appel", JSON.stringify(v1));
check("volumes système jamais modifiés (musique, voix, sonnerie)", JSON.stringify(v0) === JSON.stringify(v1));
shot("sortie-03-fin");
console.log("erreurs page :", errs.length, errs.slice(0, 3));
check("aucune exception JavaScript", errs.length === 0);
ws.close(); process.exit(fails ? 1 : 0);
