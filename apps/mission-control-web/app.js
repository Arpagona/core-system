"use strict";
const $ = (id) => document.getElementById(id);
// Appli Android (WebView déjà décalée sous la barre d'état) : le bandeau ne compte pas l'encoche une seconde fois.
if (window.AndroidMic || window.AndroidLiveCall || window.AndroidLiveMic) document.documentElement.classList.add("in-app");
// Texte de l'agent : Markdown rendu par markdown.js (tout le texte est échappé avant les balises) ; repli : texte brut.
const fmt = (text) => typeof renderMarkdown === "function" ? renderMarkdown(text) : null;
function setBubbleText(el, text, role) {
  const html = role === "assistant" ? fmt(text) : null;
  if (html === null) el.textContent = text; else el.innerHTML = html;
}
const HEADERS = { "Content-Type": "application/json", "X-Arpagona": "1" };
let busy = false;      // une réponse est en cours : le composeur reste actif (steer ou file côté serveur)
let sending = false;   // un envoi est en vol
let streaming = false; // le flux de la réponse en direct est affiché dans ce navigateur
const LIBELLES = { planifie: "Planifié", en_preparation: "Brouillon en préparation", pret: "Prêt",
  en_attente: "À valider", approuve: "Approuvé · prêt à envoyer", refuse: "Refusé", envoye: "Envoyé",
  echec: "Échec", annule: "Annulé" };
const MISSION = { en_cours: "En cours", terminee: "Terminée", echouee: "Échouée", arretee: "Arrêtée" };
const ARRET = { demande: "arrêt demandé", depassement_plafond: "plafond dépassé", plafond_mensuel: "plafond mensuel atteint", arret_moteur: "arrêté par le moteur" };
const CERTITUDES = { certain: "certaine", probable: "probable", a_confirmer: "à confirmer" };
const libelle = (code) => LIBELLES[code] || code;

function show(view) {
  $("login-view").hidden = view !== "login";
  $("app-view").hidden = view !== "app";
  $("who").hidden = view !== "app";
  for (const id of ["user-toggle", "nav-toggle"]) $(id).hidden = view !== "app";
  document.body.classList.toggle("app-on", view === "app");   // bandeau en colonne à droite une fois connecté
  if (view !== "app") {
    document.body.classList.remove("user-open", "nav-open");
    ++trackingGeneration; trackingSig = null; openTaskId = null; taskDecision = null;
    $("tracking-list").replaceChildren(); $("tracking-status").textContent = "";
    if ($("task-dialog").open) $("task-dialog").close();
    for (const id of ["user-toggle", "nav-toggle"]) $(id)?.setAttribute("aria-expanded", "false");
  }
}

function addMessage(role, text, status, id) {
  const el = document.createElement("div");
  el.className = "msg " + role + (status === "failed" ? " failed" : "");
  if (id) el.dataset.mid = String(id);  // l'identifiant de message sert d'ancre aux pastilles de tâche
  setBubbleText(el, text, role);
  $("log").appendChild(el);
  $("log").scrollTop = $("log").scrollHeight;
  return el;
}

function addReceipt(receipt) {
  const el = document.createElement("div");
  el.className = "receipt" + (receipt.statut === "terminee" ? "" : " receipt-" + receipt.statut);
  el.setAttribute("role", "note");
  el.textContent = receipt.texte;
  $("log").appendChild(el);
  return el;
}

let seenMessages = -1;
async function loadConversation() {
  const res = await fetch("/api/conversation");
  if (res.status === 401) { show("login"); return; }
  const data = await res.json();
  const log = $("log");
  seenMessages = data.messages.length;
  // l'utilisateur était en bas (ou le fil est vide) : on le garde en bas une fois pastilles et fiches posées
  const wasAtBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 100;
  log.replaceChildren();
  let pending = false, previous = null;
  for (const m of data.messages) {
    if (previous !== null && previous !== m.conversation) {
      const separator = document.createElement("div");
      separator.className = "session-break";
      separator.textContent = "nouvelle session · contexte repris";
      $("log").appendChild(separator);
    }
    previous = m.conversation;
    let el;
    if (m.status === "pending") { pending = true; el = addMessage(m.role, "…", m.status, m.id); }
    else el = addMessage(m.role, m.text, m.status, m.id);
    if (m.task) attachToTask(el, m.task, data.tasks || []);
    if (m.receipt) addReceipt(m.receipt);
  }
  for (const q of data.queued || []) addMessage("user", q.text, "queued").classList.add("queued");
  renderTasks(data.tasks || []);
  if (wasAtBottom) log.scrollTop = log.scrollHeight;  // attachToTask/renderTasks agrandissent le fil après addMessage
  const waiting = pending || (data.queued || []).length > 0;
  setBusy(waiting, waiting ? "Une réponse est en cours. Vous pouvez continuer à écrire : le message rejoint le tour ou attend la fin." : "");
  const open = (data.tasks || []).some(t => t.statut === "en_cours" || t.statut === "attend");
  clearTimeout(convTimer);
  if (waiting || open) convTimer = setTimeout(loadConversation, waiting ? 3000 : 5000);
}

// --- tâches de fond : pastille sous le message d'origine, ligne d'état, fiche ---------------------------------
let convTimer = null, openTaskId = null, taskDecision = null, taskPlanSig = null;
let trackingSig = null, trackingGeneration = 0, trackingBusy = false, taskRequest = 0, taskSending = false;
async function loadTracking() {
  if(trackingBusy || $("app-view").hidden || $("view-tasks").hidden) return;
  trackingBusy = true; const generation = trackingGeneration;
  try {
    const res = await fetch('/api/tasks');
    if(generation !== trackingGeneration) return;
    if(res.status === 401) { show('login'); return; }
    if(!res.ok) throw new Error('Actualisation indisponible.');
    const data = await res.json();
    if(generation !== trackingGeneration) return;
    const tasks = data.tasks.map(t => ({id:t.id,title:t.titre,label:t.decision ? 'Réponse attendue' : (TASK_STATE[t.statut]?.[1] || t.statut),
      closed: !['en_cours','attend'].includes(t.statut),progress:t.progress,decision:t.decision}));
    const sig = JSON.stringify(tasks);
    if(sig !== trackingSig) { trackingSig = sig; TaskTracking.list($("tracking-list"), tasks, openTask); }
    $("tracking-status").textContent = "";
  } catch(e) { if(generation === trackingGeneration) $("tracking-status").textContent = "Actualisation indisponible."; }
  finally { trackingBusy = false; }
}
$("tasks-line").addEventListener('click', () => openView('tasks', false));
setInterval(() => {
  loadTracking();
  if(openTaskId !== null && $("task-dialog").open && !taskSending) fillTask(openTaskId).catch(() => {});
}, 4000);
const TASK_STATE = { en_cours: ["running", "en cours"], attend: ["waiting", "t'attend"], terminee: ["done", "terminée"],
  echouee: ["failed", "en échec"], arretee: ["stopped", "arrêtée"] };

function renderTasks(tasks) {
  const running = tasks.filter(t => t.statut === "en_cours").length, waiting = tasks.filter(t => t.statut === "attend").length;
  const line = $("tasks-line");
  const plural = (n, one, many) => n + " " + (n > 1 ? many : one);
  const parts = [];
  if (running) parts.push(plural(running, "tâche en cours", "tâches en cours"));
  if (waiting) parts.push(waiting > 1 ? waiting + " t'attendent" : "1 t'attend");
  line.hidden = parts.length === 0;
  line.textContent = parts.join(" · ");
  line.classList.toggle("has-waiting", waiting > 0);
  for (const t of tasks) {
    const anchor = document.querySelector('#log .msg[data-mid="' + t.origine + '"]');
    if (!anchor) continue;
    let box = anchor.querySelector(":scope > .task-pills");
    if (!box) { box = document.createElement("div"); box.className = "task-pills"; anchor.appendChild(box); }
    const [cls, label] = TASK_STATE[t.statut] || ["done", t.statut];
    const pill = document.createElement("button");
    pill.type = "button"; pill.className = "task-pill " + cls; pill.dataset.task = String(t.id);
    pill.textContent = "● " + t.titre + " · " + label;
    pill.addEventListener("click", () => openTask(t.id));
    box.appendChild(pill);
  }
}

function attachToTask(el, taskId, tasks) {
  el.classList.add("task-msg"); el.dataset.task = String(taskId);
  const task = tasks.find(t => t.id === taskId);
  if (el.classList.contains("assistant") && task && task.statut === "attend" && task.question && el.textContent.includes(task.question)) {
    const reply = document.createElement("button");
    reply.type = "button"; reply.className = "btn ghost task-reply-chip"; reply.textContent = "↪ Répondre";
    reply.addEventListener("click", () => openTask(taskId, true));
    el.appendChild(reply);
  }
}

async function openTask(id, focusReply) {
  if(taskSending) return;
  openTaskId = id; taskDecision = null; taskPlanSig = null;
  $("task-reply-text").value = ""; $("task-error").textContent = "";
  try {
    if(!await fillTask(id)) return;
    if(!$("task-dialog").open) $("task-dialog").showModal();
    if(focusReply && taskDecision) $("task-reply-text").focus();
  } catch(e) { if(openTaskId === id) $("tracking-status").textContent = "La fiche ne répond pas."; }
}
async function fillTask(id) {
  const req = ++taskRequest;
  const res = await fetch("/api/tasks/show?id=" + encodeURIComponent(id));
  if(openTaskId !== id || req !== taskRequest) return false;
  if (res.status === 401) { show("login"); return; }
  const t = await res.json().catch(() => ({}));
  if(openTaskId !== id || req !== taskRequest) return false;
  if(res.status !== 200) {
    ($("task-dialog").open ? $("task-error") : $("view-tasks").hidden ? $("chat-status") : $("tracking-status")).textContent = t.error || "Tâche introuvable.";
    return false;
  }
  const planSig = JSON.stringify(t.progress);
  if(planSig !== taskPlanSig) { taskPlanSig = planSig; TaskTracking.detail($("task-plan"), t.progress); }
  const decision = t.decision?.id || null;
  if(taskDecision !== decision) {
    if(taskDecision && decision && $("task-reply-text").value) $("task-error").textContent = "La question a changé. Vérifiez la nouvelle demande.";
    $("task-reply-text").value = "";
  }
  taskDecision = decision;
  const [cls, label] = TASK_STATE[t.statut] || ["done", t.statut];
  $("task-title").textContent = t.titre;
  const state = $("task-state"); state.textContent = label; state.className = "task-pill " + cls;
  $("task-done-when").textContent = t.condition;
  $("task-cost").textContent = t.cout == null ? "non mesuré" : "≈ " + t.cout.toFixed(4) + " $ (estimé)" + (t.executions > 1 ? " · " + t.executions + " exécutions" : "");
  const steps = $("task-steps"); steps.replaceChildren();
  for (const s of t.etapes || []) steps.appendChild(node("li", s.nom + (s.n > 1 ? " × " + s.n : "")));
  $("task-steps-wrap").hidden = !(t.etapes || []).length;
  $("task-question").textContent = t.question || ""; $("task-question-wrap").hidden = !t.question;
  $("task-result").textContent = t.resultat || ""; $("task-result-wrap").hidden = !t.resultat;
  $("task-consequences").hidden = !decision;
  $("task-consequences").textContent = decision ? "Conséquences : " + (t.decision.consequences || "non renseignées") : "";
  $("task-reply-form").hidden = !decision;
  $("task-stop").hidden = !(t.statut === "en_cours" || t.statut === "attend");
  return true;
}

$("close-task").addEventListener("click", () => { openTaskId = null; $("task-dialog").close(); });
$("task-dialog").addEventListener("close", () => { openTaskId = null; });
$("task-reply-form").addEventListener("submit", async ev => {
  ev.preventDefault();
  const text = $("task-reply-text").value.trim();
  const id = openTaskId, decision = taskDecision;
  if (!text || id === null || !decision || taskSending) return;
  const btn = ev.currentTarget.querySelector('[type=submit]');
  ++taskRequest; taskSending = true; btn.disabled = true;
  $("task-error").textContent = "";
  try {
    const res = await fetch("/api/tasks/reply", {method:"POST", headers:HEADERS, body:JSON.stringify({id, text, decision_id:decision})});
    const data = await res.json().catch(() => ({}));
    if(res.status !== 200) throw new Error(data.error || "Réponse impossible.");
    if(openTaskId === id) {
      $("task-reply-text").value = ""; $("task-reply-form").hidden = true; taskDecision = null;
      $("task-error").textContent = "✓ Réponse transmise. La tâche reprend.";
      await fillTask(id).catch(() => {});
    }
    loadTracking(); loadConversation();
  } catch(e) { if(openTaskId === id) $("task-error").textContent = e.message; }
  finally { taskSending = false; btn.disabled = false; }
});
$("task-stop").addEventListener("click", async () => {
  if (openTaskId === null) return;
  const res = await fetch("/api/tasks/stop", { method: "POST", headers: HEADERS, body: JSON.stringify({ id: openTaskId }) });
  const data = await res.json().catch(() => ({}));
  if (res.status !== 200) { $("task-error").textContent = data.error || "Arrêt impossible."; return; }
  $("task-dialog").close(); loadConversation();
});

function setBusy(on, label) {
  busy = on;
  $("send").disabled = sending;
  $("chat-status").textContent = label || "";
}

async function start() {
  const res = await fetch("/api/me");
  if (res.status !== 200) { show("login"); return; }
  meUser = await res.json();
  // Mode démo Laura : bouton réservé aux comptes autorisés ; une démo déjà ouverte reprend avant tout appel aux données réelles.
  if (typeof DemoLaura !== "undefined" && await DemoLaura.sync(meUser)) { show("app"); return; }
  if (typeof DemoPme !== "undefined" && await DemoPme.sync(meUser)) { show("app"); return; }
  resetKanban();
  $("who-name").textContent = meUser.name;
  document.querySelector('.tab[data-view="memoire"]').hidden = !meUser.memoire;  // pas de mémoire branchée pour ce compte : pas d'onglet
  applyPerso(meUser.perso);
  if (meUser.gona) {
    // Même hôte, port voisin : 8700 → 8710 (ou 18700 → 18710 sur l'iMac). La session de 90 jours est partagée.
    const sw = $("switch-gona");
    // atlas.arpagona.com (Cloudflare) → gona.arpagona.com ; sinon même hôte, port voisin (8700 → 8710).
    sw.href = location.hostname.endsWith(".arpagona.com") ? "https://gona.arpagona.com/"
      : location.protocol + "//" + location.hostname + ":" + (parseInt(location.port || "80", 10) + 10) + "/";
    sw.hidden = false;
  }
  show("app");
  await loadConversation();
  await loadModules();
  openView(Navigation.restore(localStorage));
  refreshBadge();
}

// Prise à modules (docs/MODULES.md) : chaque module ajoute un bouton et un écran, affiché dans un cadre.
// Sans module, ou si /api/modules ne répond pas, le menu reste celui du noyau.
async function loadModules() {
  document.querySelectorAll("[data-module]").forEach(el => el.remove());
  let entries = [];
  try {
    const res = await fetch("/api/modules", { headers: { "X-Arpagona": "1" } });
    if (res.status === 200) entries = Navigation.fromModules((await res.json()).modules);
  } catch (e) { entries = []; }
  Navigation.setModules(entries);
  if (!entries.length) { placeCompta(); return; }
  const before = [...document.querySelectorAll("#nav .rail-title")].pop();  // « Compte » reste en bas
  const workspace = document.querySelector("#app-view .workspace");
  let groupe = null;
  for (const m of entries) {
    if (m.groupe !== groupe) {
      groupe = m.groupe;
      const title = document.createElement("p");
      title.className = "rail-title"; title.dataset.module = ""; title.textContent = groupe;
      $("nav").insertBefore(title, before);
    }
    const tab = document.createElement("button");
    tab.className = "tab"; tab.dataset.view = m.view; tab.dataset.module = m.id; tab.textContent = m.titre;
    tab.addEventListener("click", () => openView(m.view));
    $("nav").insertBefore(tab, before);
    const section = document.createElement("section");
    section.id = "view-" + m.view; section.className = "page panel module-view"; section.hidden = true; section.dataset.module = m.id;
    const frame = document.createElement("iframe");
    frame.title = m.titre; frame.className = "module-frame"; frame.dataset.src = m.ecran;
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-downloads");
    section.appendChild(frame);
    workspace.appendChild(section);
  }
  placeCompta();
}
function openModuleFrame(view) {
  const frame = document.querySelector("#view-" + view + " .module-frame");
  if (frame && !frame.getAttribute("src")) frame.setAttribute("src", frame.dataset.src);  // chargé à la première ouverture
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
  $("log").replaceChildren();
  for (const id of ["compta-root", "pdca-root", "pilotage-root"]) $(id)?.replaceChildren();   // rien d'un compte ne reste à l'écran pour le suivant
  Navigation.setPerso([]);
  resetKanban();
  show("login");
});

$("chat-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const text = $("text").value.trim();
  if (!text || sending) return;
  sending = true; $("send").disabled = true;
  const wasStreaming = streaming;
  let res;
  try {
    res = await fetch("/api/chat", { method: "POST", headers: HEADERS, body: JSON.stringify({ text }) });
  } catch (err) {
    sending = false; $("send").disabled = false;
    $("chat-status").textContent = "Connexion perdue. Message non envoyé.";
    return;
  }
  sending = false; $("send").disabled = false;
  if (res.status === 401) { show("login"); return; }
  if (res.status !== 200) {
    const data = await res.json().catch(() => ({}));
    $("chat-status").textContent = data.error || "Envoi impossible.";
    if (res.status === 502) loadConversation();
    return;
  }
  if ((res.headers.get("Content-Type") || "").includes("application/json")) {
    // Message écrit pendant un tour : injecté dans le tour (steered) ou mis en file (queued). Jamais refusé.
    const data = await res.json().catch(() => ({}));
    $("text").value = "";
    if (data.state === "queued") addMessage("user", text, "queued").classList.add("queued");
    else addMessage("user", text);
    $("chat-status").textContent = data.state === "queued"
      ? "Message en attente : il part dès la fin de la réponse en cours."
      : "Message transmis à l’agent, qui le prend en compte dans son tour.";
    if (!wasStreaming) loadConversation();  // sans flux en direct, on relit l'état réel
    return;
  }
  $("text").value = "";
  addMessage("user", text);
  const bubble = addMessage("assistant", "");
  const body = document.createElement("span");
  bubble.appendChild(body);
  let raw = "";   // Pendant le flux : texte brut ; au dernier événement : Markdown.
  body.className = "msg-stream";
  streaming = true;
  setBusy(true, "L’agent prépare… Vous pouvez continuer à écrire.");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const line = buffer.slice(0, cut); buffer = buffer.slice(cut + 2);
        if (!line.startsWith("data: ")) continue;
        const ev = JSON.parse(line.slice(6));
        if (ev.type === "delta") { raw += ev.text; body.textContent = raw; }
        else if (ev.type === "tool" && ev.state === "started") { $("chat-status").textContent = "L’agent prépare… Vous pouvez continuer à écrire."; }
        else if (ev.type === "tool") { $("chat-status").textContent = "L’agent prépare… Vous pouvez continuer à écrire."; }
        else if (ev.type === "end") {
          raw = ev.text || raw; body.classList.remove("msg-stream"); setBubbleText(body, raw, "assistant");
          if (ev.status === "failed") bubble.classList.add("failed");
        }
        $("log").scrollTop = $("log").scrollHeight;
      }
    }
  } catch (err) { /* flux coupé : l'état réel est relu ci-dessous */ }
  streaming = false;
  await loadConversation();
});

$("text").addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); $("chat-form").requestSubmit(); }
});



const ADRESSE = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;
const RELANCE = { proposee: "Relance proposée", a_verifier: "Réponse non vérifiable", reportee: "Reportée",
  preparee: "Brouillon prêt : à approuver", reponse_recue: "Le client a répondu : aucune relance", envoyee: "Relance envoyée" };
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: HEADERS, body: JSON.stringify(body) }).catch(() => null);
  const data = r ? await r.json().catch(() => ({})) : {};
  return { ok: !!r && r.status < 300, status: r ? r.status : 0, data };
}
function updateRelancesBadge(devis) {
  const n = devis.filter(d => d.relance && ["proposee", "a_verifier"].includes(d.relance.statut)).length;
  const tab = document.querySelector('.tab[data-view="relances"]');
  if (!tab) return;
  tab.textContent = "Relances";
  if (n) { const b = document.createElement("span"); b.className = "badge"; b.textContent = String(n);
    b.setAttribute("aria-label", n + " relance(s) à traiter"); tab.append(b); }
}
// Source des réponses (reprise de GONA) : dit si l'absence de réponse peut être prouvée.
function sourceLine(src) {
  if (!src.configuree) return "Aucune source de réponses branchée : sans elle, vous confirmez vous-même « aucune réponse reçue » (valable 24 h).";
  const when = new Date(src.derniere_lecture * 1000).toLocaleString("fr-FR");
  return src.a_jour ? "Réponses lues (" + src.source + ") le " + when + "."
    : "Dernière lecture des réponses (" + src.source + ") le " + when + " : trop ancienne, l'absence de réponse n'est plus prouvée.";
}
async function loadRelances(message, onRef) {
  const res = await fetch("/api/devis").catch(() => null);
  if (!res || res.status !== 200) return;
  const data = await res.json();
  const box = $("relances-list");
  box.replaceChildren();
  updateRelancesBadge(data.devis);
  box.append(node("p", sourceLine(data.source || {}), "hint"));
  if (message && !onRef) box.append(node("p", message, "hint"));
  if (!data.devis.length) { box.append(node("p", "Aucun devis enregistré.", "hint")); return; }
  const df = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" });
  for (const q of data.devis) {
    const card = document.createElement("article");
    card.className = "card"; card.dataset.devis = q.ref;
    card.append(node("h3", q.ref + " — " + q.client + " — " + q.objet));
    if (message && onRef === q.ref) { const m = node("p", message, "notice"); m.setAttribute("role", "status"); card.append(m); }
    const r = q.relance;
    const meta = document.createElement("p"); meta.className = "meta";
    meta.append(node("span", r ? RELANCE[r.statut] : "Avant l’échéance", "tag" + (r && ["proposee", "a_verifier"].includes(r.statut) ? " wait" : "")),
      " envoyé le " + df.format(new Date(q.envoye_le * 1000)) + " · relance prévue le " + df.format(new Date(q.relance_le * 1000)));
    card.append(meta);
    const rep = q.reponse;
    card.append(node("p", rep.etat === "recue" ? "Réponse reçue le " + df.format(new Date(rep.recue_le * 1000)) + (rep.de ? " (" + rep.de + ")" : "")
      : rep.etat === "aucune" ? "Aucune réponse reçue (vérifié à l’instant)"
      : "Réponse non vérifiable : aucune source récente. Ce n’est pas une absence de réponse.", "meta"));
    const choose = r && r.statut === "proposee" && r.choix_obligatoire;
    const list = document.createElement("ul");
    let chosen = null;
    for (const c of q.contacts) {
      const li = document.createElement("li");
      if (choose && c.courriel) {
        const label = document.createElement("label");
        const radio = document.createElement("input"); radio.type = "radio"; radio.name = "contact-" + q.id; radio.value = c.id;
        radio.addEventListener("change", () => { chosen = c.id; });
        label.append(radio, " ");
        label.append(c.nom + " — " + c.courriel + (c.homonyme ? " (même nom que d’autres contacts du dossier)" : ""));
        li.append(label);
      } else {
        li.textContent = c.nom + " — " + (c.courriel || "adresse manquante") + (c.homonyme ? " (homonyme)" : "");
      }
      list.append(li);
    }
    card.append(node("p", "Destinataire(s) du dossier :", "meta"), list);
    if (choose) card.append(node("p", "Plusieurs contacts : choisissez le bon destinataire. Rien n’est choisi à votre place.", "hint"));
    if (r && r.blocage) card.append(node("p", "Blocage : " + r.blocage + ". Complétez le dossier, aucune adresse n’est devinée.", "hint"));
    if (r && r.reporte_jusqu_au && r.statut === "reportee") card.append(node("p", "Reportée jusqu’au " + df.format(new Date(r.reporte_jusqu_au * 1000)) + ".", "meta"));
    const actions = document.createElement("div"); actions.className = "actions";
    const act = (label, cls, fn) => { const b = node("button", label, "btn" + (cls ? " " + cls : "")); b.type = "button";
      b.addEventListener("click", async () => { b.disabled = true; await fn(); }); actions.append(b); };
    if (r && r.actions.includes("preparer")) act("Préparer le brouillon", "", async () => {
      const out = await post("/api/relances/preparer", { id: r.id, contact_id: chosen });
      if (out.ok) { $("chat-status").textContent = ""; loadRelances("Brouillon préparé : rendez-vous dans Approbations pour le relire et l’approuver.", q.ref); refreshBadge(); }
      else loadRelances(out.data.error || "Préparation impossible.", q.ref);
    });
    if (r && r.actions.includes("confirmer")) act("Confirmer : aucune réponse reçue", "", async () => {
      const out = await post("/api/devis/confirmer", { id: q.id }); loadRelances(out.ok ? "Confirmation enregistrée (valable 24 h)." : (out.data.error || "Confirmation impossible."), q.ref);
    });
    if (r && r.actions.includes("reporter")) {
      for (const j of [3, 7, 14]) act("Reporter de " + j + " j", "ghost", async () => {
        const out = await post("/api/relances/reporter", { id: r.id, jours: j }); loadRelances(out.ok ? "Relance reportée de " + j + " jours." : (out.data.error || "Report impossible."), q.ref);
      });
    }
    if (rep.etat !== "recue" && (!r || !["envoyee", "preparee"].includes(r.statut)))
      act("Le client a répondu", "ghost", async () => {
        const out = await post("/api/devis/reponse", { id: q.id }); loadRelances(out.ok ? "Réponse enregistrée : aucune relance." : (out.data.error || "Échec."), q.ref);
      });
    if (actions.children.length) card.append(actions);
    box.append(card);
  }
}
$("devis-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const contacts = $("devis-contacts").value.split("\n").map(l => l.trim()).filter(Boolean).map(l => {
    const m = l.match(/^(.*?)\s*<([^>]*)>\s*$/);
    return m ? { nom: m[1].trim(), courriel: m[2].trim() || null } : { nom: l, courriel: null };
  });
  const at = (v) => new Date(v + "T09:00:00").getTime() / 1000;
  const out = await post("/api/devis", { ref: $("devis-ref").value, client: $("devis-client").value, objet: $("devis-objet").value,
    envoye_le: at($("devis-envoye").value), relance_le: at($("devis-relance").value), contacts });
  $("devis-status").textContent = out.ok ? "Devis enregistré." : (out.data.error || "Enregistrement impossible.");
  if (out.ok) { $("devis-form").reset(); loadRelances(); }
});

async function loadEngagements() {
  const res = await fetch("/api/engagements");
  if (res.status !== 200) return;
  const data = await res.json();
  const box = $("engagements-list");
  box.replaceChildren();
  if (!data.engagements.length) { box.textContent = "Aucun engagement enregistré."; return; }
  const nf = new Intl.DateTimeFormat("fr-FR", { dateStyle: "full", timeStyle: "short" });
  for (const e of data.engagements) {
    const card = document.createElement("article");
    card.className = "card";
    const h = document.createElement("h3");
    h.textContent = e.client + " — " + e.sujet;
    const meta = document.createElement("p");
    meta.className = "meta";
    meta.textContent = nf.format(new Date(e.echeance * 1000)) + " · " + libelle(e.statut) + " · certitude " + (CERTITUDES[e.certitude] || e.certitude);
    const p = document.createElement("p");
    p.textContent = e.decision;
    card.append(h, meta, p);
    if (e.estimation) {
      const est = document.createElement("p"); est.className = "meta";
      est.textContent = e.estimation.disponible
        ? "Coût mensuel estimé : " + Number(e.estimation.cout_mensuel).toFixed(4) + " $ (" + e.estimation.passages_mesures + " passage(s) mesuré(s))"
        : "Coût mensuel : " + e.estimation.texte;
      card.append(est);
    }
    box.append(card);
  }
}

async function loadDrafts() {
  const res = await fetch("/api/drafts");
  if (res.status !== 200) return;
  const data = await res.json();
  const box = $("drafts-list");
  box.replaceChildren();
  updateBadge(data.drafts);
  if (!data.drafts.length) { box.textContent = "Aucun brouillon pour l’instant. À l’échéance d’un engagement, l’agent en prépare un ici."; return; }
  const df = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" });
  for (const d of data.drafts) {
    const card = document.createElement("article");
    card.className = "card";
    const h = document.createElement("h3");
    h.textContent = "Pour : " + d.cible;
    const meta = document.createElement("p");
    meta.className = "meta";
    const tag = document.createElement("span");
    tag.className = "tag" + (d.statut === "en_attente" ? " wait" : (d.statut === "refuse" ? " bad" : ""));
    tag.textContent = libelle(d.statut);
    meta.append(tag, " préparé le " + df.format(new Date(d.cree * 1000)));
    if (d.livraison) meta.append(" · " + d.livraison);
    const body = document.createElement("pre");
    body.textContent = d.corps;
    const envelope = document.createElement('p');
    envelope.className = 'meta';
    envelope.textContent = 'De : ' + (d.expediteur || 'non validé') + ' · Objet : ' + (d.sujet || 'non validé');
    card.append(h, envelope, meta, body);
    if (d.statut === "en_attente" && !ADRESSE.test(d.cible)) {
      card.append(node("p", "Adresse manquante : « " + d.cible + " » n’est pas une adresse courriel. Ce brouillon ne peut pas être approuvé. Refusez-le et préparez-le depuis le dossier du devis.", "hint"));
      const actions = document.createElement("div"); actions.className = "actions";
      const no = document.createElement("button"); no.className = "btn ghost"; no.textContent = "Refuser";
      no.addEventListener("click", async () => {
        no.disabled = true;
        await fetch("/api/drafts/decide", { method: "POST", headers: HEADERS, body: JSON.stringify({ id: d.id, approve: false, empreinte: d.empreinte }) });
        loadDrafts();
      });
      actions.append(no); card.append(actions);
    } else if (d.statut === "en_attente") {
      const actions = document.createElement("div");
      actions.className = "actions";
      const ok = document.createElement("button");
      ok.className = "btn"; ok.textContent = "Approuver";
      const no = document.createElement("button");
      no.className = "btn ghost"; no.textContent = "Refuser";
      const decide = async (approve) => {
        ok.disabled = no.disabled = true;
        const r = await fetch("/api/drafts/decide", { method: "POST", headers: HEADERS,
          body: JSON.stringify({ id: d.id, approve, empreinte: d.empreinte }) });
        if (r.status !== 200) {
          const err = await r.json().catch(() => ({}));
          $("chat-status").textContent = err.error || "Décision impossible.";
        }
        loadDrafts();
      };
      ok.addEventListener("click", () => decide(true));
      no.addEventListener("click", () => decide(false));
      actions.append(ok, no);
      card.append(actions);
    } else if (d.statut === "approuve") {
      const actions = document.createElement("div");
      actions.className = "actions";
      const copy = document.createElement("button");
      copy.className = "btn ghost"; copy.textContent = "Copier le texte";
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(d.corps); copy.textContent = "Copié ✓"; }
        catch (err) { const r = document.createRange(); r.selectNodeContents(body);
          const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); copy.textContent = "Texte sélectionné : Ctrl+C"; }
      });
      actions.append(copy);
      if (meUser && meUser.mail && !d.message_id && d.sujet && d.expediteur) {
        const mail = document.createElement("button");
        mail.className = "btn"; mail.textContent = "Envoyer par courriel";
        mail.addEventListener("click", async () => {
          if (!confirm('De : ' + d.expediteur + '\nÀ : ' + d.cible + '\nObjet : ' + d.sujet +
            '\n\nEnvoyer le message affiché ? L’envoi est définitif.')) return;
          mail.disabled = true;
          const r = await fetch("/api/drafts/send", { method: "POST", headers: HEADERS,
            body: JSON.stringify({ id: d.id, empreinte: d.empreinte }) }).catch(() => null);
          if (!r || r.status !== 200) {
            const err = r ? await r.json().catch(() => ({})) : {};
            $("chat-status").textContent = err.error || "Envoi impossible.";
          }
          loadDrafts();
        });
        actions.append(mail);
      } else {
        actions.append(node('span', d.message_id ? 'Tentative enregistrée : vérifier la livraison, aucun nouvel envoi.' :
          (!d.sujet || !d.expediteur ? 'Ancien brouillon : recréez-le pour valider objet et expéditeur.' :
          'Envoi non configuré sur cette instance.'), 'hint'));
      }
      card.append(actions);
    }
    box.append(card);
  }
}

function updateBadge(drafts) {
  const n = drafts.filter(d => d.statut === "en_attente").length;
  const tab = document.querySelector('.tab[data-view="drafts"]');
  tab.textContent = "Approbations";
  if (n) { const b = document.createElement("span"); b.className = "badge"; b.textContent = String(n);
    b.setAttribute("aria-label", n + " à valider"); tab.append(b); }
}
async function refreshBadge() {
  if ($("app-view").hidden) return;
  fetch("/api/devis").then(r => r.status === 200 ? r.json() : null).then(d => { if (d) updateRelancesBadge(d.devis); }).catch(() => {});
  if (!$("view-chat").hidden && seenMessages >= 0) {   // message spontané (ex. relance à proposer) : il arrive sans recharger
    fetch("/api/conversation").then(r => r.status === 200 ? r.json() : null)
      .then(d => { if (d && d.messages.length !== seenMessages) loadConversation(); }).catch(() => {});
  }
  const res = await fetch("/api/drafts").catch(() => null);
  if (!res || res.status !== 200) return;
  const data = await res.json();
  updateBadge(data.drafts);
  if (!$("view-drafts").hidden) loadDrafts();
}
setInterval(() => { if (!(typeof DemoLaura !== "undefined" && DemoLaura.active()) && !(typeof DemoPme !== "undefined" && DemoPme.active())) refreshBadge(); }, 10000);   // en démo : aucun appel réel

function duree(a, b) {
  if (!b) return "";
  const s = Math.max(0, Math.round(b - a));
  return s < 60 ? s + " s" : Math.round(s / 60) + " min";
}
async function loadMissions() {
  const res = await fetch("/api/missions");
  if (res.status !== 200) return;
  const data = await res.json();
  $("budget").textContent = "Dépensé sur 24 h : " + Number(data.depense_24h || 0).toFixed(3) +
    " $ · plafond jour " + data.plafond_jour + " $ · plafond mission " + data.plafond_mission + " $" +
    " · ce mois-ci : " + Number(data.depense_mois || 0).toFixed(3) + " $ sur " + data.plafond_mois + " $ · seuil d'alerte " + data.seuil_alerte + " $.";
  const box = $("missions-list");
  box.replaceChildren();
  if (!data.missions.length) {
    box.textContent = "Aucune mission pour l'instant. Chaque demande envoyée dans Conversation devient une mission suivie ici.";
    return;
  }
  const df = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" });
  for (const m of data.missions) {
    const card = document.createElement("article"); card.className = "card";
    const h = document.createElement("h3"); h.textContent = m.titre;
    const meta = document.createElement("p"); meta.className = "meta";
    const tag = document.createElement("span");
    tag.className = "tag" + (m.statut === "en_cours" ? " wait" : (m.statut === "echouee" ? " bad" : ""));
    tag.textContent = MISSION[m.statut] || m.statut;
    meta.append(tag, " " + df.format(new Date(m.debut * 1000)));
    const d = duree(m.debut, m.fin); if (d) meta.append(" · " + d);
    if (m.cout !== null && m.cout !== undefined) meta.append(" · " + Number(m.cout).toFixed(4) + " $");
    if (m.source_cout) meta.append(" (" + m.source_cout + ")");
    if (m.seuil_franchi) meta.append(" · seuil d'alerte franchi");
    if (m.arret && ARRET[m.arret]) meta.append(" · " + ARRET[m.arret]);
    card.append(h, meta);
    if (m.resultat) { const pre = document.createElement("pre"); pre.textContent = m.resultat; card.append(pre); }
    if (m.statut === "en_cours") {
      const actions = document.createElement("div"); actions.className = "actions";
      const stop = document.createElement("button"); stop.className = "btn ghost"; stop.textContent = "Arrêter";
      stop.addEventListener("click", async () => {
        stop.disabled = true;
        const r = await fetch("/api/missions/stop", { method: "POST", headers: HEADERS,
          body: JSON.stringify({ id: m.id }) }).catch(() => null);
        if (!r || r.status !== 200) {
          const err = r ? await r.json().catch(() => ({})) : {};
          $("budget").textContent = err.error || "Arrêt impossible.";
        }
        loadMissions();
      });
      actions.append(stop); card.append(actions);
    }
    box.append(card);
  }
}
setInterval(() => { if (!$("view-missions").hidden) loadMissions(); }, 5000);

async function loadAudit() {
  const res = await fetch("/api/audit?limit=200");
  if (res.status !== 200) return;
  const data = await res.json();
  const box = $("audit-list");
  box.replaceChildren();
  if (!data.evenements.length) { box.textContent = "Journal vide."; return; }
  const df = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" });
  const list = document.createElement("div"); list.className = "cards";
  for (const e of [...data.evenements].reverse()) {
    const row = document.createElement("p"); row.className = "meta";
    row.textContent = df.format(new Date(e.quand * 1000)) + " · " + e.action.replaceAll("_", " ") +
      (e.detail ? " · " + e.detail : "");
    list.append(row);
  }
  box.append(list);
}

// Voix : dictée par le navigateur (Chrome peut traiter l'audio sur son service), lecture locale.
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SR) {
  const mic = $("mic"); mic.hidden = false;
  let rec = null;
  mic.addEventListener("click", () => {
    if (rec) { rec.stop(); return; }
    rec = new SR(); rec.lang = "fr-FR"; rec.interimResults = true; rec.continuous = false;
    const base = $("text").value;
    rec.onresult = (ev) => {
      let t = "";
      for (const r of ev.results) t += r[0].transcript;
      $("text").value = (base ? base + " " : "") + t;
    };
    rec.onend = () => { mic.setAttribute("aria-pressed", "false"); rec = null; };
    mic.setAttribute("aria-pressed", "true");
    try { rec.start(); } catch (err) { mic.hidden = true; }
  });
}
if ("speechSynthesis" in window) {
  const sp = $("speak"); sp.hidden = false;
  sp.addEventListener("click", () => {
    const msgs = document.querySelectorAll("#log .msg.assistant");
    const last = msgs[msgs.length - 1];
    if (!last) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(last.textContent);
    u.lang = "fr-FR";
    speechSynthesis.speak(u);
  });
}

// Une page par rubrique : la navigation latérale n'affiche qu'une section à la fois.
// Modules personnels : un onglet n'existe que si le serveur l'accorde au compte (le serveur répond 404 aux autres).
function applyPerso(list) {
  Navigation.setPerso(list);
  const granted = Navigation.all();
  for (const view of Navigation.PERSO) { const tab = document.querySelector('.tab[data-view="' + view + '"]'); if (tab) tab.hidden = !granted.includes(view); }
  const some = (...views) => views.some(v => granted.includes(v));
  document.querySelector('.rail-title[data-group="cap"]').hidden = !some("pdca", "pilotage");
  placeCompta();
}
// Compta est un module : elle se range sous « Modules », juste après les modules branchés (ex. Ductia).
// Sans module branché, son propre titre « Modules » (caché par défaut) prend la place.
function placeCompta() {
  const tab = document.querySelector('.tab[data-view="compta"]'), fallback = document.querySelector('.rail-title[data-group="compta"]');
  if (!tab || !fallback) return;
  const granted = Navigation.all().includes("compta");
  tab.hidden = !granted;
  const group = [...document.querySelectorAll("#nav .rail-title[data-module]")].find(t => t.textContent === "Modules");
  fallback.hidden = !granted || !!group;
  if (!granted) return;
  if (!group) { fallback.after(tab); return; }
  let last = group;
  while (last.nextElementSibling && !last.nextElementSibling.classList.contains("rail-title")) last = last.nextElementSibling;
  if (last !== tab) last.after(tab);
}
const LOADERS = { pdca: () => PdcaUI.load(), pilotage: () => Cap.load(), compta: () => Compta.load(), relances: () => loadRelances(), memoire: () => loadMemoire(), engagements: () => loadEngagements(), drafts: () => loadDrafts(), kanban: () => loadKanban(),
  tasks: () => loadTracking(), missions: () => loadMissions(), reports: () => ComptesRendus.load(), audit: () => loadAudit(), settings: () => loadSettings() };
function openView(name, focus) {
  const view = Navigation.pick(name);
  document.querySelectorAll(".tab").forEach(t => {
    const on = t.dataset.view === view;
    t.classList.toggle("on", on);
    if (on) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current");
  });
  $("app-view").dataset.view = view;
  for (const v of Navigation.all()) { const el = $("view-" + v); if (el) el.hidden = v !== view; }
  if (view.startsWith("module-")) openModuleFrame(view);
  document.body.classList.remove("nav-open");
  $("nav-toggle")?.setAttribute("aria-expanded", "false");
  Navigation.remember(localStorage, view);
  if (LOADERS[view]) LOADERS[view]();
  if (view === "chat" && focus !== false) $("text").focus();
}
for (const tab of document.querySelectorAll(".tab")) tab.addEventListener("click", () => openView(tab.dataset.view));
// Retour Android (05/12) : le bouton ou le geste retour de l'appli appelle window.MCBack().
// true = la page a géré (fenêtre fermée, menu fermé, ou retour à la conversation par défaut) ; false = déjà sur la conversation → l'appli passe en arrière-plan.
window.MCBack = function () {
  if (window.MCLive && window.MCLive.active && window.MCLive.active()) return false;   // appel en cours : arrière-plan
  const dialogs = document.querySelectorAll("dialog[open]");
  if (dialogs.length) { try { dialogs[dialogs.length - 1].close(); } catch (e) {} return true; }
  for (const id of ["morebtn", "user-toggle"]) {
    const control = $(id);
    if (control?.getAttribute("aria-expanded") === "true") { control.click(); control.focus(); return true; }
  }
  if (document.body.classList.contains("nav-open")) { document.body.classList.remove("nav-open"); $("nav-toggle")?.setAttribute("aria-expanded", "false"); return true; }
  if ($("app-view").dataset.view !== "chat") { openView("chat", false); return true; }
  return false;
};
// Anciennes versions de l'appli Android (≤ v0.17) : leur retour fait « page précédente » et retombait sur l'écran « Connexion… ».
// Une entrée de garde dans l'historique garde le retour dans la page. Chrome ignore les entrées créées sans geste : les gardes se posent pendant un toucher.
if ((window.AndroidMic || window.AndroidLiveCall || window.AndroidLiveMic) && !window.AndroidBack) {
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
// Thème (variables CSS, attribut data-theme sur <html>) : choix local à l'appareil.
(function () {
  const sel = $("theme");
  for (const t of ArpagonaTheme.THEMES) { const o = document.createElement("option"); o.value = t.id; o.textContent = t.label; sel.appendChild(o); }
  sel.value = ArpagonaTheme.restore(localStorage);
  sel.addEventListener("change", () => { ArpagonaTheme.remember(localStorage, sel.value); ArpagonaTheme.apply(document, sel.value); });
})();
$("density").addEventListener("change", () => { Navigation.rememberDensity(localStorage, $("density").value); applyDensity($("density").value); });
function loadSettings() {
  $("settings-account").textContent = meUser ? meUser.name + " · identifiant " + meUser.login + (meUser.admin ? " · administrateur" : "") : "";
  $("settings-version").textContent = "Version de l'interface : " + (uiVersion || "inconnue");
}
$("settings-logout").addEventListener("click", () => $("logout").click());

const COLUMNS = [["todo", "À trier / À faire", ["triage", "todo"]], ["ready", "Prêt", ["ready"]], ["running", "En cours", ["running"]], ["blocked", "Bloqué / Planifié", ["blocked", "scheduled"]], ["review", "En revue", ["review"]], ["done", "Terminé", ["done"]]];
let selectedCard = null;
let kanbanScope = "all";
let meUser = null;
let kanbanTasks = [], kanbanLoadSequence = 0, cardOpenSequence = 0;
let kanbanSignature = "";
function sessionExpired() {
  resetKanban();
  show("login");
  $("login-error").textContent = "Session expirée. Reconnectez-vous pour continuer.";
  $("login").focus();
}
async function kanban(op, data) {
  const res = await fetch("/api/kanban/" + op, data ? {method:"POST", headers:HEADERS, body:JSON.stringify(data)} : {});
  const result = await res.json().catch(() => ({}));
  if (res.status === 401) { sessionExpired(); throw new Error("Session expirée : reconnectez-vous."); }
  if (!res.ok) throw new Error(result.error || "Kanban indisponible");
  return result;
}
// Version de l'interface servie : détecte un déploiement pour les clients déjà ouverts.
let uiVersion = null;
async function checkUiVersion() {
  try {
    const res = await fetch("/api/health", {cache:"no-store"});
    if (!res.ok) return;
    const current = (await res.json()).ui;
    if (!current) return;
    const stale = KanbanView.reloadNeeded(uiVersion, current);
    uiVersion = current;
    if (stale) location.reload();
  } catch (err) { /* réseau indisponible : réessai au prochain passage au premier plan */ }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkUiVersion(); });
setInterval(checkUiVersion, 300000);
function node(tag, text, cls) {
  const el = document.createElement(tag); el.textContent = text; if(cls) el.className = cls; return el;
}
function resetKanban() {
  kanbanLoadSequence++; cardOpenSequence++; selectedCard = null;
  kanbanTasks = []; kanbanSignature = ""; kanbanScope = "all";
  $("board").replaceChildren(); $("kanban-summary").textContent = "";
  $("comment-form").reset(); $("create-card").reset(); $("comments").replaceChildren();
  $("detail-body").textContent=""; $("block-form").reset();
  $("card-assignee").dataset.signature=""; fillAssignees($("card-assignee"),[]);
  $("kanban-status").textContent = "";
  $("kanban-search").value = ""; $("kanban-done").checked = false;
  $("kanban-mode").value = window.matchMedia("(max-width:720px)").matches ? "list" : "board";
  if ($("card-dialog").open) $("card-dialog").close();
  setKanbanScope("all");
}
function setKanbanScope(scope) {
  kanbanScope = scope;
  for (const key of ["all","mine","unassigned"]) {
    const active = key === scope, btn = $("scope-"+key);
    btn.className = "btn " + (active ? "on" : "ghost");
    btn.setAttribute("aria-pressed",String(active));
  }
  renderKanban();
}

// Never equate assignment with live execution. Signal timestamps are Unix seconds.
function projectSignal(t, now=Date.now()/1000) {
  const native=t.status==='running' && t.current_run_id && Number(t.last_heartbeat_at)>0 ? {at:Number(t.last_heartbeat_at),state:'run',label:'Exécution du dossier confirmée'} : null;
  const check=t.activity?.task===t.id ? t.activity : null;
  const s=native && (!check || native.at>=check.at) ? native : check;
  if(!s) return {text:'Aucune activité confirmée',kind:'quiet'};
  const age=now-s.at, time=new Date(s.at*1000).toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const stale=s.state==='run' && (age<0 || age>60);
  return {text:(stale?'Signal perdu · dernier signal':s.state==='run'?'En cours':s.state==='done'?'Terminé':'Interrompu')+' · '+s.label+' · '+time,kind:stale?'stale':s.state};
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
  const query = $("kanban-search").value, showDone = $("kanban-done").checked;
  const cards = KanbanView.filter(kanbanTasks,{scope:kanbanScope,login:meUser?.login,query,showDone});
  const mode = $("kanban-mode").value;
  $("kanban-reset").hidden = !query && kanbanScope === "all" && !showDone;
  const unassigned = cards.filter(t=>!t.assignee).length;
  $("kanban-summary").textContent = `${cards.length} ${cards.length>1 ? "cartes affichées" : "carte affichée"}` + (unassigned ? ` · ${unassigned} sans responsable` : "");
  const signature = JSON.stringify([mode,cards,cards.map(t=>projectSignal(t).kind)]);
  if (signature === kanbanSignature) return; // ne pas perdre le focus à chaque actualisation
  kanbanSignature = signature;
  const board = $("board"), focusId = document.activeElement?.dataset.cardId;
  const left = board.scrollLeft, top = board.scrollTop;
  board.replaceChildren(); board.classList.toggle("is-list",mode === "list");
  function cardButton(card) {
    const btn = node("button","","task"); btn.type = "button"; btn.dataset.cardId = card.id;
    btn.append(node("strong",card.title,"task-title"));
    const meta = node("span","","task-meta");
    const badge = node("span",KanbanView.label(card.status),"task-state"); badge.dataset.state = card.status;
    meta.append(badge,node("span",card.assignee || "Sans responsable",card.assignee ? "task-owner" : "task-owner unassigned"));
    btn.append(meta,node("small",card.id,"task-id")); decorateProject(btn,card);
    btn.addEventListener("click",()=>openCard(card.id)); return btn;
  }
  if (!cards.length) {
    const restantes = kanbanTasks.filter(t=>t.status !== "done" && t.status !== "archived").length;
    let aide;
    if (!kanbanTasks.length) aide = "Le tableau est vide. Créez une carte avec un résultat attendu et un responsable.";
    else if (!restantes && !showDone) aide = "Toutes les cartes sont terminées. Cochez « Afficher les terminées » pour les revoir.";
    else aide = "Aucune carte dans cette sélection. Effacez les filtres pour revoir le tableau.";
    board.append(node("p",aide,"kanban-empty"));
  } else if (mode === "list") {
    for (const card of KanbanView.order(cards)) board.append(cardButton(card));
  } else {
    const known = new Set(COLUMNS.flatMap(c=>c[2]));
    const groups = [...COLUMNS,["other","Autres états",null]];
    for (const [key,title,states] of groups) {
      if (key === "done" && !showDone) continue;
      const group = cards.filter(t=>states ? states.includes(t.status) : !known.has(t.status));
      if (key === "other" && !group.length) continue;
      const col = node("section","","column"); col.dataset.status = key;
      const h = node("h3",title); h.append(node("span",String(group.length))); col.append(h);
      if (!group.length) col.append(node("p","Aucune carte","column-empty"));
      for (const card of KanbanView.order(group)) col.append(cardButton(card));
      board.append(col);
    }
  }
  board.scrollLeft = left; board.scrollTop = top;
  if (focusId) [...board.querySelectorAll("[data-card-id]")].find(b=>b.dataset.cardId===focusId)?.focus({preventScroll:true});
}
async function loadKanban() {
  if ($("app-view").hidden || $("view-kanban").hidden || getComputedStyle($("view-kanban")).display === "none") return;
  const ticket = ++kanbanLoadSequence, login = meUser?.login;
  try {
    const result = await kanban("list");
    if (ticket !== kanbanLoadSequence || login !== meUser?.login) return;
    kanbanTasks = Array.isArray(result) ? result : (result.tasks || []);
    fillAssignees($("card-assignee"),kanbanTasks.map(t=>t.assignee).filter(Boolean));
    renderKanban(); if($("card-dialog").open && selectedCard){const t=kanbanTasks.find(x=>x.id===selectedCard);if(t)activityDetail(t)}
    $("kanban-status").textContent = "À jour · actualisation automatique toutes les 10 s";
  } catch(err) {
    if (ticket !== kanbanLoadSequence) return;
    kanbanSignature="";document.querySelectorAll(".project-signal").forEach(x=>{x.dataset.kind="stale";x.textContent="Actualisation interrompue · activité inconnue"});$("kanban-status").textContent = "Actualisation impossible : " + err.message + (kanbanTasks.length ? ". Dernières cartes conservées, elles peuvent être anciennes." : ". Réessayez depuis l'onglet Kanban.");
  }
}
function fillAssignees(select, owners) {
  const knownTeam = meUser?.team?.length ? meUser.team : owners;
  const logins = [...new Set([meUser?.login,...knownTeam].filter(Boolean))];
  const signature = JSON.stringify(logins);
  if (select.dataset.signature === signature) return;
  select.dataset.signature = signature;
  const previous = select.value;
  select.replaceChildren();
  for (const login of logins) {
    const o = node("option",login === meUser?.login ? login+" (moi)" : login); o.value = login; select.append(o);
  }
  if ([...select.options].some(o=>o.value===previous)) select.value=previous;
}
for (const scope of ["all","mine","unassigned"]) $("scope-"+scope).addEventListener("click",()=>setKanbanScope(scope));
$("kanban-search").addEventListener("input",renderKanban);
$("kanban-done").addEventListener("change",renderKanban);
$("kanban-mode").addEventListener("change",renderKanban);
$("kanban-reset").addEventListener("click",()=>{ $("kanban-search").value=""; $("kanban-done").checked=false; setKanbanScope("all"); });
async function openCard(id) {
  const ticket = ++cardOpenSequence; selectedCard = id;
  try {
    const result = await kanban("show?id=" + encodeURIComponent(id));
    if (ticket !== cardOpenSequence) return;
    const task = result.task || result;
    $("block-form").hidden = true; $("block-reason").value = "";
    $("create-card").hidden = true; $("card-detail").hidden = false;
    $("card-title").textContent = task.title;
    $("detail-body").textContent = task.body || "Sans description.";
    Pilotage.show(task); activityDetail(task);
    const blocking = [...(result.events || [])].reverse().find(e=>e.kind === "blocked" && e.payload?.reason);
    $("block-context").hidden = task.status !== "blocked" || !blocking;
    $("block-context").textContent = blocking ? "Pour reprendre : " + blocking.payload.reason : "";
    $("detail-meta").textContent = KanbanView.label(task.status) + " · " + (task.assignee || "Non affectée");
    $("comments").replaceChildren(...(result.comments || task.comments || []).map(c => node("p", (c.author || "Équipe") + " · " + (c.body || c.text || c.content || ""))));
    $("card-actions").replaceChildren();
    const canDecide = task.can_decide !== false;
    if (!canDecide) $("detail-meta").textContent += task.assignee ? " · décision réservée à " + task.assignee : " · sans responsable : affectez-la avant toute décision";
    if (!task.assignee) {
      const claim = node("button", "Me l'affecter", "btn");
      claim.addEventListener("click", async () => {
        claim.disabled = true;
        try { await kanban("assign", {id, assignee: meUser.login}); if (selectedCard===id && $("card-dialog").open) await openCard(id); await loadKanban(); }
        catch(err) { $("card-error").textContent = err.message; }
        finally { claim.disabled = false; }
      });
      $("card-actions").append(claim);
    }
    for(const [op, label] of canDecide ? [...(task.status === "done" ? [] : [["complete","Terminer"],...(task.status === "blocked" ? [["unblock","Débloquer"]] : ["ready","running"].includes(task.status) ? [["block","Bloquer"]] : [])]),["archive","Archiver"]] : []) {
      const b = node("button", label, "btn ghost");
      b.addEventListener("click", async () => {
        if (op === "block") { $("block-form").hidden=false; $("block-reason").focus(); return; }
        b.disabled = true;
        try { await kanban(op, {id});
          if(op === "archive" && selectedCard===id) closeCard(); else if (selectedCard===id && $("card-dialog").open) await openCard(id);
          await loadKanban();
        } catch(err) { $("card-error").textContent = err.message; }
        finally { b.disabled = false; }
      }); $("card-actions").append(b);
    }
    $("card-error").textContent = "";
    if(!$("card-dialog").open) $("card-dialog").showModal();
  } catch(err) { if (ticket===cardOpenSequence) $("kanban-status").textContent = err.message; }
}
$("new-card").addEventListener("click", () => {
  selectedCard = null; $("card-title").textContent = "Nouvelle carte";
  $("create-card").hidden = false; $("card-detail").hidden = true;
  cardOpenSequence++; selectedCard=null;
  $("create-card").reset(); $("card-error").textContent = ""; $("card-dialog").showModal();
});
function closeCard() { cardOpenSequence++; selectedCard=null; $("card-dialog").close(); }
$("close-card").addEventListener("click",closeCard);
$("card-dialog").addEventListener("cancel",()=>{cardOpenSequence++;selectedCard=null;});
$("cancel-block").addEventListener("click",()=>{$("block-form").hidden=true;});
$("block-form").addEventListener("submit",async ev=>{
  ev.preventDefault(); const reason=$("block-reason").value.trim(); if(!reason)return;
  const id=selectedCard, btn=ev.submitter; btn.disabled=true;
  try { await kanban("block",{id,text:reason}); if (selectedCard===id && $("card-dialog").open) await openCard(id); await loadKanban(); }
  catch(err){$("card-error").textContent=err.message;} finally{btn.disabled=false;}
});
$("create-card").addEventListener("submit", async ev => {
  ev.preventDefault(); const btn = ev.submitter; btn.disabled = true;
  try { await kanban("create", {title:$("card-name").value,body:$("card-body").value,assignee:$("card-assignee").value || undefined}); closeCard(); await loadKanban(); }
  catch(err) { $("card-error").textContent = err.message; }
  finally { btn.disabled = false; }
});
$("comment-form").addEventListener("submit", async ev => {
  ev.preventDefault(); const btn = ev.submitter; btn.disabled = true;
  try { await kanban("comment", {id:selectedCard,text:$("comment-text").value}); $("comment-text").value = ""; await openCard(selectedCard); }
  catch(err) { $("card-error").textContent = err.message; }
  finally { btn.disabled = false; }
});
setInterval(() => { if (!(typeof DemoLaura !== "undefined" && DemoLaura.active()) && !(typeof DemoPme !== "undefined" && DemoPme.active())) loadKanban(); }, 10000);
start();
checkUiVersion();

// Application installable (Android) : le service worker n'existe qu'en contexte sécurisé (HTTPS ou origine autorisée).
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
}
