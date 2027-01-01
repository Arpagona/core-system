/* Pastilles du menu et lecture synchronisée.
   Deux signaux : « à traiter » (action : reste jusqu'à résolution) et « non lu » (comptes rendus : s'efface à la lecture réelle).
   L'état vient du serveur (/api/notifs, flux SSE) : une lecture faite sur un appareil se voit sur les autres sans rechargement.
   Ce fichier est le seul à écrire les pastilles ; il ne touche ni au design de l'interface ni à proto.js. */
(function () {
  "use strict";
  var BADGES = { pdca: "atoi-badge", tasks: "tasks-badge", relances: "relances-badge", compta: "compta-badge", reports: "reports-badge" };
  var KEY_SEEN = "mc.reports.seen", KEY_SEEDED = "mc.notif.seeded", KEY_PENDING = "mc.notif.pending", KEY_DEVICE = "mc.notif.device";
  var HEADERS = { "Content-Type": "application/json", "X-Gona": "1" };
  var state = { snap: null, rev: -1, es: null, retry: null, poll: null, on: false, locallyRead: {}, seen: new WeakSet(), dwell: {} };

  function $(id) { return document.getElementById(id); }
  function ls(k, v) { try { if (v === undefined) return localStorage.getItem(k); if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} return null; }
  function device() { var d = ls(KEY_DEVICE); if (!d) { d = "d" + Math.random().toString(36).slice(2, 10); ls(KEY_DEVICE, d); } return d; }
  function pending() { try { var p = JSON.parse(ls(KEY_PENDING) || "[]"); return Array.isArray(p) ? p : []; } catch (e) { return []; } }
  function setPending(p) { ls(KEY_PENDING, p.length ? JSON.stringify(p.slice(-200)) : null); }

  // ---- affichage -------------------------------------------------------------------------------------------------
  function phrase(a, u) {
    var t = [];
    if (a) t.push(a + " à traiter");
    if (u) t.push(u + (u > 1 ? " non lus" : " non lu"));
    return t.join(", ");
  }
  function paintBadge(b, a, u) {
    if (!b) return;
    var n = a + u, txt = n > 99 ? "99+" : String(n), kind = a ? "action" : "unread", changed = false;
    if (!n) { if (!b.hidden) b.hidden = true; b.textContent = ""; b.removeAttribute("data-kind"); b.removeAttribute("aria-label"); return; }
    if (b.textContent !== txt) { b.textContent = txt; changed = true; }
    if (b.getAttribute("data-kind") !== kind) b.setAttribute("data-kind", kind);
    b.setAttribute("role", "img"); b.setAttribute("aria-label", phrase(a, u));
    if (b.hidden) b.hidden = false;
    else if (changed) { b.hidden = true; b.hidden = false; }   // même état final : réveille l'observateur du menu en groupes (il n'écoute que l'attribut hidden)
  }
  function render() {
    var s = state.snap; if (!s) return;
    var rub = s.rub || {}, tot = { a: 0, u: 0 };
    Object.keys(BADGES).forEach(function (v) {
      var r = rub[v] || {}, a = r.action || 0, u = r.unread || 0;
      if (v === "reports") u = Math.max(0, u - localExtra());
      var b = $(BADGES[v]); paintBadge(b, a, u);
      var tab = document.querySelector('#nav .tab[data-view="' + v + '"]');
      if (tab) { if (a || u) tab.setAttribute("data-notif", a ? "action" : "unread"); else tab.removeAttribute("data-notif"); }
      tot.a += a; tot.u += u;
    });
    // Menu replié : un seul signal agrégé (chaque élément compté une fois). Le tiroir ouvert montre déjà les pastilles : pas de doublon.
    var nb = $("nav-badge");
    if (nb) {
      var open = document.body.classList.contains("nav-open");
      paintBadge(nb, open ? 0 : tot.a, open ? 0 : tot.u);
      paintBadge($("chat-badge"), open ? 0 : tot.a, open ? 0 : tot.u);
    }
    var all = $("reports-readall"); if (all) all.hidden = !(rub.reports && rub.reports.unread - localExtra() > 0);
    decorate();
    document.dispatchEvent(new CustomEvent("notifs:changed", { detail: s }));
  }
  function localExtra() {   // lectures déjà faites ici mais pas encore confirmées par le serveur
    var n = 0, unread = (state.snap && state.snap.unread) || [];
    unread.forEach(function (k) { if (state.locallyRead[k]) n++; });
    return n;
  }
  function isUnread(k) { return !state.locallyRead[k] && ((state.snap && state.snap.unread) || []).indexOf(k) >= 0; }
  function decorate() {
    document.querySelectorAll("#reports-list article.report[data-key]").forEach(function (a) {
      var k = a.getAttribute("data-key"), u = isUnread(k), mark = a.querySelector(":scope .report-head .report-new");
      if (u) {
        a.setAttribute("data-unread", "1");
        if (!mark) { var h = a.querySelector(".report-head"), m = document.createElement("span"); m.className = "report-new"; m.textContent = "Non lu"; if (h) h.prepend(m); }
        watch(a, k);
      } else {
        a.removeAttribute("data-unread"); if (mark) mark.remove();
      }
    });
  }

  // ---- état serveur ----------------------------------------------------------------------------------------------
  function apply(s) {
    if (!s || s.enabled === false) { state.snap = null; clear(); return; }
    if (typeof s.rev === "number" && s.rev < state.rev) return;           // réponse plus ancienne que l'état déjà vu
    state.rev = s.rev; state.snap = s;
    var present = {}; (s.unread || []).forEach(function (k) { present[k] = 1; });
    Object.keys(state.locallyRead).forEach(function (k) { if (!present[k]) delete state.locallyRead[k]; });   // le serveur a confirmé
    render();
  }
  function clear() {
    Object.keys(BADGES).forEach(function (v) { paintBadge($(BADGES[v]), 0, 0); });
    paintBadge($("nav-badge"), 0, 0);
    paintBadge($("chat-badge"), 0, 0);
    document.querySelectorAll("#reports-list article.report[data-unread]").forEach(function (a) { a.removeAttribute("data-unread"); var m = a.querySelector(".report-new"); if (m) m.remove(); });
  }
  function jfetch(path, body) {
    var opt = { credentials: "same-origin", cache: "no-store" };
    if (body) { opt.method = "POST"; opt.headers = HEADERS; opt.body = JSON.stringify(body); }
    return fetch(path, opt).then(function (r) { return r.status === 200 ? r.json() : Promise.reject(r.status); });
  }
  function refresh() { return jfetch("/api/notifs").then(apply).catch(function () {}); }
  // Une action vient d'aboutir ailleurs dans l'interface (ex. devis validé) : on relit tout de suite l'état serveur.
  document.addEventListener("mc:notifs-refresh", function () { if (state.on) refresh(); });
  function flush() {
    var p = pending(); if (!p.length) return Promise.resolve();
    var keys = p.filter(function (x) { return x.k; }).map(function (x) { return x.k; }), tasks = p.filter(function (x) { return x.t; }).map(function (x) { return x.t; });
    var jobs = [];
    if (p.some(function (x) { return x.all; })) jobs.push(jfetch("/api/notifs/read", { all: true, device: device() }));
    if (keys.length) jobs.push(jfetch("/api/notifs/read", { keys: keys.slice(0, 200), device: device() }));
    tasks.forEach(function (t) { jobs.push(jfetch("/api/notifs/read", { task: t, device: device() })); });
    return Promise.all(jobs).then(function (r) { setPending([]); apply(r[r.length - 1]); }).catch(function () {});
  }
  function seed() {
    if (ls(KEY_SEEDED)) return Promise.resolve();
    var seen = parseFloat(ls(KEY_SEEN) || "0") || 0;
    return jfetch("/api/notifs/seed", { seen: seen }).then(function (s) { ls(KEY_SEEDED, "1"); ls(KEY_SEEN, null); apply(s); }).catch(function () {});
  }

  // ---- lecture --------------------------------------------------------------------------------------------------
  function send(payload, mark) {
    var p = pending();
    return jfetch("/api/notifs/read", Object.assign({ device: device() }, payload)).then(apply).catch(function (status) {
      if (status === 401 || status === 403) return;                       // session expirée : rien à rejouer
      p.push(mark); setPending(p);                                          // hors ligne : rejoué à la reconnexion
    });
  }
  function read(key) {
    if (!key || !isUnread(key)) return Promise.resolve();
    state.locallyRead[key] = 1; render();
    return send({ keys: [key] }, { k: key });
  }
  function readTask(task) {
    if (!task || !state.snap) return Promise.resolve();
    var any = false;
    document.querySelectorAll('#reports-list article.report[data-task="' + task + '"]').forEach(function (a) { var k = a.getAttribute("data-key"); if (isUnread(k)) { state.locallyRead[k] = 1; any = true; } });
    if (any) render();
    return send({ task: task }, { t: task });
  }
  function readAll() {
    ((state.snap && state.snap.unread) || []).forEach(function (k) { state.locallyRead[k] = 1; }); render();
    return send({ all: true }, { all: true });
  }
  // Un compte rendu entièrement visible dans sa tuile (sans bouton « lire la suite ») est lu quand il reste affiché ~2 s à l'écran.
  var io = null;
  function watch(a, k) {
    if (a.getAttribute("data-inline") !== "1" || state.seen.has(a) || !window.IntersectionObserver) return;
    state.seen.add(a);
    if (!io) io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        var key = e.target.getAttribute("data-key");
        if (e.isIntersecting && e.intersectionRatio >= 0.6 && document.visibilityState === "visible") {
          if (!state.dwell[key]) state.dwell[key] = setTimeout(function () { delete state.dwell[key]; read(key); }, 2000);
        } else if (state.dwell[key]) { clearTimeout(state.dwell[key]); delete state.dwell[key]; }
      });
    }, { threshold: [0, 0.6, 1] });
    io.observe(a);
  }
  document.addEventListener("click", function (ev) {   // ouvrir, déplier, parler d'un compte rendu = l'avoir lu
    var b = ev.target.closest && ev.target.closest("#reports-list article.report button");
    if (!b) return;
    var a = b.closest("article.report"); if (a) read(a.getAttribute("data-key"));
  }, true);
  document.addEventListener("click", function (ev) { var b = ev.target.closest && ev.target.closest("#reports-readall"); if (b) readAll(); });

  // ---- connexion -------------------------------------------------------------------------------------------------
  function openStream() {
    if (state.es || !window.EventSource) return;
    var es = new EventSource("/api/notifs/stream"); state.es = es;
    es.onmessage = function (e) { try { apply(JSON.parse(e.data)); } catch (x) {} flush(); };
    es.onerror = function () {
      if (es.readyState === 2) { state.es = null; schedule(); }           // fermé pour de bon (déconnexion, redémarrage) : on retente
    };
  }
  function schedule() {
    if (state.retry || !state.on) return;
    state.retry = setTimeout(function () { state.retry = null; if (!state.on) return; refresh().then(function () { flush(); openStream(); }); }, 15000);
  }
  function start() {
    if (state.on) return; state.on = true;
    // Les anciens reports locaux partent au serveur avant le premier comptage (pdca-ui.js, window.MCReportsSync).
    Promise.resolve(window.MCReportsSync).catch(function () {}).then(function () { return seed(); })
      .then(function () { return refresh(); }).then(function () { flush(); openStream(); });
    state.poll = setInterval(function () { if (!state.es || state.es.readyState !== 1) { refresh(); flush(); } }, 45000);   // filet si le flux est coupé (proxy, veille)
  }
  function stop() {
    state.on = false; state.rev = -1; state.snap = null; state.locallyRead = {}; state.seen = new WeakSet();
    if (state.es) { state.es.close(); state.es = null; }
    clearTimeout(state.retry); state.retry = null; clearInterval(state.poll); state.poll = null;
    clear();
  }
  function gate() { var av = $("app-view"); if (av && !av.hidden) start(); else if (state.on) stop(); }
  function boot() {
    var av = $("app-view"); if (!av) return;
    new MutationObserver(gate).observe(av, { attributes: true, attributeFilter: ["hidden"] });
    new MutationObserver(function () { render(); }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
    var list = $("reports-list"); if (list) new MutationObserver(decorate).observe(list, { childList: true });
    var rf = $("reports-filters");
    if (rf && !$("reports-readall")) {
      var b = document.createElement("button"); b.type = "button"; b.id = "reports-readall"; b.className = "btn ghost report-readall"; b.hidden = true; b.textContent = "Tout marquer comme lu";
      rf.after(b);
    }
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible" && state.on) { refresh(); flush(); } });
    addEventListener("online", function () { if (state.on) { refresh(); flush(); openStream(); } });
    gate();
  }
  // ---- réglages des notifications Android (seulement dans l'appli ≥ v0.20 : pont natif AndroidNotif) -------------------------------
  function androidReglages() {
    var N = window.AndroidNotif, host = $("view-settings");
    if (!N || !host || $("android-notifs")) return;
    var sec = document.createElement("section"); sec.id = "android-notifs";
    function el(tag, txt, cls) { var e = document.createElement(tag); if (txt) e.textContent = txt; if (cls) e.className = cls; return e; }
    function btn(txt, fn) { var b = el("button", txt, "btn ghost"); b.type = "button"; b.addEventListener("click", function () { try { fn(); } catch (x) {} setTimeout(paint, 600); }); return b; }
    var etat = el("p", "", "hint"), ligne = el("div", "");
    sec.append(el("h3", "Notifications Android"), etat, ligne,
      el("p", "Trois catégories (comptes rendus, À toi, messages de GONA) : son, vibration et affichage se règlent séparément dans les réglages Android. Écran verrouillé : aucun contenu, seulement la catégorie.", "hint"));
    function paint() {
      var st; try { st = JSON.parse(N.status()); } catch (e) { st = null; }
      if (!st) { etat.textContent = "État indisponible."; return; }
      var morceaux = [st.permission ? "Autorisées" : "Refusées par Android", st.realtime ? "Temps réel (≈ 1 min)" : "Économie (≈ 15 à 30 min)"];
      if (st.last) morceaux.push("dernière vérification " + new Date(st.last * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }));
      if (st.err) morceaux.push("dernier problème : " + st.err);
      etat.textContent = morceaux.join(" · ");
      ligne.replaceChildren();
      if (!st.permission) ligne.append(btn("Autoriser les notifications", function () { N.requestPermission(); }));
      ligne.append(btn("Réglages par catégorie", function () { N.openSettings(); }),
        btn(st.realtime ? "Passer en mode économie" : "Passer en temps réel", function () { N.setRealtime(!st.realtime); }),
        btn("Vérifier maintenant", function () { N.checkNow(); }), btn("Notification d'essai", function () { N.test(); }));
    }
    host.append(sec); paint();
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") paint(); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", androidReglages); else androidReglages();
  window.Notifs = { read: read, readTask: readTask, readAll: readAll, refresh: refresh, start: start, stop: stop, state: function () { return { rev: state.rev, snap: state.snap, streaming: !!(state.es && state.es.readyState === 1) }; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
