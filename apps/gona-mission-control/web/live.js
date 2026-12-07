"use strict";
// Mode vocal Live (GONA Mission Control) — conversation vocale temps réel, indépendante de la dictée 🎙 / lecture 🔊.
// Chaîne « cascade » 100 % locale, 0 € : micro → VAD (ici, dans le navigateur) → Whisper (serveur, /api/live/stt)
// → agent Hermes de la MÊME session (mémoire, SOUL, outils) → phrases lues au fil du flux (Piper, /api/live/tts).
// Barge-in : la voix de l'utilisateur pendant que GONA parle coupe le son et arrête le tour (/api/live/interrupt).
// Transport : HTTPS + SSE (déjà en place), donc compatible Cloudflare Tunnel/Access, appli Android et kiosque iMac.

// ---- Fonctions pures (testées sous node) ------------------------------------------------------------
const ABBREV = /(?:^|\s)(?:M|Mme|Mlle|Dr|Pr|St|Ste|etc|cf|n°|p|vs|ex)$/i;

// Nettoie un texte pour la voix (le serveur refait un nettoyage : défense en profondeur).
function cleanForSpeech(t) {
  return String(t || "").replace(/```[\s\S]*?```/g, " ").replace(/MEDIA:\S+/g, " ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/https?:\/\/\S+/g, " ")
    .replace(/[*_`#>|~]+/g, "").replace(/^\s*[-•]\s+/gm, "").replace(/\s+/g, " ").trim();
}

// Découpe un flux de texte en phrases lisibles. Retourne { sentences, rest }.
// final=true : tout le reste part. first=true : première phrase du tour, coupée plus tôt (latence).
function splitSentences(buffer, final, first) {
  const out = []; let b = buffer;
  for (;;) {
    let cut = -1;
    const re = /([.!?…]+["»)]*|\n+)(\s|$)/g; let m;
    while ((m = re.exec(b))) {
      const end = m.index + m[1].length;
      const head = b.slice(0, m.index);
      if (m[2] === "" && !final) break;                       // fin de tampon : la phrase peut continuer
      if (/^[.!?…]/.test(m[1]) && (ABBREV.test(head) || /\d$/.test(head) && /^\./.test(m[1]) && /^\s*\d/.test(b.slice(end)))) continue;
      if (cleanForSpeech(head).length < (first && !out.length ? 8 : 18) && !/\n/.test(m[1]) && !final) continue;   // trop court : on regroupe
      cut = end; break;
    }
    if (cut < 0 && !final && b.length > (first && !out.length ? 70 : 140)) {   // longue phrase sans ponctuation : coupe à une virgule/espace
      const lim = Math.min(b.length, 160), c = Math.max(b.lastIndexOf(", ", lim), b.lastIndexOf("; ", lim), b.lastIndexOf(" ", lim));
      if (c > 30) cut = c + 1;
    }
    if (cut < 0) break;
    const s = cleanForSpeech(b.slice(0, cut)); b = b.slice(cut).replace(/^\s+/, "");
    if (s && /[\p{L}\p{N}]/u.test(s)) out.push(s);
  }
  if (final) { const s = cleanForSpeech(b); b = ""; if (s && /[\p{L}\p{N}]/u.test(s)) out.push(s); }
  return { sentences: out, rest: b };
}

// WAV PCM 16 bits mono à partir d'échantillons Int16.
function encodeWav(int16, rate) {
  const n = int16.length, buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  new Int16Array(buf, 44, n).set(int16);
  return buf;
}

// Détecteur de parole à énergie adaptative (bruit de fond suivi en continu, hystérésis, pré-roulement).
// push(rms, ms) → "start" | "end" | null. speaking = true entre start et end.
class Vad {
  constructor(o = {}) {
    this.minThr = o.minThr || 0.015; this.hangMs = o.hangMs || 750; this.startMs = o.startMs || 120;
    this.floor = 0.005; this.run = 0; this.quiet = 0; this.speaking = false; this.boost = 1;
  }
  threshold() { return Math.max(this.minThr, this.floor * 3.5) * this.boost; }
  push(rms, ms) {
    const thr = this.threshold();
    if (!this.speaking) {
      if (rms < thr) this.floor = Math.min(0.03, this.floor * 0.95 + rms * 0.05);
      this.run = rms >= thr ? this.run + ms : 0;
      if (this.run >= this.startMs * (this.boost > 1 ? 2.5 : 1)) { this.speaking = true; this.quiet = 0; return "start"; }
      return null;
    }
    this.quiet = rms < thr * 0.7 ? this.quiet + ms : 0;
    if (this.quiet >= this.hangMs) { this.speaking = false; this.run = 0; return "end"; }
    return null;
  }
}

// PCM16 little-endian en base64 (micro natif de l'appli Android) → Float32 [-1, 1].
function b64ToFloat(b64) {
  const bin = atob(b64), n = bin.length >> 1, out = new Float32Array(n);
  for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v & 0x8000) v -= 0x10000; out[i] = v / 32768; }
  return out;
}
if (typeof module !== "undefined") module.exports = { cleanForSpeech, splitSentences, encodeWav, Vad, b64ToFloat };

// ---- Interface ---------------------------------------------------------------------------------------
if (typeof document !== "undefined") (() => {
  const $ = id => document.getElementById(id);
  const btn = $("livebtn"); if (!btn) return;
  const mute = $("live-mute"), call = window.AndroidLiveCall && typeof window.AndroidLiveCall.begin === "function" ? window.AndroidLiveCall : null;   // appli Android ≥ v0.15 : le Live est un appel
  if (call) document.documentElement.classList.add("app-call");
  const bar = $("live-bar"), dot = $("live-dot"), lab = $("live-state"), heard = $("live-heard"), said = $("live-said"), end = $("live-end"), meter = $("live-meter");
  const H = { "X-Arpagona": "1", "X-Gona": "1", "Content-Type": "application/json" };
  const RATE = 16000, MAX_UTT_MS = 40000;
  const LABELS = { listening: "Je t’écoute", hearing: "Je t’entends…", transcribing: "Je transcris…", thinking: "Je réfléchis…", speaking: "Je parle · interromps-moi quand tu veux", error: "Erreur" };
  let muted = false;
  let on = false, st = "idle", ctx = null, stream = null, proc = null, src = null, es = null;
  let vad = new Vad(), ring = [], utt = [], uttMs = 0, voicedMs = 0, gen = 0, turn = null, skip = 0, runActive = false;
  let nextAt = 0, sources = new Set(), queue = [], pumping = false, spoken = false, resid = 0, acc = 0, nacc = 0;
  const timings = [];

  const now = () => performance.now();
  const clock = () => (window.__liveClock ? window.__liveClock() : now());
  function setState(s, text) {
    st = s; if (!bar) return;
    bar.dataset.state = s; lab.textContent = text || LABELS[s] || s;
    if (call && (on || rtOn) && s !== "idle") { try { call.state(s === "speaking" ? "Je parle" : s === "listening" ? "Je t’écoute" : s === "thinking" ? "Je réfléchis…" : s === "error" ? "Erreur" : "Je t’entends…"); } catch (_) {} }
    btn.classList.toggle("on", on || rtOn); btn.setAttribute("aria-pressed", (on || rtOn) ? "true" : "false");
  }

  // --- capture ---
  function onFrame(ev) { if (on) processFrame(ev.inputBuffer.getChannelData(0), ctx.sampleRate); }
  // Micro natif de l'appli Android (AudioRecord, PCM16 16 kHz mono, base64) → Float32, même chemin que le micro du navigateur.
  const native = { on: false, info: "" };
  window.MCLiveMic = {
    onPcm(b64) { if (on && native.on) { try { processFrame(b64ToFloat(b64), RATE); } catch (_) {} } },
    onError(name) { if (on && native.on) stop("Micro natif interrompu : " + String(name).slice(0, 40)); },
    onStop(why) { if (on && native.on) stop("Mode Live arrêté (" + String(why).slice(0, 20) + ")"); },
  };
  function processFrame(x, sampleRate) {
    if (!on) return;
    if (muted) { if (meter) meter.style.setProperty("--lvl", "0"); return; }   // micro coupé : rien n'est analysé ni envoyé
    const ms = x.length / sampleRate * 1000;
    let s = 0; for (let i = 0; i < x.length; i++) s += x[i] * x[i];
    const rms = Math.sqrt(s / x.length);
    // rééchantillonnage 16 kHz (moyenne par boîte)
    const ratio = sampleRate / RATE, pcm = [];
    for (let i = 0; i < x.length; i++) { acc += x[i]; nacc++; if (nacc >= ratio - resid) { const v = Math.max(-1, Math.min(1, acc / nacc)); pcm.push(v * 32767 | 0); resid = (nacc + resid) - ratio; acc = 0; nacc = 0; } }
    const frame = Int16Array.from(pcm);
    if (meter) meter.style.setProperty("--lvl", Math.min(1, rms * 12).toFixed(2));
    vad.boost = (st === "speaking") ? 2 : 1;   // pendant que GONA parle : seuil plus haut (écho résiduel)
    if (!vad.speaking) { ring.push({ f: frame, ms }); while (ring.length > (st === "speaking" ? 40 : 12)) ring.shift(); }   // pré-roulement plus long pendant que GONA parle : le début de l'interruption n'est pas perdu
    const ev2 = vad.push(rms, ms);
    if (ev2 === "start") {
      utt = ring.map(r => r.f); ring = []; uttMs = 0; voicedMs = 0;
      if (st === "speaking") bargeIn(); else if (st === "listening") setState("hearing");
      if (st === "thinking") setState("hearing", "Je t’entends…");
    }
    if (vad.speaking) {
      utt.push(frame); uttMs += ms; if (rms >= vad.threshold()) voicedMs += ms;
      if (uttMs > MAX_UTT_MS) { vad.speaking = false; finishUtterance(); }
    }
    if (ev2 === "end") finishUtterance();
  }

  async function finishUtterance() {
    const parts = utt, voiced = voicedMs, tEnd = clock() - vad.hangMs; utt = []; uttMs = 0; voicedMs = 0;
    if (voiced < 300) { back(); return; }   // clic, souffle : ignoré
    let n = 0; for (const p of parts) n += p.length;
    const all = new Int16Array(n); let o = 0; for (const p of parts) { all.set(p, o); o += p.length; }
    const t = { speechEnd: tEnd, vadEnd: clock() }; timings.push(t); turn = t;
    setState("transcribing");
    const id = ++gen;
    let text = "";
    try {
      const r = await fetch("/api/live/stt", { method: "POST", headers: { ...H, "Content-Type": "audio/wav" }, body: encodeWav(all, RATE) });
      const d = await r.json(); if (!r.ok) throw new Error(d.error || "transcription impossible");
      text = (d.text || "").trim();
    } catch (e) { if (on) { setState("error", "Transcription impossible : " + String(e.message || e).slice(0, 60)); setTimeout(back, 1500); } return; }
    t.stt = clock();
    if (!on) return;
    if (!text) { back(); return; }   // bruit sans parole
    if (text.startsWith("/")) text = "(dicté) " + text;   // jamais une commande par la voix
    heard.textContent = "Toi : " + text; said.textContent = "";
    t.text = text; setState("thinking");
    turn = t; spoken = false; buf = ""; first = true; sinceTool = true; t.id = id;
    const submission = "imac-mc-live-" + crypto.randomUUID();
    try {
      const r = await fetch("/api/chat", { method: "POST", headers: H, body: JSON.stringify({ id: MC.session(), text, submission_id: submission, live: true }) });
      const d = await r.json(); if (!r.ok || d.ok === false) throw new Error(d.error || "envoi refusé");
      t.sent = clock(); followSession(d.session);
    } catch (e) { setState("error", "Envoi impossible : " + String(e.message || e).slice(0, 60)); setTimeout(back, 2000); return; }
    try { MC.refresh().catch(() => {}); } catch (_) {}
  }

  // Couper / rouvrir le micro sans raccrocher (bouton de l'écran d'appel, notification Android, appel GSM).
  function setMuted(m) {
    m = !!m; if (m === muted) return; muted = m;
    if (muted) { vad.speaking = false; utt = []; ring = []; uttMs = 0; voicedMs = 0; if (on && st === "hearing") setState(runActive ? "thinking" : (sources.size ? "speaking" : "listening")); }
    if (mute) { mute.setAttribute("aria-pressed", muted ? "true" : "false"); mute.textContent = muted ? "🔇 Micro coupé" : "🎙 Couper le micro"; mute.classList.toggle("on", muted); }
    if (call) { try { call.muted(muted); } catch (_) {} }
    try { $("chat-status").textContent = muted ? "Micro coupé · GONA ne t’entend plus" : "Micro rouvert · parle naturellement"; } catch (_) {}
  }

  function back() { if (!on) return; vad.speaking = false; if (!sources.size && !queue.length && !runActive) setState("listening"); else if (st === "hearing" || st === "transcribing") setState(runActive ? "thinking" : (sources.size ? "speaking" : "listening")); }

  // --- barge-in ---
  function bargeIn() {
    const t = clock(), was = sources.size;
    stopSpeech();
    const wasRun = runActive;
    if (runActive) { skip++; runActive = false; fetch("/api/live/interrupt", { method: "POST", headers: H, body: JSON.stringify({ id: MC.session() }) }).catch(() => {}); }
    timings.push({ bargeIn: t, wasPlaying: was, afterStop: sources.size, interrupted: wasRun });
    setState("hearing");
  }
  function stopSpeech() {
    gen++; queue = []; buf = ""; first = true;
    for (const s of sources) { try { s.onended = null; s.stop(); } catch (_) {} }
    sources.clear(); nextAt = 0;
  }

  // --- flux de l'agent (même session que le chat) ---
  let buf = "", first = true, sinceTool = true;
  function onStream(d) {
    if (!on) return;
    if (d.type === "snapshot") { if (d.running) { skip++; runActive = true; } return; }
    if (d.type === "writing") { runActive = true; return; }
    if (skip > 0) { if (d.type === "complete") { skip--; runActive = false; } return; }   // reste d'un tour interrompu : jamais lu
    if (d.type === "delta") {
      if (!turn) return;
      if (!turn.firstDelta) turn.firstDelta = clock();
      sinceTool = true; buf += d.text || ""; flushBuf(false);
    } else if (d.type === "tool") {
      sinceTool = false; flushBuf(true);   // texte annoncé avant un outil (« je regarde… ») : lu tout de suite
      if (st === "thinking") lab.textContent = "J’utilise un outil · " + (d.name || "").slice(0, 24);
    } else if (d.type === "complete") {
      runActive = false;
      if (turn && !sinceTool && !buf.trim() && d.text && d.status !== "error") buf = d.text;   // réponse finale arrivée sans flux (après un outil) : on la lit en entier
      flushBuf(true);
      if (turn) turn.complete = clock();
      checkDone();
    }
  }
  function flushBuf(final) {
    const r = splitSentences(buf, final, first); buf = r.rest;
    for (const s of r.sentences) enqueue(s);
  }
  function enqueue(text) {
    first = false; spoken = true; said.textContent = "GONA : " + (said.textContent ? said.textContent.replace(/^GONA : /, "") + " " : "") + text;
    const g = gen;
    const p = fetch("/api/live/tts", { method: "POST", headers: H, body: JSON.stringify({ text }) })
      .then(r => { if (!r.ok) throw new Error("tts " + r.status); return r.arrayBuffer(); })
      .then(b => ctx.decodeAudioData(b)).catch(() => null);
    queue.push({ p, g }); pump();
  }
  async function pump() {
    if (pumping) return; pumping = true;
    try {
      while (queue.length && on) {
        const it = queue.shift(), buffer = await it.p;
        if (it.g !== gen || !on || !buffer) continue;   // coupé par un barge-in, ou synthèse échouée
        const s = ctx.createBufferSource(); s.buffer = buffer; s.connect(ctx.destination);
        const at = Math.max(ctx.currentTime + 0.03, nextAt); s.start(at); nextAt = at + buffer.duration;
        sources.add(s);
        if (turn && !turn.firstAudio) turn.firstAudio = clock() + (at - ctx.currentTime) * 1000;
        if (st !== "hearing") setState("speaking");
        s.onended = () => { sources.delete(s); checkDone(); };
      }
    } finally { pumping = false; }
  }
  function checkDone() {
    if (!on || st === "hearing" || st === "transcribing") return;
    if (!runActive && !queue.length && !sources.size && !pumping && !buf.trim()) { setState("listening"); }
  }

  // --- démarrage / arrêt ---
  async function startB() {
    if (on) return;
    if (!window.MC || !MC.session()) { $("chat-status").textContent = "Conversation non chargée"; return; }
    const natif = window.AndroidLiveMic && typeof window.AndroidLiveMic.start === "function";
    if (!natif && !navigator.mediaDevices?.getUserMedia) { $("chat-status").textContent = "Micro indisponible dans ce navigateur"; return; }
    try { window.MCVoice && MCVoice.stopAll && MCVoice.stopAll(); } catch (_) {}
    on = true; if (mute) mute.hidden = false; bar.hidden = false; setState("listening", "Ouverture du micro…");
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      ctx = new AC({ latencyHint: "interactive" });   // créé pendant le geste (autoplay), repris après le micro
      let natifErr = "";
      if (natif) {
        // Appli Android ≥ v0.14 : micro natif en flux (AudioRecord). getUserMedia du WebView échoue (NotReadableError) sur certains téléphones.
        await ctx.resume();
        let r = ""; try { r = String(window.AndroidLiveMic.start()); } catch (e) { r = "error:" + ((e && e.name) || "js"); }
        if (r.startsWith("ok")) { native.on = true; native.info = r.slice(3); }
        else natifErr = r.replace(/^error:/, "");
      }
      if (!native.on) {
        if (!navigator.mediaDevices?.getUserMedia) throw Object.assign(new Error("micro natif : " + (natifErr || "indisponible")), { name: "NativeMicError" });
        // Micro d'abord, contexte audio ensuite. Certains Android (WebView) renvoient NotReadableError
        // « Could not start audio source » avec les contraintes de traitement : on retente plus simple.
        const essais = [
          { audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } },
          { audio: { echoCancellation: true } },
          { audio: true },
        ];
        let derniere = null;
        for (const c of essais) {
          try { stream = await navigator.mediaDevices.getUserMedia(c); break; }
          catch (err) {
            derniere = err;
            if (err && err.name === "NotAllowedError") break;
            await new Promise(r => setTimeout(r, 300));
          }
        }
        if (!stream) throw derniere || new Error("micro indisponible");
        await ctx.resume();
        src = ctx.createMediaStreamSource(stream);
        proc = ctx.createScriptProcessor(2048, 1, 1); proc.onaudioprocess = onFrame;
        const mute = ctx.createGain(); mute.gain.value = 0;
        src.connect(proc); proc.connect(mute); mute.connect(ctx.destination);
      }
    } catch (e) { teardown(); $("chat-status").textContent = "Micro refusé ou indisponible · le mode Live n’a pas démarré (" + ((e && e.name) || "?") + (e && e.message ? " : " + String(e.message).slice(0, 80) : "") + (window.AndroidMic ? " · appli" : "") + ")"; return; }
    muted = false; if (mute) { mute.setAttribute("aria-pressed", "false"); mute.textContent = "🎙 Couper le micro"; mute.classList.remove("on"); }
    if (call) { let r = ""; try { r = String(call.begin()); } catch (e) { r = "error:js"; } if (!r.startsWith("ok")) $("chat-status").textContent = "Appel en arrière-plan indisponible (" + r.replace(/^error:/, "") + ") · le Live s’arrête si tu quittes l’appli"; }
    vad = new Vad(); ring = []; utt = []; runActive = false; skip = 0; buf = ""; first = true; spoken = false; turn = null;
    openStream(MC.session(), false);
    heard.textContent = ""; said.textContent = ""; setState("listening");
    $("chat-status").textContent = "Mode Live actif · parle naturellement, interromps-moi quand tu veux";
  }
  // Flux de la session. Mission Control tourne la session au premier envoi après une longue inactivité (4 h, ou la frontière
  // quotidienne) : la réponse arrive alors sur la NOUVELLE session. Le flux ouvert au début de l'appel écoutait l'ancienne,
  // donc aucune voix de tout l'appel. On suit la session renvoyée par /api/chat (adopt : le tour en cours n'est pas un reste à ignorer).
  let esSid = "", adopt = false;
  function openStream(sid, follow) {
    try { es && es.close(); } catch (_) {}
    esSid = sid; adopt = !!follow;
    es = new EventSource("/api/stream?id=" + encodeURIComponent(sid));
    es.onmessage = ev => { try { const d = JSON.parse(ev.data); if (adopt && d.type === "snapshot") { adopt = false; runActive = !!d.running; return; } onStream(d); } catch (_) {} };
  }
  function followSession(s) { if (on && typeof s === "string" && s && s !== esSid) openStream(s, true); }
  function teardown() {
    on = false; gen++; stopSpeech();
    try { es && es.close(); } catch (_) {} es = null; esSid = ""; adopt = false;
    try { proc && (proc.onaudioprocess = null, proc.disconnect()); src && src.disconnect(); } catch (_) {}
    try { stream && stream.getTracks().forEach(t => t.stop()); } catch (_) {}
    if (native.on) { native.on = false; try { window.AndroidLiveMic.stop(); } catch (_) {} }
    muted = false; if (call) { try { call.end(); } catch (_) {} }
    try { ctx && ctx.close(); } catch (_) {}
    ctx = stream = proc = src = null; utt = []; ring = []; queue = [];
    bar.hidden = true; btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false");
  }
  function stop(msg) { teardown(); setState("idle"); try { $("chat-status").textContent = msg || "Mode Live terminé · la conversation reste dans le fil"; MC.refresh().catch(() => {}); } catch (_) {} }

  // --- Live rapide (voie A, Realtime) : réglage ⚡ désactivé par défaut ; toute panne → voie B ci-dessus ---
  const fastBtn = $("livefast");
  let fast = { available: false, enabled: false }, rtOn = false;
  const FAIL_TEXT = { insufficient_quota: "quota Realtime épuisé", unauthorized: "jeton refusé", cooldown: "en pause après une erreur", disabled: "réglage désactivé",
    no_token: "jeton absent", token_expired: "jeton expiré", timeout: "délai dépassé", webrtc: "connexion WebRTC perdue", closed: "connexion fermée", network: "réseau" };
  function paintFast() { if (!fastBtn) return; fastBtn.hidden = !fast.available; fastBtn.classList.toggle("on", fast.enabled); fastBtn.setAttribute("aria-pressed", fast.enabled ? "true" : "false"); }
  const rtUi = { state: (s, t) => { if (rtOn) { bar.hidden = false; setState(s, t); } }, heard: t => { heard.textContent = t; }, said: t => { said.textContent = t; } };
  function rtDown() { rtOn = false; bar.hidden = true; btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false"); }
  async function startFast() {
    rtOn = true; if (mute) mute.hidden = true; bar.hidden = false; heard.textContent = ""; said.textContent = ""; btn.classList.add("on"); btn.setAttribute("aria-pressed", "true");
    setState("listening", "Connexion Live rapide…");
    const t0 = clock();
    const r = await MCLiveRT.start({ session: () => MC.session(), ui: rtUi, timings, onFail: why => fallbackToB(why) });
    if (r.ok) { timings.push({ mode: "A", connect: clock() - t0 }); $("chat-status").textContent = "Live rapide actif · parle naturellement, interromps-moi quand tu veux"; return true; }
    rtDown(); notifyFallback(r.reason); return false;
  }
  function notifyFallback(why) { const m = "Live rapide indisponible (" + (FAIL_TEXT[why] || String(why).slice(0, 40)) + ") · mode standard"; $("chat-status").textContent = m; timings.push({ mode: "A", fallback: String(why).slice(0, 60) }); return m; }
  async function fallbackToB(why) { rtDown(); const m = notifyFallback(why); await startB(); if (on) $("chat-status").textContent = m; }
  async function start() {
    if (on || rtOn) return;
    if (!window.MC || !MC.session()) { $("chat-status").textContent = "Conversation non chargée"; return; }
    let note = "";
    if (fast.available && fast.enabled && window.MCLiveRT) { if (await startFast()) return; note = $("chat-status").textContent; }
    await startB();
    if (note && on) $("chat-status").textContent = note;
  }
  function stopAll(msg) { if (rtOn) { MCLiveRT.stop(); rtDown(); setState("idle"); try { $("chat-status").textContent = msg || "Mode Live terminé · la conversation reste dans le fil"; MC.refresh().catch(() => {}); } catch (_) {} } else stop(msg); }
  if (mute) mute.addEventListener("click", () => { if (on) setMuted(!muted); });
  if (fastBtn) fastBtn.addEventListener("click", e => {
    e.preventDefault(); const want = !fast.enabled;
    fetch("/api/live/fast", { method: "POST", headers: H, body: JSON.stringify({ enabled: want }) }).then(r => r.json()).then(d => {
      if (typeof d.enabled === "boolean") { fast = { available: !!d.available, enabled: d.enabled }; paintFast(); }
      $("chat-status").textContent = fast.enabled ? "Live rapide activé (OpenAI Realtime · repli automatique sur le mode standard)" : "Live rapide désactivé · mode standard";
    }).catch(() => {});
  });

  btn.addEventListener("click", e => { e.preventDefault(); (on || rtOn) ? stopAll() : start(); });
  end.addEventListener("click", () => stopAll());
  document.addEventListener("keydown", e => { if ((on || rtOn) && e.key === "Escape") stopAll(); });
  window.addEventListener("pagehide", () => { if (on) teardown(); if (rtOn) { MCLiveRT.stop(); rtOn = false; } });

  window.MCLive = { active: () => on || rtOn, mode: () => (rtOn ? "A" : on ? "B" : ""), fast: () => ({ ...fast }), nativeMic: () => native.on ? native.info : "", playing: () => sources.size, state: () => st, timings: () => timings.slice(), stop: stopAll, start, mute: setMuted, muted: () => muted, appCall: () => !!call,
    _vad: () => ({ floor: vad.floor, thr: vad.threshold() }) };

  // Disponibilité : l'icône n'existe que si le serveur propose le Live.
  fetch("/api/me", { headers: H }).then(r => r.json()).then(m => { btn.hidden = !m.live; const f = m.live_fast || {}; fast = { available: !!f.available, enabled: !!f.enabled }; paintFast(); }).catch(() => { btn.hidden = true; });
})();
