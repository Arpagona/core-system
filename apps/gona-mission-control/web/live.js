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

// ---- Voix de GONA côté téléphone : niveau, intelligibilité, anti-écrêtage ----------------------------------------------
// Estelle (Pocket TTS) sort à ≈ −19 dBFS RMS pour des crêtes à ≈ −8 dBFS : ≈ 7 dB de marge inutilisée. Sur un petit haut-parleur,
// cela s'entend « faible » même volume à fond. Chaque phrase est donc : filtrée (coupe-bas 110 Hz : un haut-parleur de téléphone ne
// rend rien dessous et ces graves mangent la marge ; léger renfort de présence 2,8 kHz pour les consonnes), amenée au niveau cible
// (RMS des parties actives), puis plafonnée par un limiteur doux (jamais de coupure franche). Appli Android seulement :
// le web et l'iMac gardent la voix telle quelle. Le volume système n'est jamais touché.
//   rms/plafond en dBFS ; maxGain borne la hausse (on n'amplifie pas un souffle) ; écouteur : niveau bas, crête ≤ −8 dBFS.
const VOICE_PROFILES = {
  speaker: { rms: -13, ceil: -1, maxGain: 15, presence: 3 },
  earpiece: { rms: -22, ceil: -8, maxGain: 10, presence: 1.5 },
  media: { rms: -19, ceil: -3, maxGain: 8, presence: 1.5 },   // casque / Bluetooth : niveau modéré
};
function biquad(x, b0, b1, b2, a1, a2) {
  const y = new Float32Array(x.length); let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  for (let i = 0; i < x.length; i++) { const v = x[i], o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; y[i] = o; x2 = x1; x1 = v; y2 = y1; y1 = o; }
  return y;
}
function highpass(x, sr, fc) {   // Butterworth 2e ordre (RBJ)
  const w = 2 * Math.PI * fc / sr, c = Math.cos(w), al = Math.sin(w) / (2 * Math.SQRT1_2), a0 = 1 + al;
  return biquad(x, (1 + c) / 2 / a0, -(1 + c) / a0, (1 + c) / 2 / a0, -2 * c / a0, (1 - al) / a0);
}
function peaking(x, sr, fc, q, db) {   // cloche (RBJ)
  const A = Math.pow(10, db / 40), w = 2 * Math.PI * fc / sr, c = Math.cos(w), al = Math.sin(w) / (2 * q), a0 = 1 + al / A;
  return biquad(x, (1 + al * A) / a0, -2 * c / a0, (1 - al * A) / a0, -2 * c / a0, (1 - al / A) / a0);
}
const dB = v => 20 * Math.log10(Math.max(v, 1e-9));
function levelOf(x) {   // crête et RMS des parties actives (> −45 dBFS : on ignore les silences)
  let pk = 0, s = 0, n = 0; const gate = Math.pow(10, -45 / 20);
  for (let i = 0; i < x.length; i++) { const a = Math.abs(x[i]); if (a > pk) pk = a; if (a > gate) { s += x[i] * x[i]; n++; } }
  return { peak: dB(pk), rms: n ? dB(Math.sqrt(s / n)) : -120 };
}
function softLimit(v, knee, ceil) {   // identité sous le genou, puis tanh jusqu'au plafond : continu, monotone, jamais au-dessus
  const a = Math.abs(v); if (a <= knee) return v;
  const o = knee + (ceil - knee) * Math.tanh((a - knee) / (ceil - knee));
  return v < 0 ? -o : o;
}
// x : Float32 mono [-1, 1] → { out, stats:{inRms,inPeak,outRms,outPeak,gainDb,limited} } (limited = part des échantillons touchés par le limiteur)
function shapeVoice(x, sr, profile) {
  const P = typeof profile === "string" ? VOICE_PROFILES[profile] : profile;
  if (!P || !x.length) return { out: x, stats: null };
  const before = levelOf(x);
  let y = highpass(x, sr, 110);
  if (P.presence) y = peaking(y, sr, 2800, 0.9, P.presence);
  const mid = levelOf(y);
  const gainDb = Math.max(-12, Math.min(P.maxGain, P.rms - mid.rms)), g = Math.pow(10, gainDb / 20);
  const ceil = Math.pow(10, P.ceil / 20), knee = ceil * 0.72, fade = Math.min(Math.round(sr * 0.006), y.length >> 1);
  let lim = 0; const out = new Float32Array(y.length);
  for (let i = 0; i < y.length; i++) {
    let v = y[i] * g; if (!Number.isFinite(v)) v = 0;
    if (Math.abs(v) > knee) lim++;
    v = softLimit(v, knee, ceil);
    if (i < fade) v *= i / fade; else if (i >= y.length - fade) v *= (y.length - 1 - i) / fade;   // 6 ms : pas de claquement au début ni à la fin
    out[i] = v;
  }
  const after = levelOf(out);
  return { out, stats: { inRms: before.rms, inPeak: before.peak, outRms: after.rms, outPeak: after.peak, gainDb, limited: lim / y.length } };
}
// Float32 → PCM16 little-endian en base64 (pont AndroidLiveSpeaker.play).
function floatToB64(x) {
  const n = x.length, b = new Uint8Array(n * 2);
  for (let i = 0; i < n; i++) { let v = Math.round(Math.max(-1, Math.min(1, x[i])) * 32767); b[2 * i] = v & 255; b[2 * i + 1] = (v >> 8) & 255; }
  let s = ""; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  return typeof btoa === "function" ? btoa(s) : Buffer.from(b).toString("base64");
}
// Sortie audio (JSON de l'appli) → profil de niveau.
const profileFor = mode => (mode === "earpiece" ? "earpiece" : mode === "speaker" ? "speaker" : "media");

// Enveloppe de la SORTIE uniquement. À défaut de visèmes, la mâchoire suit
// l'énergie sur 20 ms. Le niveau ne permet pas de reconnaître les phonèmes.
function ouvertureVoix(pcm, debut = 0, fin = pcm.length) {
  if (debut < 0 || debut >= fin) return 0;
  let energie = 0;
  for (let i = debut; i < fin; i++) energie += pcm[i] * pcm[i];
  const rms = Math.sqrt(energie / (fin - debut));
  return Number.isFinite(rms) ? Math.min(1, Math.max(0, (rms - 0.006) * 6)) : 0;
}

function ouverturePhrase(pcm, hz, secondes) {
  const i = Math.floor(secondes * hz);
  return ouvertureVoix(pcm, i, Math.min(pcm.length, i + Math.round(hz * 0.02)));
}

function etatVoix(etat, ouverture) {
  if (ouverture > 0) return "parole";
  return ["transcribing", "thinking", "speaking"].includes(etat) ? "reflexion" : "écoute";
}

// Phrase honnête quand une autorisation attend une réponse (fichier protégé, commande dangereuse) : jamais de silence.
function controlPhrase(prompt) {
  const p = prompt || {};
  const why = String(p.description || p.command || "").replace(/\s+/g, " ").trim().slice(0, 140);
  return "J’ai besoin de ton accord pour une action" + (why ? " : " + why : "") + ". Réponds dans le fil : Autoriser ou Refuser.";
}

// Phrase honnête quand le tour travaille encore : on dit la vérité (on attend), on n'invente aucune action.
function waitPhrase(pendingControl) {
  return pendingControl ? "J’attends ton accord dans le fil pour continuer." : "Je travaille encore, je n’ai pas encore la réponse.";
}
if (typeof module !== "undefined") module.exports = { cleanForSpeech, splitSentences, encodeWav, Vad, b64ToFloat, VOICE_PROFILES, shapeVoice, levelOf, floatToB64, profileFor, softLimit, controlPhrase, waitPhrase };

// ---- Interface ---------------------------------------------------------------------------------------
if (typeof document !== "undefined") (() => {
  const $ = id => document.getElementById(id);
  const btn = $("livebtn"); if (!btn) return;
  const mute = $("live-mute"), call = window.AndroidLiveCall && typeof window.AndroidLiveCall.begin === "function" ? window.AndroidLiveCall : null;   // appli Android ≥ v0.15 : le Live est un appel
  if (call) document.documentElement.classList.add("app-call");
  const routeBtn = $("live-route"), routeNote = $("live-route-note");
  const bar = $("live-bar"), dot = $("live-dot"), lab = $("live-state"), heard = $("live-heard"), said = $("live-said"), end = $("live-end"), meter = $("live-meter");
  const H = { "X-Arpagona": "1", "X-Gona": "1", "Content-Type": "application/json" };
  // Trace de lecture côté appareil (sans texte de réponse) : journal serveur « voix-trace » avec l'agent utilisateur, pour corréler voix lue et appareil.
  const liveTrace = m => { try { fetch("/api/voice/trace", { method: "POST", keepalive: true, headers: H, body: JSON.stringify([new Date().toTimeString().slice(0, 8) + " live: " + m]) }).catch(() => {}); } catch (_) {} };
  const RATE = 16000, MAX_UTT_MS = 40000;
  const LABELS = { listening: "Je t’écoute", hearing: "Je t’entends…", transcribing: "Je transcris…", thinking: "Je réfléchis…", speaking: "Je parle · interromps-moi quand tu veux", error: "Erreur" };
  let muted = false;
  let pendingPrompt = null, waitTimer = null, waitCount = 0;
  const WAIT_FIRST_MS = 12000, WAIT_EVERY_MS = 45000, WAIT_MAX_SAY = 5;   // réponse longue : signal honnête à 12 s, puis toutes les 45 s
  let on = false, st = "idle", ctx = null, stream = null, proc = null, src = null, es = null;
  let vad = new Vad(), ring = [], utt = [], uttMs = 0, voicedMs = 0, gen = 0, turn = null, skip = 0, runActive = false;
  let lastVoice = "", turnSaid = "", nextAt = 0, queue = [], pumping = false, spoken = false, resid = 0, acc = 0, nacc = 0;
  const sources = new Map(); // source de lecture → fonction de mesure sur son horloge
  const timings = [];
  // L'identité de l'appel survit au repli A → B. Seule la sortie en cours
  // peut ouvrir la bouche, jamais le VAD, le texte ni l'état UI « speaking ».
  let appel = null, lectureRT = null, trame = null, ouverture = 0;
  // Numéro local à la page, indépendant des identifiants Hermès et des trames audio.
  let tour = 0, consultation = false, demandeLocale = null;
  const lectures = new Set(["read_file", "search", "search_files", "web_search", "web_extract",
    "session_search", "memory_search", "browser_snapshot"]);
  function nouveauTour() {
    tour++;
    consultation = false;
    signalerVoix();
  }
  function consulter(actif) {
    if (consultation === actif) return;
    consultation = actif;
    signalerVoix();
  }
  // Le flux de session peut aussi contenir du chat. Exiger une requête vocale
  // en cours, son début de traitement et un outil de lecture nommé explicitement.
  function autreExecution(requete, d) {
    return requete?.started && d.type !== "writing" &&
      ((d.admission && requete.admission && d.admission !== requete.admission) ||
       (d.generation != null && requete.generation != null && d.generation !== requete.generation));
  }
  function suiviOutil(requete, d) {
    if (!requete) return;
    if (d.type === "writing") {
      requete.started = true;
      requete.admission = d.admission;
      requete.generation = d.generation;
    }
    if (d.type === "error" || d.type === "gap") requete.started = false;
    if (d.type === "control") requete.bloquee = true;
    if (d.type === "control_settled") requete.bloquee = false;
    if (d.type === "tool") {
      consulter(!!requete.started && !requete.bloquee && lectures.has(d.name) &&
        d.admission === requete.admission && d.generation === requete.generation);
    } else if (["tool_done", "complete", "control", "delta", "error", "gap"].includes(d.type)) {
      consulter(false);
    }
  }
  function signalerVoix() {
    const etat = etatVoix(appel ? st : "idle", ouverture);
    // Une attente vocale n'est pas une consultation d'outil. Elle inclut la
    // transcription et la synthèse, mais jamais les silences entre phonèmes.
    const attente = !!appel && (st === "transcribing" || st === "thinking") && !sources.size && !ouverture;
    try { window.MC?.voix?.(!!appel, ouverture, etat, !!appel && consultation, tour, attente); } catch (_) {} // La scène reste facultative.
  }
  function animer() {
    if (trame === null && appel && (sources.size || lectureRT) && window.requestAnimationFrame) trame = requestAnimationFrame(lireSortie);
  }
  function lireSortie() {
    trame = null;
    let cible = 0;
    if (lectureRT) {
      const pcm = lectureRT();
      if (pcm) cible = ouvertureVoix(pcm);
    }
    for (const lire of sources.values()) cible = Math.max(cible, lire());
    const valeur = cible ? Math.round((0.4 * ouverture + 0.6 * cible) * 100) / 100 : 0;
    if (valeur !== ouverture) { ouverture = valeur; signalerVoix(); }
    animer();
  }
  function repos() {
    if (trame !== null) cancelAnimationFrame(trame);
    trame = null;
    lectureRT = null;
    ouverture = 0;
    signalerVoix();
  }
  function finSource(s) {
    if (!sources.delete(s)) return;
    checkDone();
    if (!sources.size) {
      // Après une annonce intermédiaire, le tour peut rester en cours.
      if (on && st === "speaking" && demandeLocale && runActive && !queue.length && !pumping) setState("thinking");
      repos();
    }
  }
  // --- sortie audio de l'appel (appli ≥ v0.19) : haut-parleur ⇄ écouteur ; l'état affiché est celui que l'appli relit auprès d'Android ---
  const spk = window.AndroidLiveSpeaker && typeof window.AndroidLiveSpeaker.play === "function" ? window.AndroidLiveSpeaker : null;
  const hasRoute = !!(call && spk && typeof call.route === "function" && typeof call.setEarpiece === "function");
  let route = { actif: false, mode: "aucun", ecouteur: false, native: false, volume: -1, raison: "" };
  let spkOk = false, spkRate = 0, spkId = 0; const spkEnd = new Map(), levels = [];
  const parseRoute = j => { try { const r = typeof j === "string" ? JSON.parse(j) : j; return r && typeof r === "object" ? r : null; } catch (_) { return null; } };
  const nativeVoice = () => !!(hasRoute && spkOk && route.native);
  // AudioTrack confirme la fin, sans exposer de curseur continu. Estimer
  // seulement la tête de file, puis recaler la suivante sur cette confirmation.
  window.MCLiveSpk = { onEnd(id) {
    const s = spkEnd.get(id); if (!s) return;
    spkEnd.delete(id);
    const suivante = spkEnd.values().next().value;
    if (suivante && suivante.debut === null) suivante.debut = now();
    finSource(s);
  } };
  function couperNatif() {
    for (const s of spkEnd.values()) sources.delete(s);
    spkEnd.clear();
    try { if (spk) spk.stop(); } catch (_) {}
    if (!sources.size) repos();
  }
  function paintRoute() {
    if (!routeBtn) return;
    routeBtn.hidden = !(hasRoute && on);
    if (routeBtn.hidden) { if (routeNote) routeNote.textContent = ""; return; }
    const m = route.mode, ear = m === "earpiece", can = ear || (m === "speaker" && route.ecouteur && spkOk);
    routeBtn.textContent = ear ? "📞 Écouteur" : m === "speaker" ? "🔊 Haut-parleur" : m === "bluetooth" ? "🎧 Bluetooth" : m === "wired" ? "🎧 Casque" : "🔊 Sortie audio…";
    routeBtn.setAttribute("aria-pressed", ear ? "true" : "false");
    routeBtn.disabled = !can;
    routeBtn.classList.toggle("on", ear);
    routeBtn.setAttribute("aria-label", ear ? "Sortie audio : écouteur. Revenir au haut-parleur" : m === "speaker" ? (can ? "Sortie audio : haut-parleur. Passer à l’écouteur" : "Sortie audio : haut-parleur. Écouteur indisponible") : "Sortie audio : " + (m === "bluetooth" ? "Bluetooth" : m === "wired" ? "casque" : "inconnue") + ", non modifiable");
    let note = route.raison || "";
    if (m === "speaker" && !spkOk && route.ecouteur) note = "Écouteur indisponible : lecture native de la voix non démarrée";
    else if (route.volume >= 0 && route.volume < 40 && (m === "speaker" || ear)) note = "Volume d’appel bas (" + route.volume + " %) · monte-le avec les touches du téléphone";
    if (routeNote) routeNote.textContent = note;
  }
  function setRoute(j) {
    const r = parseRoute(j); if (!r) return;
    const was = route.mode; route = { ...route, ...r };
    if (was !== route.mode && on && was !== "aucun") { try { $("chat-status").textContent = route.mode === "earpiece" ? "Écouteur actif · colle le téléphone à l’oreille" : route.mode === "speaker" ? "Haut-parleur actif" : route.mode === "bluetooth" ? "Bluetooth connecté · le son suit l’appareil" : route.mode === "wired" ? "Casque branché · le son suit le casque" : $("chat-status").textContent; } catch (_) {} }
    paintRoute();
  }
  // Au démarrage de l'appel le service Android démarre en différé : on relit la sortie jusqu'à ce qu'il réponde, puis on ouvre la lecture native.
  function initRoute(tries = 0, courant = appel) {
    if (!hasRoute || !on || courant !== appel) return;
    setRoute(call.route());
    if (route.actif) {
      if (route.native && !spkOk && ctx) {
        let r = ""; try { r = String(spk.open(ctx.sampleRate)); } catch (e) { r = "error:js"; }
        spkOk = r === "ok"; spkRate = spkOk ? ctx.sampleRate : 0;
        if (!spkOk) { liveLevel("lecture native indisponible : " + r); if (tries < 8) { paintRoute(); setTimeout(() => initRoute(tries + 1, courant), 250); return; } }
      }
      paintRoute(); return;
    }
    if (tries < 20) setTimeout(() => initRoute(tries + 1, courant), 250);
  }
  const liveLevel = m => { levels.push(m); if (levels.length > 40) levels.shift(); };
  function toggleRoute() {
    if (!hasRoute || !on) return;
    const want = route.mode !== "earpiece";
    let res = null; try { res = parseRoute(call.setEarpiece(want)); } catch (_) {}
    if (!res) { $("chat-status").textContent = "Sortie audio : l’appli n’a pas répondu · état inchangé"; return; }
    if (spkOk && want) { couperNatif(); checkDone(); }
    setRoute(res);
    if (want && route.mode !== "earpiece") $("chat-status").textContent = "Écouteur indisponible" + (route.raison ? " · " + route.raison : "") + " · le son reste sur " + (route.mode === "speaker" ? "le haut-parleur" : route.mode);
    else if (!want && route.mode === "earpiece") $("chat-status").textContent = "Retour au haut-parleur impossible pour l’instant · le son reste sur l’écouteur";
  }

  const now = () => performance.now();
  const clock = () => (window.__liveClock ? window.__liveClock() : now());
  function setState(s, text) {
    st = s; signalerVoix(); if (!bar) return;
    bar.dataset.state = s; lab.textContent = text || (s === "speaking" && lastVoice ? LABELS[s].replace("Je parle", "Je parle · voix " + lastVoice) : LABELS[s]) || s;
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
      // L’envoi peut précéder writing. Son complete doit encore être consommé.
      const interrompre = !!demandeLocale && runActive && !skip;
      if (demandeLocale && !interrompre) { demandeLocale.ignore = true; skip++; }
      demandeLocale = null;
      turn = null;
      consultation = false;
      tour++;
      utt = ring.map(r => r.f); ring = []; uttMs = 0; voicedMs = 0;
      if (st === "speaking" || sources.size || pumping || queue.length || interrompre) bargeIn();
      else setState("hearing");
    }
    if (vad.speaking) {
      utt.push(frame); uttMs += ms; if (rms >= vad.threshold()) voicedMs += ms;
      if (uttMs > MAX_UTT_MS) { vad.speaking = false; finishUtterance(); }
    }
    if (ev2 === "end") finishUtterance();
  }

  // Deux groupes de souffle peuvent se chevaucher côté Whisper. Garder
  // leurs résultats dans l'ordre de capture, jamais après le raccrochage.
  let dictee = null;
  async function finishUtterance() {
    const parts = utt, voiced = voicedMs, tEnd = clock() - vad.hangMs; utt = []; uttMs = 0; voicedMs = 0;
    if (voiced < 300) {
      if (dictee) { setState("transcribing"); return envoyerDictee(dictee); }
      back(); return;
    }   // clic, souffle : ignoré
    let n = 0; for (const p of parts) n += p.length;
    const all = new Int16Array(n); let o = 0; for (const p of parts) { all.set(p, o); o += p.length; }
    const t = { speechEnd: tEnd, vadEnd: clock() }; timings.push(t); turn = t;
    setState("transcribing");
    const lot = dictee ||= { id: gen, parties: [], enCours: 0 };
    const index = lot.parties.push("") - 1;
    lot.enCours++;
    lot.t = t;
    try {
      const r = await fetch("/api/live/stt", { method: "POST", headers: { ...H, "Content-Type": "audio/wav" }, body: encodeWav(all, RATE) });
      const d = await r.json(); if (!r.ok) throw new Error(d.error || "transcription impossible");
      lot.parties[index] = (d.text || "").trim();
    } catch (e) { lot.erreur = true; }
    t.stt = clock();
    lot.enCours--;
    return envoyerDictee(lot);
  }
  async function envoyerDictee(lot) {
    if (!on || lot !== dictee || lot.enCours || vad.speaking) return;
    dictee = null;
    const { id, t } = lot;
    if (gen !== id) return;
    turn = t;
    if (lot.erreur) {
      setState("error", "Transcription incomplète · répète ta demande");
      setTimeout(() => { if (turn === t && st === "error") back(); }, 1500);
      return;
    }
    let text = lot.parties.filter(Boolean).join(" ");
    if (!text) { back(); return; }   // bruit sans parole
    if (text.startsWith("/")) text = "(dicté) " + text;   // jamais une commande par la voix
    // Un nouvel envoi remplace le reste de la voix du tour précédent (encore en file ou en cours de lecture) :
    // sinon elle relance l'état « speaking » et la parole suivante croit interrompre GONA (arrêt du tour, 21/12/2026).
    stopSpeech();
    heard.textContent = "Toi : " + text; said.textContent = "";
    t.text = text; setState("thinking");
    turn = t; spoken = false; buf = ""; first = true; sinceTool = true; t.id = id; turnSaid = "";
    const appelEnvoi = appel;
    const submission = "imac-mc-live-" + crypto.randomUUID();
    const demande = demandeLocale = { submission, bloquee: !!pendingPrompt };
    try {
      const r = await fetch("/api/chat", { method: "POST", headers: H, body: JSON.stringify({ id: MC.session(), text, submission_id: submission, live: true }) });
      const d = await r.json(); if (!r.ok || d.ok === false) throw new Error(d.error || "envoi refusé");
      if (!on || turn !== t || demandeLocale !== demande) return;
      t.sent = clock(); followSession(d.session); armWait();
      demande.sid = d.session || esSid;
      setTimeout(() => verifierReponse(demande), 3500);
    } catch (e) {
      if (on && demande.ignore && skip && appelEnvoi === appel) skip--;
      if (on && demandeLocale === demande) {
        demandeLocale = null; consulter(false);
        setState("error", "Envoi impossible : " + String(e.message || e).slice(0, 60));
        setTimeout(() => { if (turn === t && st === "error") back(); }, 2000);
      }
      return;
    }
    try { MC.refresh().catch(() => {}); } catch (_) {}
  }

  // Couper / rouvrir le micro sans raccrocher (bouton de l'écran d'appel, notification Android, appel GSM).
  function setMuted(m) {
    m = !!m; if (m === muted) return; muted = m;
    if (muted) { vad.speaking = false; utt = []; ring = []; uttMs = 0; voicedMs = 0; if (dictee) envoyerDictee(dictee); else if (on && st === "hearing") setState(runActive ? "thinking" : (sources.size ? "speaking" : "listening")); }
    if (mute) { mute.setAttribute("aria-pressed", muted ? "true" : "false"); mute.textContent = muted ? "🔇 Micro coupé" : "🎙 Couper le micro"; mute.classList.toggle("on", muted); }
    if (call) { try { call.muted(muted); } catch (_) {} }
    try { $("chat-status").textContent = muted ? "Micro coupé · GONA ne t’entend plus" : "Micro rouvert · parle naturellement"; } catch (_) {}
  }

  function back() { if (!on) return; vad.speaking = false; if (!sources.size && !queue.length && !runActive) setState("listening"); else if (st === "hearing" || st === "transcribing") setState(runActive ? "thinking" : (sources.size ? "speaking" : "listening")); }

  // --- barge-in ---
  function bargeIn() {
    const t = clock(), was = sources.size;
    stopSpeech(); clearWait();
    const wasRun = runActive;
    if (runActive && !skip) { skip++; runActive = false; fetch("/api/live/interrupt", { method: "POST", headers: H, body: JSON.stringify({ id: MC.session() }) }).catch(() => {}); }
    timings.push({ bargeIn: t, wasPlaying: was, afterStop: sources.size, interrupted: wasRun });
    setState("hearing");
  }
  function stopSpeech() {
    gen++; queue = []; pumping = false; buf = ""; first = true;
    for (const s of sources.keys()) { try { s.onended = null; s.stop?.(); } catch (_) {} }
    sources.clear(); nextAt = 0;
    if (spkEnd.size || spkOk) couperNatif();
    else repos();
  }

  // --- flux de l'agent (même session que le chat) ---
  let buf = "", first = true, sinceTool = true;
  // Le SSE est rapide mais non durable. Relire uniquement la soumission
  // courante si sa fin a été perdue. Jamais de second POST, même après panne.
  async function verifierReponse(req) {
    if (!on || demandeLocale !== req || !req.sid || req.verification) return;
    req.verification = true;
    try {
      const r = await fetch("/api/channel/reply?id=" + encodeURIComponent(req.sid) +
        "&submission=" + encodeURIComponent(req.submission), {cache: "no-store"});
      const d = await r.json();
      if (r.ok && on && demandeLocale === req && d.state === "ready" && d.detail) {
        liveTrace("fin de tour récupérée");
        req.reprise = true;
        onStream({ type: "complete", submission: req.submission, text: d.voice_reply || "",
          status: d.detail === "done" && d.voice_reply ? "complete" : d.detail === "cancelled" ? "interrupted" : "error" });
      }
    } catch (_) { /* la prochaine lecture est idempotente */ }
    finally {
      req.verification = false;
      if (on && demandeLocale === req) setTimeout(() => verifierReponse(req), 3500);
    }
  }
  function onStream(d) {
    if (!on) return;
    if (d.type === "snapshot") {
      consulter(false);
      if (demandeLocale) {
        // Après reconnexion le premier delta peut être le préfixe entier.
        // Attendre la réponse finale plutôt que lire ce préfixe deux fois.
        demandeLocale.reprise = true;
      } else {
        skip = d.running ? 1 : 0;
        runActive = !!d.running;
      }
      if (Array.isArray(d.prompts) && d.prompts.length && !pendingPrompt) { pendingPrompt = d.prompts[0]; armWait(); }
      return;
    }
    if (demandeLocale && d.submission && ["writing", "delta", "complete"].includes(d.type)) {
      if (d.submission !== demandeLocale.submission) return;
      skip = 0;
    }
    if (skip > 0 && d.type !== "control" && d.type !== "control_settled") {
      if (d.type === "complete") { skip--; runActive = false; clearWait(); }
      return;
    }
    if (autreExecution(demandeLocale, d)) return;
    suiviOutil(demandeLocale, d);
    if (d.type === "control") {   // autorisation demandée (fichier protégé, commande dangereuse) : dite, jamais silencieuse
      pendingPrompt = d.prompt || {};
      setState("thinking", "Accord demandé dans le fil");
      liveTrace("autorisation demandée dans le fil");
      announce(controlPhrase(d.prompt));
      armWait();
      return;
    }
    if (d.type === "control_settled") {
      pendingPrompt = null;
      if (d.text) announce(d.text);
      if (st === "thinking" && !runActive) setState("listening");
      return;
    }
    if (d.type === "writing") { runActive = true; if (turn && turn.sent && !waitTimer) armWait(); return; }
    if (!demandeLocale && d.type !== "complete") return;
    if (d.type === "delta") {
      if (demandeLocale.reprise) return;
      if (!turn.firstDelta) turn.firstDelta = clock();
      sinceTool = true; buf += d.text || ""; flushBuf(false);
    } else if (d.type === "tool") {
      sinceTool = false; flushBuf(true);   // texte annoncé avant un outil (« je regarde… ») : lu tout de suite
      if (st === "thinking") lab.textContent = "J’utilise un outil · " + (d.name || "").slice(0, 24);
    } else if (d.type === "complete") {
      runActive = false; pendingPrompt = null; clearWait();
      if (!demandeLocale) { checkDone(); return; }
      const reprise = demandeLocale.reprise;
      demandeLocale = null;
      if (d.status === "interrupted" || d.status === "error") {
        buf = "";
        if (d.status === "error") announce("Je n’ai pas pu traiter cette demande. Tu peux reprendre la parole.");
        checkDone(); return;
      }
      if (reprise || (!buf.trim() && !turnSaid)) { buf = ""; sinceTool = false; }
      if (!sinceTool && !buf.trim() && d.text) {
        // Réponse finale « entière » : ne jamais relire ce qui a déjà été dit pendant ce tour (une seule voix par réponse).
        const norm = x => (x || "").replace(/\s+/g, " ").trim(), full = norm(d.text), had = norm(turnSaid);
        if (!had) buf = d.text;
        else if (full.startsWith(had) && full.length > had.length) buf = full.slice(had.length);
        else if (!had.includes(full) && !full.includes(had.slice(0, 40))) buf = d.text;
        liveTrace("fin de tour : " + (buf ? "reste lu " + buf.length + " car." : "rien à relire (déjà dit)"));
      }   // réponse finale arrivée sans flux (après un outil) : on la lit en entier
      flushBuf(true);
      if (turn) turn.complete = clock();
      checkDone();
    }
  }
  // --- signal d'attente honnête : le Live dit qu'il attend (et pourquoi), jamais le silence -------------------------
  function clearWait() { if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; } waitCount = 0; }
  function armWait() { if (waitTimer) { clearTimeout(waitTimer); waitTimer = null; } if (on && turn && turn.sent) waitTimer = setTimeout(waitTick, WAIT_FIRST_MS); }
  function waitTick() {
    waitTimer = null; if (!on) return;
    const busy = !!(turn && turn.sent) && (runActive || !!pendingPrompt);
    if (busy && !sources.size && !queue.length && !pumping) {
      setState("thinking", pendingPrompt ? "J’attends ton accord dans le fil" : "GONA travaille encore…");
      if (waitCount < WAIT_MAX_SAY) {   // 5 signaux au plus (~3 min) : on informe sans harceler
        waitCount++;
        liveTrace(pendingPrompt ? "attente d’une autorisation" : "attente : réponse longue");
        announce(waitPhrase(pendingPrompt));
      }
    }
    if (busy) waitTimer = setTimeout(waitTick, WAIT_EVERY_MS);
  }
  // Phrase d'état dite à voix haute, hors réponse d'agent : ne touche pas turnSaid (anti-doublon de lecture).
  function announce(text) { if (!on || !text) return; liveTrace("annonce : " + String(text).length + " car."); enqueue(text, true); }
  function flushBuf(final) {
    const r = splitSentences(buf, final, first); buf = r.rest;
    for (const s of r.sentences) enqueue(s);
  }
  function enqueue(text, aside) {
    if (!text || !String(text).trim()) return;
    if (aside) said.textContent = "GONA : " + text;   // phrase d'état : jamais comptée comme la réponse du tour
    else {
      first = false; spoken = true; turnSaid += (turnSaid ? " " : "") + text;
      said.textContent = "GONA : " + (said.textContent ? said.textContent.replace(/^GONA : /, "") + " " : "") + text;
    }
    const g = gen;
    const p = fetch("/api/live/tts", { method: "POST", headers: H, body: JSON.stringify({ text }) })
      .then(r => { if (!r.ok) throw new Error("tts " + r.status); return r.arrayBuffer(); })
      .then(b => {
        if (!on || g !== gen) return null;
        try {
          const sr = new DataView(b).getUint32(24, true);
          lastVoice = sr === 24000 ? "Estelle" : sr === 22050 ? "de repli" : sr + " Hz";
          liveTrace("tts " + (sr === 24000 ? "Estelle" : sr === 22050 ? "repli Piper" : "voix " + sr) + " · " + sr + " Hz · " + text.length + " car.");
        } catch (_) {}
        return ctx.decodeAudioData(b);
      })
      .catch(() => { if (on && g === gen) voiceFailed(text); return null; });
    queue.push({ p, g, text }); pump();
  }
  // Voix en échec (synthèse ou décodage) : jamais un silence — le texte reste affiché et un message visible le dit.
  function voiceFailed(text) {
    liveTrace("voix en échec · texte affiché dans le fil");
    try { said.textContent = "GONA : " + text; $("chat-status").textContent = "Voix indisponible · la réponse est écrite dans le fil"; } catch (_) {}
  }
  async function pump() {
    if (pumping) return; pumping = true;
    const generation = gen;
    try {
      while (queue.length && on && generation === gen) {
        const it = queue.shift(); let buffer = await it.p;
        if (it.g !== gen || !on || !buffer) continue;   // coupé par un barge-in, ou synthèse échouée
        // Appli Android : niveau et anti-écrêtage propres à la sortie ; web et iMac : voix inchangée.
        let shaped = null;
        if (hasRoute) {
          try {
            const r = shapeVoice(buffer.getChannelData(0), buffer.sampleRate, profileFor(route.mode));
            if (r.stats) {
              shaped = r.out; liveLevel(route.mode + " : " + r.stats.inRms.toFixed(1) + " → " + r.stats.outRms.toFixed(1) + " dBFS RMS · crête " + r.stats.inPeak.toFixed(1) + " → " + r.stats.outPeak.toFixed(1) + " · limiteur " + (r.stats.limited * 100).toFixed(2) + " %");
            }
          } catch (_) { shaped = null; }
        }
        if (shaped && nativeVoice()) {
          if (spkRate !== buffer.sampleRate) { let o = ""; try { o = String(spk.open(buffer.sampleRate)); } catch (_) { o = "error:js"; } if (o === "ok") spkRate = buffer.sampleRate; else { spkOk = false; paintRoute(); } }
          if (spkOk) {
            const id = ++spkId, s = { debut: null };
            let r = ""; try { r = String(spk.play(id, floatToB64(shaped))); } catch (_) { r = "error:js"; }
            if (r === "ok") {
              if (!spkEnd.size) s.debut = now();
              spkEnd.set(id, s);
              sources.set(s, () => s.debut === null || route.volume === 0 ? 0 :
                ouverturePhrase(shaped, buffer.sampleRate, (now() - s.debut) / 1000));
              animer();
              if (turn && !turn.firstAudio) turn.firstAudio = clock();
              if (st !== "hearing" && st !== "transcribing") setState("speaking");
              continue;
            }
            spkOk = false; paintRoute();   // lecture native en échec : repli franc sur le son de la page, écouteur désactivé
          }
        }
        if (shaped) { const nb = ctx.createBuffer(1, shaped.length, buffer.sampleRate); nb.getChannelData(0).set(shaped); buffer = nb; }   // son de la page (casque, Bluetooth, repli) : même niveau mesuré
        const s = ctx.createBufferSource(); s.buffer = buffer; s.connect(ctx.destination);
        const at = Math.max(ctx.currentTime + 0.03, nextAt); s.start(at); nextAt = at + buffer.duration;
        const pcm = buffer.getChannelData(0);
        sources.set(s, () => ctx.state === "running" ? ouverturePhrase(pcm, buffer.sampleRate, ctx.currentTime - at) : 0);
        s.onended = () => finSource(s);
        animer();
        if (turn && !turn.firstAudio) turn.firstAudio = clock() + (at - ctx.currentTime) * 1000;
        if (st !== "hearing" && st !== "transcribing") setState("speaking");
      }
    } finally { if (generation === gen) { pumping = false; checkDone(); } }
  }
  function checkDone() {
    if (!on || st === "hearing" || st === "transcribing") return;
    if (!runActive && !queue.length && !sources.size && !pumping && !buf.trim()) { setState("listening"); }
  }

  // --- démarrage / arrêt ---
  async function startB() {
    if (on) return;
    const courant = appel;
    if (!window.MC || !MC.session()) { $("chat-status").textContent = "Conversation non chargée"; return; }
    const natif = window.AndroidLiveMic && typeof window.AndroidLiveMic.start === "function";
    if (!natif && !navigator.mediaDevices?.getUserMedia) { $("chat-status").textContent = "Micro indisponible dans ce navigateur"; return; }
    on = true; liveTrace("appel démarré (voie B, Estelle)"); if (mute) mute.hidden = false; bar.hidden = false; setState("listening", "Ouverture du micro…");
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      ctx = new AC({ latencyHint: "interactive" });   // créé pendant le geste (autoplay), repris après le micro
      let natifErr = "";
      if (natif) {
        // Appli Android ≥ v0.14 : micro natif en flux (AudioRecord). getUserMedia du WebView échoue (NotReadableError) sur certains téléphones.
        await ctx.resume();
        if (courant !== appel) return;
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
          if (courant !== appel) return;
          try {
            const micro = await navigator.mediaDevices.getUserMedia(c);
            if (courant !== appel) { micro.getTracks().forEach(t => t.stop()); return; }
            stream = micro; break;
          }
          catch (err) {
            if (courant !== appel) return;
            derniere = err;
            if (err && err.name === "NotAllowedError") break;
            await new Promise(r => setTimeout(r, 300));
          }
        }
        if (!stream) throw derniere || new Error("micro indisponible");
        await ctx.resume();
        if (courant !== appel) return;
        src = ctx.createMediaStreamSource(stream);
        proc = ctx.createScriptProcessor(2048, 1, 1); proc.onaudioprocess = onFrame;
        const mute = ctx.createGain(); mute.gain.value = 0;
        src.connect(proc); proc.connect(mute); mute.connect(ctx.destination);
      }
    } catch (e) {
      if (courant !== appel) return;
      teardown();
      $("chat-status").textContent = "Micro refusé ou indisponible · le mode Live n’a pas démarré (" + ((e && e.name) || "?") + (e && e.message ? " : " + String(e.message).slice(0, 80) : "") + (window.AndroidMic ? " · appli" : "") + ")";
      return;
    }
    muted = false; if (mute) { mute.setAttribute("aria-pressed", "false"); mute.textContent = "🎙 Couper le micro"; mute.classList.remove("on"); }
    if (call) { let r = ""; try { r = String(call.begin()); } catch (e) { r = "error:js"; } if (!r.startsWith("ok")) $("chat-status").textContent = "Appel en arrière-plan indisponible (" + r.replace(/^error:/, "") + ") · le Live s’arrête si tu quittes l’appli"; }
    vad = new Vad(); ring = []; utt = []; runActive = false; skip = 0; buf = ""; first = true; spoken = false; turn = null;
    openStream(MC.session(), false);
    initRoute();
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
    const courant = es;
    es.onerror = () => { if (es !== courant) return;
      suiviOutil(demandeLocale, { type: "gap" });
      if (demandeLocale) demandeLocale.reprise = true;
    };
    es.onmessage = ev => { if (es !== courant) return; try { const d = JSON.parse(ev.data); if (adopt && d.type === "snapshot") { adopt = false; runActive = !!d.running; return; } onStream(d); } catch (_) {} };
  }
  function followSession(s) { if (on && typeof s === "string" && s && s !== esSid) openStream(s, true); }
  function teardown() {
    dictee = null; demandeLocale = null; consultation = false; appel = null; on = false; turn = null; st = "idle"; stopSpeech(); clearWait(); pendingPrompt = null;
    try { es && es.close(); } catch (_) {} es = null; esSid = ""; adopt = false;
    try { proc && (proc.onaudioprocess = null, proc.disconnect()); src && src.disconnect(); } catch (_) {}
    try { stream && stream.getTracks().forEach(t => t.stop()); } catch (_) {}
    if (native.on) { native.on = false; try { window.AndroidLiveMic.stop(); } catch (_) {} }
    muted = false; if (call) { try { call.end(); } catch (_) {} }
    spkOk = false; spkRate = 0; spkEnd.clear(); route = { actif: false, mode: "aucun", ecouteur: false, native: false, volume: -1, raison: "" }; paintRoute();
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
  const rtUi = {
    nouveauTour, suiviOutil, autreExecution,
    state: (s, t) => { if (rtOn) { bar.hidden = false; setState(s, t); } },
    heard: t => { heard.textContent = t; }, said: t => { said.textContent = t; },
    output(lire) {
      if (!rtOn) return;
      if (!lire) { repos(); return; }
      lectureRT = lire; animer();
    }
  };
  function rtDown() {
    consultation = false; rtOn = false; repos(); bar.hidden = true;
    btn.classList.remove("on"); btn.setAttribute("aria-pressed", "false");
  }
  async function startFast(courant) {
    rtOn = true; if (mute) mute.hidden = true; bar.hidden = false; heard.textContent = ""; said.textContent = ""; btn.classList.add("on"); btn.setAttribute("aria-pressed", "true");
    setState("listening", "Connexion Live rapide…");
    const t0 = clock();
    let r;
    try {
      r = await MCLiveRT.start({ session: () => MC.session(), ui: rtUi, timings, onFail: why => {
        if (appel === courant && rtOn) startLocal(why);
      } });
    } catch (_) {
      if (appel !== courant || !rtOn) return;
      MCLiveRT.stop();
      return startLocal("webrtc");
    }
    if (appel !== courant || !rtOn) return;
    if (r.reason === "denied") { stopAll("Micro refusé · le mode Live n’a pas démarré"); return; }
    if (!r.ok) return startLocal(r.reason);
    timings.push({ mode: "A", connect: clock() - t0 });
    $("chat-status").textContent = "Live rapide actif · parle naturellement, interromps-moi quand tu veux";
  }
  function notifyFallback(why) { const m = "Live rapide indisponible (" + (FAIL_TEXT[why] || String(why).slice(0, 40)) + ") · mode standard"; $("chat-status").textContent = m; timings.push({ mode: "A", fallback: String(why).slice(0, 60) }); return m; }
  async function startLocal(why) {
    const courant = appel;
    if (rtOn) rtDown();
    const note = why && notifyFallback(why);
    try { await startB(); }
    catch (_) { if (courant === appel) stop("Le mode Live n’a pas démarré"); }
    if (courant !== appel) return;
    if (!on) { appel = null; st = "idle"; repos(); }
    else if (note) $("chat-status").textContent = note;
  }
  async function start() {
    if (appel) return;
    if (!window.MC || !MC.session()) { $("chat-status").textContent = "Conversation non chargée"; return; }
    try { window.MCVoice?.stopAll?.(); } catch (_) {}
    appel = {};
    st = "listening";
    nouveauTour();
    if (fast.available && fast.enabled && window.MCLiveRT) return startFast(appel);
    return startLocal();
  }
  function stopRT() { appel = null; MCLiveRT.stop(); rtDown(); setState("idle"); }
  function stopAll(msg) { if (rtOn) { stopRT(); try { $("chat-status").textContent = msg || "Mode Live terminé · la conversation reste dans le fil"; MC.refresh().catch(() => {}); } catch (_) {} } else stop(msg); }
  if (mute) mute.addEventListener("click", () => { if (on) setMuted(!muted); });
  if (routeBtn) routeBtn.addEventListener("click", toggleRoute);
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
  window.addEventListener("pagehide", () => { if (on) teardown(); if (rtOn) stopRT(); });

  window.MCLive = { active: () => !!appel, mode: () => (rtOn ? "A" : on ? "B" : ""), fast: () => ({ ...fast }), nativeMic: () => native.on ? native.info : "", playing: () => sources.size, state: () => st, timings: () => timings.slice(), stop: stopAll, start, mute: setMuted, muted: () => muted, appCall: () => !!call, route: setRoute, routeState: () => ({ ...route, voixNative: nativeVoice() }), levels: () => levels.slice(),
    _vad: () => ({ floor: vad.floor, thr: vad.threshold() }) };

  // Disponibilité : l'icône n'existe que si le serveur propose le Live.
  fetch("/api/me", { headers: H }).then(r => r.json()).then(m => { btn.hidden = !m.live; const f = m.live_fast || {}; fast = { available: !!f.available, enabled: !!f.enabled }; paintFast(); }).catch(() => { btn.hidden = true; });
})();

// Tests synthétiques autonomes : node web/live.js
// Jamais lancés dans la page ni lors d'un require() par les autres bancs.
if (typeof module !== "undefined" && typeof require === "function" && require.main === module) {
  const test = require("node:test"), assert = require("node:assert/strict");
  test("Sunset · lecture programmée, pause et reprise sur le PCM sortant", () => {
    const pcm = new Float32Array(1600).fill(0.1);
    pcm.fill(0, 480, 1120);
    const a = ms => ouverturePhrase(pcm, 16000, (ms - 30) / 1000);
    assert.equal(a(29), 0);
    assert.ok(a(30) > 0);
    assert.equal(a(70), 0);
    assert.ok(a(105) > 0);
    assert.equal(a(130), 0);
  });
  test("Sunset · silence, souffle, valeurs invalides et saturation", () => {
    for (const niveau of [0, 0.001, NaN, Infinity]) assert.equal(ouvertureVoix([niveau]), 0);
    assert.equal(ouvertureVoix([]), 0);
    assert.equal(ouvertureVoix([-1, 1]), 1);
  });
  test("Sunset · ni le micro ni l'annonce de lecture ne déclenchent la parole", () => {
    assert.equal(etatVoix("hearing", 0), "écoute");
    assert.equal(etatVoix("thinking", 0), "reflexion");
    assert.equal(etatVoix("speaking", 0), "reflexion");
    assert.equal(etatVoix("speaking", 0.4), "parole");
  });
}
