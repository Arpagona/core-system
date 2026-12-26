// Test Android du Live « comme un appel » (appli ≥ v0.15 : service au premier plan, notification d'appel, raccrocher, micro coupé).
// Émulateur Android 15 headless ; parole injectée dans le micro virtuel (gRPC injectAudio). Banc isolé uniquement :
//   BENCH_KEY_FILE=<clé live-bench> python3 sandbox_live_real.py 8781 8782 ; adb reverse tcp:8781 tcp:8781 ; appli de test (HTTP localhost autorisé)
//   adb forward tcp:9444 localabstract:webview_devtools_remote_<pid>
// Usage : INJECT_PY=<android_inject_audio.py> node android_live_appel.mjs <dossier-captures> <wav>
// Vérifie : notification d'appel (CallStyle, Raccrocher, Couper le micro) · service au premier plan (microphone|mediaPlayback) ·
//   Live actif appli en arrière-plan ET écran éteint (parole injectée transcrite) · micro coupé depuis la notification (rien n'est transcrit) ·
//   toucher la notification = retour à l'appli · Raccrocher depuis la notification = Live arrêté, service et notification disparus.
import { execFileSync, spawn } from "node:child_process";
import { writeFileSync } from "node:fs";
const HOME = process.env.HOME, ADB = HOME + "/Android/Sdk/platform-tools/adb", OUT = process.argv[2], WAV = process.argv[3], INJ = process.env.INJECT_PY;
const PKG = "com.arpagona.missioncontrol", BASE = process.env.BENCH_URL || "http://localhost:8781";
const sleep = ms => new Promise(r => setTimeout(r, ms));
const adb = (...a) => execFileSync(ADB, a, { encoding: "utf8", maxBuffer: 64e6 });
const sh = c => adb("shell", c);
const shot = name => writeFileSync(OUT + "/" + name + ".png", execFileSync(ADB, ["exec-out", "screencap", "-p"], { maxBuffer: 64e6 }));
let fails = 0; const check = (k, ok, x = "") => { console.log((ok ? "PASS " : "FAIL ") + k + (x ? " · " + x : "")); if (!ok) fails++; };
const pid = sh(`pidof ${PKG}`).trim();
try { adb("forward", "tcp:9444", "localabstract:webview_devtools_remote_" + pid); } catch (e) { }
let list = await (await fetch("http://127.0.0.1:9444/json/list")).json();
let t = list.find(x => x.type === "page");
let ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
let n = 0; const w = new Map(); const errs = [];
ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && w.has(m.id)) { w.get(m.id)(m); w.delete(m.id); } if (m.method === "Runtime.exceptionThrown") errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
const cmd = (method, params = {}) => new Promise(r => { const id = ++n; w.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const ev = async x => { const r = await cmd("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true, userGesture: true }); return r.result?.result?.value ?? r.result?.exceptionDetails?.exception?.description ?? r.result?.exceptionDetails?.text; };
const utts = async () => Number(await ev(`window.MCLive.timings().filter(x=>x.text).length`));
const heardNow = async () => String(await ev(`document.getElementById("live-heard").textContent`));
const notif = () => sh(`dumpsys notification --noredact`);
const svc = () => sh(`dumpsys activity services ${PKG}`);
const appNotif = nt => nt.split("NotificationRecord").filter(b => b.includes("pkg=" + PKG) && b.includes("id=4107"))[0] || "";
// uiautomator ne trouve jamais l'écran « au repos » (chronomètre de la notification) : on touche aux coordonnées du volet (écran 1080×2400).
// La notification d'appel est la première carte du volet ; boutons sur la même ligne (Raccrocher à gauche, Micro à droite).
const SHADE = { corps: [400, 700], raccrocher: [306, 856], micro: [772, 856] };
function tapShade(k) { sh(`input tap ${SHADE[k][0]} ${SHADE[k][1]}`); return true; }
async function parler() {
  await new Promise(res => { const p = spawn("uv", ["run", "--quiet", "--with", "grpcio", "--with", "grpcio-tools", "python", INJ, WAV], { stdio: "inherit", cwd: INJ.replace(/[^/]*$/, "") }); p.on("close", res); });
}
async function attendreEnonce(avant, ms = 45000) { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await utts() > avant) return true; await sleep(300); } return false; }
const audios = async () => Number(await ev(`window.MCLive.timings().filter(x=>x.firstAudio).length`));
async function attendreReponse(avant, ms = 60000) { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await audios() > avant) return String(await ev(`document.getElementById("live-said").textContent`)); await sleep(400); } return ""; }

await cmd("Runtime.enable"); await cmd("Page.enable");
await cmd("Page.navigate", { url: BASE + "/?t=sandbox-token" }); await sleep(5000);
check("interface AndroidLiveCall présente (appli v0.15)", await ev(`typeof window.AndroidLiveCall==="object"||typeof window.AndroidLiveCall==="function"`));
check("page en mode « appel » (écran d'appel)", await ev(`document.documentElement.classList.contains("app-call")&&window.MCLive.appCall()`));
check("interface AndroidLiveMic (micro natif) toujours présente", await ev(`!!window.AndroidLiveMic`));
shot("appel-01-avant");

// 1. Appel : service + notification
await ev(`document.getElementById("livebtn").click(); 1`); await sleep(3500);
const info = await ev(`window.MCLive.active()+" / "+window.MCLive.state()+" / "+window.MCLive.nativeMic()`);
check("Live en écoute (micro natif)", /^true \/ listening \/ (VOICE_|MIC)/.test(info), info);
shot("appel-02-ecran-appel");
let nt = notif(); const mine = appNotif(nt);
check("notification d'appel présente", mine.length > 0);
check("notification persistante (ongoing, service au premier plan)", /FOREGROUND_SERVICE|ONGOING/.test(mine));
check("notification de type appel (CallStyle / catégorie call)", /CallStyle|category=call/.test(mine));
check("bouton Raccrocher dans la notification (CallStyle hangUpIntent)", /android\.hangUpIntent=PendingIntent/.test(mine) && /\[0\] "(Hang Up|Raccrocher)"/.test(mine));
check("bouton Couper le micro dans la notification", /Couper le micro/.test(mine));
let s = svc();
check("service au premier plan, types microphone + mediaPlayback", /isForeground=true/.test(s) && /types=0x00000082/.test(s), (s.match(/types=0x\w+/) || [""])[0] + " (0x80 microphone | 0x02 mediaPlayback)");

// 2. Parole en avant-plan (témoin)
let u0 = await utts(); await parler();
check("avant-plan : énoncé transcrit", await attendreEnonce(u0), await heardNow());
await sleep(9000);

// 3. Autre appli (accueil) : le Live continue, micro + son
sh("input keyevent KEYCODE_HOME"); await sleep(2500);
shot("appel-03-accueil");
check("appli en arrière-plan : Live toujours actif", await ev(`window.MCLive.active()`));
check("appli en arrière-plan : micro natif toujours ouvert", /VOICE_|MIC/.test(await ev(`window.MCLive.nativeMic()`)));
u0 = await utts(); let said0 = await audios(); await parler();
check("arrière-plan : énoncé injecté dans le micro transcrit", await attendreEnonce(u0), await heardNow());
let said = await attendreReponse(said0);
check("arrière-plan : réponse de GONA reçue (son joué par la page)", /^GONA : /.test(said), said.slice(0, 80));

// 4. Écran éteint
sh("input keyevent KEYCODE_SLEEP"); await sleep(2500);
const power = sh("dumpsys power");
check("écran éteint (Asleep)", /mWakefulness=Asleep/.test(power), (power.match(/mWakefulness=\w+/) || [""])[0]);
check("écran éteint : Live toujours actif", await ev(`window.MCLive.active()`));
await sleep(8000);
u0 = await utts(); said0 = await audios(); await parler();
check("écran éteint : énoncé injecté transcrit", await attendreEnonce(u0), await heardNow());
said = await attendreReponse(said0);
check("écran éteint : réponse de GONA reçue", /^GONA : /.test(said), said.slice(0, 80));
console.log("audio :", sh("dumpsys audio | grep -i -E 'mode' | head -3").trim().replace(/\n/g, " | "));

// 5. Réveil, volet de notifications, toucher la notification
sh("input keyevent KEYCODE_WAKEUP"); sh("wm dismiss-keyguard"); await sleep(1500);
sh("cmd statusbar expand-notifications"); await sleep(1800);
shot("appel-04-notification");
check("toucher la notification ramène à l'écran d'appel", tapShade("corps") && (await sleep(2500), sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp'").includes(PKG)));
shot("appel-05-retour-ecran-appel");
check("retour à l'appli : Live toujours actif", await ev(`window.MCLive.active()`));

// 6. Couper le micro depuis la notification
sh("cmd statusbar expand-notifications"); await sleep(1800);
check("« Couper le micro » touché dans la notification", tapShade("micro")); await sleep(1500);
check("page informée : micro coupé", await ev(`window.MCLive.muted()`));
sh("cmd statusbar collapse"); await sleep(500); shot("appel-06-micro-coupe");
u0 = await utts(); await parler(); await sleep(6000);
check("micro coupé : aucune parole transcrite", (await utts()) === u0);
sh("cmd statusbar expand-notifications"); await sleep(1800);
check("« Réactiver le micro » touché", tapShade("micro")); await sleep(1500);
check("micro rouvert", !(await ev(`window.MCLive.muted()`)));
u0 = await utts(); await parler();
check("micro rouvert : parole transcrite", await attendreEnonce(u0), await heardNow());

// 7. Raccrocher depuis la notification (appli en arrière-plan)
sh("input keyevent KEYCODE_HOME"); await sleep(1500);
sh("cmd statusbar expand-notifications"); await sleep(1800);
shot("appel-07-avant-raccrocher");
check("« Raccrocher » touché dans la notification", tapShade("raccrocher")); await sleep(2500);
check("raccroché : Live arrêté côté page", !(await ev(`window.MCLive.active()`)));
check("raccroché : micro natif libéré", (await ev(`window.MCLive.nativeMic()`)) === "");
s = svc(); check("raccroché : service arrêté", !/isForeground=true/.test(s), s.split("\n").slice(0, 2).join(" ").slice(0, 120));
nt = notif(); check("raccroché : notification disparue", appNotif(nt) === "");
sh("cmd statusbar collapse"); await sleep(500);
sh(`am start -n ${PKG}/.MainActivity`); await sleep(2000); shot("appel-08-apres-raccrocher");
console.log("erreurs page:", errs.length, errs.slice(0, 2));
ws.close(); process.exit(fails ? 1 : 0);
