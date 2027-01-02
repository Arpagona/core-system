// Test Android « téléphone simulé avec écouteur » (appli ≥ v0.19) : la LOGIQUE DE LA PAGE face à des réponses natives simulées
// (écouteur présent, refus, Bluetooth). L'APK, le service d'appel et la lecture native de la voix sont réels ; seules les réponses
// route() / setEarpiece() sont simulées par un proxy posé par la page de banc (?sim=1) avant live.js. Ne prouve PAS le routage physique.
// Usage : SERIAL=emulator-5570 node android_sortie_simule.mjs <dossier-captures>   (banc : sandbox_sortie.py 8791, adb reverse, appli lancée)
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
const ADB = process.env.HOME + "/Android/Sdk/platform-tools/adb", SERIAL = process.env.SERIAL || "emulator-5570", OUT = process.argv[2] || ".";
const PKG = "com.arpagona.missioncontrol", BASE = process.env.BENCH_URL || "http://localhost:8791";
const sleep = ms => new Promise(r => setTimeout(r, ms));
const adb = (...a) => execFileSync(ADB, ["-s", SERIAL, ...a], { encoding: "utf8", maxBuffer: 64e6 });
const shot = name => writeFileSync(OUT + "/" + name + ".png", execFileSync(ADB, ["-s", SERIAL, "exec-out", "screencap", "-p"], { maxBuffer: 64e6 }));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const pid = adb("shell", `pidof ${PKG}`).trim();
try { adb("forward", "tcp:9444", "localabstract:webview_devtools_remote_" + pid); } catch (e) { }
const list = await (await fetch("http://127.0.0.1:9444/json/list")).json();
const ws = new WebSocket(list.find(x => x.type === "page").webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let n = 0; const w = new Map(); const errs = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && w.has(m.id)) { w.get(m.id)(m); w.delete(m.id); } if (m.method === "Runtime.exceptionThrown") errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
const cmd = (method, params = {}) => new Promise(r => { const id = ++n; w.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const ev = async x => { const r = await cmd("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true, userGesture: true }); return r.result?.result?.value ?? r.result?.exceptionDetails?.exception?.description ?? r.result?.exceptionDetails?.text; };
const until = async (f, ms = 20000, step = 250) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await f()) return true; await sleep(step); } return false; };
const J = async x => JSON.parse(await ev(`JSON.stringify(${x})`));
const ui = () => J(`(()=>{const b=document.getElementById("live-route");return {hidden:b.hidden,text:b.textContent,pressed:b.getAttribute("aria-pressed"),disabled:b.disabled,note:document.getElementById("live-route-note").textContent,status:document.getElementById("chat-status").textContent}})()`);
const pic = async () => (await J(`JSON.parse(window.AndroidLiveSpeaker.diag())`)).pic;
const parler = async () => { const k = await ev(`window.MCLive.levels().length`); await ev(`window.__loud=true; 1`); await sleep(900); await ev(`window.__loud=false; 1`); await until(async () => (await ev(`window.MCLive.levels().length`)) > k, 25000); await until(async () => (await ev(`window.MCLive.playing()`)) === 0 && (await ev(`window.MCLive.state()`)) === "listening", 25000); };

await cmd("Runtime.enable"); await cmd("Page.enable");
// L'appli recharge sa propre page au démarrage (garde-fou de connexion) : on renavigue jusqu'à ce que la page de banc soit bien en place.
for (let i = 0; i < 6; i++) { await cmd("Page.navigate", { url: BASE + "/?sim=1" }); await sleep(3500); if (await ev(`typeof window.__sim==="object"`) === true) break; }
await ev(`document.getElementById("livebtn").hidden=false; document.getElementById("livebtn").click(); 1`);
check("appel démarré", await until(async () => (await ev(`window.MCLive.routeState().voixNative`)) === true, 10000));
let u = await ui(); console.log("UI", JSON.stringify(u));
check("écouteur annoncé disponible : bouton actif, état « Haut-parleur », pressed=false", !u.hidden && !u.disabled && /Haut-parleur/.test(u.text) && u.pressed === "false");
check("volume d'appel bas signalé sans toucher au volume (30 %)", /Volume d’appel bas \(30 %\)/.test(u.note), u.note);

await ev(`document.getElementById("live-route").click(); 1`); await sleep(400);
u = await ui();
check("clic → setEarpiece(true) appelé une fois", JSON.stringify(await J(`window.__simCalls`)) === "[true]");
check("état affiché = état relu : Écouteur, pressed=true", /Écouteur/.test(u.text) && u.pressed === "true" && /Écouteur actif/.test(u.status), u.text + " | " + u.status);
shot("simule-01-ecouteur");
await parler();
let lv = await J(`window.MCLive.levels()`); const dernier = lv[lv.length - 1]; console.log("niveau écouteur :", dernier);
const m = dernier.match(/^earpiece : (-?\d+\.\d) → (-?\d+\.\d) dBFS RMS · crête (-?\d+\.\d) → (-?\d+\.\d)/);
check("profil écouteur appliqué : crête ≤ −8 dBFS et RMS ≤ −21 dBFS", !!m && +m[4] <= -7.99 && +m[2] <= -21, dernier);

await ev(`document.getElementById("live-route").click(); 1`); await sleep(400);
u = await ui();
check("clic → retour haut-parleur, état relu", /Haut-parleur/.test(u.text) && u.pressed === "false" && /Haut-parleur actif/.test(u.status), u.text);

await ev(`window.__sim.refuse=true; document.getElementById("live-route").click(); 1`); await sleep(400);
u = await ui();
check("refus natif : AUCUN faux succès (reste Haut-parleur, message d'échec)", /Haut-parleur/.test(u.text) && u.pressed === "false" && /Écouteur indisponible/.test(u.status), u.status);
await ev(`window.__sim.refuse=false; 1`);

// Bluetooth branché : la sortie suit le périphérique, la page ne force rien, la lecture repasse par le son de la page
const p0 = await pic();
await ev(`window.__sim.mode="bluetooth"; window.__simRoute({actif:true,mode:"bluetooth",ecouteur:false,native:false,volume:60,raison:"Bluetooth connecté : le son suit l'appareil Bluetooth"}); 1`); await sleep(300);
u = await ui(); console.log("UI BT", JSON.stringify(u));
check("Bluetooth : bouton désactivé, état « Bluetooth », raison affichée", u.disabled && /Bluetooth/.test(u.text) && /Bluetooth/.test(u.note));
await parler();
lv = await J(`window.MCLive.levels()`); const bt = lv[lv.length - 1]; console.log("niveau Bluetooth :", bt);
const mb = bt.match(/^bluetooth : (-?\d+\.\d) → (-?\d+\.\d) dBFS RMS · crête (-?\d+\.\d) → (-?\d+\.\d)/);
check("Bluetooth : profil modéré (crête ≤ −3 dBFS, RMS ≤ −17 dBFS)", !!mb && +mb[4] <= -2.99 && +mb[2] <= -17, bt);
check("Bluetooth : la lecture native n'est PAS utilisée (son de la page, route du périphérique)", (await pic()) === p0, p0 + " → " + (await pic()));
shot("simule-02-bluetooth");

await ev(`document.getElementById("live-end").click(); 1`); await sleep(1500);
u = await ui();
check("fin d'appel : bouton masqué et état remis à zéro", u.hidden && (await J(`window.MCLive.routeState().mode`)) === "aucun");
console.log("erreurs page :", errs.length, errs.slice(0, 3));
check("aucune exception JavaScript", errs.length === 0);
ws.close(); process.exit(fails ? 1 : 0);
