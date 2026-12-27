/* Interface de Mission Control — une seule interface, toujours active.
   Cinq éléments permanents : menu (groupes repliables, Conversation et À toi en accès direct), fermer (croix collante
   dans chaque fenêtre), couleur (un thème par groupe), mouvement (entrées courtes), relief (ombres en couches).
   Les jetons sont posés dans <html data-px="menu fermer couleur mouvement relief"> par index.html et rappelés ici.
   Aucun réglage d'interface, aucun retour arrière, aucun appel réseau : ce fichier construit seulement les groupes du
   menu (état replié mémorisé sur l'appareil dans « arpagona.proto.groupes ») et la croix des fenêtres.
   Une ancienne adresse (?proto=…) est nettoyée sans rien changer : l'interface actuelle reste affichée. */
(function () {
  "use strict";
  var ELS = ["menu", "fermer", "couleur", "mouvement", "relief"];
  var KEYG = "arpagona.proto.groupes";
  var root = document.documentElement;
  var GROUPES = [
    { id: "travail", nom: "Travail", vues: ["tasks", "kanban", "reports", "engagements", "pilotage", "navigateur"] },
    { id: "argent", nom: "Argent", vues: ["compta", "relances"] },
    { id: "carriere", nom: "Carrière", vues: ["candidatures", "freelance", "marche"] },
    { id: "systeme", nom: "Agent et réglages", vues: ["formation", "memoire", "settings"] }
  ];
  var DEFAUT_PLIE = { carriere: true, systeme: true };

  root.setAttribute("data-px", ELS.join(" "));
  // Ancienne adresse (?proto=off|on) : le paramètre est retiré, l'interface actuelle reste. Aucun rechargement, aucune boucle.
  try {
    var u = new URL(location.href);
    if (u.searchParams.has("proto")) {
      u.searchParams.delete("proto");
      history.replaceState(history.state, "", u.pathname + (u.search || "") + u.hash);
    }
  } catch (e) {}

  // ---- menu : groupes repliables (état local à l'appareil) ----
  function groupesPlies() { try { var r = JSON.parse(localStorage.getItem(KEYG) || "null"); if (r && typeof r === "object") return r; } catch (e) {} return Object.assign({}, DEFAUT_PLIE); }
  function sauvePlies(p) { try { localStorage.setItem(KEYG, JSON.stringify(p)); } catch (e) {} }
  function tab(v) { return document.querySelector('#nav .tab[data-view="' + v + '"]'); }
  function el(tag, cls, text, attrs) {
    var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text;
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }

  function buildMenu() {
    var nav = document.getElementById("nav"); if (!nav || nav.querySelector(".px-gt")) return;
    var plies = groupesPlies();
    GROUPES.forEach(function (g, i) {
      var b = el("button", "px-gt", null, { type: "button", "data-pxg": g.id, "aria-expanded": String(!plies[g.id]) });
      b.append(el("span", "px-dot", null, { "aria-hidden": "true" }), el("span", "px-gt-nom", g.nom), el("span", "px-gt-n", null, { "aria-hidden": "true" }), el("span", "px-chev", null, { "aria-hidden": "true" }));
      b.style.order = String(10 + i * 10);
      b.addEventListener("click", function () { var p = groupesPlies(); p[g.id] = !p[g.id]; sauvePlies(p); majMenu(); });
      nav.append(b);
      g.vues.forEach(function (v) { var t = tab(v); if (t) t.dataset.pxg = g.id; });
    });
    var c = tab("chat"), a = tab("pdca");
    if (c) { c.classList.add("px-direct"); c.dataset.pxk = "chat"; }
    if (a) { a.classList.add("px-direct"); a.dataset.pxk = "atoi"; }
    new MutationObserver(function () { majMenu(); }).observe(nav, { attributes: true, subtree: true, attributeFilter: ["hidden"], childList: false });
    var av = document.getElementById("app-view");
    if (av) new MutationObserver(function () { majMenu(true); }).observe(av, { attributes: true, attributeFilter: ["data-view"] });
    majMenu(true);
  }
  function majMenu(ouvrirActif) {
    var nav = document.getElementById("nav"); if (!nav) return;
    var plies = groupesPlies(), vue = (document.getElementById("app-view") || {}).dataset ? document.getElementById("app-view").dataset.view : "chat";
    GROUPES.forEach(function (g) {
      var b = nav.querySelector('.px-gt[data-pxg="' + g.id + '"]'); if (!b) return;
      var tabs = g.vues.map(tab).filter(Boolean), visibles = tabs.filter(function (t) { return !t.hidden; });
      if (ouvrirActif && visibles.some(function (t) { return t.dataset.view === vue; }) && plies[g.id]) { plies[g.id] = false; sauvePlies(plies); }
      var plie = !!plies[g.id];
      if (b.hidden !== !visibles.length) b.hidden = !visibles.length; b.setAttribute("aria-expanded", String(!plie));
      tabs.forEach(function (t) { t.classList.toggle("px-plie", plie); });
      var n = 0; visibles.forEach(function (t) { var bd = t.querySelector(".badge"); if (bd && !bd.hidden && bd.textContent.trim()) n += parseInt(bd.textContent, 10) || 1; });
      var cnt = b.querySelector(".px-gt-n"); var txt = plie && n ? String(n) : ""; if (cnt.textContent !== txt) cnt.textContent = txt; if (cnt.hidden !== !(plie && n)) cnt.hidden = !(plie && n);
      b.classList.toggle("px-gt-actif", visibles.some(function (t) { return t.dataset.view === vue; }));
    });
  }

  // ---- croix : une croix collante dans chaque fenêtre, ajoutée à l'ouverture, remise si le contenu est reconstruit ----
  function croix(d) {
    if (!d || d.classList.contains("media-lightbox")) return;
    if (d.querySelector(":scope > .px-x")) return;
    var b = el("button", "px-x", "×", { type: "button", "aria-label": "Fermer la fenêtre", title: "Fermer (Échap)" });
    b.addEventListener("click", function (ev) { ev.preventDefault(); try { d.close(); } catch (e) {} });
    d.prepend(b); placer(d);
  }
  // `position: sticky` se cale sur le bord intérieur du remplissage : on compense pour que la croix reste à 10 px du bord visible
  function placer(d) {
    var x = d.querySelector(":scope > .px-x"); if (!x) return;
    var cs = getComputedStyle(d), compense = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.borderTopWidth) || 0);
    var mobile = window.matchMedia && window.matchMedia("(max-width:760px)").matches;
    x.style.top = ((mobile ? 8 : 10) - compense) + "px";
  }
  function surveillerFenetres() {
    var vus = new WeakSet();
    function suivre(d) {
      if (vus.has(d)) return; vus.add(d); croix(d);
      new MutationObserver(function () { if (!d.querySelector(":scope > .px-x")) croix(d); }).observe(d, { childList: true });
      new MutationObserver(function () { if (d.open) placer(d); }).observe(d, { attributes: true, attributeFilter: ["open", "class"] });
    }
    document.querySelectorAll("dialog").forEach(suivre);
    window.addEventListener("resize", function () { document.querySelectorAll("dialog[open]").forEach(placer); });
    new MutationObserver(function (ml) { ml.forEach(function (m) { m.addedNodes.forEach(function (n) { if (n.nodeName === "DIALOG") suivre(n); }); }); }).observe(document.body, { childList: true });
  }

  function boot() { buildMenu(); surveillerFenetres(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();
