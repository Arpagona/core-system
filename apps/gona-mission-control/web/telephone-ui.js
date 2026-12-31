/* Espace privé — Téléphone. Aucune donnée reçue n'est interprétée comme du HTML : tout passe par textContent.
   Aucun appel à un modèle, aucun envoi sortant. Les boutons ne font que décider d'une proposition ou d'un rappel. */
(function () {
  "use strict";
  var H = { "Content-Type": "application/json", "X-Gona": "1" };
  var $ = function (id) { return document.getElementById(id); };

  function el(tag, texte, cls) {
    var e = document.createElement(tag);
    if (texte != null) e.textContent = texte;
    if (cls) e.className = cls;
    return e;
  }
  function dire(t, ok) {
    var m = $("msg");
    m.textContent = t || "";
    m.className = t ? (ok ? "ok" : "erreur") : "";
  }
  function bouton(label, fn, cls) {
    var b = el("button", label, "btn " + (cls || ""));
    b.type = "button";
    b.addEventListener("click", function () { b.disabled = true; Promise.resolve(fn()).finally(function () { b.disabled = false; }); });
    return b;
  }
  async function appel(chemin, corps) {
    var r;
    try {
      r = await fetch(chemin, corps === undefined ? { headers: { "X-Gona": "1" } }
        : { method: "POST", headers: H, body: JSON.stringify(corps) });
    } catch (e) { throw new Error("Serveur injoignable"); }
    var j = await r.json().catch(function () { return {}; });
    if (!r.ok) throw new Error(j.error || ("Erreur " + r.status));
    return j;
  }

  var SOURCE = { partage: "Partage", notification: "Notification", appel: "Appel manqué", lieu: "Lieu", prive: "Espace privé" };
  var GENRE = { rdv: "Rendez-vous", rappel: "Rappel", appel_manque: "Appel manqué", lieu: "Lieu", autre: "Autre" };

  function vider(id) { var z = $(id); while (z.firstChild) z.removeChild(z.firstChild); return z; }

  function rendrePropositions(liste) {
    var z = vider("propositions");
    if (!liste.length) { z.appendChild(el("p", "Aucune proposition en attente.", "vide")); return; }
    liste.forEach(function (p) {
      var c = el("div", null, "carte");
      var l = el("div", null, "ligne");
      var gauche = el("div");
      gauche.appendChild(el("div", p.resume, "resume"));
      var meta = [SOURCE[p.source] || p.source, GENRE[p.genre] || p.genre];
      if (p.quand) meta.push("quand : " + p.quand.replace("T", " "));
      if (p.zone) meta.push("zone : " + p.zone);
      if (p.contact) meta.push("contact : " + p.contact);
      meta.push("reçu " + p.recu);
      if (p.etat === "acceptee") meta.push("rappel créé");
      gauche.appendChild(el("div", meta.join(" · "), "meta"));
      l.appendChild(gauche);
      var act = el("div", null, "ligne");
      if (p.etat === "a_decider") {
        act.appendChild(bouton("Accepter", function () { return agir({ id: p.id, action: "accepter" }, "Rappel créé."); }, "principal"));
        act.appendChild(bouton("Ignorer", function () { return agir({ id: p.id, action: "ignorer" }, "Proposition ignorée."); }));
      }
      act.appendChild(bouton("Supprimer", function () { return agir({ id: p.id, action: "supprimer" }, "Proposition supprimée."); }, "danger"));
      l.appendChild(act);
      c.appendChild(l);
      z.appendChild(c);
    });
  }

  function rendreRappels(liste) {
    var z = vider("rappels");
    if (!liste.length) { z.appendChild(el("p", "Aucun rappel actif.", "vide")); return; }
    liste.forEach(function (r) {
      var c = el("div", null, "carte");
      var l = el("div", null, "ligne");
      var g = el("div");
      g.appendChild(el("div", r.resume, "resume"));
      var meta = [SOURCE[r.source] || r.source];
      meta.push(r.quand ? ("quand : " + r.quand.replace("T", " ")) : "sans date (déclenché par une zone)");
      if (r.zone) meta.push("zone : " + r.zone);
      if (r.contact) meta.push("contact : " + r.contact);
      meta.push(r.etat === "fait" ? "fait" : "actif");
      if (r.notifie) meta.push("affiché sur le téléphone " + r.notifie);
      g.appendChild(el("div", meta.join(" · "), "meta"));
      l.appendChild(g);
      var act = el("div", null, "ligne");
      if (r.etat === "actif") act.appendChild(bouton("Fait", function () { return rappelEtat({ id: r.id, etat: "fait" }, "Rappel marqué fait."); }, "principal"));
      act.appendChild(bouton("Supprimer", function () { return rappelEtat({ id: r.id, etat: "supprimer" }, "Rappel supprimé."); }, "danger"));
      l.appendChild(act);
      c.appendChild(l);
      z.appendChild(c);
    });
  }

  function rendreLieux(liste) {
    var z = vider("lieux");
    if (!liste.length) { z.appendChild(el("p", "Aucun lieu choisi signalé.", "vide")); return; }
    liste.forEach(function (l) {
      var c = el("div", null, "ligne");
      c.appendChild(el("span", l.zone, "resume"));
      c.appendChild(el("span", "dernier passage " + l.vu, "meta"));
      z.appendChild(c);
    });
  }

  function rendreAppareils(liste) {
    var z = vider("appareils");
    if (!liste.length) { z.appendChild(el("p", "Aucun téléphone enregistré. Rien n'est collecté.", "vide")); return; }
    liste.forEach(function (a) {
      var c = el("div", null, "carte");
      var t = el("div", "Appareil " + a.id + (a.revoque ? " · révoqué" : ""));
      t.className = "resume";
      c.appendChild(t);
      var p = el("div", null, "meta");
      [["partage", "Partage SMS/WhatsApp", a.partage], ["notification", "Notifications SMS/WhatsApp", a.notification], ["appels", "Appels manqués", a.appels], ["lieux", "Lieux choisis", a.lieux], ["pause", "Pause", a.pause]]
        .forEach(function (x) {
          var s = el("span", x[1] + (x[2] ? " : oui" : " : non"), "puce " + (x[2] ? "on" : "off"));
          p.appendChild(s);
        });
      p.appendChild(el("span", "rétention " + a.retention_jours + " j" + (a.maj ? " · déclaré " + a.maj : ""), "meta"));
      c.appendChild(p);
      z.appendChild(c);
    });
  }

  async function charger() {
    try {
      var e = await appel("/api/telephone");
      if (!e.actif) { dire("Espace privé Téléphone désactivé sur cette installation.", false); return; }
      rendrePropositions(e.propositions || []);
      rendreRappels(e.rappels || []);
      rendreLieux(e.lieux || []);
      rendreAppareils(e.appareils || []);
      var c = e.compteurs || {};
      $("pied").textContent = "Rétention " + e.retention_jours + " jours · " + (c.propositions_a_decider || 0) + " à décider · " +
        (c.rappels_actifs || 0) + " rappel(s) actif(s) · mis à jour " + (e.maj || "");
    } catch (err) {
      dire(err.message || "Erreur", false);
    }
  }

  async function agir(corps, ok) {
    try { await appel("/api/telephone/propositions", corps); dire(ok, true); await charger(); }
    catch (err) { dire(err.message, false); }
  }
  async function rappelEtat(corps, ok) {
    try { await appel("/api/telephone/rappels", corps); dire(ok, true); await charger(); }
    catch (err) { dire(err.message, false); }
  }

  $("form-rappel").addEventListener("submit", async function (ev) {
    ev.preventDefault();
    try {
      await appel("/api/telephone/rappel", { resume: $("r-resume").value, quand: $("r-quand").value || "", zone: $("r-zone").value || "" });
      $("form-rappel").reset();
      dire("Rappel créé.", true);
      await charger();
    } catch (err) { dire(err.message, false); }
  });
  $("rafraichir").addEventListener("click", charger);
  $("purger").addEventListener("click", async function () {
    if (!window.confirm("Supprimer toutes les propositions, rappels et lieux, et couper les consentements ?")) return;
    try { await appel("/api/telephone/purge", {}); dire("Tout est supprimé, consentements coupés.", true); await charger(); }
    catch (err) { dire(err.message, false); }
  });

  // Dans l'appli Android : ouvre l'écran natif des consentements, zones et rétention (aucun envoi depuis ce bouton).
  if (window.AndroidTelephone && window.AndroidTelephone.reglages) {
    $("reglages").hidden = false;
    $("reglages").addEventListener("click", function () { try { window.AndroidTelephone.reglages(); } catch (e) { dire("Réglages indisponibles sur cet appareil.", false); } });
  }

  charger();
  setInterval(function () { if (!document.hidden) charger(); }, 8000);
})();
