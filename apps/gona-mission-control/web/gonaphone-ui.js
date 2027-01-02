/* GONA Phone — page privée : écran réel de l'émulateur dédié + commandes tactiles bornées.
   Aucune saisie de texte : mot de passe, code et recherche restent dans la fenêtre native du Ryzen.
   Prise en main exclusive : un identifiant d'onglet (sessionStorage) tient l'appareil ; une autre session est refusée.
   Rien n'est journalisé ici, aucun contenu serveur n'est injecté en HTML (textContent seulement). */
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var img = $("ecran"), voile = $("voile"), msg = $("msg"), cadre = $("cadre");
  var pAppareil = $("p-appareil"), pMain = $("p-main");
  var CLE = "gona.phone.session";
  var session = "";
  var etat = { pret: false, taille: null, prise: null, ttl_s: 60 };
  var tient = false, dernier = 0, occupe = false, boucle = null, tabVisible = true, pause = false, enCours = false;

  function nouvelleSession() {
    var b = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(b);
    return Array.from(b).map(function (x) { return ("0" + x.toString(16)).slice(-2); }).join("");
  }
  try { session = sessionStorage.getItem(CLE) || ""; } catch (e) {}
  if (!/^[0-9a-f]{16,64}$/.test(session)) { session = nouvelleSession(); try { sessionStorage.setItem(CLE, session); } catch (e) {} }

  function dire(texte, genre) { msg.textContent = texte || ""; msg.className = genre || ""; }

  function puces() {
    pAppareil.textContent = etat.pret ? "Appareil prêt" : (etat.etat === "absent" ? "Appareil absent" : "Appareil " + (etat.etat || "inconnu"));
    pAppareil.className = "puce " + (etat.pret ? "on" : "off");
    pMain.textContent = tient ? "Tu tiens le téléphone" : (etat.prise ? "Tenue par une autre session (" + etat.prise.reste_s + " s)" : "Libre — prends-le en main");
    pMain.className = "puce " + (tient ? "on" : (etat.prise ? "off" : ""));
    $("b-prendre").disabled = tient || !etat.pret;
    $("b-prendre").textContent = etat.prise && !tient ? "Reprendre la main" : "Prendre en main";
    $("b-liberer").disabled = !tient;
  }

  async function lireEtat() {
    var r = await fetch("/api/gonaphone/etat", { cache: "no-store", credentials: "same-origin" });
    if (r.status === 401 || r.status === 403 || r.status === 404) {
      dire("Accès réservé à Thibaud.", "erreur"); arreter(); return;
    }
    if (!r.ok) { dire("État indisponible (" + r.status + ").", "erreur"); return; }
    etat = await r.json();
    if (!etat.pret) dire(etat.raison || "Le téléphone est absent.", "erreur"); else if (!tient && !etat.prise) dire("", "");
    puces();
  }

  function arreter() { if (boucle) { clearTimeout(boucle); boucle = null; } }

  async function rafraichir() {
    boucle = null;
    if (!tabVisible || pause) return;
    if (!etat.pret) { await lireEtat(); return programmer(4000); }
    enCours = true;
    try { await chargerEcran(); } finally { enCours = false; }
  }

  async function chargerEcran() {
    var url = "/api/gonaphone/ecran?session=" + encodeURIComponent(session) + "&_=" + Date.now();
    try {
      var r = await fetch(url, { cache: "no-store", credentials: "same-origin" });
      if (r.status === 409) {
        var d = {};
        try { d = await r.json(); } catch (e) {}
        tient = false; voile.hidden = false; voile.textContent = d.error || "Prise en main par une autre session.";
        dire("", ""); await lireEtat(); return programmer(3000);
      }
      if (r.status === 401 || r.status === 403 || r.status === 404) { dire("Accès réservé à Thibaud.", "erreur"); return; }
      if (!r.ok) { voile.hidden = false; voile.textContent = "Écran indisponible (" + r.status + ")."; return programmer(3000); }
      var blob = await r.blob();
      var o = URL.createObjectURL(blob);
      if (img.src) URL.revokeObjectURL(img.src);
      img.src = o;
      voile.hidden = true; tient = true; dernier = Date.now(); dire("", "");
      puces();
    } catch (e) {
      voile.hidden = false; voile.textContent = "Connexion interrompue.";
    }
    programmer(tabVisible ? 1500 : 6000);
  }
  function programmer(delai) { arreter(); boucle = setTimeout(rafraichir, delai); }

  async function poster(op, corps) {
    if (occupe) return null;
    occupe = true;
    try {
      var r = await fetch("/api/gonaphone/" + op, {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-Gona": "1", "X-Gona-Session": session },
        body: JSON.stringify(corps || {})
      });
      var d = {};
      try { d = await r.json(); } catch (e) {}
      if (r.status === 409) { tient = false; dire(d.error || "Prise en main par une autre session.", "erreur"); await lireEtat(); return null; }
      if (!r.ok) { dire(d.error || ("Refusé (" + r.status + ")"), "erreur"); return null; }
      dernier = Date.now(); tient = true; puces(); return d;
    } catch (e) { dire("Connexion interrompue.", "erreur"); return null; }
    finally { occupe = false; }
  }

  function versAppareil(ev) {
    var rect = img.getBoundingClientRect(), t = etat.taille;
    if (!rect.width || !rect.height) return null;
    var nw = img.naturalWidth || rect.width, nh = img.naturalHeight || rect.height;
    var x = Math.round((ev.clientX - rect.left) / rect.width * nw);
    var y = Math.round((ev.clientY - rect.top) / rect.height * nh);
    if (!t) t = { l: nw, h: nh };
    if (x < 0 || y < 0 || x >= t.l || y >= t.h) return null;
    return { x: x, y: y };
  }

  var depart = null;
  cadre.addEventListener("pointerdown", function (ev) {
    if (!tient) { dire("Prends d'abord le téléphone en main.", "erreur"); return; }
    try { cadre.setPointerCapture(ev.pointerId); } catch (e) {}
    var p = versAppareil(ev); if (!p) return;
    depart = { x: p.x, y: p.y, cx: ev.clientX, cy: ev.clientY };
  });
  cadre.addEventListener("pointerup", async function (ev) {
    if (!depart || !tient) { depart = null; return; }
    var d = depart; depart = null;
    var p = versAppareil(ev); if (!p) return;
    var dx = ev.clientX - d.cx, dy = ev.clientY - d.cy;
    if (Math.sqrt(dx * dx + dy * dy) < 12) {
      await poster("tactile", { action: "tap", x: p.x, y: p.y });
    } else {
      await poster("tactile", { action: "swipe", x: d.x, y: d.y, x2: p.x, y2: p.y, ms: 220 });
    }
    programmer(120);
  });
  cadre.addEventListener("pointercancel", function () { depart = null; });
  cadre.addEventListener("contextmenu", function (ev) { ev.preventDefault(); });

  $("b-prendre").addEventListener("click", async function () {
    var reprise = !!etat.prise && !tient;
    pause = false;
    var d = await poster("prendre", reprise ? { force: true } : {});
    if (d) { dire(reprise ? "Main reprise sur le téléphone." : "Téléphone pris en main.", "ok"); voile.hidden = true; programmer(0); }
  });
  $("b-liberer").addEventListener("click", async function () {
    pause = true; arreter();   // sans cela, le rafraîchissement suivant reprendrait l'appareil aussitôt
    // Attendre la fin d'une capture déjà partie : sinon elle reprendrait l'appareil après la libération.
    for (var i = 0; i < 60 && enCours; i++) await new Promise(function (r) { setTimeout(r, 50); });
    var d = await poster("liberer", {});
    if (d) { tient = false; voile.hidden = false; voile.textContent = "Téléphone libéré."; dire("Téléphone libéré.", "ok"); puces(); }
  });
  [["b-retour", "retour"], ["b-accueil", "accueil"], ["b-recentes", "recentes"]].forEach(function (paire) {
    $(paire[0]).addEventListener("click", async function () {
      if (!tient) { dire("Prends d'abord le téléphone en main.", "erreur"); return; }
      var d = await poster("touche", { touche: paire[1] });
      if (d) programmer(250);
    });
  });

  document.addEventListener("visibilitychange", function () {
    tabVisible = !document.hidden;
    if (tabVisible) programmer(0);
  });
  // L'onglet de Mission Control prévient quand on le quitte : la prise en main est libérée et l'écran ne se
  // rafraîchit plus. Au retour, le rafraîchissement reprend.
  window.addEventListener("message", function (ev) {
    if (ev.origin !== location.origin || !ev.data || ev.data.source !== "gona-mc") return;
    if (ev.data.type === "gonaphone:quitter") {
      pause = true; arreter();
      if (tient) poster("liberer", {}).then(function () { tient = false; });
    } else if (ev.data.type === "gonaphone:revenir") {
      pause = false; programmer(0);
    }
  });
  (async function demarrer() { await lireEtat(); programmer(0); })();
})();
