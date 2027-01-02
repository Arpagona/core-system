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
    { id: "travail", nom: "Travail", vues: ["atelier", "tasks", "kanban", "reports", "engagements", "pilotage", "navigateur", "gonaphone"] },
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

  // Tracés locaux sur une grille de 24. Le badge reste un enfant direct du bouton.
  const ICONES = {
    chat: "M5 4h14q2 0 2 2v10q0 2-2 2H9l-6 4V6q0-2 2-2ZM8 9h8M8 13h5",
    pdca: "M9 5H5v16h14V5h-4M9 3h6v4H9ZM8 14l3 3 5-6",
    compta: "M5 3h14v18H5ZM9 7h6M9 12h.2M12 12h.2M15 12h.2M9 16h.2M12 16h.2M15 16h.2",
    tasks: "M3 6l2 2 4-5M12 6h9M3 16l2 2 4-5M12 16h9",
    reports: "M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6M9 17h4",
    engagements: "M3 6h18v15H3ZM7 3v5M17 3v5M3 11h18M9 16l2 2 4-4",
    relances: "M4 10a8 8 0 1 1 1 7M4 4v6h6M12 8v5l3 2",
    navigateur: "M3 4h18v16H3ZM3 9h18M7 6.5h.2M10 6.5h.2",
    gonaphone: "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM10 18.5h4",
    candidatures: "M3 5h18v14H3ZM3 6l9 7 9-7",
    freelance: "M3 7h18v13H3ZM8 7V4h8v3M3 11q9 5 18 0M12 13v3",
    marche: "M3 4v16h18M7 15l4-5 4 2 6-7M16 5h5v5",
    formation: "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
    memoire: "M6 6h12v12H6ZM10 10h4v4h-4ZM10 3v3M14 3v3M10 18v3M14 18v3M3 10h3M3 14h3M18 10h3M18 14h3",
    settings: "M3 7h4m5 0h9M3 17h9m5 0h4M7 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M12 17a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0"
  };
  function illustrer(t) {
    const d = ICONES[t.dataset.view];
    if (!d) return;
    const label = el("span", "px-label");
    label.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
    label.append(t.firstChild);
    t.prepend(label);
  }

  function buildMenu() {
    var nav = document.getElementById("nav"); if (!nav || nav.querySelector(".px-gt")) return;
    nav.querySelectorAll(".tab").forEach(illustrer);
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
