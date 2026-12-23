/* Mode démo PME — « Métallerie des Deux Ponts », entreprise fictive [DÉMO].
   Instance Atlas dédiée uniquement : toutes les données viennent de /api/demo/pme/*.
   Pendant la démo, tout autre appel réseau est refusé par un enrobage de fetch.
   Aucun envoi, paiement ou publication n'existe dans ce mode. */
const DemoPme = (() => {
  const API = "/api/demo/pme/";
  const ALLOWED = [/^\/api\/demo\/pme\//, /^\/api\/me$/, /^\/api\/logout$/, /^\/api\/login$/, /^\/api\/health$/];
  const SECTIONS = [
    ["entreprise", "Aujourd'hui"], ["devis", "Devis"], ["commandes", "Commandes"],
    ["production", "Production"], ["fournisseurs", "Fournisseurs"], ["factures", "Factures"],
    ["anomalies", "Anomalies"], ["journal", "Journal"], ["scenes", "Scènes"],
  ];
  let actif = false, gere = false, etat = null, courant = "entreprise", racine = null, message = "", rejeu = null;
  const esc = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const eur = (cts) => (Math.round(Number(cts) || 0) / 100).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";

  /* innerHTML : tout contenu serveur passe par esc() avant injection (même règle que demo-laura.js). */
  function installerGarde() {
    if (gere) return; gere = true;
    const orig = window.fetch.bind(window);
    window.fetch = (input, init) => {
      const url = typeof input === "string" ? input : (input && input.url) || "";
      if (actif && !ALLOWED.some((r) => r.test(url))) return Promise.reject(new Error("appel réel bloqué en démo"));
      return orig(input, init);
    };
  }

  async function api(chemin, corps) {
    const res = await fetch(API + chemin, corps === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    return data;
  }

  const pill = (s) => `<span class="pme-pill pme-${esc(String(s).toLowerCase().replace(/[^a-z0-9_]/g, ""))}">${esc(s)}</span>`;

  function kpis(k) {
    return `<div class="pme-kpis">
      <div class="pme-kpi"><b>${esc(k.devis_a_traiter)}</b><span>Devis à traiter</span></div>
      <div class="pme-kpi"><b>${esc(k.commandes_en_cours)}</b><span>Commandes en cours</span></div>
      <div class="pme-kpi"><b>${esc(k.of_en_cours)}</b><span>OF en cours</span></div>
      <div class="pme-kpi warn"><b>${esc(k.retards_fournisseurs + k.pannes_ouvertes)}</b><span>Retards / pannes</span></div>
      <div class="pme-kpi"><b>${eur(k.ca_facture_ht_cents)}</b><span>Facturé HT</span></div>
      <div class="pme-kpi warn"><b>${esc(k.anomalies_ouvertes)}</b><span>Anomalies ouvertes</span></div>
    </div>`;
  }

  function docs(liste, avecActions) {
    if (!liste || !liste.length) return `<p class="pme-vide">Aucun document sur cette période.</p>`;
    return `<div class="pme-cards">` + liste.map((d) => {
      const montant = d.montant_ht_cents ? `<span class="pme-montant">${eur(d.montant_ht_cents)} HT</span>` : "";
      const client = d.client ? `<span>${esc(d.client)}</span>` : (d.fournisseur ? `<span>${esc(d.fournisseur)}</span>` : "");
      const actions = avecActions && d.doc_action ? `<button class="pme-btn pme-ok" data-act="valider" data-id="${d.doc_action}" data-decision="valide">Valider (simulé)</button><button class="pme-btn" data-act="valider" data-id="${d.doc_action}" data-decision="refuse">Refuser</button>` : "";
      return `<article class="pme-card"><div class="pme-card-top"><strong>${esc(d.ref)}</strong>${pill(d.statut_libelle || d.statut)}</div>
        <p class="pme-libelle">${esc(d.libelle)}</p><p class="pme-meta">${client}${montant}<span>màj ${esc(d.date_maj)}</span></p>${d.mention ? `<p class="pme-mention">${esc(d.mention)}</p>` : ""}${actions}</article>`;
    }).join("") + `</div>`;
  }

  function sceneCards(scenes) {
    return `<div class="pme-cards">` + (scenes || []).map((s) => `<article class="pme-card pme-scene">
      <div class="pme-card-top"><strong>${esc(s.titre)}</strong>${pill(s.angle)}</div>
      <p class="pme-libelle">${esc(s.narration)}</p>
      <p class="pme-meta"><span>écran : ${esc(s.ecran)}</span><span>${esc(s.date)}</span></p>
      <button class="pme-btn" data-act="section" data-section="${esc(s.ecran)}">Voir l'écran →</button></article>`).join("") + `</div>`;
  }

  async function chargerSection(nom) {
    if (nom === "entreprise") return api("etat");
    if (nom === "scenes") return api("section/scenes");
    return api("section/" + nom);
  }

  function entete() {
    const j = etat.jour || {};
    return `<header class="pme-head">
      <div><p class="pme-eyebrow">[DÉMO] PME industrielle fictive</p><h1>${esc(etat.entreprise.nom)}</h1>
        <p class="pme-sub">${esc(etat.entreprise.forme)} · ${esc(etat.entreprise.secteur)}</p></div>
      <div class="pme-day"><span class="pme-daynum">Jour ${esc(j.numero)}</span><span>${esc(j.date_longue)}</span>
        <span class="pme-mode">dernier ajout : ${esc(j.mode_dernier || "—")}</span>
        <button class="pme-btn" data-act="quitter" title="Fermer la session de démonstration">Quitter</button></div>
    </header>
    <div class="pme-warn">${esc(etat.entreprise.avertissement)}</div>`;
  }

  function controles() {
    const scenes = (etat.jour && etat.jour.scenes) || [];
    return `<section class="pme-controls${new URLSearchParams(location.search).get("shot") ? " pme-shot" : ""}">
      <div class="pme-ctl-title">Piloter la démonstration</div>
      <div class="pme-ctl-row">
        <button class="pme-btn pme-primary" data-act="avancer">Avancer 1 jour <small>(accéléré)</small></button>
        <select id="pme-ev-type" aria-label="Type d'événement">
          <option value="demande_devis">Demande de devis</option><option value="panne_machine">Panne machine</option>
          <option value="retard_fournisseur">Retard fournisseur</option><option value="anomalie">Anomalie qualité</option>
          <option value="paiement">Règlement reçu</option></select>
        <button class="pme-btn" data-act="evenement">Événement à la demande</button>
        <button class="pme-btn" data-act="instantane">Instantané</button>
        <button class="pme-btn" data-act="rejouer">Rejouer 3 jours (isolé)</button>
        <button class="pme-btn" data-act="agent">Lancer l'agent</button>
      </div>
      ${message ? `<p class="pme-msg">${esc(message)}</p>` : ""}
      ${rejeu ? `<div class="pme-rejeu"><strong>Rejeu isolé « ${esc(rejeu.snapshot)} » sur ${esc(rejeu.jours_rejoues)} jour(s)</strong>
        <span>chronologie réelle ${rejeu.chronologie_inchangee ? "intacte ✓" : "modifiée ✗"} · ${esc(rejeu.empreinte_avant)} → ${esc(rejeu.empreinte_apres)}</span>
        <span>${(rejeu.jours || []).map((j) => `J${esc(j.numero)} ${esc(j.date)} : ${esc(j.resume)}`).join(" · ")}</span></div>` : ""}
      <p class="pme-next">Cycle quotidien réel : ${esc(etat.heure_quotidienne)} (${etat.derniere_quotidienne_reelle ? "dernière exécution le " + esc(etat.derniere_quotidienne_reelle) : "pas encore déclenché"})${etat.premier_declenchement_reel ? " · premier déclenchement " + esc(etat.premier_declenchement_reel.replace("T", " ").slice(0, 16)) : ""} · scènes du jour : ${scenes.length}</p>
    </section>`;
  }

  async function rendre() {
    const data = await chargerSection(courant);
    let corps = "";
    if (courant === "entreprise") {
      corps = `<section class="pme-bloc"><h2>La journée</h2><p class="pme-resume">${esc(data.jour.resume)}</p>
        <p class="pme-meta"><span>mode : ${esc(data.jour.mode_dernier)}</span><span>validations en attente : ${esc(data.kpis.validations_en_attente)}</span><span>notes agent en attente : ${esc(data.kpis.agents_en_attente)}</span></p></section>
        <section class="pme-bloc"><h2>Scènes à raconter</h2>${sceneCards(data.jour.scenes)}</section>
        <section class="pme-bloc"><h2>Documents récents</h2>${docs(data.documents_recents, false)}</section>`;
    } else if (courant === "scenes") {
      corps = `<section class="pme-bloc"><h2>Repérage des scènes</h2><p class="pme-sub">Scènes prêtes à capturer dans l'interface réelle, en vertical et horizontal.</p>${sceneCards(data.scenes)}</section>`;
    } else if (courant === "journal") {
      const jours = (data.jours || []).map((j) => {
        const evs = (data.evenements || []).filter((e) => e.date === j.date).map((e) => `<li><span class="pme-ev-type">${esc(e.type)}</span> ${esc(e.titre)}${e.effet_externe ? ` ${pill(e.statut === "a_valider" ? "à valider" : e.statut)}` : ""}</li>`).join("");
        const notes = (data.agents || []).filter((a) => a.date === j.date);
        const note = notes.length ? `<div class="pme-note-agent"><span>Note de l'agent réel (${esc(notes[0].statut)})</span><p>${esc((notes[0].reponse || notes[0].erreur || "en attente").slice(0, 600))}</p></div>` : "";
        return `<article class="pme-jour"><div class="pme-card-top"><strong>Jour ${esc(j.numero)} · ${esc(j.date)}</strong>${pill(j.mode)}</div><p class="pme-libelle">${esc(j.resume)}</p><ul class="pme-list">${evs}</ul>${note}</article>`;
      }).join("");
      const entrees = (data.journal || []).slice(0, 12).map((x) => `<li><span class="pme-ev-type">${esc(x.kind)}</span> ${esc(x.detail)} <small>${esc((x.at || "").replace("T", " ").slice(0, 16))}</small></li>`).join("");
      corps = `<section class="pme-bloc"><h2>Historique des journées</h2><div class="pme-cards">${jours || "<p class='pme-vide'>Aucune journée.</p>"}</div></section>
        <section class="pme-bloc"><h2>Journal horodaté</h2><ul class="pme-list">${entrees}</ul></section>`;
    } else {
      const avecActions = courant === "devis" || courant === "factures";
      corps = `<section class="pme-bloc"><h2>${esc((SECTIONS.find((s) => s[0] === courant) || ["", courant])[1])}</h2>
        ${courant === "fournisseurs" ? `<p class="pme-meta"><span>${esc(etat.entreprise.fournisseurs.join(" · "))}</span></p>` : ""}
        ${docs(data.documents, avecActions)}</section>`;
    }
    racine.innerHTML = entete() + `<nav class="pme-tabs" aria-label="Sections de la démo">` +
      SECTIONS.map(([id, label]) => `<button class="pme-tab${id === courant ? " on" : ""}" data-act="section" data-section="${id}">${esc(label)}</button>`).join("") +
      `</nav>` + (new URLSearchParams(location.search).get("shot") ? "" : controles()) + `<main class="pme-content">${kpis((data.kpis) || etat.kpis)}${corps}</main>
      <footer class="pme-foot">Données 100 % fictives [DÉMO] · aucun envoi, paiement ou publication · instance dédiée Atlas · ${esc(etat.entreprise.nom)}</footer>`;
  }

  async function rafraichir() {
    etat = await api("etat");
    await rendre();
  }

  async function agir(act, el) {
    try {
      if (act === "section") { courant = el.dataset.section; await rendre(); return; }
      if (act === "avancer") { message = "Journée accélérée ajoutée."; await api("avancer", { jours: 1 }); await rafraichir(); return; }
      if (act === "evenement") {
        const type = document.getElementById("pme-ev-type").value;
        const r = await api("evenement", { type });
        message = "Événement ajouté : " + r.evenement.titre;
        await rafraichir(); return;
      }
      if (act === "instantane") {
        const nom = "rdv-" + (new Date().toISOString().slice(0, 10));
        const r = await api("instantane", { nom });
        message = "Instantané « " + r.nom + " » enregistré (" + r.jours + " jours).";
        await rafraichir(); return;
      }
      if (act === "rejouer") {
        const liste = await api("section/instantanes");
        const nom = (liste.instantanes && liste.instantanes[0] && liste.instantanes[0].nom) || "";
        if (!nom) { message = "Créez d'abord un instantané."; await rafraichir(); return; }
        rejeu = await api("rejouer", { nom, jours: 3 });
        message = "Rejeu terminé sur une copie jetable — la chronologie réelle n'a pas bougé.";
        await rafraichir(); return;
      }
      if (act === "agent") {
        const r = await api("agent/executer", {});
        message = r.fait ? ("Agent réel : " + r.statut + (r.run_id ? " (run " + r.run_id + ")" : "")) : "Aucune note en attente.";
        await rafraichir(); return;
      }
      if (act === "quitter") {
        try { await fetch("/api/logout", { method: "POST", headers: { "X-Arpagona": "1" } }); } catch (e) { /* rien */ }
        actif = false; location.reload(); return;
      }
      if (act === "valider") {
        const r = await api("validation", { id: Number(el.dataset.id), decision: el.dataset.decision });
        message = r.ok ? "Validation enregistrée — effet simulé, aucun envoi réel." : ("Déjà traité : " + r.raison);
        await rafraichir(); return;
      }
    } catch (e) {
      message = "Erreur : " + e.message;
      try { await rafraichir(); } catch (e2) { /* garde le message */ }
    }
  }

  function construire() {
    racine = document.getElementById("demo-pme");
    if (!racine) {
      racine = document.createElement("div");
      racine.id = "demo-pme";
      racine.className = "pme-root";
      document.body.appendChild(racine);
      racine.addEventListener("click", (ev) => {
        const el = ev.target.closest("[data-act]");
        if (el) { ev.preventDefault(); agir(el.dataset.act, el); }
      });
    }
    document.body.classList.add("pme-on");
  }

  async function sync(me) {
    if (!me || !me.demo_pme) return false;
    actif = true;
    installerGarde();
    construire();
    const m = (location.hash || "").match(/^#pme\/([a-z]+)/);
    if (m && SECTIONS.some((s) => s[0] === m[1])) courant = m[1];
    await rafraichir();
    return true;
  }

  return { sync, active: () => actif, section: (nom) => { courant = nom; return rendre(); } };
})();
