"use strict";
// Live rapide (voie A) — Realtime OpenAI en WebRTC, derrière le réglage ⚡ (désactivé par défaut).
// Le serveur garde le jeton Codex et la clé éphémère : le navigateur n'envoie que son SDP à /api/live/rt/offer.
// Le modèle vocal n'a qu'un outil, delegate_to_hermes : la demande part dans la MÊME session Hermes que le chat
// (/api/chat, live:true), la réponse revient par le flux SSE puis est dite par la voix Realtime.
// Toute erreur (quota, 401, 4xx/5xx, WebRTC, délai) rend la main à live.js, qui bascule sur la voie B locale.

// ---- Fonctions pures (testées sous node) ------------------------------------------------------------
// Erreurs Realtime sans gravité (annulation d'une réponse déjà finie, tampon vide) : l'appel continue.
const BENIGN = /cancel|no_active|not_active|already_has_active|commit_empty|buffer_empty/i;

// Raison de repli portée par un événement Realtime, sinon null.
function fallbackReason(ev) {
  if (!ev || typeof ev !== "object") return null;
  if (ev.type === "error") {
    const e = ev.error || {};
    return String(e.code || e.type || "error").slice(0, 60);
  }
  if (ev.type === "response.done" && ev.response && ev.response.status === "failed") {
    const e = (ev.response.status_details || {}).error || {};
    return String(e.code || e.type || "failed").slice(0, 60);
  }
  return null;
}

// Appels d'outils d'une réponse : [{ call_id, name, args }].
function functionCalls(response) {
  const out = [];
  for (const it of (response && response.output) || []) {
    if (!it || it.type !== "function_call") continue;
    let args = {}; try { args = JSON.parse(it.arguments || "{}"); } catch (_) {}
    out.push({ call_id: it.call_id, name: it.name, args: args && typeof args === "object" ? args : {} });
  }
  return out;
}

// Texte dit à voix haute par une réponse (transcription audio).
function assistantText(response) {
  const parts = [];
  for (const it of (response && response.output) || [])
    for (const c of it.content || []) { const t = c.transcript || c.text; if (t) parts.push(t); }
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

// Texte rendu au modèle vocal : sans markdown, code, liens ni fichiers joints, borné.
function forModel(t) {
  return String(t || "").replace(/```[\s\S]*?```/g, " ").replace(/MEDIA:\S+/g, " ").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " ").replace(/[*_`#>|~]+/g, "").replace(/\s+/g, " ").trim().slice(0, 1500);
}

// Promesse d'action sans outil : « je viens de lancer la vérification », « je te tiens au courant »… (constaté le 26/12/2026 :
// la voix a annoncé une vérification lancée en réponse à « Mhm. » sans appeler delegate_to_hermes). Une telle réponse est un mensonge.
const PROMISE_CLAIM = /\b(?:je (?:viens de |ai )?(?:lanc[ée]|v[ée]rifi[ée]|cherch[ée]|regard[ée]|enqu[êe]t[ée])|je (?:vais |suis en train de )(?:v[ée]rifier|chercher|lancer|regarder|enqu[êe]ter|faire)|j'ai (?:bien )?(?:re[çc]u|compris).{0,20}je (?:v[ée]rifie|regarde|lance)|je (?:v[ée]rifie|regarde|cherche|lance|m'en occupe)\b|je te (?:tiens au courant|pr[ée]viens|dis d[èe]s que|recontacte))/i;
function promiseClaim(text) { return PROMISE_CLAIM.test(String(text || "")); }

if (typeof module !== "undefined") module.exports = { BENIGN, fallbackReason, functionCalls, assistantText, forModel, promiseClaim };

// ---- Session WebRTC -----------------------------------------------------------------------------------
if (typeof window !== "undefined") (() => {
  const H = { "X-Arpagona": "1", "X-Gona": "1", "Content-Type": "application/json" };
  const OPEN_TIMEOUT_MS = 12000, TOOL_TIMEOUT_MS = 180000, SILENCE_MS = 500;
  let o = null, active = false, pc = null, dc = null, stream = null, audio = null, es = null, turn = null;
  let users = new Map(), said = "", tool = null, lastDone = 0, discTimer = null;
  const clock = () => (window.__liveClock ? window.__liveClock() : performance.now());

  function send(obj) { try { if (dc && dc.readyState === "open") { dc.send(JSON.stringify(obj)); return true; } } catch (_) {} return false; }

  function cleanup() {
    active = false; clearTimeout(discTimer);
    try { es && es.close(); } catch (_) {} es = null;
    try { dc && (dc.onmessage = dc.onclose = dc.onerror = null, dc.close()); } catch (_) {} dc = null;
    try { pc && (pc.onconnectionstatechange = null, pc.ontrack = null, pc.close()); } catch (_) {} pc = null;
    try { stream && stream.getTracks().forEach(t => t.stop()); } catch (_) {} stream = null;
    try { if (audio) { audio.pause(); audio.srcObject = null; } } catch (_) {} audio = null;
    users = new Map(); said = ""; tool = null; turn = null; promiseGuard = 0;
  }
  function fail(reason) { if (!active) return; const cb = o && o.onFail; cleanup(); if (cb) cb(reason); }

  async function start(opts) {
    o = opts; active = true;
    try { audio = new Audio(); audio.autoplay = true; } catch (_) {}
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (_) { cleanup(); return { ok: false, reason: "mic" }; }
    try {
      pc = new RTCPeerConnection();
      pc.ontrack = e => { if (audio) audio.srcObject = e.streams[0]; };
      pc.onconnectionstatechange = () => {
        const s = pc && pc.connectionState;
        if (s === "failed") fail("webrtc");
        else if (s === "disconnected") { clearTimeout(discTimer); discTimer = setTimeout(() => { if (pc && pc.connectionState !== "connected") fail("webrtc"); }, 4000); }
      };
      stream.getTracks().forEach(t => pc.addTrack(t, stream));
      dc = pc.createDataChannel("oai-events");
      const opened = new Promise(res => { dc.onopen = () => res(true); });
      dc.onmessage = ev => { try { onEvent(JSON.parse(ev.data)); } catch (_) {} };
      dc.onclose = () => fail("closed");
      await pc.setLocalDescription(await pc.createOffer());
      const r = await fetch("/api/live/rt/offer", { method: "POST", headers: H, body: JSON.stringify({ sdp: pc.localDescription.sdp }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.sdp) { cleanup(); return { ok: false, reason: d.reason || ("http_" + r.status) }; }
      await pc.setRemoteDescription({ type: "answer", sdp: d.sdp });
      const up = await Promise.race([opened, new Promise(res => setTimeout(() => res(false), OPEN_TIMEOUT_MS))]);
      if (!up) { cleanup(); return { ok: false, reason: "timeout" }; }
    } catch (e) { cleanup(); return { ok: false, reason: "webrtc" }; }
    es = new EventSource("/api/stream?id=" + encodeURIComponent(o.session()));
    es.onmessage = ev => { try { onStream(JSON.parse(ev.data)); } catch (_) {} };
    o.ui.state("listening", "Je t’écoute · Live rapide");
    return { ok: true };
  }

  function stop() { cleanup(); }

  // --- événements Realtime ---
  function newTurn() { turn = { mode: "A", speechStart: clock() }; o.timings.push(turn); return turn; }
  function onEvent(ev) {
    if (!active) return;
    if (window.__rtLog && ev.type !== "response.output_audio_transcript.delta") window.__rtLog.push(ev);   // banc de test
    const why = fallbackReason(ev);
    if (why && !BENIGN.test(why)) return fail(why);   // quota, 401, 4xx/5xx, réponse en échec : voie B
    switch (ev.type) {
      case "input_audio_buffer.speech_started": {
        newTurn(); promiseGuard = 0; if (playing) { turn.bargeIn = clock(); turn.wasPlaying = 1; playing = false; }
        o.ui.state("hearing"); break;
      }
      case "input_audio_buffer.speech_stopped":
        if (!turn) newTurn();
        turn.speechEnd = clock() - SILENCE_MS; o.ui.state("thinking", "Je réfléchis…"); said = ""; break;
      case "conversation.item.input_audio_transcription.completed":
        if (ev.transcript && ev.transcript.trim()) {
          users.set(ev.item_id, ev.transcript.trim()); o.ui.heard("Toi : " + ev.transcript.trim()); o.ui.said("");
          if (turn) { turn.text = (turn.text ? turn.text + " " : "") + ev.transcript.trim(); turn.stt = clock(); }
        }
        break;
      case "response.created": if (said && !/\s$/.test(said)) said += " "; break;
      case "response.output_audio_transcript.delta": said += ev.delta || ""; o.ui.said("GONA : " + said); break;
      case "output_audio_buffer.started":
        playing = true; if (turn) { if (!turn.firstAudio) turn.firstAudio = clock(); if (turn.toolEnd && !turn.answerAudio) turn.answerAudio = clock(); }
        o.ui.state("speaking", "Je parle · interromps-moi quand tu veux"); break;
      case "output_audio_buffer.stopped": case "output_audio_buffer.cleared":
        playing = false; if (!tool) o.ui.state("listening", "Je t’écoute · Live rapide"); break;
      case "response.done": onResponseDone(ev.response || {}); break;
    }
  }
  let playing = false, promiseGuard = 0;

  function onResponseDone(resp) {
    const calls = functionCalls(resp);
    if (calls.length) { for (const c of calls) if (c.name === "delegate_to_hermes") delegate(c); return; }
    if (resp.status === "cancelled") return;
    // échange direct (politesse) : le fil et la session Hermes doivent le connaître
    const u = [...users.values()].join(" "), a = assistantText(resp);
    users = new Map();
    if (a && promiseClaim(a)) {   // action annoncée sans appeler l'outil = mensonge : corrigé à voix haute, jamais écrit dans le fil
      if (!promiseGuard) { promiseGuard = 1; fixPromise(); }
      return;
    }
    if (u && a) fetch("/api/live/rt/transcript", { method: "POST", headers: H, body: JSON.stringify({ id: o.session(), user: u, assistant: a, key: String(resp.id || Date.now()).replace(/[^A-Za-z0-9_.-]/g, "") }) })
      .then(() => { try { window.MC && MC.refresh().catch(() => {}); } catch (_) {} }).catch(() => {});
  }

  // Correction immédiate d'une promesse sans action : une seule fois par parole (jamais de boucle).
  function fixPromise() {
    o.ui.state("thinking", "Je corrige…");
    const text = tool
      ? "[Système] Hermes travaille encore sur la demande précédente. La réponse qui vient d'être dite a annoncé une action sans appeler d'outil : c'était faux. Dis-le en une phrase honnête : rien de nouveau n'a été lancé, le travail précédent continue. Ne promets aucun rappel."
      : "[Système] La réponse qui vient d'être dite a annoncé une action sans appeler d'outil : c'était faux. Corrige-le à voix haute en une phrase honnête, sans rien inventer et sans promettre de rappel.";
    send({ type: "conversation.item.create", item: { type: "message", role: "system", content: [{ type: "input_text", text }] } });
    send({ type: "response.create" });
  }

  async function delegate(call) {
    const t = turn || newTurn(); t.toolStart = clock();
    o.ui.state("thinking", "J’interroge Hermes…");
    // la transcription exacte de la parole (Whisper-class) vaut mieux que la reformulation du modèle vocal
    for (let i = 0; i < 15 && !users.size; i++) await new Promise(r => setTimeout(r, 100));
    let text = ([...users.values()].join(" ") || String(call.args.request || "")).trim();
    users = new Map();
    if (!text) text = "(demande vocale vide)";
    if (text.startsWith("/")) text = "(dicté) " + text;
    const sub = "imac-mc-liveA-" + crypto.randomUUID();
    let output;
    try {
      const done = new Promise(res => { tool = { res, sub }; setTimeout(() => res({ text: "", status: "timeout" }), TOOL_TIMEOUT_MS); });
      const r = await fetch("/api/chat", { method: "POST", headers: H, body: JSON.stringify({ id: o.session(), text, submission_id: sub, live: true }) });
      const d = await r.json().catch(() => ({})); if (!r.ok || d.ok === false) throw new Error(d.error || "envoi refusé");
      t.sent = clock();
      try { window.MC && MC.refresh().catch(() => {}); } catch (_) {}
      const res = await done;
      output = res.status === "error" || res.status === "timeout" || !res.text ? { error: "Hermes n’a pas pu répondre." } : { reply: forModel(res.text) };
    } catch (e) { output = { error: "Hermes est indisponible : " + String(e.message || e).slice(0, 80) }; }
    tool = null; t.toolEnd = clock();
    if (!active) return;
    send({ type: "conversation.item.create", item: { type: "function_call_output", call_id: call.call_id, output: JSON.stringify(output) } });
    send({ type: "response.create" });
  }

  function onStream(d) {
    if (!tool) return;
    if (d.type === "tool") o.ui.state("thinking", "J’utilise un outil · " + String(d.name || "").slice(0, 24));
    else if (d.type === "complete") { const r = tool.res; tool = null; r({ text: d.text || "", status: d.status || "complete" }); }
  }

  window.MCLiveRT = { start, stop, active: () => active, _event: ev => onEvent(ev) };   // _event : banc de test (injection d'une erreur Realtime en cours d'appel)
})();
