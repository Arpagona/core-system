/* Essai d'interface (prototype réversible, propriétaire seul).
   Cinq éléments indépendants : menu, fermer, couleur, mouvement, relief. Chacun = un jeton dans <html data-px="…">.
   Sans jeton, proto.css ne s'applique pas : l'ancienne interface est intacte. Coupure d'urgence : /?proto=off.
   Chargé dans <head> : la 1re partie (état local) s'exécute avant le premier affichage, sans clignotement. */
(function () {
  "use strict";
  var ELS = ["menu", "fermer", "couleur", "mouvement", "relief"];
  var KEY = "arpagona.proto", KEYG = "arpagona.proto.groupes";
  var NOMS = {
    menu: ["Menu en groupes", "Conversation et À toi en accès direct, le reste rangé par thème."],
    fermer: ["Croix toujours visible", "Dans chaque fenêtre, même en bas d'un long compte rendu."],
    couleur: ["Plus de couleur", "Une couleur par thème, boutons et pastilles plus vifs. Bandeau blanc inchangé."],
    mouvement: ["Mouvement fluide", "Entrées courtes, appui des boutons. Aucun effet sur les gestes répétés."],
    relief: ["Relief 3D", "Ombres en couches et reflets sur boutons, cartes et fenêtres."]
  };
  var root = document.documentElement;
  var state = { on: {}, verdict: {}, owner: null };   // owner : null = pas encore su, true/false ensuite
  ELS.forEach(function (k) { state.on[k] = false; state.verdict[k] = "essai"; });

  function readLocal() {
    try { var r = JSON.parse(localStorage.getItem(KEY) || "null"); if (r && r.on) { ELS.forEach(function (k) { if (typeof r.on[k] === "boolean") state.on[k] = r.on[k]; if (r.verdict && /^(essai|garde|retire)$/.test(r.verdict[k])) state.verdict[k] = r.verdict[k]; }); return true; } } catch (e) {}
    return false;
  }
  function writeLocal() { try { localStorage.setItem(KEY, JSON.stringify({ on: state.on, verdict: state.verdict })); } catch (e) {} }
  function paint() {
    var t = ELS.filter(function (k) { return state.on[k]; });
    if (t.length) root.setAttribute("data-px", t.join(" ")); else root.removeAttribute("data-px");
    root.setAttribute("data-px-owner", state.owner ? "1" : "0");
  }
  // 1) avant le premier affichage : état local (si Thibaud a déjà un état sur cet appareil)
  var hadLocal = readLocal();
  try {
    var q = new URLSearchParams(location.search).get("proto");
    if (q === "off") { ELS.forEach(function (k) { state.on[k] = false; }); writeLocal(); }
    else if (q === "on") { ELS.forEach(function (k) { state.on[k] = true; state.verdict[k] = "essai"; }); writeLocal(); }
    if (q) { var u = new URL(location.href); u.searchParams.delete("proto"); history.replaceState(history.state, "", u.pathname + (u.search || "") + u.hash); window.__pxUrl = q; }
  } catch (e) {}
  paint();

  // ---- réseau ----
  function jget(path) { return fetch(path, { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.status === 200 ? r.json() : null; }).catch(function () { return null; }); }
  var pending = null;
  function save(on, verdict, source) {
    var body = { on: on || {}, verdict: verdict || {}, source: source || "ui" };
    return fetch("/api/proto", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Gona": "1" }, body: JSON.stringify(body) })
      .then(function (r) { return r.status === 200 ? r.json() : null; }).catch(function () { return null; });
  }
  function adopt(s) {
    if (!s || !s.on) return;
    ELS.forEach(function (k) { if (typeof s.on[k] === "boolean") state.on[k] = s.on[k]; if (s.verdict && /^(essai|garde|retire)$/.test(s.verdict[k])) state.verdict[k] = s.verdict[k]; });
    writeLocal(); paint(); refreshUi();
  }
  var syncing = false;
  function sync() {
    if (syncing || state.owner !== null && state.owner === false) return;
    syncing = true;
    jget("/api/me").then(function (me) {
      if (!me) { syncing = false; return; }                       // pas connecté : on garde l'état local, on réessaiera
      if (!me.proto) {                                             // pas propriétaire (ou coupure serveur) : ancienne interface, rien d'autre
        state.owner = false; ELS.forEach(function (k) { state.on[k] = false; }); try { localStorage.removeItem(KEY); } catch (e) {}
        paint(); removeUi(); syncing = false; return;
      }
      state.owner = true;
      return jget("/api/proto").then(function (s) {
        var q = window.__pxUrl;
        if (q === "off" || q === "on") {                           // l'URL d'urgence prime et se propage aux autres appareils
          var on = {}, vd = {}; ELS.forEach(function (k) { on[k] = q === "on"; if (q === "on") vd[k] = "essai"; });
          return save(on, vd, "url").then(function (r) { window.__pxUrl = null; adopt(r || { on: on, verdict: state.verdict }); });
        }
        if (s && s.enabled) adopt(s); else paint();
      });
    }).then(function () { buildUi(); syncing = false; }, function () { syncing = false; });
  }
  function set(k, val, verdict, source) {
    var on = {}, vd = {};
    on[k] = val; state.on[k] = val;
    if (verdict) { vd[k] = verdict; state.verdict[k] = verdict; }
    writeLocal(); paint(); refreshUi();
    return save(on, vd, source).then(function (r) { if (!r) statut("Enregistré sur cet appareil seulement (serveur injoignable)."); });
  }
  function setAll(val, verdict, source) {
    var on = {}, vd = {};
    ELS.forEach(function (k) { on[k] = val; state.on[k] = val; if (verdict) { vd[k] = verdict; state.verdict[k] = verdict; } });
    writeLocal(); paint(); refreshUi();
    return save(on, vd, source).then(function (r) { if (!r) statut("Enregistré sur cet appareil seulement (serveur injoignable)."); });
  }
  function adopte() { return ELS.every(function (k) { return state.verdict[k] === "garde"; }); }   // verdict rendu : tout gardé
  function titrePanneau() { return adopte() ? "Interface adoptée · retour possible" : "Essai d'interface · garder quoi ?"; }
  function anyOn() { return ELS.some(function (k) { return state.on[k]; }); }

  // ---- interface ----
  function el(tag, cls, text, attrs) {
    var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text;
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }
  var live = null;
  function statut(msg) { if (live) live.textContent = msg; }
  function removeUi() { document.querySelectorAll("[data-px-ui]").forEach(function (n) { n.remove(); }); document.querySelectorAll(".px-gt,.px-x").forEach(function (n) { n.remove(); }); }

  // Groupes du menu : thème, couleur, vues. Les boutons restent à leur place dans le DOM (app.js les retrouve par data-view) ; seul l'ordre visuel change.
  var GROUPES = [
    { id: "travail", nom: "Travail", vues: ["tasks", "kanban", "reports", "engagements", "pilotage"] },
    { id: "argent", nom: "Argent", vues: ["compta", "relances"] },
    { id: "carriere", nom: "Carrière", vues: ["candidatures", "freelance", "marche"] },
    { id: "systeme", nom: "Agent et réglages", vues: ["memoire", "settings"] }
  ];
  var DEFAUT_PLIE = { carriere: true, systeme: true };
  function groupesPlies() { try { var r = JSON.parse(localStorage.getItem(KEYG) || "null"); if (r && typeof r === "object") return r; } catch (e) {} return Object.assign({}, DEFAUT_PLIE); }
  function sauvePlies(p) { try { localStorage.setItem(KEYG, JSON.stringify(p)); } catch (e) {} }
  function tab(v) { return document.querySelector('#nav .tab[data-view="' + v + '"]'); }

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

  // Croix : une croix collante dans chaque fenêtre, ajoutée à l'ouverture, remise si le contenu est reconstruit.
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

  // Contrôles : un interrupteur par élément + verdict. Servi en trois endroits (À toi, Paramètres, menu).
  var vues = [];
  function ligneEl(k, avecApercu) {
    var row = el("div", "px-row", null, { "data-pxe": k });
    var tete = el("div", "px-row-t");
    var sw = el("button", "px-sw", null, { type: "button", role: "switch", "aria-checked": String(!!state.on[k]), "aria-label": NOMS[k][0] });
    sw.append(el("span", "px-sw-k", null, { "aria-hidden": "true" }));
    sw.addEventListener("click", function () { set(k, !state.on[k], state.verdict[k] === "essai" ? null : "essai", "interrupteur"); });
    var txt = el("div", "px-row-x"); txt.append(el("strong", null, NOMS[k][0]), el("span", "px-row-d", NOMS[k][1]));
    tete.append(sw, txt); row.append(tete);
    if (avecApercu) {
      var im = el("div", "px-ap");
      [["avant", "Avant"], ["apres", "Après"]].forEach(function (p) {
        var f = el("figure", "px-fig" + (k === "menu" ? " px-fig-menu" : "")); var i = el("img", null, null, { src: "/proto-img/" + k + "-" + p[0] + ".png", alt: p[1] + " : " + NOMS[k][0], loading: "lazy", width: "320", height: "200" });
        var lien = el("a", null, null, { href: i.getAttribute("src"), target: "_blank", rel: "noopener", "aria-label": "Agrandir : " + p[1] + ", " + NOMS[k][0] }); lien.append(i); f.append(lien, el("figcaption", null, k === "mouvement" && p[0] === "apres" ? "Après (image figée au début de l'entrée)" : p[1])); im.append(f);
      });
      row.append(im);
    }
    var vd = el("div", "px-vd", null, { role: "group", "aria-label": "Verdict : " + NOMS[k][0] });
    [["garde", "Garder"], ["retire", "Retirer"]].forEach(function (p) {
      var b = el("button", "px-chip", p[1], { type: "button", "aria-pressed": String(state.verdict[k] === p[0]), "data-v": p[0] });
      b.addEventListener("click", function () {
        if (state.verdict[k] === p[0]) { set(k, state.on[k], "essai", "verdict"); return; }   // second appui = annule le verdict
        set(k, p[0] === "garde", p[0], "verdict");
      });
      vd.append(b);
    });
    var etat = el("span", "px-etat", null, { "data-etat": "" });
    vd.append(etat); row.append(vd);
    return row;
  }
  function majLigne(row) {
    var k = row.dataset.pxe;
    var sw = row.querySelector(".px-sw"); sw.setAttribute("aria-checked", String(!!state.on[k]));
    row.querySelectorAll(".px-chip").forEach(function (b) { b.setAttribute("aria-pressed", String(state.verdict[k] === b.dataset.v)); });
    var v = state.verdict[k];
    row.querySelector(".px-etat").textContent = v === "garde" ? "Gardé" : v === "retire" ? "Retiré" : (state.on[k] ? "En essai" : "Éteint, à l'essai");
    row.classList.toggle("px-row-on", !!state.on[k]);
  }
  function pied(avecResume) {
    var f = el("div", "px-actions");
    var a = el("button", "btn px-btn-all", "Tout garder", { type: "button" }); a.addEventListener("click", function () { setAll(true, "garde", "tout-garder"); });
    var r = el("button", "btn px-btn-none", "Tout retirer", { type: "button" }); r.addEventListener("click", function () { setAll(false, "retire", "tout-retirer"); });
    var b = el("button", "btn px-btn-back", "↩ Revenir à l'ancienne interface", { type: "button" });
    b.addEventListener("click", function () { setAll(false, "essai", "retour"); statut("Ancienne interface rétablie."); });
    var e = el("button", "btn px-btn-essai", "Remettre l'essai complet", { type: "button" }); e.addEventListener("click", function () { setAll(true, "essai", "essai-complet"); statut("Essai complet remis."); });
    f.append(b, e, a, r); return f;
  }
  function bloc(avecApercu, titre, intro) {
    var s = el("section", "px-bloc", null, { "data-px-ui": "1" });
    s.append(el("h3", "px-h", titre));
    if (intro) s.append(el("p", "hint", intro));
    var liste = el("div", "px-liste"); ELS.forEach(function (k) { liste.append(ligneEl(k, avecApercu)); });
    s.append(liste, pied());
    var st = el("p", "hint px-statut", null, { role: "status" }); s.append(st);
    if (!live) live = st;
    vues.push(s); majLigne2(s); return s;
  }
  function majLigne2(s) { s.querySelectorAll(".px-row").forEach(majLigne); }
  function refreshUi() {
    vues.forEach(function (s) { if (s.isConnected) majLigne2(s); }); majPied();
    var sm = document.querySelector("#px-atoi > summary"); if (sm && sm.textContent !== titrePanneau()) sm.textContent = titrePanneau();
  }

  // Pied de menu : un bouton, toujours le même, pour basculer d'un geste (bureau : bas du menu ; téléphone : dans le tiroir Menu)
  var pied_menu = null;
  function buildFoot() {
    var nav = document.getElementById("nav"); if (!nav || nav.querySelector(".px-foot")) return;
    var f = el("div", "px-foot", null, { "data-px-ui": "1" });
    var b = el("button", "px-foot-b", null, { type: "button" });
    b.addEventListener("click", function () { if (anyOn()) setAll(false, "essai", "pied-menu"); else setAll(true, "essai", "pied-menu"); });
    var p = el("button", "px-foot-p", "Choisir…", { type: "button" });
    p.addEventListener("click", function () { var t = tab("pdca"); if (t && !t.hidden) t.click(); else { var s = tab("settings"); if (s) s.click(); } setTimeout(function () { var z = document.getElementById("px-atoi") || document.getElementById("px-reglages"); if (z) z.scrollIntoView({ block: "start" }); }, 250); });
    f.append(b, p); nav.append(f); pied_menu = b; majPied();
  }
  function majPied() {
    if (!pied_menu) return;
    pied_menu.textContent = anyOn() ? "↩ Ancienne interface" : "✨ Essayer la nouvelle";
    pied_menu.setAttribute("aria-label", anyOn() ? "Revenir à l'ancienne interface" : "Essayer la nouvelle interface");
    pied_menu.classList.toggle("px-foot-off", !anyOn());
  }

  function buildPanels() {
    var a = document.getElementById("view-pdca");
    if (a && !document.getElementById("px-atoi")) {
      var d = el("details", "px-atoi", null, { id: "px-atoi", "data-px-ui": "1" });
      if (!adopte()) d.open = true;   // plus rien à arbitrer : le panneau reste là (restauration) mais replié
      d.append(el("summary", null, titrePanneau()));
      var corps = bloc(true, "Chaque élément se garde ou se retire seul", "Compare avant et après, puis choisis. Rien n'est définitif avant ton verdict : « Revenir » remet l'ancienne interface tout de suite.");
      d.append(corps);
      var h2 = a.querySelector("h2"); if (h2) h2.after(d); else a.prepend(d);
    }
    var s = document.getElementById("view-settings");
    if (s && !document.getElementById("px-reglages")) {
      var z = el("div", "px-reglages", null, { id: "px-reglages", "data-px-ui": "1" });
      z.append(bloc(false, "Essai d'interface", "Prototype réservé à ton compte. Chaque élément s'active seul. L'ancienne interface revient d'un bouton."));
      s.append(z);
    }
  }
  function buildUi() {
    if (state.owner !== true) return;
    surveillerFenetres(); buildMenu(); buildFoot(); buildPanels(); refreshUi();
  }

  function boot() {
    sync();
    var av = document.getElementById("app-view");
    if (av) new MutationObserver(function () { if (!av.hidden) sync(); }).observe(av, { attributes: true, attributeFilter: ["hidden"] });
    document.addEventListener("visibilitychange", function () { if (!document.hidden && state.owner) jget("/api/proto").then(function (s) { if (s && s.enabled) adopt(s); }); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
  window.ProtoUI = { state: state, set: set, setAll: setAll, ELS: ELS };
})();
