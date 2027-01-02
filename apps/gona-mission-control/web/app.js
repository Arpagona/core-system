// Appli Android : la WebView est déjà décalée sous la barre d'état (MainActivity) ; la feuille de style ne compte pas l'encoche une seconde fois.
if (window.AndroidMic || window.AndroidLiveCall || window.AndroidLiveMic) document.documentElement.classList.add("in-app");
// Contexte non sécurisé (http://10.68.100.1) : crypto.randomUUID n'existe pas, l'envoi échouait en silence.
if (!crypto.randomUUID) crypto.randomUUID = () => ([1e7]+-1e3+-4e3+-8e3+-1e11).replace(/[018]/g, c => (c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16));
"use strict";
addEventListener("offline",()=>{const l=document.querySelector(".live"); if(l) l.textContent="● Hors ligne";});
addEventListener("online",()=>{const l=document.querySelector(".live"); if(l) l.textContent="● En ligne"; if($("app-view") && $("app-view").dataset.view==="reports") loadReports(true);});
const $ = (id) => document.getElementById(id);
const HEADERS = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1" };
const cmdBubbles = [];
const attached = [];
function paintAttached() {
  const l = $("attach-list"); if(!l) return; l.replaceChildren();
  attached.forEach((f, i) => { const c = node("button", (f.kind === "image" ? "🖼 " : "📄 ") + f.name + " ✕", "btn ghost"); c.type = "button"; c.onclick = () => { attached.splice(i, 1); paintAttached(); }; l.append(c); });
}
const CMDKEY = "mc_cmd_bubbles";
// /status et /model : encarts éphémères (commande + résultat). Visibles 8 s après la réponse, puis retirés du fil ;
// jamais enregistrés ni restaurés (l'historique de la conversation n'est pas touché : ce sont des notes locales).
const EPHEMERAL_CMD = /^\/(status|model)(\s|$)/i, EPHEMERAL_MS = 8000;
const isEphemeralCmd = t => EPHEMERAL_CMD.test(String(t == null ? "" : t).trim());
function setHold(box, why) {   // suspend le retrait (sélecteur ouvert, changement en cours, confirmation attendue)
  if(!box || !box.dataset) return;
  if(why) { box.dataset.hold = why; if(box._eph) box._eph.pause(); }
  else { delete box.dataset.hold; if(box._eph) box._eph.arm(); }
}
function dismissBubble(b) {
  const i = cmdBubbles.indexOf(b); if(i >= 0) cmdBubbles.splice(i, 1);
  const log = $("log");
  if(!b.isConnected || !log) { b.remove(); return; }
  const lr = log.getBoundingClientRect(), br = b.getBoundingClientRect();
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 4;
  const above = br.bottom <= lr.top, hidden = br.height === 0 || br.top >= lr.bottom;
  const drop = () => {
    const before = log.scrollHeight, top = log.scrollTop;
    log.style.overflowAnchor = "none"; b.remove();
    if(atBottom) log.scrollTop = log.scrollHeight;
    else if(above) log.scrollTop = Math.max(0, top - (before - log.scrollHeight));
    requestAnimationFrame(() => { log.style.overflowAnchor = ""; });
  };
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if(above || hidden || still) { drop(); return; }
  // Repli doux : la hauteur se referme, aucune case vide ne reste.
  const cs = getComputedStyle(b);
  b.style.boxSizing = "border-box"; b.style.overflow = "hidden"; b.style.height = br.height + "px";
  b.style.transition = "height .18s ease, opacity .18s ease, margin .18s ease, padding .18s ease, border-width .18s ease";
  requestAnimationFrame(() => { b.style.height = "0"; b.style.opacity = "0"; b.style.marginTop = "0"; b.style.marginBottom = "0";
    b.style.paddingTop = "0"; b.style.paddingBottom = "0"; b.style.borderWidth = "0"; });
  let fin = false; const end = () => { if(fin) return; fin = true; drop(); };
  b.addEventListener("transitionend", e => { if(e.propertyName === "height") end(); });
  setTimeout(end, 320);
}
function makeEphemeral(b) {
  b.dataset.eph = "1";
  let timer = null, over = false, focus = false;
  const held = () => over || focus || !!b.dataset.hold;
  const pause = () => { clearTimeout(timer); timer = null; };
  const arm = () => { pause(); if(!held()) timer = setTimeout(() => { if(!held()) dismissBubble(b); }, EPHEMERAL_MS); };
  b._eph = { arm, pause };
  b.addEventListener("pointerenter", () => { over = true; pause(); });
  b.addEventListener("pointerleave", () => { over = false; arm(); });
  b.addEventListener("pointerdown", () => { over = true; pause(); });
  b.addEventListener("focusin", () => { focus = true; pause(); });
  b.addEventListener("focusout", () => { setTimeout(() => { focus = b.contains(document.activeElement); arm(); }, 0); });
  return arm;
}
const stopInfo = text => /^Interruption demandée sur le tour en cours(?: \(même mécanisme que \/stop dans Telegram\))?\.$/.test(String(text).trim());
let stopTimer;
function showStopInfo(message) {
  const toast = $("stop-info");
  clearTimeout(stopTimer);
  toast.textContent = message || "Interruption demandée sur le tour en cours.";
  toast.classList.add("shown");
  stopTimer = setTimeout(() => toast.classList.remove("shown"), 5000);
}
function saveBubbles() {
  try { sessionStorage.setItem(CMDKEY, JSON.stringify(cmdBubbles.filter(b => !b.dataset.eph).map(b => { const c = b.cloneNode(true); c.querySelectorAll("button,input,select").forEach(x => x.remove()); return c.innerHTML; }))); } catch(e) {}
}
function restoreBubbles() {
  try {
    let dropped = false;
    for(const h of JSON.parse(sessionStorage.getItem(CMDKEY) || "[]")) {
      const b = document.createElement("div"); b.className = "msg system cmd"; b.innerHTML = h;
      const head = b.querySelector("small");   // anciens encarts /status et /model : retirés dès le chargement
      if(head && (isEphemeralCmd(head.textContent) || (head.textContent.trim() === "/stop" && !b.querySelector("pre")?.textContent.startsWith("⚠")))) { dropped = true; continue; }
      cmdBubbles.push(b);
    }
    if(dropped) sessionStorage.setItem(CMDKEY, JSON.stringify(cmdBubbles.map(b => b.innerHTML)));
  } catch(e) {}
}
restoreBubbles();
let busy = false, session = null, snapshot = null, missionFilter = "", lastMessages = null;
let stream = null, streamTimer = null, lastToolLine = null, commands = [], menuItems = [], menuIndex = 0;
let lastStreamSign = Date.now(), lastBusyOn = 0;
const PENDING = "arpagona-alpha-pending";
const escapeHtml = text => String(text == null ? "" : text).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = text => typeof renderMarkdown === "function" ? renderMarkdown(text) : escapeHtml(text);
// Accès pour voice.js (bouton micro) : session courante, messages, rafraîchissement.
window.MC = Object.assign(window.MC || {}, {
  session: () => session, messages: () => lastMessages || [],
  refresh: () => loadConversation(), busy: () => busy
});
async function api(path, body) {
  let res;
  try { res = await fetch(path, body === undefined ? {} : {method:"POST",headers:HEADERS,body:JSON.stringify(body)}); }
  catch(e) { throw new Error(navigator.onLine ? "Serveur injoignable · nouvel essai automatique" : "Hors ligne · reconnexion automatique…"); }
  // Une page d'erreur HTML (proxy, tunnel coupé) ne doit pas afficher « Unexpected token < ».
  const data = await res.json().catch(() => ({ error: res.status >= 500 ? "Serveur momentanément indisponible (" + res.status + ")" : "Réponse illisible (" + res.status + ")" }));
  if(res.status===401) show("login");
  if(!res.ok){ const err = new Error(data.error || "Source indisponible"); err.code = data.code || ""; err.status = res.status; throw err; }
  return data;
}

function show(view) {
  $("login-view").hidden = view !== "login";
  $("app-view").hidden = view !== "app";
  $("who").hidden = view !== "app";
  document.body.classList.toggle("app-on", view === "app");   // refonte 03/12 : bandeau en colonne à droite une fois connecté
}

function stamp(ts) {
  if(!ts) return "";
  const d = new Date(ts * 1000), now = new Date();
  const hm = d.toLocaleTimeString("fr-FR", {hour:"2-digit", minute:"2-digit"});
  return d.toDateString() === now.toDateString() ? hm : d.toLocaleDateString("fr-FR", {day:"2-digit", month:"2-digit"}) + " " + hm;
}
const chatLog = $("log");
const chatBottom = $("chat-bottom");
function nearBottom() {
  return chatLog.scrollHeight - chatLog.scrollTop - chatLog.clientHeight < 100;
}
function updateJump() { chatBottom.hidden = nearBottom(); }
chatLog.addEventListener("scroll", updateJump, { passive: true });
new ResizeObserver(updateJump).observe(chatLog);
new MutationObserver(updateJump).observe(chatLog, {childList: true});
chatBottom.onclick = () => chatLog.scrollTo({top: chatLog.scrollHeight,
  behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
for(const suggestion of document.querySelectorAll(".chat-start button")) {
  suggestion.onclick = () => {
    const field = $("text");
    if(!field.value.trim()) field.value = suggestion.textContent + " : ";
    field.dispatchEvent(new Event("input", {bubbles:true}));
    field.focus();
  };
}
function appendToChat(el) {
  const follow = nearBottom() || el.classList.contains("user");
  chatLog.append(el);
  if(follow) chatLog.scrollTop = chatLog.scrollHeight;
}
const chatMenu = $("chat-menu");
if(chatMenu) chatMenu.onclick = () => {
  if(matchMedia("(max-width:1000px)").matches) { $("nav-toggle")?.click(); return; }
  const first = document.querySelector("#nav .tab:not([hidden])");
  if(first) { first.focus({preventScroll:true}); first.scrollIntoView({block:"nearest"}); }
};
function updateDelivery() {
  const users = [...chatLog.querySelectorAll(".msg.user")];
  users.forEach(el => { el.classList.remove("last-user"); el.removeAttribute("data-receipt"); });
  const last = users.at(-1);
  if(!last || last.classList.contains("failed")) return;
  last.classList.add("last-user");
  const after = [...chatLog.children].filter(el => last.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
  const seen = after.some(el => el.classList.contains("assistant") && !el.classList.contains("streaming") && !el.classList.contains("failed") && el.textContent.trim());
  last.dataset.receipt = seen ? "Vu" : "Envoyé";
}
function addMessage(role, text, status, extra, ts) {
  const el = document.createElement("div");
  el.className = "msg " + role + (status === "failed" || status === "error" ? " failed" : "") + (extra ? " " + extra : "");
  if(role === "assistant" || role === "system") el.innerHTML = fmt(text);
  else el.textContent = text;
  if(ts && (role === "user" || role === "assistant")) { const t = document.createElement("time"); t.className = "msg-time"; t.textContent = stamp(ts); el.appendChild(t); }
  appendToChat(el); updateDelivery();
  return el;
}
// Règle « À toi » (24/12/2026) : les questions à Thibaud vivent uniquement dans l'onglet « À toi ».
// Ce raccourci y conduit (lot QCM) sans jamais afficher la question ailleurs.
function ouvrirAtoi() {
  if(window.MCOpen && window.MCOpen({view: "pdca", item: "qcm"})) return;
  openView("pdca");
  setTimeout(() => { const el = document.querySelector("#atoi-qcm"); if(el) el.scrollIntoView({block: "start"}); }, 700);
}
// Arrivée d'une réponse (Sillage) : fondu + 6 px en 180 ms, texte lisible tout de suite (pas de machine à écrire).
// Seulement pour un message vraiment nouveau, jamais pour l'historique rechargé ni après un flux déjà vu écrire.
function arrive(el) {
  if(!el || (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
  el.classList.add("msg-arrive"); setTimeout(() => el.classList.remove("msg-arrive"), 400);
}
let renduCount = -1;


// Compte rendu d'un travail de fond (carte Kanban, délégation, tâche planifiée) : carte distincte d'une réponse de GONA.
function addNotice(m) {
  const ref = m.ref || {}, el = document.createElement("div");
  el.className = "msg notice " + (ref.state || "");
  el.dataset.source = ref.type || "";
  const body = document.createElement("div"); body.className = "notice-body"; body.innerHTML = fmt(m.text || "");
  el.appendChild(body);
  if(ref.type === "kanban" && ref.task) {
    if(ref.jalon) {   // jalon d'une tâche : la fiche dit où ça en est, ce qui s'est passé et ce qui suit
      const f = node("button", "Ouvrir la fiche", "btn primary notice-fiche"); f.type = "button";
      f.onclick = () => (window.Tasks && window.Tasks.openFiche ? window.Tasks.openFiche(ref.task) : openCard(ref.task)); el.appendChild(f);
    }
    if(ref.atoi) {   // la question n'est jamais recopiée dans le fil : un lien vers « À toi » seulement
      const a = node("button", "Ouvrir À toi", "btn primary notice-atoi"); a.type = "button";
      a.onclick = ouvrirAtoi; el.appendChild(a);
    }
    const b = node("button", "Ouvrir la carte", "btn ghost notice-open"); b.type = "button";
    b.onclick = () => openCard(ref.task); el.appendChild(b);
  }
  if(ref.type === "relance") {
    const b = node("button", "Ouvrir Relances", "btn ghost notice-open"); b.type = "button";
    b.onclick = () => openView("relances"); el.appendChild(b);
  }
  if(window.Tasks && ref.task && (ref.type === "kanban" || ref.type === "checkpoint")) Tasks.noticeButtons(el, ref);
  if(m.ts) { const t = document.createElement("time"); t.className = "msg-time"; t.textContent = stamp(m.ts); el.appendChild(t); }
  appendToChat(el);
  return el;
}

// Lecture automatique (25/11) : toute nouvelle réponse finale de GONA est lue si 🔊 est actif,
// quel que soit le chemin d'arrivée (flux, vérification du fil, Telegram). Pas de relecture de l'historique.
let spokenKey = null;
const norm = t => (t||"").replace(/\s+/g," ").trim().slice(0,80);
function autoSpeak() {
  try {
    const a = [...(lastMessages||[])].reverse().find(m=>m.role==="assistant" && (m.text||m.content||"").trim());
    const key = a ? (a.ts||"")+"|"+norm(a.text||a.content) : "";
    const V = window.MCVoice;
    if(spokenKey === null) {   // premier chargement : l'historique est marqué « déjà lu »
      spokenKey = key;
      if(V) (lastMessages||[]).forEach(m => m.role==="assistant" && V.seen(m.text||m.content||""));
      return;
    }
    if(!a || key === spokenKey) return;
    if(stream && stream.active) { if(V && V.trace) V.trace("auto: flux actif, attente"); return; }   // réponse encore en cours d'écriture
    spokenKey = key;
    if(V && V.trace) V.trace("auto: nouvelle réponse, voix " + (V.enabled() ? "on" : "off") + ", visible=" + document.visibilityState);
    if(!V || !V.enabled()) { if(V && V.flush) V.flush(); return; }
    V.say(a.text||a.content);                     // file + anti-doublon côté voix
  } catch(e) {}
}
async function loadConversation(force) {
  if(!session) return;
  const data = await api("/api/channel/messages?id="+encodeURIComponent(session));
  data.messages = (data.messages || []).filter(m => m.role !== "assistant" || !stopInfo(m.text || m.content));
  lastMessages = data.messages || [];
  autoSpeak();
  if(stream && stream.active && !force) return;
  const sig=JSON.stringify(data.messages);
  if($("log").dataset.signature===sig) return;
  const previousTop = nearBottom() ? null : chatLog.scrollTop;
  $("log").replaceChildren();
  const fresh = renduCount >= 0 && Date.now() - lastStreamSign > 20000;   // 1er rendu = historique ; flux récent = déjà vu
  const prevCount = renduCount; renduCount = (data.messages || []).length;
  for(const [i, m] of (data.messages || []).entries()) {
    if(m.role==="notice") addNotice(m);
    else { const el = addMessage(m.role==="user"?"user":"assistant",m.text || m.content || "","",null,m.ts);
      if(fresh && i >= prevCount && m.role !== "user") arrive(el);
      if(m.submission) el.dataset.submission = m.submission;
      if(m.origin === "telegram") el.append(node("small", "📱 envoyé depuis Telegram", "msg-note"));
      if(m.ref && m.ref.type === "reply") el.append(node("small", "↪ réponse à la tâche " + m.ref.task, "msg-note"));
      if(m.reply_report && m.reply_report.title) el.append(node("small", "↪ Réponse au compte rendu « " + m.reply_report.title + " »" + (m.reply_report.date ? " · " + m.reply_report.date : ""), "msg-note")); }
  }
  for(const b of cmdBubbles) $("log").append(b);
  $("log").dataset.signature=sig;
  if(window.Tasks) Tasks.paint();
  chatLog.scrollTop = previousTop ?? chatLog.scrollHeight;
}
async function pollReply() {
  const saved=sessionStorage.getItem(PENDING); if(!saved) return;
  const p=JSON.parse(saved);
  let r;
  try { r=await api("/api/channel/reply?id="+encodeURIComponent(p.id)+"&submission="+encodeURIComponent(p.submission_id)); }
  catch(e) {
    if(/Session (Telegram )?active/.test(e.message)) {
      sessionStorage.removeItem(PENDING);
      if(!$("text").value) $("text").value=p.text||"";
      setBusy(false,"La conversation a changé : message non envoyé, renvoie-le.");
      await syncSession();
      return;
    }
    throw e;
  }
  await loadConversation();
  // Repli alpha (20/11) : quand l'agent est occupé, le gateway met le message en file et perd son submission_id.
  // On retrouve alors l'envoi par son texte (message utilisateur identique postérieur à l'envoi).
  if(r.state==="waiting" && Array.isArray(lastMessages)) {
    const t0=(p.t||0)/1000-30;
    const i=lastMessages.findIndex(m=>m.role==="user" && (m.text||m.content||"").trim()===(p.text||"").trim() && (!m.ts || m.ts>=t0));
    if(i>=0) {
      const done=lastMessages.slice(i+1).some(m=>m.role==="assistant");
      const other=lastMessages.slice(i+1).some(m=>m.role==="user");
      r.state = done ? (other?"ambiguous":"ready") : "working";
    }
  }
  // Garde-fou alpha (20/11) : un envoi jamais arrivé dans le fil (waiting) ou une attente sans fin ne bloque plus le chat.
  const age=Date.now()-(p.t||0);
  const api_mode = window.MC_BACKEND === "api";
  if((r.state==="waiting" && age>120000) || (r.state==="working" && age>(api_mode ? 4*3600000 : 900000))) {
    sessionStorage.removeItem(PENDING);
    if(r.state==="waiting" && !$("text").value) $("text").value=p.text||"";
    setBusy(false, r.state==="waiting" ? "Message non arrivé dans le fil : vérifie puis renvoie-le." : "Réponse longue : elle s’affichera dans le fil.");
    return;
  }
  if(["ready","ambiguous"].includes(r.state)) {
    sessionStorage.removeItem(PENDING);
    // Voix : lue par autoSpeak() (chemin unique) au chargement du fil.
    setBusy(false,r.state==="ambiguous"?"Une autre intervention est intervenue ; consulte le fil.":"");
  } else if(!(stream && stream.active)) setBusy(true,"GONA travaille…"+(window.MC_BACKEND==="api"?"":" · même fil que Telegram"));
}
// Envoi toujours possible, même quand GONA travaille : le serveur ajoute le message au tour en cours
// (comme Telegram) ou le met en file. Seul un envoi déjà en vol bloque le bouton (anti double clic).
let sending = false, lastFailed = null;
function setBusy(on, label) {
  const changed = busy !== !!on;
  busy = on;
  if(on) $("view-chat").removeAttribute("data-error");
  if(changed && window.Tasks && Tasks.repaintSpirit) Tasks.repaintSpirit();
  $("send").disabled = sending || (!$("text").value.trim() && !attached.length);
  $("stop").hidden = !on;
  $("chat-status").textContent = label || "";
}

function closeStream() {
  if(stream && stream.es) stream.es.close();
  stream = null;
  if(streamTimer) { clearTimeout(streamTimer); streamTimer = null; }
}

function scheduleStream(delay) {
  if(streamTimer) clearTimeout(streamTimer);
  streamTimer = setTimeout(() => { streamTimer = null; if(session) startStream(); }, delay || 1500);
}

function startStream() {
  if(!session || !window.EventSource) return;
  closeStream();
  const es = new EventSource("/api/stream?id=" + encodeURIComponent(session));
  stream = { es, active: false, bubble: null, raw: "", tool: null, queued: false };
  es.onmessage = ev => {
    if(!stream || stream.es !== es) return;
    let data;
    try { data = JSON.parse(ev.data); } catch(e) { return; }
    handleStream(data);
  };
  es.onerror = () => {
    if(!stream || stream.es !== es) return;
    if(es.readyState === EventSource.CLOSED) {
      closeStream();
      $("chat-status").textContent = "Flux interrompu · actualisation automatique…";
      loadConversation(true).catch(() => {});
      scheduleStream(5000);
    } else {
      $("chat-status").textContent = "Reconnexion au flux…";
    }
  };
}

function streamBubble() {
  if(!stream) return null;
  if(!stream.bubble) {
    stream.bubble = addMessage("assistant", "", null, "streaming");
    stream.raw = "";
  }
  return stream.bubble;
}

function paintStream() {
  if(!stream || !stream.bubble || stream.queued) return;
  stream.queued = true;
  const paint = () => {
    if(!stream) return;
    stream.queued = false;
    if(!stream.bubble) return;
    const bottom = $("log").scrollHeight - $("log").scrollTop - $("log").clientHeight < 120;
    stream.bubble.innerHTML = fmt(stream.raw) + '<span class="caret" aria-hidden="true"></span>';
    if(bottom) $("log").scrollTop = $("log").scrollHeight;
  };
  if(window.requestAnimationFrame) requestAnimationFrame(paint); else setTimeout(paint, 30);
}

function finishStreamBubble() {
  if(!stream || !stream.bubble) return null;
  const el = stream.bubble;
  el.classList.remove("streaming");
  el.innerHTML = fmt(stream.raw);
  updateDelivery();
  return el;
}

function addToolLine(name, preview, failed) {
  const text = (name || "outil") + (preview ? " · " + preview : "");
  const el = node("div", text, "tool-line" + (failed ? " failed" : ""));
  appendToChat(el);
  lastToolLine = el;
  return el;
}

function genericError() { return "Source indisponible ; aucune confirmation d’effet"; }

function controlCard(prompt) {
  const card = node("article", "", "control-card");
  card.dataset.prompt = prompt.prompt_id || "";
  card.dataset.kind = prompt.kind || "";
  card.append(node("small", prompt.kind === "approval" ? "Approbation requise" : "GONA demande une précision"));
  if(prompt.kind === "approval") {
    if(prompt.description) card.append(node("p", prompt.description, "control-question"));
    if(prompt.command) card.append(node("pre", prompt.command, "control-command"));
  } else {
    card.append(node("p", prompt.question || "Ta réponse", "control-question"));
  }
  const row = node("div", "", "control-actions");
  const send = (value) => respondControl(card, prompt, value);
  if(prompt.kind === "approval") {
    const labels = { once: "Autoriser une fois", session: "Autoriser la session", always: "Toujours autoriser", deny: "Refuser" };
    for(const choice of prompt.choices || ["once", "deny"]) {
      const b = node("button", labels[choice] || choice, "btn" + (choice === "deny" ? " danger" : choice === "once" ? " primary" : ""));
      b.onclick = () => send(choice);
      row.append(b);
    }
  } else {
    for(const choice of prompt.choices || []) {
      const b = node("button", choice, "btn");
      b.onclick = () => send(choice);
      row.append(b);
    }
    const input = node("input", "", "control-answer");
    input.placeholder = "Autre réponse…";
    input.maxLength = 4000;
    const b = node("button", "Répondre", "btn primary");
    b.onclick = () => { if(input.value.trim()) send(input.value.trim()); };
    input.onkeydown = ev => { if(ev.key === "Enter") { ev.preventDefault(); b.click(); } };
    row.append(input, b);
  }
  card.append(row);
  if(prompt.timeout_s) {
    const s = Number(prompt.timeout_s);
    if(s > 0) card.append(node("p", "Sans réponse dans " + (s >= 60 ? Math.round(s / 60) + " min" : s + " s") + ", l’action est refusée et GONA continue sans elle.", "hint"));
  }
  $("log").append(card);
  $("log").scrollTop = $("log").scrollHeight;
  return card;
}

async function respondControl(card, prompt, value) {
  card.querySelectorAll("button,input").forEach(el => el.disabled = true);
  try {
    const body = { id: session, kind: prompt.kind, prompt_id: prompt.prompt_id, generation: prompt.generation };
    if(prompt.kind === "approval") body.choice = value; else body.answer = value;
    await api("/api/control/respond", body);
    card.classList.add("resolved");
    card.append(node("p", "Réponse transmise.", "hint"));
  } catch(e) {
    card.querySelectorAll("button,input").forEach(el => el.disabled = false);
    card.append(node("p", e.message || genericError(), "error"));
  }
}

function findControl(promptId) {
  for(const card of document.querySelectorAll(".control-card")) {
    if(card.dataset.prompt === promptId) return card;
  }
  return null;
}

function settleControls(kind, promptId, text) {
  for(const card of document.querySelectorAll(".control-card")) {
    if(card.dataset.kind !== kind) continue;
    if(promptId && card.dataset.prompt !== promptId) continue;
    if(card.classList.contains("resolved")) continue;
    card.classList.add("resolved");
    card.querySelectorAll("button,input").forEach(el => el.disabled = true);
    if(text && !card.querySelector(".control-settled")) card.append(node("p", text, "hint control-settled"));
  }
}

function handleStream(data) {
  lastStreamSign = Date.now();
  if(!stream) return;
  if(data.type === "snapshot") {
    if($("app-view") && $("app-view").dataset.view === "reports") loadReports(true);   // reconnexion : la page bornée se relit (10 entrées)
    for(const p of data.prompts || []) if(!findControl(p.prompt_id)) controlCard(p);
    if(data.running) setBusy(true, "GONA travaille…");
    else if(!(data.prompts || []).length) {
      setBusy(false, "");
      // Reconnexion du flux : si le tour s'est fini pendant la coupure, « complete » n'est jamais arrivé.
      // Sans cette remise à zéro, stream.active reste vrai et le fil ne se redessine plus (figé jusqu'au rechargement).
      if(stream.active) { stream.active = false; loadConversation(true).catch(() => {}); }
    }
    return;
  }
  if(data.type === "writing") {
    stream.active = true; setBusy(true, "GONA écrit…"); streamBubble(); return;
  }
  if(data.type === "delta") {
    stream.active = true; setBusy(true, "GONA écrit…");
    streamBubble();
    stream.raw += data.text || "";
    paintStream();
    return;
  }
  if(data.type === "tool") {
    stream.active = true;
    // Texte intermédiaire (« je vais vérifier… ») : jamais une bulle, une note discrète dans la trace d'outils.
    if(stream.bubble) {
      const interim = (stream.raw || "").replace(/\s+/g, " ").trim();
      stream.bubble.remove();
      if(interim) { const n = node("div", interim.length > 220 ? interim.slice(0, 220) + "…" : interim, "tool-line interim"); $("log").append(n); }
    }
    stream.bubble = null; stream.raw = "";
    addToolLine(data.name, data.preview, false);
    setBusy(true, data.name ? "GONA utilise " + data.name + "…" : "GONA travaille…");
    return;
  }
  if(data.type === "tool_done") {
    if(lastToolLine) {
      lastToolLine.classList.add("done");
      if(data.is_error) lastToolLine.classList.add("failed");
    }
    return;
  }
  if(data.type === "complete") {
    stream.active = false;
    sessionStorage.removeItem(PENDING);
    setBusy(false, "");
    const text = data.text || stream.raw || "";
    $("view-chat").toggleAttribute("data-error", data.status === "error");
    if(data.status !== "error" && stopInfo(text)) {
      stream.bubble?.remove();
      closeStream();
      return showStopInfo();
    }
    if(stream.bubble && text) {
      finishStreamBubble();
      stream.bubble.innerHTML = fmt(text);
      if(data.status === "error") stream.bubble.classList.add("failed");
    } else if(stream.bubble) {
      stream.bubble.remove();
    } else if(text) { const el = addMessage("assistant", text, data.status); if(Date.now() - lastStreamSign > 20000) arrive(el); }
    if(data.warning) addMessage("system", data.warning, "failed");
    // Haut-parleur : lecture immédiate de la réponse finale (anti-doublon avec autoSpeak côté voix).
    if(text && data.status !== "error" && window.MCVoice && window.MCVoice.enabled()) window.MCVoice.say(text);
    closeStream();
    setTimeout(() => loadConversation(true).catch(() => {}), 250);
    return;
  }
  if(data.type === "control") {
    setBusy(true, "Décision attendue…");
    controlCard(data.prompt);
    return;
  }
  if(data.type === "control_settled") {
    settleControls(data.kind, data.prompt_id, data.text || (data.auto ? "Sans réponse : action refusée." : ""));
    return;
  }
  // Statut en direct (« toujours en cours… ») : une ligne d'état, jamais une bulle dans le fil.
  if(data.type === "notice" && data.text) { $("chat-status").textContent = String(data.text).replace(/\s+/g, " ").slice(0, 160); return; }
  // Compte rendu de fond arrivé pendant un tour : ajouté sans toucher à la bulle en cours ; sinon le fil est relu.
  if(data.type === "feed") {
    if(data.ref && data.ref.type === "relance" && typeof Relances !== "undefined") Relances.refreshBadge();   // signal spontané : pastille + message dans le fil
    if(isReportRef(data.ref)) { reportsChanged(); return; }   // compte rendu : onglet dédié, jamais dans le dialogue
    if(stream && stream.active) addNotice({text: data.text, ref: data.ref, ts: Date.now() / 1000});
    else loadConversation(true).catch(() => {});
    return;
  }
  if(data.type === "reports") { reportsChanged(); return; }
  if(data.type === "refresh") { if(!(stream && stream.active)) loadConversation(true).catch(() => {}); return; }   // message arrivé d'une autre interface (Telegram)
  if(data.type === "info" && data.info) { return; }
  if(data.type === "gap") {
    if(stream) stream.active = false;
    closeStream();
    addMessage("system", "Le flux a sauté : le fil vient d’être rechargé.");
    loadConversation(true).catch(() => {});
    scheduleStream(1500);
    return;
  }
  if(data.type === "fatal") {
    if(stream) stream.active = false;
    closeStream();
    setBusy(false, "Flux direct indisponible ; actualisation automatique.");
    loadConversation(true).catch(() => {});
    scheduleStream(15000);
  }
}

// Resynchronise l'id de session (après un /new fait ailleurs, ex. Telegram). Renvoie true si changé.
async function syncSession() {
  const ch = await api("/api/channels").catch(() => null);
  const s = ch && ((ch.channels || []).find(c => !c.thread) || (ch.channels || [])[0] || {}).session;
  if(!s || s === session) return false;
  session = s; sessionStorage.removeItem(PENDING);
  closeStream();
  await loadConversation(true).catch(() => {}); startStream();
  return true;
}
async function start() {
  const res = await fetch("/api/me");
  if (res.status !== 200) { show("login"); return; }
  const me = await res.json();
  const sw = $("switch-atlas");
  if (sw) {  // gona.arpagona.com → atlas.arpagona.com ; sinon même hôte, port voisin (8710 → 8700).
    sw.href = location.hostname.endsWith(".arpagona.com") ? "https://atlas.arpagona.com/"
      : location.protocol + "//" + location.hostname + ":" + (parseInt(location.port || "80", 10) - 10) + "/";
    sw.hidden = false;
  }
  $("who-name").textContent = me.name;
  window.MC_BACKEND = me.backend || "telegram";
  for (const view of ["formation", "memoire", "pilotage", "pdca", "compta", "candidatures", "freelance", "marche", "navigateur", "gonaphone", "atelier"]) {
    const tab = document.querySelector(`.tab[data-view="${view}"]`);
    if (tab) tab.hidden = !me[view]; // Une vue interne n’a pas forcément de bouton.
  }
  { const lien = document.getElementById("settings-telephone-lien"); if (lien) lien.hidden = !me.telephone; } // espace privé Téléphone : lien vers /telephone
  if (me.atlas) {
    // Même hôte, port voisin : 8710 → 8700. La session de 90 jours émise par Atlas reste valable des deux côtés.
    const sw = $("switch-atlas");
    sw.href = location.hostname.endsWith(".arpagona.com") ? "https://atlas.arpagona.com/"
      : location.protocol + "//" + location.hostname + ":" + (parseInt(location.port || "80", 10) - 10) + "/";
    sw.hidden = false;
  }
  show("app");
  const channels = await api("/api/channels");
  session=(channels.channels.find(c=>!c.thread) || channels.channels[0] || {}).session;
  await loadConversation(); await pollReply();
  openView(Navigation.restore(localStorage));
  loadCommands().catch(() => {});
  startStream();
}

async function loadCommands() {
  const data = await api("/api/commands");
  commands = data.commands || [];
}

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("login-error").textContent = "";
  const res = await fetch("/api/login", { method: "POST", headers: HEADERS,
    body: JSON.stringify({ login: $("login").value, password: $("password").value }) });
  if (res.status === 200) { $("password").value = ""; start(); return; }
  const data = await res.json().catch(() => ({}));
  $("login-error").textContent = data.error || "Connexion impossible.";
});

$("logout").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST", headers: HEADERS, body: "{}" });
  closeStream();
  $("log").replaceChildren();
  show("login");
});

$("chat-form").addEventListener("submit",async ev=>{
  ev.preventDefault(); let text=$("text").value.trim();
  if((!text && !attached.length) || !session) return;
  if(text.startsWith("/") && !attached.length) { await runCommand(text); return; }
  if(sending) return;
  if(attached.length) text = ((text || "Voir la pièce jointe.") + "\n\n" + attached.map(x => x.ref).join("\n")).slice(0, 16000);
  // Renvoi du même texte après un échec : même clé, le serveur ne crée jamais de doublon.
  const sid_ = lastFailed && lastFailed.text === text ? lastFailed.submission_id : "imac-mc-"+crypto.randomUUID();
  const rrPending = reportReply && reportReply.key ? reportReply : null;
  const p={id:session,text,submission_id:sid_,t:Date.now()};
  const tgt = window.Tasks && Tasks.target(); if(tgt) p.reply_task = tgt.task;   // reply ciblé : le message va à la carte
  if(!tgt && rrPending) p.reply_report = {key: rrPending.key};   // réponse à un compte rendu : clé vérifiée côté serveur
  const wasBusy = busy;
  sending = true; sessionStorage.setItem(PENDING,JSON.stringify(p)); setBusy(true,"Envoi…");
  window.__mcTypedReply = Date.now(); try { window.MCVoice && window.MCVoice.unlock(); } catch(e) {}
  const echo = addMessage("user", text); echo.dataset.submission = sid_;
  if(rrPending) echo.append(node("small", "↪ Réponse au compte rendu « " + rrPending.title + " »", "msg-note"));
  try { let r; try { r = await api("/api/chat",p); } catch(e) {
          if(!/Session (Telegram )?active/.test(e.message) || !(await syncSession())) throw e;
          p.id=session; sessionStorage.setItem(PENDING,JSON.stringify(p)); r = await api("/api/chat",p); }
        // Rotation automatique (session-lifecycle) : le serveur a ouvert une session neuve avant l'envoi.
        // On la suit sans vider le fil : l'utilisateur ne voit pas de différence.
        if(r && r.session && r.session !== session) {
          session = r.session; p.id = session; sessionStorage.setItem(PENDING,JSON.stringify(p));
          closeStream(); startStream();
        }
        lastFailed = null; sending = false;
        if(r && r.state === "routed") {   // réponse ciblée : transmise à la carte, aucun tour du chat n'est lancé
          $("text").value = ""; attached.length = 0; paintAttached(); sessionStorage.removeItem(PENDING);
          setBusy(!!(stream && stream.active), r.note || "");
          echo.append(node("small", "↪ " + (r.note || "transmis à la tâche"), "msg-note"));
          if(window.Tasks) { Tasks.clearTarget(); Tasks.refresh(); }
          return;
        }
        $("text").value=""; attached.length = 0; paintAttached(); $("send").disabled = true; if(!stream || !stream.es) startStream();
        if(rrPending && reportReply && reportReply.key === rrPending.key) clearReportReply();   // envoi accepté : référence consommée
        // Confirmation visible sous la bulle (la ligne d'état est réécrite par le flux en direct).
        const note = r && r.state === "steered" ? "✓ transmis à GONA pendant son travail" : wasBusy ? "✓ en file : traité juste après" : "";
        if(note) { echo.dataset.note = note; echo.append(node("small", note, "msg-note")); setBusy(true, (stream && stream.active) ? "GONA travaille…" : note); }
        else await pollReply(); }
  catch(e) {
    // Jamais de chat verrouillé : le texte revient dans la zone de saisie, renvoi sans doublon possible.
    sending = false; echo.remove(); lastFailed = p; sessionStorage.removeItem(PENDING);
    if(!$("text").value.trim()) $("text").value = p.text;
    setBusy(!!(stream && stream.active), "⚠ " + e.message + " · ton texte est resté dans la zone : renvoie-le.");
  }
});
// Commandes « / » : réponse affichée comme note de service, jamais envoyée à l'agent.
function modelPicker(box, out) {
  const list = node("div", "", "picker-list");
  const providers = (out.providers || []).filter(p => p && p.slug && Array.isArray(p.models));
  if(!providers.length) {
    box.append(node("p", (out.shortcuts || []).length ? "Changer : " + out.shortcuts.map(x => "/model " + x.alias).join(" · ") : "Aucun fournisseur authentifié.", "hint"));
    return;
  }
  function showProviders() {
    list.replaceChildren();
    for(const a of out.shortcuts || []) {
      const qb = node("button", a.alias + (a.model === out.model ? " · actuel" : ""), "btn" + (a.model === out.model ? " primary" : ""));
      qb.title = a.model + " (" + a.provider + ")";
      qb.onclick = () => switchModel(a.model, a.provider, box, qb);
      list.append(qb);
    }
    list.append(node("p", "Tous les fournisseurs :", "hint"));
    for(const p of providers) {
      const b = node("button", (p.name || p.slug) + " · " + p.models.length, "btn");
      b.onclick = () => {
        setHold(box, "picker");
        list.replaceChildren(node("p", p.name || p.slug, "hint"));
        const back = node("button", "← Fournisseurs", "btn ghost");
        back.onclick = () => { setHold(box, ""); showProviders(); };
        list.append(back);
        for(const m of p.models.slice(0, 40)) {
          const mb = node("button", typeof m === "string" ? m : (m.label || m.id || m.model || String(m)), "btn");
          mb.onclick = () => switchModel(typeof m === "string" ? m : (m.id || m.model || m), p.slug, box, mb);
          list.append(mb);
        }
      };
      list.append(b);
    }
  }
  showProviders();
  box.append(list);
}

async function switchModel(model, provider, box, btn) {
  box.querySelectorAll(".picker-list button").forEach(x => x.disabled = true);
  setHold(box, "switch");
  if(btn) btn.classList.add("primary");
  const note = node("p", "Changement vers " + model + "…", "hint"); box.append(note);
  box.scrollIntoView({block: "end", behavior: "smooth"});
  const done = (txt, err) => { note.textContent = txt; note.className = err ? "error" : "hint ok";
    box.querySelectorAll(".picker-list button").forEach(x => x.disabled = false); box.scrollIntoView({block: "end"});
    setHold(box, box.dataset.confirm ? "confirm" : ""); };
  try {
    const r = await api("/api/command", { id: session, command: "/model " + model + (provider ? " --provider " + provider : "") });
    if(r.ok === false) { done("⚠ " + (r.error || "Modèle refusé"), true); return; }
    if(r.kind === "confirm") {
      done(r.text || "Confirmation requise.");
      const b = node("button", "Confirmer " + model, "btn primary");
      box.dataset.confirm = "1"; setHold(box, "confirm");
      b.onclick = () => { b.disabled = true; delete box.dataset.confirm; setHold(box, ""); runCommand(r.confirm_command); };
      box.append(b);
      return;
    }
    done("✔ " + (r.text || "Modèle changé."));
  } catch(e) { done("⚠ " + (e.message || genericError()), true); }
}

function reasoningPicker(box, out) {
  const list = node("div", "", "picker-list");
  for(const level of out.levels || ["low", "medium", "high", "xhigh", "reset"]) {
    const b = node("button", level + (level === out.current ? " · actuel" : ""), "btn" + (level === out.current ? " primary" : ""));
    b.onclick = () => runCommand("/reasoning " + level);
    list.append(b);
  }
  box.append(list);
}

// /goal : objectif persistant (géré par Hermes). Carte d'état + gestes utiles : pause, reprise, effacement.
// `out.goal` est l'état Hermes (status active | paused | done, turns_used / max_turns) ; aucun objectif -> null/cleared.
function goalCard(box, out) {
  const g = out.goal || {};
  if(!g.goal || g.status === "cleared") {
    box.append(node("p", "Aucun objectif en cours.", "hint"));
    box.append(node("p", "Écris /goal suivi de ton objectif. Exemple : /goal trie mes notes de frais de décembre.", "hint"));
    return;
  }
  const st = g.status || "active";
  const label = st === "active" ? "Objectif actif" : st === "paused" ? "Objectif en pause" : st === "done" ? "Objectif atteint" : "Objectif";
  const line = node("p", "", "goal-line");
  line.append(node("strong", label));
  if(g.max_turns) line.append(document.createTextNode(" · " + (g.turns_used || 0) + " / " + g.max_turns + " tours"));
  box.append(line);
  box.append(node("p", g.goal, "goal-text"));
  if(st === "paused" && g.paused_reason) box.append(node("p", "Motif : " + g.paused_reason, "hint"));
  if(out.started) box.append(node("p", "GONA s'y met maintenant.", "hint ok"));
  const row = node("div", "", "picker-list goal-actions");
  const add = (txt, cmd, primary) => {
    const b = node("button", txt, "btn" + (primary ? " primary" : ""));
    b.type = "button"; b.onclick = () => runCommand(cmd); row.append(b);
  };
  if(st === "active") add("⏸ Pause", "/goal pause");
  if(st === "paused") add("▶ Reprendre", "/goal resume", true);
  if(st === "active" || st === "paused" || st === "done") add("🗑 Effacer", "/goal clear");
  if(st === "paused") add("↻ État", "/goal");
  if(row.children.length) box.append(row);
}

async function runCommand(text) {
  setBusy(true, "Commande " + text.split(" ")[0] + "…");
  let out;
  try { out = await api("/api/command", { id: session, command: text }); }
  catch(e) { out = { ok: false, error: e.message }; }
  const running = !!(stream && stream.active);
  setBusy(running, running ? "GONA travaille…" : "");
  if(out.kind === "new" && out.ok) {
    // Suivre la nouvelle session : le gateway l'a déjà rebranchée sur Telegram.
    for(let i = 0; i < 10; i++) {
      const ch = await api("/api/channels").catch(() => ({ channels: [] }));
      const s = ((ch.channels || []).find(c => !c.thread) || (ch.channels || [])[0] || {}).session;
      if(s && s !== session) { session = s; break; }
      await new Promise(r => setTimeout(r, 1500));
    }
    closeStream();
    $("log").replaceChildren(); sessionStorage.removeItem(PENDING);
    await loadConversation(true).catch(() => {});
    startStream();
    $("text").value = "";
    return;
  }
  if(out.ok && out.kind === "info" && text.trim() === "/stop") {
    $("text").value = "";
    return showStopInfo(stopInfo(out.text) ? null : out.text);
  }
  const b = node("div", "", "msg system cmd");
  const eph = isEphemeralCmd(text);
  cmdBubbles.push(b); if(cmdBubbles.length > 6) cmdBubbles.shift();
  setTimeout(saveBubbles, 1500);
  b.append(node("small", text));
  if(out.ok === false) b.append(node("pre", "⚠ " + (out.error || "Commande refusée")));
  else if(out.kind === "help") {
    b.append(node("pre", out.text || "Commandes disponibles :"));
    for(const [c, d] of out.items || []) b.append(node("p", c + " — " + d, "hint"));
    b.append(node("p", "/stop — interrompre le tour en cours", "hint"));
  } else if(out.kind === "status") {
    b.append(node("p", (out.agent || "GONA") + " · " + (out.model_label || out.model) + " (" + (out.provider || "?") + ")" +
      (out.reasoning ? " · réflexion " + out.reasoning : "") + (out.running ? " · en train de travailler" : "")));
  } else if(out.kind === "models") {
    b.append(node("p", (out.agent || "GONA") + " · " + (out.model_label || out.model) + " (" + (out.provider || "?") + ") · réflexion " + (out.reasoning || "—")));
    modelPicker(b, out);
  } else if(out.kind === "reasoning") {
    b.append(node("p", "Niveau de réflexion actuel : " + (out.current || "profil"), "hint"));
    reasoningPicker(b, out);
  } else if(out.kind === "goal") {
    goalCard(b, out);
  } else if(out.kind === "confirm") {
    b.append(node("pre", out.text || "Confirmation requise."));
    const btn = node("button", "Confirmer", "btn primary");
    b.dataset.confirm = "1"; if(eph) setHold(b, "confirm");
    btn.onclick = () => { btn.disabled = true; delete b.dataset.confirm; setHold(b, ""); runCommand(out.confirm_command); };
    b.append(btn);
  } else {
    b.append(node("pre", out.text || JSON.stringify(out)));
  }
  $("log").append(b);
  $("log").scrollTop = $("log").scrollHeight;
  if(eph) makeEphemeral(b)();   // 8 s à partir de l'affichage de la réponse
  $("text").value = "";
  hideCommandMenu();
}

function updateCommandMenu() {
  const ta = $("text"), menu = $("command-menu");
  const value = ta.value;
  if(!value.startsWith("/") || /\s/.test(value)) { hideCommandMenu(); return; }
  menuItems = commands.filter(c => c.command.startsWith(value.toLowerCase())).slice(0, 8);
  if(!menuItems.length) { hideCommandMenu(); return; }
  menuIndex = Math.min(menuIndex, menuItems.length - 1);
  menu.replaceChildren();
  menuItems.forEach((c, i) => {
    const b = node("button", "", "command-item" + (i === menuIndex ? " on" : ""));
    b.type = "button"; b.setAttribute("role", "option");
    b.append(node("strong", c.command));
    b.append(node("small", c.description || ""));
    b.onmousedown = ev => { ev.preventDefault(); selectCommand(c); };
    menu.append(b);
  });
  menu.hidden = false;
}

function hideCommandMenu() {
  const menu = $("command-menu");
  if(menu) menu.hidden = true;
  menuItems = [];
  menuIndex = 0;
}

function selectCommand(command) {
  const ta = $("text");
  hideCommandMenu();
  if(["/model", "/reasoning", "/goal"].includes(command.command)) {
    ta.value = command.command + " ";
    ta.focus();
    return;
  }
  ta.value = command.command;
  $("chat-form").requestSubmit();
}

$("stop").addEventListener("click", () => runCommand("/stop"));
$("text").addEventListener("input", updateCommandMenu);
$("text").addEventListener("input", () => { $("send").disabled = sending || (!$("text").value.trim() && !attached.length); });
$("text").addEventListener("keydown", (ev) => {
  const menu = $("command-menu");
  if(!menu.hidden) {
    if(ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      const step = ev.key === "ArrowDown" ? 1 : -1;
      menuIndex = (menuIndex + step + menuItems.length) % menuItems.length;
      updateCommandMenu();
      return;
    }
    if(ev.key === "Tab" || (ev.key === "Enter" && !ev.shiftKey)) {
      ev.preventDefault();
      if(menuItems[menuIndex]) selectCommand(menuItems[menuIndex]);
      return;
    }
    if(ev.key === "Escape") { ev.preventDefault(); hideCommandMenu(); return; }
  }
  if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); $("chat-form").requestSubmit(); }
});



// ---- Onglet Comptes rendus (01/12) : rapports automatiques rangés par provenance, séparés du dialogue ----
const REPORT_LABELS = {all: "Tous", brief: "Briefs", cron: "Rapports planifiés", cron_alert: "Alertes", kanban: "Cartes", delegation: "Délégations"};
const REPORT_ICONS = {brief: "🌅", cron: "🗓️", cron_alert: "⚠️", kanban: "🗂️", delegation: "🧩"};
const reportsState = {kind: "all", page: 1, cur: null, pages: {}, items: [], counts: {}, total: 0, empty: false, seq: 0, pending: null, seenKey: "mc.reports.seen"};
function isReportRef(ref) {
  ref = ref || {};
  if(ref.type === "kanban") return ref.state === "done" || ref.state === "failed";   // « partial » : jamais listée comme terminée
  return ref.type === "delegation" || ref.type === "cron";
}
// Pastilles et « non lu » : web/notifs.js (état de lecture côté serveur, partagé entre appareils).
function refreshReportsBadge() { if(window.Notifs) Notifs.refresh(); }
function reportsChanged() { if($("app-view").dataset.view === "reports") loadReports(true); refreshReportsBadge(); }
// Carte terminée : le compte rendu (résultat) d'abord, jamais le brief présenté comme rapport (06/12/2026).
// Correction 06/12 (2e passe) : titre « Compte rendu », conclusion d'emblée, UN bouton « Lire le compte rendu complet »,
// texte intégral au premier plan dans la fiche, brief et suivi technique repliés.
const CONCL_LABEL = /^[\s*_#>]*conclusion\s*[.:\-–—]*[\s*_]*/i;
// Une conclusion longue ne doit jamais repousser le bouton sous le pli sur téléphone.
// La fiche rend toujours le texte intact sous cet aperçu.
const PREVIEW_MAX = 285;
function cutWords(text, max) {
  const original = String(text || "").trim();
  text = original.replace(/\s+/g, " "); // compact même si la source contient des retours à la ligne
  if(text.length <= max) return {text, cut: /\n/.test(original)};
  const k = text.lastIndexOf(" ", max);
  return {text: text.slice(0, Math.max(k, 0)).replace(/[\s,;:(\[]+$/, "") + " …", cut: true};
}
function reportParts(rp) {
  const none = {state: "absent", conclusion: "", lead: "", body: "", size: 0, cut: false};
  if(!rp || rp.state === "absent") return none;
  const content = String(rp.content || "").replace(/\r\n?/g, "\n").trim();
  if(rp.state === "summary") { const c = cutWords(content, PREVIEW_MAX); return {state: "summary", conclusion: c.text, lead: "", body: "", size: content.length, cut: c.cut}; }
  const lines = content.split("\n");
  while(lines.length && (!lines[0].trim() || /^#\s/.test(lines[0]))) lines.shift();   // le titre H1 est déjà affiché
  let k = 0; while(k < lines.length && lines[k].trim()) k++;
  const first = lines.slice(0, k).join("\n"), rest = lines.slice(k).join("\n").trim();
  let conclusion = "", body = lines.join("\n").trim(), lead = "";
  if(CONCL_LABEL.test(first)) { conclusion = first.replace(CONCL_LABEL, "").trim(); body = rest; }
  else if(rp.conclusion) conclusion = rp.conclusion;
  else { lead = first; body = rest; }   // sans conclusion annoncée : le 1er paragraphe sert d'aperçu
  const c = cutWords(conclusion || lead, PREVIEW_MAX);
  return {state: "result", conclusion: conclusion ? c.text : "", lead: lead ? c.text : "", body, size: content.length, cut: c.cut, h1: /^#\s/.test(content)};
}
function readMinutes(n) { return Math.max(1, Math.round(n / 1100)); }
function reportTextAll(it) {   // texte intégral d'un item sans fiche (brief, cron, délégation)
  return it.text || "";
}
function briefDetails(text) {
  const d = node("details", "", "report-brief"), sm = node("summary", "Brief de la carte (consigne initiale, secondaire)");
  const pre = node("pre", ""); pre.textContent = text; d.append(sm, pre); return d;
}
function conclusionBlock(label, text) {
  const box = node("section", "", "report-conclusion"); box.append(node("p", label, "report-label"));
  const t = node("div", "", "report-conclusion-text"); t.innerHTML = fmt(text); box.append(t); return box;
}
// « À retenir » (règle Thibaud 23/12/2026) : résumé serveur (section explicite ou extrait fidèle du rapport),
// phrases courtes espacées ; le compte rendu complet reste accessible intégralement.
function aRetenirPoints(it, rp) {
  const ar = (rp && rp.a_retenir) || (it && it.a_retenir) || null;
  if(ar && Array.isArray(ar.points) && ar.points.length) {
    return ar.points.filter(p => p && String(p.text || "").trim()).slice(0, 4)
      .map(p => ({label: String(p.label || ""), text: String(p.text || "")}));
  }
  const clean = s => String(s || "").replace(/[*_`#]+/g, "").replace(/\s+/g, " ").trim();
  let source = "";
  if(rp) { const parts = reportParts(rp); source = parts.conclusion || parts.lead || ""; }
  else source = (it && it.text) || "";
  const sents = clean(source).split(/(?<=[.!?…])\s+/).filter(x => x.length >= 12).slice(0, 2);
  return sents.map((t, i) => ({label: i === 0 ? (rp ? "Résultat" : "") : (rp ? "Impact" : ""), text: t}));
}
function aRetenirBlock(points) {
  const box = node("section", "", "report-a-retenir report-conclusion");
  box.setAttribute("aria-label", "À retenir");
  box.append(node("p", "À retenir", "report-a-retenir-title"));
  const list = node("div", "", "report-points");
  for(const p of points) {
    const row = node("p", "", "report-point" + (p.label ? " has-label" : ""));
    if(p.label) row.append(node("span", p.label, "report-point-label"));
    row.append(node("span", p.text, "report-point-text"));
    list.append(row);
  }
  box.append(list);
  return box;
}
let reportReply = null;
function when(ts) {
  if(!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleDateString("fr-FR", {day:"2-digit", month:"2-digit", year:"numeric"}) + " · "
    + d.toLocaleTimeString("fr-FR", {hour:"2-digit", minute:"2-digit"});
}
function paintReportReply() {
  const chip = $("report-reply-chip"), lab = $("report-reply-text");
  if(!chip || !lab) return;
  if(!reportReply) { chip.hidden = true; lab.textContent = ""; return; }
  lab.textContent = "↪ Compte rendu : « " + reportReply.title + " » · " + reportReply.stamp;
  chip.hidden = false;
}
function replyToReport(ref) {
  if(!ref || !ref.key) return;
  reportReply = {key: ref.key, title: ref.title || "Compte rendu", stamp: ref.stamp || when(ref.ts)};
  document.querySelectorAll("dialog[open]").forEach(d => { try { d.close(); } catch(e) {} });
  openView("chat", false);
  paintReportReply();
  const ta = $("text");   // jamais le brouillon modifié : on ouvre le chat et on place le curseur
  if(ta) { ta.focus(); try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch(e) {} }
}
function clearReportReply() {
  reportReply = null; paintReportReply();
  const ta = $("text"); if(ta) ta.focus();
}
// Média du compte rendu (règle Thibaud 24/12/2026) : le livrable visuel pertinent s'affiche EN TÊTE — vidéo avec
// lecteur intégré (lecture sur téléphone et ordinateur, sans plein écran obligatoire) ou image agrandissable.
// Jamais de chemin, jamais d'illustration inventée : seul ce que la carte porte réellement.
function reportMedia(rp, where) {
  const list = rp && Array.isArray(rp.media) ? rp.media : [];
  if(!list.length) return null;
  const box = node("section", "", "report-media report-media-" + (where || "full"));
  const only = list[0] || {};
  box.setAttribute("aria-label", list.length > 1 ? "Vidéos et images du compte rendu"
    : (only.kind === "video" ? "Vidéo du compte rendu" : "Image du compte rendu"));
  if(list.length === 1) box.classList.add("single");
  for(const m of list) {
    const fig = node("figure", "", "report-figure report-figure-" + (m.kind || "image"));
    if(m.kind === "video") {
      const v = node("video", "", "msg-video report-video");
      v.controls = true; v.playsInline = true; v.setAttribute("playsinline", ""); v.setAttribute("webkit-playsinline", "");
      v.preload = "metadata"; v.src = m.url; v.setAttribute("aria-label", m.alt || m.name || "Vidéo du compte rendu");
      if(m.poster && m.poster.url) v.poster = m.poster.url;
      fig.append(v); if(m.caption) fig.append(node("figcaption", m.caption));
    } else {
      const img = node("img", "", "msg-media report-img");
      img.src = m.url; img.alt = m.alt || m.name; img.title = "Agrandir"; img.tabIndex = 0; img.setAttribute("role", "button");
      img.decoding = "async"; if(where === "tile") img.loading = "lazy";
      fig.append(img); if(m.caption) fig.append(node("figcaption", m.caption));
    }
    box.append(fig);
  }
  return box;
}
// Même synthèse sur la fiche et dans la liste. Jamais de HTML produit par le modèle.
function localSummary(rp) {
  const paragraphs = rp?.local_summary;
  if(!Array.isArray(paragraphs) || paragraphs.length !== 3) return null;
  const box = node("section", "", "report-en-clair local-summary");
  box.setAttribute("aria-label", "Synthèse locale");
  for(const text of paragraphs) box.append(node("p", text, "report-en-clair-text"));
  return box;
}
function reportEnClair(rp) {
  const s = rp && rp.simple;
  const txt = s && s.result ? Suivi.plain(s.result) || "Compte rendu disponible dans la fiche." : "";
  if(!txt) return null;
  const box = node("section", "", "report-en-clair");
  box.setAttribute("aria-label", "Résultat");
  box.append(node("p", txt, "report-en-clair-text"));
  return box;
}
// Ordre d'un compte rendu (règle 24/12/2026) : média d'abord, question ensuite (visible avant toute coupure),
// résultat concret en clair, puis les actions. Aucun rapport technique, aucun identifiant, aucun chemin.
function reportHead(rp, task, where) {
  const nodes = [];
  const pics = reportMedia(rp, where); if(pics) nodes.push(pics);
  const rd = window.ReportDecisions && ReportDecisions.block(task, rp, {compact: where === "tile"}); if(rd) nodes.push(rd);
  const parts = reportParts(rp);
  if(parts.state === "absent") nodes.push(node("p", "Aucun compte rendu n'est enregistré dans cette carte terminée.", "report-note"));
  else if(parts.state === "summary" && !(rp.simple && rp.simple.result)) nodes.push(node("p", "Seul un résumé de clôture est enregistré ; le rapport complet n'a pas été conservé dans la carte.", "report-note"));
  const plain = localSummary(rp) || reportEnClair(rp); if(plain) nodes.push(plain);
  const docs = Suivi.documents(rp?.content); if(docs) nodes.push(docs);
  return nodes;
}
function renderReportCard(it) {
  const el = node("article", "", "card report " + (it.state || "") + " type-" + it.type);
  el.dataset.key = it.key; el.dataset.type = it.type; if(it.task) el.dataset.task = it.task;
  const head = node("div", "", "report-head");
  head.append(node("span", it.state === "failed" ? "Compte rendu · échec" : "Compte rendu", "report-kicker"));
  const meta = [REPORT_LABELS[it.type] || it.type, it.channel === "telegram" ? "envoyé sur Telegram" : it.channel === "local" ? "interne" : ""].filter(Boolean).join(" · ");
  head.append(node("small", meta, "report-meta"));
  const t = node("time", stamp(it.ts), "report-time"); t.dateTime = new Date(it.ts * 1000).toISOString(); head.append(t);
  el.append(head);
  const title = (REPORT_ICONS[it.type] || "•") + " " + (it.title || it.source || REPORT_LABELS[it.type] || "Compte rendu");
  el.append(node("h3", Suivi.subject(title), "report-title report-source"));
  const row = node("div", "", "notice-actions report-actions");
  const rep = it.report;
  const ref = {key: it.key, title: it.title || it.source || REPORT_LABELS[it.type] || "Compte rendu", ts: it.ts, stamp: when(it.ts)};
  if(rep && it.task) {
    for(const n of reportHead(rep, it.task, "tile")) el.append(n);   // média, question, résultat en clair
    const rdChip = window.ReportDecisions && ReportDecisions.chip(rep);
    const reply = node("button", "💬 Répondre", "btn report-reply" + (rdChip ? " ghost" : " primary")); reply.type = "button";
    reply.title = "Répondre à ce compte rendu dans le chat (brouillon conservé)";
    reply.onclick = () => replyToReport(ref);
    row.append(reply);
    if(rdChip && !rdChip.startsWith("❓")) {   // décision déjà prise : le rappel reste discret
      const ans = node("button", rdChip, "btn ghost report-decide"); ans.type = "button";
      ans.onclick = () => openCard(it.task, true); row.append(ans);
    }
    const sec = node("div", "", "report-secondary");
    const open = node("button", "Ouvrir la fiche", "btn ghost notice-open"); open.type = "button"; open.onclick = () => openCard(it.task); sec.append(open);
    if(window.Tasks) { const f = node("button", "Fiche de la tâche", "btn ghost"); f.type = "button"; f.onclick = () => Tasks.openFiche(it.task); sec.append(f); }
    if(row.children.length) el.append(row);
    el.append(sec);
    el.dataset.inline = "1";   // tout est lisible dans la tuile : lue quand elle reste affichée
    return el;
  }
  // brief, rapport planifié, délégation : « À retenir », puis le texte du message, aperçu replié + bouton pour tout lire
  const summary = localSummary(it); if(summary) el.append(summary);
  const shown = reportTextAll(it);
  const pts = aRetenirPoints(it, null);
  if(pts.length) el.append(aRetenirBlock(pts));
  const body = node("div", "", "report-body"); body.innerHTML = fmt(shown);
  const long = shown.length > 700 || shown.split("\n").length > 10;
  if(long) body.classList.add("clamped");
  el.append(body);
  const reply = node("button", "💬 Répondre", "btn primary report-reply"); reply.type = "button";
  reply.title = "Répondre à ce compte rendu dans le chat (brouillon conservé)";
  reply.onclick = () => replyToReport(ref);
  row.append(reply);
  if(long) { const more = node("button", "Lire le compte rendu complet", "btn ghost report-cta"); more.type = "button";
    more.onclick = () => { const c = body.classList.toggle("clamped"); more.textContent = c ? "Lire le compte rendu complet" : "Réduire"; }; row.append(more); }
  const sec = node("div", "", "report-secondary");
  if(it.task) {
    const open = node("button", "Ouvrir la carte", "btn ghost notice-open"); open.type = "button"; open.onclick = () => openCard(it.task); sec.append(open);
    if(window.Tasks) { const f = node("button", "Fiche de la tâche", "btn ghost"); f.type = "button"; f.onclick = () => Tasks.openFiche(it.task); sec.append(f); }
  }
  if(/^\s*❓|\n\s*❓/.test(it.text || "")) { const dec = node("button", "Ouvrir À toi", "btn ghost"); dec.type = "button"; dec.onclick = () => openView("pdca"); sec.append(dec); }
  el.append(row);
  if(!long) el.dataset.inline = "1";
  el.append(sec);
  return el;
}
function renderReportFilters() {
  const box = $("reports-filters"); box.replaceChildren();
  const total = Object.values(reportsState.counts).reduce((a, b) => a + b, 0);
  for(const k of ["all", "brief", "cron", "cron_alert", "kanban", "delegation"]) {
    const n = k === "all" ? total : (reportsState.counts[k] || 0);
    const b = node("button", REPORT_LABELS[k] + " · " + n, "btn ghost chip" + (reportsState.kind === k ? " on" : "")); b.type = "button"; b.dataset.kind = k;
    b.setAttribute("aria-pressed", String(reportsState.kind === k));
    b.onclick = () => { reportsState.kind = k; reportsState.page = 1; loadReports(true); }; box.append(b);
  }
}
// Pagination à la source (23/12/2026) : 10 entrées par page, seconde page de 10 seulement sur demande, jamais de
// troisième page (20 entrées au plus). Chaque page est une requête bornée ; Précédent réaffiche la page 1 en mémoire.
const REPORT_PAGE_SIZE = 10;
function paintReportsPage(d) {
  const list = $("reports-list"), page = reportsState.page;
  reportsState.counts = d.counts || {};
  reportsState.total = d.total || 0;
  reportsState.items = d.items || [];
  list.replaceChildren(...reportsState.items.map(renderReportCard));
  if(!Suivi.classic()) Suivi.reports(list, reportsState.items);
  renderReportFilters();
  const n = reportsState.items.length, next = page === 1 && !!d.next_cursor;
  let label = "";
  if(n) {
    if(page === 2) label = "Page 2 sur 2 · du " + (REPORT_PAGE_SIZE + 1) + " au " + (REPORT_PAGE_SIZE + n) + " sur " + reportsState.total;
    else if(next) label = "Page 1 sur 2 · les " + n + " plus récents sur " + reportsState.total;
    else label = n + (n > 1 ? " plus récents" : " plus récent") + " sur " + reportsState.total;
  }
  for(const box of document.querySelectorAll(".reports-pager")) {
    const pb = box.querySelector("[data-pager-prev]"), nb = box.querySelector("[data-pager-next]"), lb = box.querySelector("[data-pager-label]");
    if(pb) pb.hidden = !(page > 1);
    if(nb) nb.hidden = !next;
    if(lb) lb.textContent = label;
  }
  $("reports-empty-n").textContent = d.empty ? " (" + d.empty + ")" : "";
  $("reports-status").textContent = n ? "" : "Aucun compte rendu pour ce filtre.";
  if(window.Notifs) Notifs.refresh();   // ouvrir la liste ne marque rien : un compte rendu est lu quand il est réellement ouvert
}
function reportsListTop(p) {
  const el = $("reports-pager-top") || $("reports-list");
  const go = () => { try { el.scrollIntoView({ block: "start" }); } catch(e) {} };
  if(p && p.then) p.then(go, go); else go();
}
async function loadReports(reset) {
  const page = reset ? 1 : (reportsState.page || 1);
  if(reset) { reportsState.page = 1; reportsState.cur = null; reportsState.pages = {}; }
  if(page === 2 && !reportsState.cur) { reportsState.page = 1; return loadReports(true); }
  const seq = ++reportsState.seq;
  const q = "/api/reports?limit=" + REPORT_PAGE_SIZE
    + (reportsState.kind !== "all" ? "&kind=" + encodeURIComponent(reportsState.kind) : "")
    + (reportsState.empty ? "&empty=1" : "")
    + (page === 2 ? "&cursor=" + encodeURIComponent(reportsState.cur) : "");
  reportsState.pending = (async () => {
    try {
      const d = await api(q);
      if(seq !== reportsState.seq) return;   // réponse périmée : filtre ou page changés entre-temps
      reportsState.page = page;
      if(page === 1) { reportsState.cur = d.next_cursor || null; reportsState.pages[1] = d; }
      paintReportsPage(d);
      reportsState.pending = null;
      // questions en attente : elles restent dans la conversation et dans « À toi » (À décider), jamais copiées ici
      api("/api/tasks").then(t => {
        const n = t.waiting || 0, p = $("reports-decisions");
        p.hidden = !n; p.textContent = n ? n + (n > 1 ? " décisions ouvertes dans À toi" : " décision ouverte dans À toi") + " — ouvre « À toi » pour répondre." : "";
      }).catch(() => {});
    } catch(e) { if(seq === reportsState.seq) { $("reports-status").textContent = "⚠ " + e.message; reportsState.pending = null; } }
  })();
  return reportsState.pending;
}
for(const b of document.querySelectorAll("[data-pager-next]")) b.addEventListener("click", () => {
  if(reportsState.page !== 1 || !reportsState.cur) return;
  reportsState.page = 2;
  reportsListTop(loadReports(false));
});
for(const b of document.querySelectorAll("[data-pager-prev]")) b.addEventListener("click", () => {
  if(reportsState.page === 1) return;
  reportsState.page = 1;
  const cached = reportsState.pages[1];
  if(cached) { reportsState.seq++; paintReportsPage(cached); }
  else loadReports(true);
  reportsListTop();
});
$("reports-empty").addEventListener("change", ev => { reportsState.empty = ev.target.checked; reportsState.page = 1; loadReports(true); });
// Lien direct (notification Android, retour) vers un compte rendu précis : s'il n'est pas dans les 20 affichés, il est
// servi seul par sa clé (/api/reports?key=…), sans élargir la pagination ni relire l'historique.
async function openReportTarget(key) {
  if(!key) return;
  await (reportsState.pending || Promise.resolve());
  const el0 = document.querySelector('#reports-list article.report[data-key="' + key + '"]');
  let el = el0;
  if(!el) {
    try {
      const d = await api("/api/reports?key=" + encodeURIComponent(key));
      const it = (d.items || [])[0];
      if(it) {
        el = renderReportCard(it); el.classList.add("report-cible"); $("reports-list").prepend(el);
        if(window.Notifs) Notifs.refresh();
        await new Promise(r => setTimeout(r, 60));
      }
    } catch(e) {}
  }
  if(el) { if(!Suivi.classic()) Suivi.reveal(); el.hidden=false; try { el.scrollIntoView({ block: "center" }); } catch(e) {} el.classList.add("notif-cible"); setTimeout(() => el.classList.remove("notif-cible"), 3000); }
}

// Une page par rubrique (30/11) : la navigation latérale n'affiche qu'une section à la fois.
const GONA_VIEWS = ["chat", "kanban", "tasks", "reports", "relances", "formation", "memoire", "pdca", "pilotage", "compta", "candidatures", "freelance", "marche", "navigateur", "gonaphone", "atelier", "engagements", "settings"];
// L'Atelier (30/12) : scène de gestion interactive du Kanban Hermès. Page isolée chargée dans l'onglet par iframe
// (sa propre session, même origine) ; le chargement n'a lieu qu'à la première ouverture de l'onglet.
// Sunset ouvre la 3D réelle par défaut. La vue légère (/?atelier=legere ou repli sans WebGL)
// et l'ancienne vue (/?atelier=classique) restent accessibles.
const Atelier = {
  VUES: ["sunset", "legere", "classique"],
  vue: "sunset",
  lien(vue) {
    if (vue === "classique") return "/atelier?monde=reel";
    if (vue === "legere") return "/atelier?monde=reel&vue=sunset";
    return "/atelier?monde=reel&vue=sunset3d";
  },
  lue() {
    const p = new URLSearchParams(location.search).get("atelier");
    return this.VUES.includes(p) ? p : "sunset";
  },
  charger(vue) {
    const f = $("atelier-frame");
    if (f) f.src = this.lien(vue);
  },
  open() {
    const f = $("atelier-frame");
    if (!f) return;
    if (!f.dataset.vues) {
      f.dataset.vues = "1";
      // L'ancienne vue (lien « Ancienne vue » ou historique de l'iframe) est suivie : l'entrée Sunset la ramène.
      f.addEventListener("load", () => {
        const src = f.getAttribute("src") || "";
        if (!src || src === "about:blank") return;
        try {
          const u = new URL(f.contentWindow.location.href);
          if (!/^\/atelier/.test(u.pathname)) return;
          const vue = u.searchParams.get("vue");
          this.vue = vue === "sunset3d" ? "sunset" : vue === "sunset" ? "legere" : "classique";
          // Les événements clavier ne remontent pas de l'iframe au parent.
          f.contentWindow.addEventListener("keydown", AtelierVoix.raccrocher, true);
          if (AtelierVoix.appel && AtelierVoix.visible()) AtelierVoix.transmettre();
        } catch (e) {}
      });
    }
    const src = f.getAttribute("src") || "";
    if (!src || src === "about:blank") {
      this.vue = this.lue();
      this.charger(this.vue);
    } else if (this.vue === "classique") {
      this.vue = "sunset";
      this.charger("sunset");
    }
  }
};

// Le cadre garde le dossier, son défilement et sa caméra. Le parent ne
// transmet que l'état visuel, avec une séquence unique pour toute la page.
const AtelierVoix = {
  seq: 0, attente: false, consultation: false, tour: 0, appel: false, ouverture: 0, etat: "écoute", commandes: null, suivi: false, retourChat: null,
  visible() { return !$("app-view").hidden && $("app-view").dataset.view === "atelier"; },
  raccrocher(ev) {
    if (ev.key !== "Escape" || ev.defaultPrevented || !AtelierVoix.commandes) return;
    ev.preventDefault();
    ev.stopPropagation();
    window.MCLive.stop();
  },
  transmettre() {
    const { appel, ouverture, etat, consultation, tour, attente } = this;
    $("atelier-frame").contentWindow?.postMessage({
      type: "sunset:voix", appel, ouverture, etat, consultation, tour, attente, seq: ++this.seq
    }, location.origin);
  },
  mettreAJour(appel, ouverture, etat, consultation = false, tour = 0, attente = false) {
    if (!Number.isSafeInteger(tour) || tour < this.tour) return;
    consultation = !!appel && consultation === true;
    if (appel === this.appel && ouverture === this.ouverture && etat === this.etat &&
        attente === this.attente && consultation === this.consultation && tour === this.tour) return;
    const changement = appel !== this.appel;
    Object.assign(this, { appel, ouverture, etat, consultation, tour, attente });
    if (changement && appel && this.visible() && AtelierChat.estOuvert()) {
      this.retourChat = document.activeElement;
      AtelierChat.fermer({ focus: false });
    }
    if (changement) this.afficherCommandes();
    if (this.visible() || (!appel && this.suivi)) {
      this.transmettre();
      this.suivi = appel;
    }
    if (!appel && this.retourChat) {
      if (this.visible() && !AtelierChat.estOuvert()) {
        AtelierChat.ouvrir({ focus: false });
        this.retourChat.focus({ preventScroll: true });
      }
      this.retourChat = null;
    }
  },
  afficherCommandes() {
    // Réutiliser les boutons Live sans son calque plein écran Android.
    // Une ligne dédiée laisse les commandes de la scène accessibles.
    const afficher = this.appel && this.visible() && !AtelierChat.estOuvert();
    if (afficher === !!this.commandes) return;
    const etat = $("live-state"), boutons = [$("live-route"), $("live-mute"), $("live-end")];
    if (afficher) {
      const ligne = this.commandes = node("div", "");
      ligne.setAttribute("role", "group");
      ligne.setAttribute("aria-label", "Appel avec GONA");
      Object.assign(ligne.style, { display: "flex", flex: "none", flexWrap: "wrap", alignItems: "center",
        justifyContent: "center", gap: "6px", padding: "6px" });
      // La longueur du libellé de parole ne doit pas recadrer la scène.
      const statut = node("div", "");
      statut.setAttribute("role", "status");
      Object.assign(statut.style, { flex: "1 1 10em", minWidth: "0", whiteSpace: "nowrap",
        overflow: "hidden", textOverflow: "ellipsis", textAlign: "center" });
      statut.append(etat);
      for (const bouton of boutons) bouton.style.minHeight = "44px";
      ligne.append(statut, ...boutons);
      $("view-atelier").append(ligne);
    } else {
      const rendreFocus = this.commandes.contains(document.activeElement);
      for (const bouton of boutons) bouton.style.minHeight = "";
      $("live-heard").before(etat);
      $("live-bar").append(...boutons);
      this.commandes.remove();
      this.commandes = null;
      if (rendreFocus && this.visible() && !AtelierChat.estOuvert()) $("atelier-frame").focus({ preventScroll: true });
    }
  },
  navigation() {
    if (!this.visible()) this.retourChat = null;
    this.afficherCommandes();
    if (this.visible() && this.appel) { this.suivi = true; this.transmettre(); }
  }
};
window.MC.voix = (...args) => AtelierVoix.mettreAJour(...args);
window.addEventListener("message", ev => {
  if (ev.data?.type !== "sunset:appeler" || ev.origin !== location.origin ||
      !ev.source || ev.source !== $("atelier-frame").contentWindow || !AtelierVoix.visible()) return;
  const live = window.MCLive;
  if (!live || live.active() || $("livebtn").hidden || !MC.session()) {
    AtelierVoix.transmettre();
    return;
  }
  live.start();
});

// Un seul fil : on déplace la vue entière, avec ses écouteurs et son composeur.
const AtelierChat = {
  suivant: $("view-chat").nextSibling,
  position: null,
  refuses: 0,
  journal: [],
  messages() { return this.journal.slice(); },
  estOuvert() { return !$("atelier-chat").hidden; },
  retenir() {
    // Une fois masqué, le fil ne donne plus sa position de lecture.
    this.position = chatLog.scrollHeight - chatLog.clientHeight - chatLog.scrollTop <= 1 ? null : chatLog.scrollTop;
  },
  restaurer() { chatLog.scrollTop = this.position ?? chatLog.scrollHeight; },
  signaler(ouvert) {
    $("atelier-frame").contentWindow.postMessage({ source: "gona-mc", type: "conversation:etat", ouvert }, location.origin);
  },
  ouvrir({ focus = true } = {}) {
    if (this.estOuvert() || $("app-view").dataset.view !== "atelier") return;
    const vue = $("view-chat"), calque = $("atelier-chat");
    $("atelier-chat-slot").appendChild(vue);
    vue.classList.add("superpose");
    vue.hidden = false;
    clearTimeout(this.finSortie);
    calque.classList.remove("sortie");
    calque.inert = false;
    calque.hidden = false;
    $("app-view").dataset.atelierChat = "ouvert";
    if (window.MCLive?.active()) AtelierVoix.afficherCommandes();
    if (focus) $("text").focus({ preventScroll: true });
    this.restaurer();
    this.signaler(true);
  },
  fermer({ focus = true } = {}) {
    if (!this.estOuvert()) return;
    const vue = $("view-chat"), calque = $("atelier-chat");
    this.retenir();
    vue.classList.remove("superpose");
    calque.classList.add("sortie");
    this.finSortie = setTimeout(() => calque.classList.remove("sortie"), 150);
    calque.hidden = true;
    calque.inert = true;
    this.suivant.before(vue);
    vue.hidden = true;
    delete $("app-view").dataset.atelierChat;
    if (window.MCLive?.active()) AtelierVoix.afficherCommandes();
    if (focus) $("atelier-frame").focus({ preventScroll: true });
    this.signaler(false);
  }
};

window.addEventListener("message", ev => {
  const data = ev.data;
  if (!data || typeof data !== "object" || data.source !== "gona-atelier") return;
  const accepte = ev.origin === location.origin && ev.source === $("atelier-frame").contentWindow &&
    data.type === "conversation:ouvrir" && $("app-view").dataset.view === "atelier";
  AtelierChat.journal.push({ accepte });
  if (AtelierChat.journal.length > 32) AtelierChat.journal.shift();
  if (!accepte) { AtelierChat.refuses++; return; }
  AtelierChat.ouvrir();
});
$("atelier-chat-x").onclick = () => AtelierChat.fermer();
document.addEventListener("keydown", ev => {
  if (ev.key !== "Escape" || ev.defaultPrevented || !AtelierChat.estOuvert() ||
      document.querySelector("dialog[open]") || window.MCLive?.active?.()) return;
  ev.preventDefault();
  ev.stopPropagation();
  AtelierChat.fermer();
});

// Continuité spatiale (Sillage) : la rubrique entre du côté où se trouve son onglet dans le menu ; jamais bloquant.
function glisseVue(from, to) {
  if(!from || from === to || !$("app-view") || $("app-view").hidden) return;
  if(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) { var calme = true; }
  const order = Array.from(document.querySelectorAll(".tab")).map(t => t.dataset.view);
  const dir = order.indexOf(to) >= order.indexOf(from) ? 1 : -1, el = $("view-" + to);
  if(!el) return;
  el.style.setProperty("--vue-dir", String(dir));
  el.classList.remove("vue-entre", "vue-entre-calme"); void el.offsetWidth;
  el.classList.add(calme ? "vue-entre-calme" : "vue-entre");
  clearTimeout(el._vueT); el._vueT = setTimeout(() => el.classList.remove("vue-entre", "vue-entre-calme"), 500);
}
// GONA Phone : page privée du téléphone Android dédié, chargée dans une iframe même origine à la première
// ouverture de l'onglet. Quitter l'onglet libère la prise en main (message à la page) et arrête son rafraîchissement.
const GonaPhone = {
  cadre() { return $("gonaphone-frame"); },
  message(type) { const f = this.cadre(); try { f && f.contentWindow && f.contentWindow.postMessage({ source: "gona-mc", type }, location.origin); } catch (e) {} },
  entrer() {
    const f = this.cadre();
    if (!f) return;
    const src = f.getAttribute("src") || "";
    if (!src || src === "about:blank") f.src = "/gonaphone"; else this.message("gonaphone:revenir");
  },
  quitter() { this.message("gonaphone:quitter"); },
};
function openView(name, focus) {
  const view = GONA_VIEWS.includes(name) ? name : "chat";
  const prevView = $("app-view").dataset.view;
  if (prevView === 'pdca' && view !== prevView && PdcaUI.dirtyMail?.() &&
      !confirm('Un mail n’est pas enregistré. Quitter À toi sans enregistrer ?')) return;
  if (AtelierChat.estOuvert() && view !== "atelier") AtelierChat.fermer({ focus: false });
  if (prevView === "chat" && view !== "chat") AtelierChat.retenir();
  if(view !== "chat") $("stop-info").classList.remove("shown");
  document.querySelectorAll(".tab").forEach(t => {
    const on = t.dataset.view === view;
    t.classList.toggle("on", on);
    if (on) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current");
  });
  $("app-view").dataset.view = view;
  if (prevView !== view && (view === "atelier" || prevView === "atelier")) AtelierVoix.navigation();
  for (const v of GONA_VIEWS) $("view-" + v).hidden = v !== view && !(v === "chat" && AtelierChat.estOuvert());
  if (view === "chat" && prevView === "atelier") AtelierChat.restaurer();
  glisseVue(prevView, view);
  document.body.classList.remove("nav-open");
  $("nav-toggle")?.setAttribute("aria-expanded", "false");
  Navigation.remember(localStorage, view);
  if (view === "relances") Relances.load();
  if (view === "reports") loadReports(true);
  if (view === "tasks") Tasks.refresh();
  if (view === "formation") ouvrirFormation();
  if (view === "memoire") loadMemoire();
  if (view === "pdca") PdcaUI.load();
  if (view === "pilotage") Cap.load();
  if (view === "compta") Compta.load();
  if (view === "candidatures") Cand.load();
  if (view === "freelance") Free.load();
  if (view === "marche") Marche.load();
  if (view === "navigateur") Navigateur.load(); else Navigateur.quitter();
  if (view === "atelier") Atelier.open();
  if (view === "gonaphone") GonaPhone.entrer();
  if (prevView === "gonaphone" && view !== "gonaphone") GonaPhone.quitter();
  if (view === "kanban") loadKanban();
  if (view === "settings") loadSettings();
  if (view === "chat" && focus !== false) $("text").focus();
}
for (const tab of document.querySelectorAll(".tab")) tab.addEventListener("click", () => openView(tab.dataset.view));
// Badges (À toi, Tâches, Comptes rendus, Relances, Compta) et signal agrégé « ☰ Menu » : web/notifs.js.
// Retour Android (05/12) : le bouton ou le geste retour de l'appli appelle window.MCBack().
// true = la page a géré (fenêtre fermée, menu fermé, ou retour à la conversation par défaut) ; false = déjà sur la conversation → l'appli passe en arrière-plan.
window.MCBack = function () {
  const live = window.MCLive && window.MCLive.active && window.MCLive.active();
  if (live) return false;   // appel Live en cours : le retour met l'appli en arrière-plan, l'appel continue
  const dialogs = document.querySelectorAll("dialog[open]");
  if (dialogs.length) { try { dialogs[dialogs.length - 1].close(); } catch (e) {} return true; }
  if (document.body.classList.contains("nav-open")) { document.body.classList.remove("nav-open"); $("nav-toggle")?.setAttribute("aria-expanded", "false"); return true; }
  if (AtelierChat.estOuvert()) { AtelierChat.fermer(); return true; }
  if ($("app-view").dataset.view !== "chat") { openView("chat", false); return true; }
  return false;
};
// Notification Android (appli ≥ v0.20) : le toucher ouvre directement la cible. window.MCOpen({view, key, task, item, id}) → true si pris en charge
// (false : page pas prête, l'appli réessaie). Compte rendu = sa carte (lue) ou sa tuile ; À toi = lot, carte ou question ; chat = bas du fil.
window.MCOpen = function (t) {
  if (!t || typeof t !== "object" || $("app-view").hidden) return false;
  const view = ["chat", "reports", "pdca"].includes(t.view) ? t.view : "chat";
  document.querySelectorAll("dialog[open]").forEach(d => { try { d.close(); } catch (e) {} });
  openView(view, false);
  const cherche = (sel, fin) => {
    let n = 0;
    const iv = setInterval(() => {
      const el = document.querySelector(sel);
      if (el) { clearInterval(iv); el.scrollIntoView({ block: "center" }); el.classList.add("notif-cible"); setTimeout(() => el.classList.remove("notif-cible"), 3000); if (fin) fin(el); }
      else if (++n > 24) clearInterval(iv);
    }, 250);
  };
  const css = v => String(v || "").replace(/[^A-Za-z0-9_:.\-]/g, "");
  if (view === "reports") {
    if (/^t_[0-9a-f]{8,32}$/.test(t.task || "")) openCard(t.task);
    else if (t.key) openReportTarget(css(t.key));
  } else if (view === "pdca") {
    if (t.item === "qcm") cherche("#atoi-qcm");
    else if (t.item === "carte" && t.id) cherche('#view-pdca [data-carte="' + css(t.id) + '"]');
    else if (t.item === "ask" && t.id) cherche('#view-pdca [data-question="' + css(t.id) + '"]');
  } else {
    setTimeout(() => { const l = $("log"); if (l) l.scrollTop = l.scrollHeight; }, 400);
  }
  return true;
};
// Anciennes versions de l'appli (≤ v0.17) : leur retour fait « page précédente » et retombait sur l'écran « Connexion… ».
// Une entrée de garde dans l'historique garde le retour dans la page : il revient à la conversation, jamais à l'écran de chargement.
// Chrome ignore les entrées créées sans geste de l'utilisateur : la garde se pose au premier toucher, et se repose après chaque retour.
if (document.documentElement.classList.contains("in-app") && !window.AndroidBack) {
  // Pile de 6 gardes posées pendant un toucher ; chaque retour en consomme une, le toucher suivant les complète.
  const PROFONDEUR = 6;
  const garde = () => { try { let n = (history.state && history.state.mcGarde) || 0; while (n < PROFONDEUR) history.pushState({ mcGarde: ++n }, ""); } catch (e) {} };
  try { if (!history.state || history.state.mcGarde === undefined) history.replaceState({ mcGarde: 0 }, ""); } catch (e) {}
  addEventListener("pointerdown", garde, true);
  addEventListener("keydown", garde, true);
  addEventListener("popstate", () => { window.MCBack(); });
}
$("nav-toggle")?.addEventListener("click", () => {
  const open = document.body.classList.toggle("nav-open");
  $("nav-toggle").setAttribute("aria-expanded", String(open));
});
function applyDensity(value) {
  const d = Navigation.density(value);
  document.body.classList.remove("densite-confort", "densite-compact");
  document.body.classList.add(Navigation.densityClass(d));
  $("density").value = d;
}
applyDensity(Navigation.restoreDensity(localStorage));
$("density").addEventListener("change", () => { Navigation.rememberDensity(localStorage, $("density").value); applyDensity($("density").value); });
function loadSettings() { $("settings-account").textContent = $("who-name").textContent || ""; }

// Board Pilotage (refonte 30/11) : colonnes à sens fixe. Focus = priorité >= 9 ; Idées = triage ou priorité <= 1.
const PRIO=t=>Number(t.priority||0);
const COLUMNS = [
  ["focus", "Focus de la semaine", t=>["ready","todo","running","triage"].includes(t.status) && PRIO(t)>=9],
  ["review", "À valider par toi", t=>t.status==="review"],
  ["wait", "En attente / planifié", t=>["blocked","scheduled"].includes(t.status)],
  ["background", "En fond", t=>["ready","todo","running"].includes(t.status) && PRIO(t)>1 && PRIO(t)<9],
  ["ideas", "Idées", t=>(t.status==="triage" || PRIO(t)<=1) && PRIO(t)<9 && !["done","blocked","scheduled","review"].includes(t.status)],
  ["done", "Terminé", t=>t.status==="done"]];
let gateItems = [];
let selectedCard = null;
async function kanban(op, data) {
  const res = await fetch("/api/kanban/" + op, data ? {method:"POST", headers:HEADERS, body:JSON.stringify(data)} : {});
  const result = await res.json();
  if (!res.ok) throw new Error(result.error || "Kanban indisponible");
  return result;
}
function node(tag, text, cls) {
  const el = document.createElement(tag); el.textContent = text; if(cls) el.className = cls; return el;
}
// Les missions de kanban_map sont des fichiers ; les ombrelles sont des noms courts.
function missionFor(key,p,map) {
  if(map.umbrellas[p.mission]) return p.mission;
  if(key==="cours-cprp") return "cours";
  return ({prof:"formations",gonasys:"hermes",lab3d:"lab3d",etsy:"lab3d",nvtr:"nvtr",arpagona:"arpagona"})[p.tenant] || "";
}
function waiting(t) { return t.status==="blocked" && t.block_kind==="needs_input" || t.status==="needs_input"; }
// Sans responsable : champ natif assignee vide. Pas de badge pour une attente humaine, une carte terminée/archivée ou une ombrelle (sans responsable par choix).
function unowned(t) {
  const umbrellas=Object.values((snapshot&&snapshot.mapping&&snapshot.mapping.umbrellas)||{});
  return !String(t.assignee||"").trim() && !waiting(t) && t.block_kind!=="needs_input" && !["done","archived"].includes(t.status) && !umbrellas.includes(t.id);
}
function taskButton(t) {
  const b=node('button','','task'); b.append(node('strong',t.title));
  b.append(node('span',waiting(t)||t.status==='review'?'À toi':t.block_kind==='dependency'?'Attend une dépendance':t.assignee?'En charge : '+t.assignee:'Non affecté','task-state')); decorateProject(b,t);
  b.onclick=()=>openCard(t.id); return b;
}

// Never equate assignment with live execution. Signal timestamps are Unix seconds.
function projectSignal(t, now=Date.now()/1000) {
  const native=t.status==='running' && t.current_run_id && Number(t.last_heartbeat_at)>0 ? {at:Number(t.last_heartbeat_at),state:'run',label:'Exécution du dossier confirmée'} : null;
  const check=t.activity?.task===t.id ? t.activity : null;
  const s=native && (!check || native.at>=check.at) ? native : check;
  if(!s) return {text:'Aucune activité confirmée',kind:'quiet'};
  const age=now-s.at, time=new Date(s.at*1000).toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const stale=s.state==='run' && (age<0 || age>600);   // 10 min : un banc ou un build long ne fait pas un « signal perdu »
  return {text:(stale?'Sans nouvelles':s.state==='run'?'En cours':s.state==='done'?'Terminé':'Interrompu')+' · '+s.label+' · '+time,kind:stale?'stale':s.state};
}
function decorateProject(b,t) {
  const d=Pilotage.dossier(t), s=projectSignal(t);
  b.classList.add('project-tile'); b.dataset.cardId=t.id;
  const next=d.decision!=='Aucune demande de décision explicite.'?d.decision:d.next;
  b.append(node('span',next,'project-next'));
  const flag=node('small',s.text,'project-signal');flag.dataset.kind=s.kind;b.append(flag);
}
function activityDetail(t){
  let box=document.getElementById('project-log');if(!box){box=node('section','','project-log');box.id='project-log';document.getElementById('detail-body').before(box)}
  box.replaceChildren(node('strong','Activité de ce dossier'),node('p',projectSignal(t).text));
  for(const e of (t.activity?.events||[]).slice(-5).reverse())box.append(node('div',new Date(e.at*1000).toLocaleTimeString('fr-FR')+' · '+e.label));
}

function renderKanban() {
  if(!snapshot) return;
  const {tasks,mapping:map}=snapshot, tenant=$("tenant-filter").value;
  const entries=Object.entries(map.projects), known=new Set([...Object.values(map.umbrellas),...entries.map(([,p])=>p.card)]);
  const filtered=tasks.filter(t=>(!tenant || t.tenant===tenant) && t.status!=="archived");
  const flip=TaskTracking.flipStart($("board"),".task[data-card-id]",n=>n.dataset.cardId);
  const group=$("mission-groups"); group.replaceChildren();
  renderGate();
  const filters=node("div","","mission-filters"), all=node("button","Toutes les missions","btn");
  all.onclick=()=>{missionFilter="";renderKanban();};filters.append(all);
  for(const [mission,id] of Object.entries(map.umbrellas)) {
    const ids=new Set([id,...entries.filter(([k,p])=>missionFor(k,p,map)===mission).map(([,p])=>p.card)]);
    const count=filtered.filter(t=>ids.has(t.id)).length;
    if(tenant && !count) continue;
    const umbrella=tasks.find(t=>t.id===id);
    const b=node("button",(umbrella?.title || mission)+" · "+count,"btn"+(missionFilter===mission?" primary":""));
    b.onclick=()=>{missionFilter=missionFilter===mission?"":mission;renderKanban();}; filters.append(b);
  } group.append(filters);
  const ids=missionFilter?new Set([map.umbrellas[missionFilter],...entries.filter(([k,p])=>missionFor(k,p,map)===missionFilter).map(([,p])=>p.card)]):null;
  const visible=filtered.filter(t=>(!$("mine-projects").checked || waiting(t) || t.status==="review") && (!ids || ids.has(t.id)) && ($("history-filter").checked || known.has(t.id)));
  $("board").replaceChildren();
  for(const [key,title,states] of [COLUMNS[1],COLUMNS[0],...COLUMNS.slice(2)]) {
    const umb=new Set(Object.values(map.umbrellas));
    let cards=visible.filter(t=>(key==="review" ? (states(t)||waiting(t)) : states(t) && !waiting(t)) && !umb.has(t.id));
    if(key==="done") cards=cards.sort((a,b)=>(b.completed_at||0)-(a.completed_at||0));
    const fold=["background","ideas","done"].includes(key);const col=node(fold?"details":"section","","column"); if(fold){col.open=sessionStorage.getItem("pilot.fold."+key)==="1";col.ontoggle=()=>sessionStorage.setItem("pilot.fold."+key,col.open?"1":"0");} col.dataset.status=key;
    const h=node(fold?"summary":"h3",title);h.append(node("span",String(cards.length)));col.append(h);
    if(key==="done") cards=cards.slice(0,15);
    for(const t of cards) {
      const entry=entries.find(([,p])=>p.card===t.id);
      const mission=entry?missionFor(entry[0],entry[1],map):Object.keys(map.umbrellas).find(k=>map.umbrellas[k]===t.id);
      const b=taskButton(t);if(mission) b.prepend(node("small",mission+(entry?" · Projet":" · Ombrelle")));
      if(entry) b.title=entry[1].mission;col.append(b);
    } $("board").append(col);
  }
  TaskTracking.flipEnd($("board"),flip);
  $("kanban-status").textContent=tasks.length+" cartes au total · "+tasks.filter(t=>t.status==="archived").length+" archivées · "+visible.length+" affichées · actualisation 10 s";
}
// Portail de décision : ce qui attend Thibaud, en Oui / Non. Préciser = texte dans le chat.
function renderGate() {
  const g=$("gate"); if(!g) return; g.replaceChildren();
  const h=node("h3","Ta décision · "+gateItems.length); g.append(h);
  if(!gateItems.length) { g.append(node("p","Aucune décision ouverte. ✔","hint")); return; }
  for(const it of gateItems) {
    const c=node("article","","gate-card"); c.dataset.id=it.id;
    c.append(node("small",(it.tenant||"")+" · "+it.title));
    c.append(node("p",it.question||"GONA attend une information de ta part.","gate-q"));
    if(it.context && !it.question) c.append(node("p",it.context,"hint"));
    const row=node("div","","gate-actions");
    if(it.question) {
      for(const [ans,label,cls,note] of [["oui","✔ Oui","gate-yes",it.oui],["non","✖ Non","gate-no",it.non]]) {
        const b=node("button",label,"btn "+cls); if(note) b.title=note;
        b.onclick=()=>gateDecide(it,ans,c); row.append(b);
      }
    }
    const p=node("button","💬 Préciser","btn gate-more");
    p.onclick=()=>{ const ta=$("text"); ta.value="["+it.title+"] "; ta.focus(); };
    row.append(p);
    if(it.kind==="card") { const o=node("button","Voir la carte","btn ghost"); o.onclick=()=>openCard(it.id); row.append(o); }
    c.append(row);
    if(it.question && (it.oui||it.non)) c.append(node("p","Oui → "+(it.oui||"—")+" · Non → "+(it.non||"—"),"hint gate-effects"));
    g.append(c);
  }
}
async function gateDecide(it,answer,el) {
  el.querySelectorAll("button").forEach(b=>b.disabled=true);
  try {
    const r=await fetch("/api/gate/decide",{method:"POST",headers:HEADERS,body:JSON.stringify({kind:it.kind,id:it.id,answer})});
    const d=await r.json(); if(!r.ok || d.error) throw new Error(d.error||"refusé");
    el.classList.add(answer==="oui"?"gate-done-yes":"gate-done-no");
    el.querySelector(".gate-actions").replaceChildren(node("strong",(answer==="oui"?"✔ Oui":"✖ Non")+" enregistré"));
    setTimeout(loadKanban,1500);
  } catch(e) { el.querySelectorAll("button").forEach(b=>b.disabled=false); el.append(node("p",e.message,"error")); }
}
async function loadKanban() {
  if($("app-view").hidden || $("view-kanban").hidden) return;
  try {
    try { const r=await fetch("/api/gate"); if(r.ok) gateItems=(await r.json()).items||[]; } catch(e) {}
    snapshot=await kanban("list");const current=$("tenant-filter").value;
    const all=node("option","Tous");all.value="";$("tenant-filter").replaceChildren(all);
    for(const tenant of [...new Set(snapshot.tasks.map(t=>t.tenant).filter(Boolean))].sort()) {
      const o=node("option",tenant);o.value=tenant;$("tenant-filter").append(o);
    } $("tenant-filter").value=current;renderKanban(); if($("card-dialog").open && selectedCard){const t=snapshot.tasks.find(x=>x.id===selectedCard);if(t) activityDetail(t)} if($("card-dialog").open && window.ReportDecisions) ReportDecisions.refresh();
  } catch(e) { document.querySelectorAll(".project-signal").forEach(x=>{x.dataset.kind="stale";x.textContent="Actualisation interrompue · activité inconnue"});$("kanban-status").textContent=e.message; }
}
$("tenant-filter").onchange=()=>{missionFilter="";renderKanban();};
$("mine-projects").onchange=renderKanban;
$("history-filter").onchange=renderKanban;
// Fiche d'une carte : si elle est terminée, le COMPTE RENDU (conclusion + texte complet) ouvre la fiche ;
// brief, suivi du dossier et activité passent dans des blocs repliés, secondaires.
function layoutCard(task, rp) {
  const body = $("detail-body"), dlg = $("card-dialog");
  const dossier = $("pilotage-dossier"), log = $("project-log");
  let main = $("report-main"), tech = $("report-tech");
  if(!rp) {
    for(const x of [dossier, log]) if(x) { x.hidden = false; body.before(x); }
    if(tech) tech.remove(); if(main) main.remove();
    body.hidden = false; dlg.classList.remove("has-report"); return;
  }
  // Compte rendu terminé (règle Thibaud 24/12/2026) : média, question, résultat en clair. Le suivi technique,
  // le brief et le rapport détaillé restent dans la carte (données internes), plus rien de technique à l'écran.
  if(tech) tech.remove();
  for(const x of [dossier, log]) if(x) x.hidden = true;
  if(!main) { main = node("section", "", "report-main"); main.id = "report-main"; body.before(main); }
  body.hidden = true; dlg.classList.add("has-report");
  const kick = node("p", task.status === "done" ? "Compte rendu" : "Compte rendu · " + task.status, "report-kicker");
  const nodes = [kick];
  for(const n of reportHead(rp, task.id, "full")) nodes.push(n);
  const rr = (rp.key || ((reportsState.items.find(x => x.task === task.id) || {}).key)) ? {
    key: rp.key || (reportsState.items.find(x => x.task === task.id) || {}).key,
    title: task.title || "Compte rendu",
    ts: task.completed_at || task.created_at || Math.floor(Date.now() / 1000)
  } : null;
  if(rr) {
    const actions = node("div", "", "notice-actions report-actions report-actions-main");
    const reply = node("button", "💬 Répondre au compte rendu", "btn primary report-reply report-reply-big"); reply.type = "button";
    reply.title = "Ouvrir le chat sur ce compte rendu (brouillon conservé)";
    reply.onclick = () => replyToReport(rr);
    actions.append(reply); nodes.push(actions);
  }
  main.replaceChildren(...nodes);
}
async function openCard(id, toDecisions) {
  if(window.Notifs) Notifs.readTask(id);   // carte ouverte pour de bon : son compte rendu est lu sur tous les appareils
  try {
    const result = await kanban("show?id=" + encodeURIComponent(id));
    const task = result.task || result;
    selectedCard = id;
    $("create-card").hidden = true; $("card-detail").hidden = false;
    $("card-title").textContent = Suivi.subject(task.title);
    const rp = task.report, finished = task.status === "done" && rp;
    $("detail-body").textContent = finished ? "" : (task.body || "Sans description.");
    document.querySelectorAll("#card-detail .report-brief").forEach(n => n.remove());
    Pilotage.show(task); activityDetail(task);
    document.querySelectorAll("#card-detail .closure-warn").forEach(n => n.remove());
    if(rp && rp.closure) $("detail-meta").after(node("p", (rp.closure.regularised ? "ℹ " : "⚠ ") + rp.closure.text, rp.closure.regularised ? "closure-note" : "closure-warn"));
    layoutCard(task, finished ? rp : null);
    $("detail-meta").textContent = (COLUMNS.find(c => c[2](task)) || [null,task.status])[1] + (rp && rp.closure && rp.closure.verdict === "partial" ? (rp.closure.regularised ? " (clôture incomplète, régularisée)" : " (clôture incomplète)") : "") + " · " + (task.assignee || "Non affectée");
    $("comments").replaceChildren(...(result.comments || task.comments || []).map(c => node("p", (c.author || "Équipe") + " · " + (c.body || c.text || c.content || ""))));
    $("card-actions").replaceChildren();
    // Cartes existantes strictement en lecture seule.
    $("card-error").textContent = "";
    if(!$("card-dialog").open) $("card-dialog").showModal();
    $("card-dialog").scrollTop = 0;   // le compte rendu est la première chose lue
    const rdBox = toDecisions && $("report-decisions"); if(rdBox) rdBox.scrollIntoView({block: "start"});
  } catch(err) { $("kanban-status").textContent = err.message; }
}
$("new-card").addEventListener("click", () => {
  selectedCard = null; $("card-title").textContent = "Nouvelle carte";
  $("create-card").hidden = false; $("card-detail").hidden = true;
  $("create-card").reset(); $("card-error").textContent = ""; $("card-dialog").showModal();
});
$("close-card").addEventListener("click", () => $("card-dialog").close());
$("create-card").addEventListener("submit", async ev => {
  ev.preventDefault(); const btn = ev.submitter; btn.disabled = true;
  try { await kanban("create", {title:$("card-name").value,body:$("card-body").value}); $("card-dialog").close(); await loadKanban(); }
  catch(err) { $("card-error").textContent = err.message; }
  finally { btn.disabled = false; }
});
// Chien de garde : si « occupé » dure sans aucun signe du flux et que le serveur dit qu'aucun tour n'est en cours, on libère le bouton.
setInterval(async()=>{
  const streamStuck = !!(stream && stream.active);   // flux marqué « actif » : même sans bouton occupé, il peut être resté bloqué
  if($("app-view").hidden || !(busy || streamStuck)) { lastBusyOn = 0; return; }
  if(!lastBusyOn) lastBusyOn = Date.now();
  if(Date.now() - (busy ? Math.max(lastBusyOn, lastStreamSign) : lastStreamSign) < 45000) return;
  try {
    const r = await api("/api/channel/idle?id=" + encodeURIComponent(session));
    if(r && r.idle) { sessionStorage.removeItem(PENDING); if(stream) stream.active = false; setBusy(false, ""); lastBusyOn = 0; await loadConversation(true).catch(()=>{}); }
  } catch(e) {}
}, 10000);
setInterval(async()=>{
  if($("app-view").hidden) return;
  try { if(!busy && !sessionStorage.getItem(PENDING) && await syncSession()) return;
        if(sessionStorage.getItem(PENDING)) await pollReply(); else if(!busy && !(stream && stream.active)) await loadConversation(); }
  catch(e) { $("chat-status").textContent = navigator.onLine ? e.message : "Hors ligne · reconnexion automatique…"; }
},4000);
setInterval(loadKanban,10000);
// Mise à jour automatique : après un déploiement, l'écran (iMac, Android) se recharge seul, sans F5,
// seulement quand rien n'est en cours (pas de saisie, pas d'envoi, pas de voix).
let uiVersion = null;
setInterval(async()=>{
  try {
    const v = (await (await fetch("/api/version", {cache:"no-store"})).json()).version;
    if(!uiVersion) { uiVersion = v; return; }
    const idle = !sending && !$("text").value.trim() && !attached.length && !(window.MCVoice && window.MCVoice.busy()) && !(stream && stream.active) && !document.querySelector("dialog[open]");
    if(v && v !== uiVersion && idle) location.reload();
  } catch(e) {}
}, 30000);
$("send").disabled = true;
start();

// Menu « ⚙ Modèle » du bas : modèle par fournisseur + options vocales, dans un panneau (hors fil).
(function(){
  const btn = $("modelbtn"), panel = $("model-panel"); if(!btn || !panel) return;
  async function open() {
    panel.hidden = false; panel.replaceChildren(node("p", "Chargement…", "hint"));
    let out; try { out = await api("/api/command", { id: session, command: "/model" }); } catch(e) { out = { ok: false, error: e.message }; }
    panel.replaceChildren();
    const head = node("div", "", "mp-head"); head.append(node("strong", "Modèle & voix"));
    const x = node("button", "✕", "btn ghost"); x.type = "button"; x.onclick = () => { panel.hidden = true; }; head.append(x); panel.append(head);
    if(out.ok === false) panel.append(node("p", "⚠ " + (out.error || "Indisponible"), "error"));
    else {
      panel.append(node("p", (out.model_label || out.model || "?") + " (" + (out.provider || "?") + ")", "hint"));
      const box = node("div", "", "mp-models"); panel.append(box); modelPicker(box, out);
    }
    const v = node("div", "", "mp-voice"); v.append(node("strong", "Voix"));
    const spk = node("button", "", "btn"); spk.type = "button";
    const paint = () => { spk.textContent = localStorage.getItem("mc_speaker") === "off" ? "🔇 Réponse en texte" : "🔊 Réponse vocale"; };
    paint(); spk.onclick = () => { $("speakerbtn").click(); setTimeout(paint, 50); }; v.append(spk);
    const cur = parseFloat(localStorage.getItem("mc-voice-rate")) || 1.15;
    for(const r of [1, 1.15, 1.3, 1.5]) {
      const b = node("button", r + "×", "btn" + (Math.abs(r - cur) < 0.01 ? " primary" : "")); b.type = "button";
      b.onclick = () => { localStorage.setItem("mc-voice-rate", r); v.querySelectorAll(".rate").forEach(e => e.classList.remove("primary")); b.classList.add("primary"); };
      b.classList.add("rate"); v.append(b);
    }
    panel.append(v);
  }
  btn.addEventListener("click", () => { if(panel.hidden) open(); else panel.hidden = true; });
})();

// Pièces jointes : upload borné côté serveur, la référence est ajoutée au message (comme dans Telegram).
(function(){
  const pick = $("filepick"), btn = $("attachbtn"); if(!pick || !btn) return;
  btn.addEventListener("click", () => pick.click());
  pick.addEventListener("change", async () => {
    const f = pick.files[0]; pick.value = ""; if(!f) return;
    if(attached.length >= 5) { setBusy(busy, "5 pièces jointes maximum."); return; }
    setBusy(busy, "Envoi de " + f.name + "…");
    try {
      const res = await fetch("/api/upload", { method: "POST", headers: { "Content-Type": f.type || "application/octet-stream", "X-Arpagona": "1", "X-Gona": "1", "X-Filename": encodeURIComponent(f.name) }, body: f });
      const d = await res.json().catch(() => ({}));
      if(!res.ok || !d.ok) throw new Error(d.error || "Envoi du fichier refusé");
      attached.push(d); paintAttached(); setBusy(busy, ""); $("send").disabled = false;
    } catch(e) { setBusy(busy, "⚠ " + e.message); }
  });
})();

/* Dossier métier : projection des données autorisées, sans effet externe. */
const Pilotage = (()=>{
 function dossier(t){const rows=String(t.body||'').split(/\r?\n/).map(l=>l.replace(/^\s*[-*#]+\s*/, '').trim());
 const field=(prefix,missing)=>{for(const r of rows){const i=r.indexOf(':');if(i>0 && prefix.includes(r.slice(0,i).trim().toLocaleLowerCase('fr')))return r.slice(i+1).trim()||missing;}return missing;};
 const rp=t.status==='done'&&t.report&&t.report.state!=='absent'?(t.report.conclusion||t.report.content||'').split(/\r?\n/).find(l=>l.trim()):'';
 return {result:rp?rp.replace(/^[\s#>*-]+/,'').slice(0,300):field(['état réel','résultat obtenu','dernière avancée'],'Aucun résultat renseigné.'),next:field(['prochaine action','prochaine étape'],'Prochain geste à préciser.'),wait:field(['qui attend qui','attente'],'Aucune attente renseignée.'),decision:field(['décision attendue','question à trancher'],'Aucune demande de décision explicite.')};}
 function context(t,value){return `[Dossier ${t.id} · ${t.title}]\n${value||''}`;}
 function show(t){const body=document.getElementById('detail-body');let box=document.getElementById('pilotage-dossier');if(!box){box=document.createElement('section');box.id='pilotage-dossier';body.before(box);}box.replaceChildren();const data=dossier(t);for(const [label,key] of [['Dernier résultat','result'],['Prochain geste','next'],['Qui attend qui','wait'],['À décider','decision']]){let p=document.createElement('p'),s=document.createElement('strong');s.textContent=label+' : ';p.append(s,document.createTextNode(data[key]));box.append(p);}const b=document.createElement('button');b.className='btn ghost';b.type='button';b.textContent='Parler de ce dossier dans le chat';b.onclick=()=>{const input=document.getElementById('text');if(!input)return;document.getElementById('card-dialog').close();document.querySelector('button[data-view="chat"]')?.click();if(!input.value.startsWith(`[Dossier ${t.id} ·`)){input.value=context(t,input.value);input.dispatchEvent(new Event('input',{bubbles:true}));}input.focus();};box.append(b);}
 return {dossier,context,show};})();
if(typeof module!=='undefined')module.exports=Pilotage;

// Tâches de fond (fil vivant T2) : pastille sous le message d'origine, ligne d'état, fiche, réponse ciblée.
(function(){
  const LABEL = {scheduled:"reportée", running:"en cours", waiting:"attend ton geste", blocked:"bloquée côté GONA", queued:"attend son tour",
    done:"terminée", failed:"échec", stopped:"arrêtée", unconfirmed:"sans nouvelles", partial:"clôture incomplète"};
  const ICON = {scheduled:"◷", running:"⏳", waiting:"👉", blocked:"⛔", queued:"⌛", done:"✅", failed:"❌", stopped:"⏹", unconfirmed:"◌", partial:"⚠"};
  const active = s => ["running", "waiting", "blocked", "queued", "unconfirmed"].includes(s);
  const say = t => t.label || LABEL[t.state] || t.state;
  const why = t => t.detail || t.reason || "";
  let data = {tasks:[], running:0, waiting:0, threshold:0, enabled:false}, sig = "", targetTask = null, ficheId = null, ficheDecision = null;
  let requestNo = 0, refreshing = false, trackingSig = null, ficheSig = null, submitting = false;
  const get = id => data.tasks.find(t => t.task === id);
  function pluralLine(d) {
    const parts = [], q = d.presence;   // mêmes nombres que la puce : une seule source (présence serveur, sans doublon)
    const run = q ? q.working : d.running, wait = q ? q.waiting : d.waiting,
      blk = q ? (q.blocked || 0) : (d.blocked || d.paused || 0), que = q ? (q.queued || 0) : d.queued,
      stale = q ? q.stale : d.unconfirmed;
    if(run) parts.push(run + (run > 1 ? " tâches en cours" : " tâche en cours"));
    if(wait) parts.push(wait + (wait > 1 ? " attendent" : " attend") + " ton geste");
    if(blk) parts.push(blk + (blk > 1 ? " bloquées" : " bloquée") + " côté GONA");
    if(que) parts.push(que + (que > 1 ? " attendent" : " attend") + " son tour");
    if(d.partial) parts.push(d.partial + (d.partial > 1 ? " clôtures incomplètes" : " clôture incomplète"));
    if(stale) parts.push(stale + (stale > 1 ? " tâches sans nouvelles" : " tâche sans nouvelles"));
    return parts.join(" · ");
  }
  // Esprit de GONA (en-tête du chat) : UN état issu de data.presence (calculé côté serveur, sans doublon).
  const NONE = {mode:"rest", count:0, working:0, waiting:0, blocked:0, queued:0, stale:0, tasks:{}};
  let spiritOpen = false, spiritSig = "";
  const plural = (n, one, many) => n + " " + (n > 1 ? many : one);
  function spiritSentence(p, unknown) {
    if(unknown) return "GONA : état inconnu (actualisation indisponible)";
    const parts = [];
    if(p.working) parts.push(plural(p.working, "tâche en cours", "tâches en cours"));
    if(p.waiting) parts.push(plural(p.waiting, "attend ton geste", "attendent ton geste"));
    if(p.blocked) parts.push(plural(p.blocked, "bloquée côté GONA", "bloquées côté GONA"));
    if(p.stale) parts.push(plural(p.stale, "tâche sans nouvelles", "tâches sans nouvelles"));
    if(p.queued) parts.push(plural(p.queued, "attend son tour", "attendent leur tour"));
    const head = {rest:"GONA est au repos", working:"GONA travaille", waiting:"À toi de jouer",
                  blocked:"GONA est bloqué de son côté, il reprend la main",
                  stale:"Sans nouvelles de la tâche en cours", queued:"GONA : rien ne tourne, des tâches attendent leur tour"}[p.mode] || "GONA";
    return parts.length ? head + " — " + parts.join(" · ") : head;
  }
  function paintSpirit(unknown) {
    const el = $("spirit"); if(!el) return;
    const p = Object.assign({}, NONE, unknown ? {} : data.presence || {});
    // « Réfléchit » = un tour de chat est réellement en cours (busy) alors qu'aucune tâche ne travaille : signal réel, jamais simulé.
    const thinking = !unknown && busy && ["rest", "queued", "stale"].includes(p.mode);
    const mode = unknown ? "unknown" : thinking ? "thinking" : p.mode, n = unknown ? 0 : thinking ? 0 : p.count;
    const also = (mode !== "waiting" && p.waiting) ? "waiting" : "";
    const sentence = thinking ? "GONA réfléchit à ta demande" : spiritSentence(p, unknown), sig = mode + "|" + n + "|" + also + "|" + sentence;
    el.dataset.state = mode; el.dataset.n = String(Math.min(n, 3)); if(also) el.dataset.also = also; else delete el.dataset.also;
    const num = $("spirit-n"); num.hidden = !(n > 0 && mode !== "rest"); num.textContent = n > 99 ? "99+" : String(n);
    el.title = sentence; el.setAttribute("aria-label", sentence + ". " + (spiritOpen ? "Masquer" : "Afficher") + " les tâches.");
    if(sig !== spiritSig) { spiritSig = sig; $("spirit-live").textContent = sentence; }   // annoncé seulement quand il change
  }
  function setSpiritOpen(open) {
    spiritOpen = open; const el = $("spirit"); el.setAttribute("aria-expanded", String(open));
    paintSpirit(spiritUnknown); paintLine();
    if(open) { const panel = $("tasks-panel"); panel.hidden = false; $("tasks-toggle").setAttribute("aria-expanded", "true"); }
  }
  let spiritUnknown = false;
  function paintLine() {
    const line = $("tasks-line"); if(!line) return;
    const p = data.presence || NONE;
    $("tasks-toggle").textContent = "⏳ " + (pluralLine(data) || "Rien en cours");
    line.hidden = !spiritOpen;   // plus de ligne permanente sous le chat : la puce de l'en-tête la révèle
    const panel = $("tasks-panel");
    if(line.hidden) panel.hidden = true;
    let rest = $("tasks-rest");
    if(!rest) { rest = node("p", "", "tasks-rest"); rest.id = "tasks-rest"; panel.after(rest); }
    rest.textContent = p.mode === "rest" ? (p.blocked ? "GONA est au repos." : "Aucune tâche ouverte : GONA est au repos.") : "";
    rest.hidden = p.mode !== "rest";
  }
  function pill(t) {
    const b = node("button", ICON[t.state] + " Tâche · " + t.title + " — " + say(t) + (why(t) ? " · " + why(t) : ""), "task-pill " + t.state);
    b.type = "button"; b.dataset.task = t.task; b.title = "Ouvrir la fiche de la tâche";
    b.onclick = () => openFiche(t.task);
    return b;
  }
  function paint() {
    const line = $("tasks-line"); if(!line) return;
    const panel = $("tasks-panel"); panel.replaceChildren();
    for(const t of data.tasks.filter(x => active(x.state))) panel.append(pill(t));
    const done = data.tasks.filter(x => x.state === "done" || x.state === "partial");   // terminées des dernières 24 h
    if(done.length) {
      const sep = node("p", "Terminées (24 h)", "hint tasks-done-sep"); sep.classList.add("tasks-done-sep"); panel.append(sep);
      for(const t of done) panel.append(pill(t));
    }
    for(const e of data.extra || []) {   // signaux récents de GONA hors chat : lisibles, sans fiche
      const b = node("span", ICON.running + " Carte · " + e.title + " — " + LABEL.running, "task-pill running extra"); b.dataset.task = e.task; panel.append(b);
    }
    paintLine(); paintSpirit(spiritUnknown);
    document.querySelectorAll("#log .task-pills").forEach(x => x.remove());
    const by = {};
    for(const t of data.tasks) if(t.origin) (by[t.origin] = by[t.origin] || []).push(t);
    for(const [origin, list] of Object.entries(by)) {
      const msg = document.querySelector('#log .msg.user[data-submission="' + CSS.escape(origin) + '"]'); if(!msg) continue;
      const box = node("div", "", "task-pills"); for(const t of list) box.append(pill(t)); msg.append(box);
    }
  }
  function renderTracking() {
    const tracking = data.tasks.concat(data.deferred || []);
    const list = tracking.map(t => ({id:t.task, title:t.title, label:say(t), detail:why(t), state:t.state,
      closed: !active(t.state) && t.state !== "scheduled", progress:t.progress, closure:t.closure, result:t.result || ""}));
    const next = JSON.stringify(tracking);
    if(next !== trackingSig) {
      trackingSig = next;
      if(Suivi.classic()) TaskTracking.list($("tracking-list"), list, openFiche);
      else Suivi.tasks($("tracking-list"), tracking);
    }
    $("tracking-status").textContent = data.enabled ? "" : "Le suivi des tâches est désactivé.";
  }
  async function refresh() {
    if(!session || $("app-view").hidden || refreshing) return;
    refreshing = true;
    try { data = await api("/api/tasks"); }
    catch(e) { $("tracking-status").textContent = "Actualisation indisponible."; spiritUnknown = true; paintSpirit(true); return; }
    finally { refreshing = false; }
    spiritUnknown = false;
    if($("app-view").dataset.view === 'tasks') renderTracking();
    const s = JSON.stringify([data.tasks.map(t => [t.task, t.state, t.title, t.origin, t.detail, t.label]), (data.extra || []).map(e => e.task)]);
    if(s !== sig || !document.querySelector("#log .task-pills") && data.tasks.some(t => t.origin)) { sig = s; paint(); }
    else { paintLine(); paintSpirit(false); }
    if(!$("task-threshold").matches(":focus") && data.threshold) $("task-threshold").value = data.threshold;
    if(ficheId && $("task-dialog").open) fillFiche(ficheId).catch(() => {});
  }
  function setTarget(task, title) {
    targetTask = {task, title};
    $("reply-chip-text").textContent = "↪ Réponse à la tâche : " + title; $("reply-chip").hidden = false; $("text").focus();
  }
  function clearTarget() { targetTask = null; $("reply-chip").hidden = true; }
  function agoText(sec) {
    sec = Math.max(0, Number(sec) || 0);
    if(sec < 60) return "à l’instant";
    if(sec < 3600) return "il y a " + Math.floor(sec / 60) + " min";
    return "il y a " + Math.floor(sec / 3600) + " h " + String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
  }
  const LIFE_SAY = {battement:"signe de vie", commentaire:"commentaire de GONA", preuve:"preuve déposée",
                    plan:"plan mis à jour", "événement":"activité de la tâche"};
  // État vivant de la fiche : dernier résultat vérifié (heure), action en cours, suite si connue, dernière activité.
  // Rien n'est inventé : tout vient de la carte relue par le serveur (aucun pourcentage, aucun faux battement).
  function fillLive(t) {
    const box = $("task-live"); if(!box) return;
    const lines = [];
    const lr = t.last_result;
    lines.push(["Dernier résultat", lr && lr.text ? lr.text + " · " + stamp(lr.at) : "aucun résultat vérifié pour l’instant"]);
    if(t.current) lines.push(["Action en cours", t.current]);
    if(t.next_step) lines.push(["Suite", t.next_step]);
    const life = t.life || {};
    if(life.at) lines.push(["Dernière activité", (LIFE_SAY[life.source] || "activité") + " à " + stamp(life.at) + " (" + agoText(life.age) + ")"]);
    box.replaceChildren(...lines.map(([k, v]) => {
      const p = document.createElement("p"); p.className = "live-line";
      const s = document.createElement("span"); s.className = "live-k"; s.textContent = k;
      p.append(s, document.createTextNode(v)); return p;
    }));
    box.hidden = !lines.length;
  }
  async function fillFiche(id) {
    const req = ++requestNo;
    const t = await api("/api/task?id=" + encodeURIComponent(id));
    if(id !== ficheId || req !== requestNo) return;
    const signature = JSON.stringify(t.progress);
    if(signature !== ficheSig) { ficheSig = signature; TaskTracking.detail($("task-plan"), t.progress, "fiche:" + t.task); }
    ficheDecision = null;   // règle À toi : aucune décision ne se répond dans la fiche
    $("task-title").textContent = Suivi.subject(t.title);
    $("task-meta").textContent = ICON[t.state] + " " + LABEL[t.state] + " · " + (t.worker_route ? t.worker_route + " · " : "") + t.task + " · coût " + (t.cost || 0).toFixed(2) + " $ (point d’étape à " + (t.threshold || 0).toFixed(2) + " $)";
    $("task-done").textContent = t.done_when ? "Condition de fin : " + t.done_when : "";
    const att = t.atoi || {};
    const neutral = att.texte || why(t);
    $("task-question").hidden = !neutral; $("task-question").textContent = neutral;
    fillLive(t);
    $("task-consequences").hidden = true; $("task-consequences").textContent = "";
    $("task-atoi-box").hidden = !(att.etat === "atoi" || att.etat === "repondu");
    const finished = t.state === "done" || t.state === "failed" || t.state === "partial";   // terminée : l'aperçu tronqué cède la place au rapport complet
    $("task-closure").hidden = !t.closure; $("task-closure").textContent = t.closure ? (t.closure.verdict === "partial" && !t.closure.regularised ? "Attention : " : "") + t.closure.text : "";
    $("task-result").hidden = !t.result; $("task-result").textContent = t.result ? (finished ? "Aperçu : " : "Résultat : ") + t.result : "";
    $("task-read-report").hidden = !finished; $("task-read-report").onclick = () => { $("task-dialog").close(); openCard(id); };
    $("task-steps").replaceChildren(...(t.steps || []).map(s => node("li", stamp(s.ts) + " · " + s.text)));
    $("task-comments").replaceChildren(...(t.comments || []).map(c => node("p", c.author + " · " + c.text)));
    const open = active(t.state);
    Suivi.management(t, $("task-management"));
    $("task-stop").hidden = !open || !(t.can_stop ?? (t.conv || t.origin)) || att.etat === "atoi";
  }
  async function openFiche(id) {
    if(submitting) return;
    ficheId = id; ficheDecision = null; ficheSig = null;
    $("task-error").textContent = "";
    try { await fillFiche(id); }
    catch(e) { if(ficheId === id) $("tracking-status").textContent = e.message; return; }
    if(ficheId === id && !$("task-dialog").open) $("task-dialog").showModal();
  }
  async function stopTask(id, btn) {
    if(!confirm("Arrêter sans archiver ? La carte restera dans « Arrêtées ».")) return false;
    if(btn) btn.disabled = true;
    try { await api("/api/task/stop", {task:id}); await refresh(); if($("task-dialog").open) await fillFiche(id); return true; }
    catch(e) { $("task-error").textContent = e.message; $("chat-status").textContent = "⚠ " + e.message; }
    finally { if(btn) btn.disabled = false; }
  }
  function noticeButtons(el, ref) {
    const row = node("div", "", "notice-actions");
    const known = () => get(ref.task);
    if(ref.type === "checkpoint") {
      const cont = node("button", "Continuer", "btn ghost"); cont.type = "button"; cont.onclick = () => row.remove();
      const stop = node("button", "■ Stop", "btn danger"); stop.type = "button"; stop.onclick = async () => { if(await stopTask(ref.task, stop)) row.remove(); };
      row.append(cont, stop);
    }
    // Plus de « Répondre » depuis une notification de carte (règle À toi) : une décision se prend dans « À toi ».
    if(ref.type === "kanban" && ref.atoi) {
      const at = node("button", "Ouvrir À toi", "btn ghost notice-atoi"); at.type = "button";
      at.onclick = ouvrirAtoi; row.append(at);
    }
    el.append(row);
  }
  $("spirit").onclick = () => setSpiritOpen(!spiritOpen);
  addEventListener("keydown", ev => { if(ev.key === "Escape" && spiritOpen && !document.querySelector("dialog[open]") && ($("tasks-line").contains(document.activeElement) || document.activeElement === $("spirit"))) { setSpiritOpen(false); $("spirit").focus(); } });
  document.addEventListener("visibilitychange", () => { const el = $("spirit"); if(document.hidden) el.dataset.paused = "1"; else delete el.dataset.paused; });
  $("tasks-toggle").onclick = () => { const p = $("tasks-panel"); p.hidden = !p.hidden; $("tasks-toggle").setAttribute("aria-expanded", String(!p.hidden)); };
  $("tasks-view-shortcut").onclick = () => openView("tasks", false);
  $("reply-chip-x").onclick = clearTarget;
  $("report-reply-x").onclick = clearReportReply;
  $("task-close").onclick = () => $("task-dialog").close();
  $("task-dialog").addEventListener('close', () => { if(!$("task-dialog").open) { ficheId = null; ++requestNo; } });
  $("task-stop").onclick = () => ficheId && stopTask(ficheId, $("task-stop"));
  $("task-open-card").onclick = () => { const id = ficheId; $("task-dialog").close(); if(id) openCard(id); };
  $("task-atoi").onclick = () => { $("task-dialog").close(); ouvrirAtoi(); };
  $("task-threshold-save").onclick = async () => {
    try { const r = await api("/api/task/threshold", {value: $("task-threshold").value}); $("task-threshold-msg").textContent = "✓ Seuil : " + r.threshold + " $"; }
    catch(e) { $("task-threshold-msg").textContent = "⚠ " + e.message; }
  };
  window.Tasks = {stopTask, repaintSpirit: () => paintSpirit(spiritUnknown), refresh, paint, noticeButtons, openFiche, target: () => targetTask, clearTarget, setTarget,
                  state: () => data};
  setInterval(refresh, 4000); setTimeout(refresh, 600);
})();
