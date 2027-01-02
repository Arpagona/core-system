/* Onglet « Compta » : devis, factures, avoirs, encaissements ; entités LAB3D et ARPAGONA séparées.
   Le navigateur ne fait aucun calcul légal : numérotation, verrouillage et contrôles sont dans le service.
   Rien n'est envoyé d'ici : « marquer envoyé » enregistre seulement que Thibaud a envoyé la pièce lui-même. */
const Compta = (() => {
  const $c = (id) => document.getElementById(id);
  const KEY = "arpagona.compta.entite";
  const el = (tag, text, cls, attrs) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    if (attrs) for (const k of Object.keys(attrs)) e.setAttribute(k, attrs[k]);
    return e;
  };
  const euro = (c) => (c < 0 ? "-" : "") + (Math.abs(c) / 100).toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
  const fd = (iso) => (iso ? iso.split("-").reverse().join("/") : "—");
  const URG = { rouge: "Urgent", orange: "À surveiller", vert: "À jour" };
  const STATUT = { brouillon: "Brouillon", envoye: "Envoyé", accepte: "Accepté", refuse: "Refusé", emise: "Émise" };
  const PAIE = { payee: "Payée", partielle: "Partiellement payée", impayee: "Impayée" };
  const MODES = { virement: "Virement", cheque: "Chèque", cb: "Carte bancaire", especes: "Espèces", prelevement: "Prélèvement", autre: "Autre" };
  let resume = null, etat = null, entity = null, demo = false, sub = "devis", message = "";

  const base = () => "/api/compta/" + entity;
  const post = (op, body) => api(base() + "/" + op, Object.assign({ demo }, body || {})).then((r) => { document.dispatchEvent(new Event("mc:notifs-refresh")); return r; });
  const chip = (u, texte) => { const c = el("span", "● " + (texte || URG[u]), "cp-chip"); c.dataset.urgence = u; return c; };
  const btn = (label, fn, cls) => { const b = el("button", label, "btn " + (cls || "ghost")); b.type = "button"; b.addEventListener("click", fn); return b; };

  async function load(keep) {
    try {
      resume = await api("/api/compta");
      if (!entity) { try { entity = localStorage.getItem(KEY); } catch (e) {} }
      if (!entity || !resume.entites.some((x) => x.id === entity)) entity = resume.entites[0].id;
      etat = await api(base() + "?demo=" + (demo ? 1 : 0));
      if (!keep) message = "";
    } catch (e) { message = e.message; etat = null; }
    render();
  }

  function render() {
    const root = $c("compta-root");
    if (!root) return;
    root.replaceChildren();
    if (message) root.append(el("p", message, "cp-msg", { role: "status" }));
    if (!etat) return;
    // Entités : deux onglets, couleur = pire urgence de l'entité
    const ents = el("div", null, "cp-ents", { role: "tablist" });
    for (const e of resume.entites) {
      const b = el("button", null, "cp-ent" + (e.id === entity ? " on" : ""), { role: "tab", "aria-selected": String(e.id === entity) });
      b.dataset.urgence = e.urgence; b.dataset.entite = e.id;
      b.append(el("strong", e.nom), el("span", e.relances_n ? e.relances_n + " à relancer" : "rien à relancer", "cp-ent-sub"));
      b.addEventListener("click", () => { entity = e.id; try { localStorage.setItem(KEY, entity); } catch (x) {} sub = "devis"; load(); });
      ents.append(b);
    }
    root.append(ents);
    const tools = el("div", null, "cp-tools");
    const lab = el("label", null, "cp-demo"), cb = el("input"); cb.type = "checkbox"; cb.checked = demo; cb.id = "compta-demo";
    cb.addEventListener("change", () => { demo = cb.checked; load(); });
    lab.append(cb, " Voir les données [DEMO]");
    tools.append(lab);
    if (demo && etat.a_demo) tools.append(btn("Retirer la démo", async () => { if (await confirmer("Retirer les données [DEMO] de " + etat.nom + " ?", "Seules les données marquées [DEMO] sont supprimées. Les vraies pièces ne sont jamais touchées.", "Retirer la démo")) { await act(() => post("demo_retirer")); demo = false; load(); } }));
    if (demo && !etat.a_demo) tools.append(btn("Charger la démo", () => act(() => post("demo_charger")).then(() => load())));
    tools.append(btn("Demander à GONA…", () => parler()));
    root.append(tools);
    if (demo) root.append(el("p", "[DEMO] Données fictives, émetteur fictif, série DEMO-… : rien de réel, rien dans la comptabilité.", "cp-banner demo"));
    if (!demo && !etat.pret) {
      const b = el("div", null, "cp-banner warn");
      b.append(el("strong", "Profil d'émetteur à confirmer avant de valider un devis ou d'émettre une facture. "), el("span", "Manque : " + etat.manquants.join(", ") + "."), btn("Compléter", versEmetteur));
      root.append(b);
    }
    if (etat.a_valider && etat.a_valider.length) root.append(aValider(etat.a_valider));
    const t = etat.tableau;
    const kp = el("div", null, "cp-kpis");
    const kpi = (titre, val, sous, urg) => { const k = el("div", null, "cp-kpi"); if (urg) k.dataset.urgence = urg; k.append(el("p", titre, "cp-kpi-t"), el("p", val, "cp-kpi-v"), el("p", sous, "cp-kpi-s")); return k; };
    kp.append(kpi("Encaissé " + t.annee, euro(t.ca_encaisse_annee_c), euro(t.ca_encaisse_mois_c) + " ce mois-ci"));
    kp.append(kpi("Impayés", euro(t.impayes_c), t.impayes_n + " facture(s)", t.compteurs.rouge ? "rouge" : t.compteurs.orange ? "orange" : "vert"));
    kp.append(kpi("Devis en attente", euro(t.devis_attente_c), t.devis_attente_n + " envoyé(s)"));
    kp.append(kpi("À envoyer", String(t.a_envoyer_n), "pièce(s) émise(s) non envoyée(s)", t.a_envoyer_n ? "orange" : "vert"));
    root.append(kp);
    if (t.seuils && t.seuils.jauges.length) root.append(seuils(t.seuils, t.annee));
    root.append(relances(t));
    const tabs = el("div", null, "cp-subtabs", { role: "tablist" });
    for (const [k, n] of [["devis", "Devis"], ["factures", "Factures"], ["clients", "Clients"], ["emetteur", "Émetteur"], ["banque", "Banque"], ["controle", "Contrôle"]]) {
      const b = el("button", n, "cp-sub" + (sub === k ? " on" : ""), { role: "tab" }); b.dataset.sub = k;
      b.addEventListener("click", () => { sub = k; render(); }); tabs.append(b);
    }
    root.append(tabs);
    const body = el("div", null, "cp-body");
    ({ devis: vueDocs, factures: vueDocs, clients: vueClients, emetteur: vueEmetteur, banque: vueBanque, controle: vueControle })[sub](body);
    root.append(body);
  }

  function seuils(s, annee) {
    const box = el("div", null, "cp-seuils");
    box.append(el("h3", "CA encaissé " + annee + " face aux seuils", "cp-h"));
    for (const j of s.jauges) {
      const g = el("div", null, "cp-seuil"); g.dataset.urgence = j.urgence; g.dataset.seuil = j.id;
      const lib = { rouge: "Seuil atteint", orange: "À surveiller", vert: "Marge OK" }[j.urgence];
      g.append(el("p", j.titre + " : " + euro(j.cumul_c) + " sur " + euro(j.seuil_c) + (j.seuil_majore_c ? " (majoré " + euro(j.seuil_majore_c) + ")" : "") + " · " + j.pct.toLocaleString("fr-FR") + " % · " + lib, "cp-seuil-t"));
      const bar = el("div", null, "cp-bar"), fill = el("div", null, "cp-bar-f"); fill.style.width = Math.min(100, j.pct) + "%"; bar.append(fill); g.append(bar);
      g.append(el("p", j.message, "cp-seuil-m")); box.append(g);
    }
    box.append(el("p", s.a_confirmer + " Source : impots.gouv.fr, service-public.fr.", "cp-seuil-m"));
    return box;
  }
  function relances(t) {
    const s = el("section", null, "cp-relances");
    s.append(el("h3", "Relances à faire"));
    if (!t.relances.length) { const p = el("p", "Rien à relancer.", "cp-rien"); p.dataset.urgence = "vert"; s.append(p); return s; }
    for (const r of t.relances) {
      const row = el("div", null, "cp-rel"); row.dataset.urgence = r.urgence;
      const txt = el("div", null, "cp-rel-t");
      txt.append(el("strong", r.action), el("span", " — " + r.client + " · " + r.number + " · " + euro(r.solde_c), "meta"));
      row.append(chip(r.urgence), txt, btn("Préparer la relance", () => relanceTexte(r.id)), btn("Ouvrir", () => detail(r.id)));
      s.append(row);
    }
    return s;
  }

  function vueDocs(body) {
    const typ = sub === "devis" ? "devis" : "facture";
    const docs = etat.docs.filter((d) => (typ === "devis" ? d.type === "devis" : d.type !== "devis"));
    const head = el("div", null, "cp-head");
    head.append(btn(typ === "devis" ? "+ Nouveau devis" : "+ Nouvelle facture", () => editeur(typ)));
    if (typ === "facture") head.append(el("span", "Série " + etat.serie + "-AAAA-NNNN · numéro attribué à l'émission, jamais avant.", "hint"));
    body.append(head);
    if (!docs.length) { body.append(el("p", demo ? "Aucune pièce de démo." : "Aucune pièce. Crée un brouillon, ou demande à GONA de le préparer.", "cp-rien")); return; }
    const tb = el("table", null, "cp-table");
    const th = el("tr"); for (const h of ["Numéro", "Client", "Date", "Total TTC", "État", ""]) th.append(el("th", h));
    tb.append(th);
    for (const d of docs) {
      const tr = el("tr", null, "cp-row"); if (d.urgence && d.urgence !== "vert") tr.dataset.urgence = d.urgence; tr.dataset.id = d.id;
      tr.append(el("td", (d.number || "Brouillon #" + d.id) + (d.type === "avoir" ? " (avoir)" : "")), el("td", (d.client && d.client.name) || "—"),
        el("td", fd(d.issue_date || d.created_at.slice(0, 10))), el("td", euro(d.ttc_c), "num"));
      const st = el("td"); st.append(el("span", d.type === "facture" && d.statut_paiement ? PAIE[d.statut_paiement] : STATUT[d.status] || d.status, "tag"));
      if (d.urgence && d.urgence !== "vert") st.append(" ", chip(d.urgence, d.relance));
      if (d.verrouille) st.append(" ", el("span", "🔒", "cp-lock", { title: "Verrouillée : correction par avoir" }));
      tr.append(st);
      const act = el("td"); act.append(btn("Ouvrir", () => detail(d.id))); tr.append(act);
      tb.append(tr);
    }
    body.append(tb);
  }

  function vueClients(body) {
    const head = el("div", null, "cp-head"); head.append(btn("+ Nouveau client", () => clientForm()));
    body.append(head);
    if (!etat.clients.length) { body.append(el("p", "Aucun client.", "cp-rien")); return; }
    const ul = el("ul", null, "cp-clients");
    for (const c of etat.clients) {
      const li = el("li"); li.append(el("strong", c.name), el("span", " · " + (c.kind === "pro" ? "professionnel" : "particulier") + (c.siren ? " · " + c.siren : "") + (c.ville ? " · " + c.ville : ""), "meta"), " ", btn("Modifier", () => clientForm(c)));
      ul.append(li);
    }
    body.append(ul);
  }

  function field(label, input) { const l = el("label", null, "cp-field"); l.append(el("span", label), input); return l; }
  const inp = (v, type, name) => { const i = el("input"); i.type = type || "text"; i.value = v == null ? "" : v; if (name) i.name = name; return i; };
  const sel = (opts, v) => { const s = el("select"); for (const [k, t] of opts) { const o = el("option", t); o.value = k; if (k === v) o.selected = true; s.append(o); } return s; };

  function vueEmetteur(body) {
    const p = etat.profil; const F = {};
    body.append(el("p", demo ? "Émetteur fictif [DEMO] : non modifiable." : "Identité qui figure sur chaque pièce. Une pièce émise garde l'identité du jour de l'émission. Toute modification demande une nouvelle confirmation de Thibaud.", "hint"));
    if (demo) return;
    const f = el("form", null, "cp-form");
    const add = (k, label, input) => { F[k] = input; f.append(field(label, input)); };
    add("forme", "Forme", sel([["ei", "Entrepreneur individuel (EI)"], ["societe", "Société"]], p.forme));
    add("nom", p.forme === "ei" ? "Nom et prénom" : "Dénomination sociale", inp(p.nom));
    add("nom_commercial", "Nom commercial", inp(p.nom_commercial));
    add("siren", "SIREN (9 chiffres)", inp(p.siren));
    add("adresse", "Adresse", inp(p.adresse)); add("cp", "Code postal", inp(p.cp)); add("ville", "Ville", inp(p.ville));
    add("forme_societe", "Forme de société (SAS, SARL…)", inp(p.forme_societe)); add("capital", "Capital social", inp(p.capital)); add("rcs", "RCS (ville)", inp(p.rcs));
    add("tva_regime", "TVA", sel([["franchise", "Franchise en base (art. 293 B)"], ["assujetti", "Assujetti : TVA applicable"]], p.tva_regime));
    add("tva_intra", "N° de TVA intracommunautaire", inp(p.tva_intra));
    const mi = inp("", "checkbox"); mi.checked = !!p.micro; add("micro", "Micro-entrepreneur (régime micro)", mi);
    add("activite", "Activité (seuils)", sel([["services", "Prestations de services"], ["vente", "Vente de marchandises"], ["mixte", "Mixte (seuil des services par prudence)"]], p.activite));
    add("debut_activite", "Début d'activité (AAAA-MM-JJ)", inp(p.debut_activite));
    add("code", "Code de série (3 lettres)", inp(p.code)); add("delai_jours", "Délai de paiement (jours)", inp(p.delai_jours, "number"));
    add("email", "E-mail", inp(p.email)); add("tel", "Téléphone", inp(p.tel)); add("iban", "IBAN (affiché sur les factures)", inp(p.iban));
    add("mediateur", "Médiateur de la consommation (particuliers)", inp(p.mediateur));
    add("penalites", "Taux des pénalités de retard", inp(p.penalites));
    const od = inp("", "checkbox"); od.checked = !!p.option_debits; add("option_debits", "Option pour le paiement de la TVA d'après les débits", od);
    const actions = el("div", null, "cp-actions");
    actions.append(btn("Enregistrer", async () => {
      const b = {}; for (const k of Object.keys(F)) b[k] = F[k].type === "checkbox" ? F[k].checked : F[k].value;
      await act(() => post("profil", b)); load(true);
    }, "primary"));
    if (!etat.pret) actions.append(btn("Confirmer ce profil", async () => {
      if (await confirmer("Confirmer le profil de " + etat.nom + " ?", "Les pièces émises porteront ces informations légales. Tu les as vérifiées.", "Confirmer")) { await act(() => post("profil_confirmer")); load(true); }
    }));
    f.addEventListener("submit", (e) => e.preventDefault());
    body.append(f, actions);
    if (etat.manquants.length) body.append(el("p", "Manque : " + etat.manquants.join(", ") + ".", "cp-msg"));
    else body.append(el("p", "Profil complet et confirmé.", "cp-ok"));
  }

  async function vueControle(body) {
    body.append(el("p", "Contrôle d'intégrité : numéros continus par série et par année, dates chronologiques, empreinte SHA-256 de chaque pièce émise.", "hint"));
    const out = el("div", null, "cp-controle"); body.append(out);
    const c = await api(base() + "/controle").catch((e) => ({ erreur: e.message }));
    if (c.erreur) { out.append(el("p", c.erreur, "cp-msg")); } else {
      out.append(el("p", (c.ok ? "✔ Chaîne intacte" : "✖ Problème") + " · " + c.pieces_numerotees + " pièce(s) numérotée(s) · séries : " + (c.series.join(", ") || "aucune"), c.ok ? "cp-ok" : "cp-msg"));
      for (const p of c.problemes) out.append(el("p", p, "cp-msg"));
    }
    const l = el("p"); const a = el("a", "Livre des recettes (CSV, " + (demo ? "démo" : "réel") + ")", "btn ghost");
    a.href = base() + "/recettes.csv?demo=" + (demo ? 1 : 0); a.target = "_blank"; a.rel = "noopener";
    l.append(a); body.append(l);
    body.append(el("p", "Conservation : 10 ans à partir de la clôture de l'exercice (service-public F10029). Les pièces émises et la base sont versionnées localement (git) et copiées par la sauvegarde hebdomadaire du profil.", "hint"));
    body.append(el("p", "Registre des achats : prévu, non inclus dans cette version.", "hint"));
  }

  // ---- Banque Finom : lecture seule (MCP Finom), aucune action bancaire possible d'ici
  const FIN_ST = { Completed: "Exécutée", Processing: "En cours", Scheduled: "Programmée", ToPay: "À payer", OnHold: "En attente", Declined: "Refusée", Cancelled: "Annulée" };
  const FIN_PAIE = { Paid: "Payée", Unpaid: "Impayée", PartiallyPaid: "Partiellement payée" };
  async function vueBanque(body) {
    body.append(el("p", "Banque Finom : lecture seule. Soldes, transactions des 30 derniers jours et factures. Aucun virement ni action bancaire depuis ici.", "hint"));
    const out = el("div", null, "cp-banque"); out.dataset.banque = "chargement"; body.append(out);
    out.append(el("p", "Lecture de Finom…", "cp-rien"));
    const v = await api("/api/compta/finom").catch((e) => ({ etat: "erreur", message: e.message }));
    out.replaceChildren(); out.dataset.banque = v.etat;
    if (v.etat !== "ok") {
      out.append(el("p", v.message || "Finom indisponible.", "cp-msg", { role: "status" }));
      if (v.action) out.append(el("p", "À faire sur le Ryzen : " + v.action, "hint"));
      if (!v.derniere) return;
      out.append(el("p", "Dernières données connues (périmées, lues à " + v.derniere.maj.replace("T", " ") + ") :", "hint"));
      v = v.derniere;
    }
    const kp = el("div", null, "cp-kpis");
    const kpi = (t, val, sous) => { const k = el("div", null, "cp-kpi"); k.append(el("p", t, "cp-kpi-t"), el("p", val, "cp-kpi-v"), el("p", sous, "cp-kpi-s")); return k; };
    kp.append(kpi("Solde total", v.total_c == null ? "—" : euro(v.total_c), (v.societe || "Finom") + (v.disponible_c != null ? " · disponible " + euro(v.disponible_c) : "")));
    for (const c of v.comptes) kp.append(kpi(c.nom + (c.defaut ? " (principal)" : ""), c.solde_c == null ? "—" : euro(c.solde_c), c.devise));
    out.append(kp);
    out.append(el("h3", "Transactions (30 jours)", "cp-h"));
    if (!v.transactions.length) out.append(el("p", "Aucune transaction sur 30 jours.", "cp-rien"));
    else {
      const tb = el("table", null, "cp-fin"); const th = el("tr"); for (const h of ["Date", "Tiers", "Montant", "État"]) th.append(el("th", h)); tb.append(th);
      for (const t of v.transactions) { const tr = el("tr"); tr.append(el("td", fd(t.date)), el("td", t.tiers || t.libelle || "—"), el("td", t.montant_c == null ? "—" : euro(t.montant_c), "num"), el("td", FIN_ST[t.statut] || t.statut || "")); tb.append(tr); }
      out.append(tb);
      if (v.transactions_plus) out.append(el("p", "Liste tronquée : le détail complet est dans Finom.", "hint"));
    }
    out.append(el("h3", "Factures", "cp-h"));
    if (!v.factures.length) out.append(el("p", "Aucune facture.", "cp-rien"));
    else {
      const tb = el("table", null, "cp-fin"); const th = el("tr"); for (const h of ["Numéro", "Tiers", "Total", "État"]) th.append(el("th", h)); tb.append(th);
      for (const f of v.factures) { const tr = el("tr"); if (f.en_retard) tr.dataset.urgence = "rouge"; tr.append(el("td", f.numero + (f.sens === "emise" ? " (émise)" : " (reçue)")), el("td", f.tiers || "—"), el("td", f.total_c == null ? "—" : euro(f.total_c), "num"), el("td", (FIN_PAIE[f.statut_paiement] || f.statut_paiement || "") + (f.en_retard ? " · en retard" : ""))); tb.append(tr); }
      out.append(tb);
      if (v.factures_plus || v.factures_partielles) out.append(el("p", v.factures_partielles ? "Une source de factures n'a pas répondu : liste partielle." : "Liste tronquée : le reste est dans Finom.", "hint"));
    }
    out.append(el("p", "Lu à " + v.maj.replace("T", " ") + (v.cache ? " (cache de 2 min)" : "") + " · source : MCP Finom, lecture seule.", "hint"));
  }

  // ---- fenêtres
  function modal(titre, build) {
    const d = $c("compta-dialog");
    d.replaceChildren();
    const h = el("div", null, "cp-dlg-h"); h.append(el("h3", titre), btn("Fermer", () => d.close()));
    d.append(h); build(d);
    if (!d.open) d.showModal();
    return d;
  }
  function confirmer(titre, texte, ok) {
    return new Promise((res) => {
      const d = modal(titre, (d) => {
        d.append(el("p", texte));
        const a = el("div", null, "cp-actions");
        a.append(btn(ok || "Valider", () => { d.dataset.r = "1"; d.close(); }, "primary"), btn("Annuler", () => d.close()));
        d.append(a);
      });
      d.dataset.r = "0";
      d.addEventListener("close", () => res(d.dataset.r === "1"), { once: true });
    });
  }
  async function act(fn) {
    try { const r = await fn(); message = ""; return r; }
    catch (e) { message = e.message; const d = $c("compta-dialog"); if (d && d.open) { const p = el("p", e.message, "cp-msg", { role: "alert" }); d.append(p); } throw e; }
  }

  function clientForm(c) {
    c = c || { kind: "pro" }; const F = {};
    modal(c.id ? "Modifier le client" : "Nouveau client", (d) => {
      const f = el("form", null, "cp-form");
      const add = (k, l, i) => { F[k] = i; f.append(field(l, i)); };
      add("kind", "Type", sel([["pro", "Professionnel"], ["particulier", "Particulier"]], c.kind));
      add("name", "Nom ou dénomination", inp(c.name)); add("siren", "SIREN / SIRET (professionnel)", inp(c.siren)); add("tva_intra", "N° de TVA du client", inp(c.tva_intra));
      add("address", "Adresse", inp(c.address)); add("cp", "Code postal", inp(c.cp)); add("ville", "Ville", inp(c.ville)); add("email", "E-mail", inp(c.email));
      f.addEventListener("submit", (e) => e.preventDefault());
      const a = el("div", null, "cp-actions");
      a.append(btn("Enregistrer", async () => {
        const b = { id: c.id }; for (const k of Object.keys(F)) b[k] = F[k].value;
        const r = await act(() => post("client", b)).catch(() => null);
        if (r) { d.close(); await load(true); if (window.__cpApresClient) { window.__cpApresClient(r); window.__cpApresClient = null; } }
      }, "primary"));
      d.append(f, a);
    });
  }

  function editeur(typ, doc) {
    const franchise = etat.regime === "franchise";
    const lines = (doc && doc.lines.length ? doc.lines : [{ desc: "", qty: "1", unit: "u", pu_ht: "", tva: franchise ? "0" : "20", kind: "service", remise: "0" }]).map((l) => Object.assign({}, l));
    modal((doc ? "Modifier " : "Nouveau ") + (typ === "devis" ? "devis" : "facture") + (doc ? " (brouillon)" : ""), (d) => {
      const f = el("form", null, "cp-form");
      const cl = sel([["", "— choisir un client —"]].concat(etat.clients.map((c) => [String(c.id), c.name])), doc && doc.client_id ? String(doc.client_id) : "");
      const lc = el("label", null, "cp-field"); lc.append(el("span", "Client"), cl, btn("+ Nouveau client", () => { window.__cpApresClient = (c) => editeur(typ, Object.assign(doc || { lines }, { client_id: c.id, lines })); clientForm(); })); f.append(lc);
      const F = {};
      if (typ === "devis") { F.valid_until = inp(doc && doc.valid_until, "date"); F.delay_text = inp(doc && doc.delay_text); f.append(field("Valable jusqu'au", F.valid_until), field("Délai d'exécution", F.delay_text)); }
      else { F.service_date = inp(doc && doc.service_date, "date"); F.due_date = inp(doc && doc.due_date, "date"); F.po_number = inp(doc && doc.po_number); f.append(field("Date de la prestation / livraison", F.service_date), field("Échéance (défaut : délai du profil)", F.due_date), field("N° de bon de commande du client", F.po_number)); }
      F.delivery_address = inp(doc && doc.delivery_address); f.append(field("Adresse de livraison (si différente)", F.delivery_address));
      const tbl = el("table", null, "cp-lines"), tot = el("p", null, "cp-total");
      const calc = () => { let ht = 0, tva = 0; for (const l of lines) { const q = parseFloat(String(l.qty).replace(",", ".")) || 0, p = parseFloat(String(l.pu_ht).replace(",", ".")) || 0, r = parseFloat(String(l.remise).replace(",", ".")) || 0; const m = Math.round(q * p * (1 - r / 100) * 100); ht += m; tva += Math.round(m * (parseFloat(l.tva) || 0) / 100); } tot.textContent = "Total HT " + euro(ht) + " · TVA " + euro(tva) + " · TTC " + euro(ht + tva) + " (aperçu ; le calcul légal est fait à l'enregistrement)"; };
      const drawLines = () => {
        tbl.replaceChildren(); const th = el("tr"); for (const h of ["Désignation", "Qté", "Unité", "PU HT €", franchise ? "" : "TVA %", "Type", "Remise %", ""]) th.append(el("th", h)); tbl.append(th);
        lines.forEach((l, i) => {
          const tr = el("tr");
          const cell = (k, w, type) => { const td = el("td"), x = inp(l[k], type); x.className = "cp-w" + w; x.addEventListener("input", () => { l[k] = x.value; calc(); }); td.append(x); tr.append(td); };
          cell("desc", "desc"); cell("qty", "s"); cell("unit", "s"); cell("pu_ht", "m");
          if (franchise) tr.append(el("td")); else { const td = el("td"), s = sel([["20", "20"], ["10", "10"], ["5.5", "5,5"], ["2.1", "2,1"], ["0", "0"]], String(l.tva)); s.addEventListener("change", () => { l.tva = s.value; calc(); }); td.append(s); tr.append(td); }
          { const td = el("td"), s = sel([["service", "Service"], ["bien", "Bien"]], l.kind); s.addEventListener("change", () => { l.kind = s.value; }); td.append(s); tr.append(td); }
          cell("remise", "s");
          const td = el("td"); td.append(btn("✕", () => { lines.splice(i, 1); if (!lines.length) lines.push({ desc: "", qty: "1", unit: "u", pu_ht: "", tva: franchise ? "0" : "20", kind: "service", remise: "0" }); drawLines(); })); tr.append(td);
          tbl.append(tr);
        }); calc();
      };
      drawLines();
      f.append(tbl, btn("+ Ligne", () => { lines.push({ desc: "", qty: "1", unit: "u", pu_ht: "", tva: franchise ? "0" : "20", kind: "service", remise: "0" }); drawLines(); }), tot);
      F.notes = el("textarea"); F.notes.value = (doc && doc.notes) || ""; F.notes.rows = 2; f.append(field("Notes (affichées sur la pièce)", F.notes));
      f.addEventListener("submit", (e) => e.preventDefault());
      const a = el("div", null, "cp-actions");
      a.append(btn("Enregistrer le brouillon", async () => {
        const b = { type: typ, id: doc && doc.id, client_id: cl.value || null, lines }; for (const k of Object.keys(F)) b[k] = F[k].value;
        const r = await act(() => post("doc", b)).catch(() => null);
        if (r) { d.close(); sub = typ === "devis" ? "devis" : "factures"; await load(); detail(r.id); }
      }, "primary"));
      d.append(f, a);
    });
  }

  async function detail(id) {
    const d = await api(base() + "/doc/" + id).catch((e) => { message = e.message; render(); return null; });
    if (!d) return;
    const typeNom = { devis: "Devis", facture: "Facture", avoir: "Avoir" }[d.type];
    modal(typeNom + " " + (d.number || "(brouillon #" + d.id + ")"), (dlg) => {
      const top = el("div", null, "cp-detail-top");
      top.append(el("span", STATUT[d.status] || d.status, "tag"));
      if (d.type === "facture" && d.statut_paiement) top.append(" ", el("span", PAIE[d.statut_paiement], "tag"));
      if (d.urgence && d.urgence !== "vert") top.append(" ", chip(d.urgence, d.relance));
      if (d.verrouille) top.append(" ", el("span", "🔒 Émise : non modifiable, correction par avoir", "hint"));
      if (d.demo) top.append(" ", el("span", "[DEMO]", "tag"));
      dlg.append(top);
      const meta = el("p", null, "meta");
      meta.textContent = ["Client : " + ((d.client && d.client.name) || "—"), d.issue_date ? "Émise le " + fd(d.issue_date) : null, d.due_date ? "Échéance " + fd(d.due_date) : null, d.valid_until && d.type === "devis" ? "Valable jusqu'au " + fd(d.valid_until) : null, d.ref_number ? "Réf. " + d.ref_number : null].filter(Boolean).join(" · ");
      dlg.append(meta);
      const tb = el("table", null, "cp-table"); const th = el("tr"); for (const h of ["Désignation", "Qté", "PU HT", "TVA", "Total HT"]) th.append(el("th", h)); tb.append(th);
      for (const l of d.lines) { const tr = el("tr"); tr.append(el("td", l.desc), el("td", l.qty + " " + l.unit), el("td", l.pu_ht + " €"), el("td", d.tva_regime === "franchise" ? "—" : l.tva + " %"), el("td", euro(Math.round(parseFloat(l.qty) * parseFloat(l.pu_ht) * (1 - parseFloat(l.remise || 0) / 100) * 100)), "num")); tb.append(tr); }
      dlg.append(tb);
      dlg.append(el("p", "Total HT " + euro(d.ht_c) + " · TVA " + euro(d.tva_c) + " · TTC " + euro(d.ttc_c) + (d.tva_regime === "franchise" ? " · TVA non applicable, art. 293 B du CGI" : ""), "cp-total"));
      if (d.paiements && d.paiements.length) { const u = el("ul", null, "cp-pays"); for (const p of d.paiements) u.append(el("li", fd(p.date) + " · " + euro(p.amount_c) + " · " + MODES[p.mode] + (p.ref ? " · " + p.ref : "") + (p.note ? " · " + p.note : ""))); dlg.append(u); dlg.append(el("p", "Payé " + euro(d.paye_c) + (d.avoirs_c ? " · avoirs " + euro(d.avoirs_c) : "") + " · solde " + euro(d.solde_c), "cp-total")); }
      if (d.facture_liee) dlg.append(el("p", "Facturé : " + (d.facture_liee.number || "brouillon #" + d.facture_liee.id), "hint"));
      const a = el("div", null, "cp-actions");
      const pdf = (fx) => () => window.open(base() + "/pdf/" + d.id + (fx ? "?facturx=1" : ""), "_blank", "noopener");
      a.append(btn("PDF", pdf(false)));
      if (d.type !== "devis" && d.verrouille) {
        a.append(btn("Factur-X (PDF + XML) · expérimental", pdf(true)));
        a.append(btn("XML Factur-X", () => window.open(base() + "/xml/" + d.id, "_blank", "noopener")));
      }
      const run = (fn) => async () => { await act(fn).then(() => { $c("compta-dialog").close(); return load(); }).catch(() => {}); };
      if (d.status === "brouillon") {
        a.append(btn("Modifier", () => editeur(d.type, d)));
        if (d.type === "devis") a.append(btn("Marquer comme envoyé", async () => { if (await confirmer("Marquer le devis comme envoyé ?", "L'outil n'envoie rien : tu confirmes l'avoir envoyé toi-même. Le devis reçoit son numéro et n'est plus modifiable.", "Marquer envoyé")) await run(() => post("devis_statut", { id: d.id, statut: "envoye" }))(); }, "primary"));
        else a.append(btn("Émettre la facture", async () => { if (await confirmer("Émettre cette facture ?", "Elle reçoit son numéro (séquence continue), puis elle est verrouillée : toute correction passera par un avoir.", "Émettre")) await run(() => post("emettre", { id: d.id }))(); }, "primary"));
        a.append(btn("Supprimer le brouillon", async () => { if (await confirmer("Supprimer ce brouillon ?", "Pas encore numéroté : il n'y a pas de trou dans la séquence.", "Supprimer")) await run(() => post("doc_supprimer", { id: d.id }))(); }));
      }
      if (d.type === "devis" && d.status === "envoye") { a.append(btn("Accepté", run(() => post("devis_statut", { id: d.id, statut: "accepte" })), "primary"), btn("Refusé", run(() => post("devis_statut", { id: d.id, statut: "refuse" })))); }
      if (d.type === "devis" && d.status === "accepte" && !d.facture_liee) a.append(btn("Convertir en facture", async () => { const r = await act(() => post("convertir", { id: d.id })).catch(() => null); if (r) { sub = "factures"; await load(); detail(r.id); } }, "primary"));
      if (d.type === "facture" && d.status === "emise") {
        if (d.solde_c > 0) a.append(btn("Enregistrer un paiement", () => paiement(d), "primary"));
        if (!d.envoye_au_client) a.append(btn("Marquer envoyée", run(() => post("envoye", { id: d.id })))); 
        a.append(btn("Avoir (correction)", () => avoir(d)), btn("Préparer la relance", () => relanceTexte(d.id)));
      }
      if (d.type === "devis" && d.status === "envoye") a.append(btn("Préparer la relance", () => relanceTexte(d.id)));
      if (d.type === "avoir" && !d.envoye_au_client) a.append(btn("Marquer envoyé", run(() => post("envoye", { id: d.id }))));
      dlg.append(a);
    });
  }

  function paiement(d) {
    modal("Paiement reçu — " + d.number, (dlg) => {
      const F = { amount: inp((d.solde_c / 100).toFixed(2).replace(".", ","), "text"), date: inp(new Date().toISOString().slice(0, 10), "date"), mode: sel(Object.entries(MODES), "virement"), ref: inp("") };
      const f = el("form", null, "cp-form"); f.append(field("Montant TTC (€)", F.amount), field("Date", F.date), field("Mode", F.mode), field("Référence", F.ref));
      f.addEventListener("submit", (e) => e.preventDefault());
      const a = el("div", null, "cp-actions");
      a.append(btn("Enregistrer", async () => { const r = await act(() => post("paiement", { id: d.id, amount: F.amount.value, date: F.date.value, mode: F.mode.value, ref: F.ref.value })).catch(() => null); if (r) { dlg.close(); await load(); } }, "primary"));
      dlg.append(f, el("p", "Un encaissement ne se modifie pas : une erreur se corrige par une écriture inverse.", "hint"), a);
    });
  }

  function avoir(d) {
    modal("Avoir sur " + d.number, (dlg) => {
      const F = { reason: inp(""), mode: sel([["total", "Avoir total (annule toute la facture)"], ["partiel", "Avoir partiel"]], "total"), desc: inp(""), ht: inp(""), tva: sel([["20", "20"], ["10", "10"], ["5.5", "5,5"], ["2.1", "2,1"], ["0", "0"]], "20") };
      const f = el("form", null, "cp-form"); f.append(field("Motif (obligatoire)", F.reason), field("Type", F.mode), field("Partiel : désignation", F.desc), field("Partiel : montant HT (€)", F.ht), field("Partiel : TVA %", F.tva));
      f.addEventListener("submit", (e) => e.preventDefault());
      const a = el("div", null, "cp-actions");
      a.append(btn("Émettre l'avoir", async () => {
        const b = { id: d.id, reason: F.reason.value }; if (F.mode.value === "partiel") b.lines = [{ desc: F.desc.value, qty: "1", unit: "u", pu_ht: F.ht.value, tva: d.tva_regime === "franchise" ? "0" : F.tva.value, kind: "service" }];
        const r = await act(() => post("avoir", b)).catch(() => null); if (r) { dlg.close(); sub = "factures"; await load(); detail(r.id); }
      }, "primary"));
      dlg.append(f, el("p", "L'avoir reçoit son propre numéro (série AV) et référence la facture d'origine. La facture, elle, ne change pas.", "hint"), a);
    });
  }

  async function relanceTexte(id) {
    const t = await api(base() + "/relance/" + id).catch((e) => ({ erreur: e.message }));
    modal("Relance préparée (non envoyée)", (dlg) => {
      if (t.erreur) { dlg.append(el("p", t.erreur, "cp-msg")); return; }
      dlg.append(el("p", "Objet : " + t.objet, "cp-total"));
      const ta = el("textarea"); ta.value = t.corps; ta.rows = 12; ta.readOnly = true; dlg.append(ta);
      dlg.append(el("p", "Texte préparé par GONA. Rien n'est envoyé d'ici : tu relis, puis tu l'envoies toi-même.", "hint"));
      const a = el("div", null, "cp-actions"); a.append(btn("Copier le texte", () => { ta.select(); try { navigator.clipboard.writeText(t.corps); } catch (e) { document.execCommand("copy"); } }, "primary")); dlg.append(a);
    });
  }


  // Ouvre l'onglet Émetteur ET amène le formulaire à l'écran (il est sous la liste des devis : sans défilement, le clic semble ne rien faire).
  function versEmetteur() { sub = "emetteur"; render(); const b = document.querySelector("#compta-root .cp-subtabs"); if (b && b.scrollIntoView) b.scrollIntoView({ block: "start" }); }
  // Devis préparés par GONA (commande vocale ou chat) : aperçu, correction à la voix, validation par Thibaud. Rien ne part d'ici.
  function aValider(liste) {
    const box = el("section", null, "cp-prep", { "aria-label": "Devis préparés par GONA" });
    // Un devis « à valider » dont il manque quelque chose (émetteur non confirmé, délai…) compte dans la pastille (action réelle en attente),
    // mais « Valider » le refuserait : on le dit sur la carte et on propose le geste qui débloque, jamais un bouton qui échoue en silence.
    const attente = liste.filter((x) => x.prep === "a_valider"), bloques = attente.filter((x) => (x.manquants_avant_validation || []).length);
    box.append(el("h3", "Devis préparés par GONA — à valider (" + attente.length + ")", "cp-prep-t"));
    if (attente.length) box.append(el("p", (attente.length - bloques.length) + " prêt" + (attente.length - bloques.length > 1 ? "s" : "") + " à valider, " + bloques.length + " bloqué" + (bloques.length > 1 ? "s" : "") + (bloques.length ? " : voir le motif sur chaque carte." : "."), "cp-prep-sum"));
    // L'action attendue (celle que compte la pastille) est nommée en tête et ses cartes passent avant les devis déjà validés.
    if (attente.length) {
      const todo = el("div", null, "cp-prep-todo", { role: "status" });
      todo.append(el("strong", attente.length + " action" + (attente.length > 1 ? "s" : "") + " attendue" + (attente.length > 1 ? "s" : "") + " (la pastille Compta) :"));
      const ul = el("ul");
      for (const q of attente) {
        const m = q.manquants_avant_validation || [], li = el("li");
        li.append(el("span", ((q.client && q.client.name) || "Client à choisir") + " · " + q.total + " — " + (m.length ? "à compléter : " + m.join(", ") : "prêt à valider") + " "));
        li.append(btn("Aller au devis", () => { const c = box.querySelector('.cp-prep-card[data-id="' + q.id + '"]'); if (c) { c.scrollIntoView({ block: "center" }); c.classList.add("cp-prep-flash"); setTimeout(() => c.classList.remove("cp-prep-flash"), 2500); } }));
        ul.append(li);
      }
      todo.append(ul); box.append(todo);
    }
    const ordre = (x) => (x.prep === "a_valider" ? 0 : 1);
    for (const q of liste.slice().sort((a, b) => ordre(a) - ordre(b))) {
      const manq = q.manquants_avant_validation || [], bloque = q.prep === "a_valider" && manq.length > 0, sansEmetteur = manq.includes("émetteur non confirmé");
      const card = el("article", null, "cp-prep-card"); card.dataset.prep = q.prep; card.dataset.id = q.id; card.dataset.bloque = bloque ? "1" : "0";
      const tete = el("div", null, "cp-prep-head");
      tete.append(el("strong", (q.client && q.client.name) || "Client à choisir"), el("span", q.total, "cp-prep-total"));
      tete.append(el("span", q.prep === "valide" ? "✔ Validé : prêt à envoyer par toi" : bloque ? "À valider · bloqué" : "À valider", "cp-prep-etat"));
      card.append(tete);
      const ul = el("ul", null, "cp-prep-lines");
      for (const l of q.lignes) ul.append(el("li", l.desc + " — " + l.qty + " × " + l.pu + (Number(l.remise) ? " (−" + l.remise + " %)" : "") + " = " + l.total));
      card.append(ul);
      card.append(el("p", "Validité : " + fd(q.valid_until) + " · Délai : " + (q.delai || "—"), "cp-prep-m"));
      for (const h of q.hypotheses || []) card.append(el("p", "Hypothèse : " + h, "cp-prep-h"));
      if (manq.length) card.append(el("p", "À compléter avant validation : " + manq.join(", "), "cp-msg"));
      if (q.a_completer_client && q.a_completer_client.length) card.append(el("p", "Fiche client : " + q.a_completer_client.join(", ") + " (facultatif)", "cp-prep-h"));
      if (q.corrections && q.corrections.length) card.append(el("p", "Dernières corrections : " + q.corrections.slice(-3).join(" ; "), "cp-prep-m"));
      if (bloque && manq.some((m) => /^délai/.test(m))) card.append(formDelai(q));
      const a = el("div", null, "cp-actions");
      a.append(btn("Aperçu PDF", () => window.open(base() + "/pdf/" + q.id, "_blank", "noopener")));
      a.append(btn("Corriger à la voix", () => corrigerVoix(q)));
      if (bloque && sansEmetteur) a.append(btn("Confirmer l'émetteur", versEmetteur, "primary"));
      else if (q.prep === "a_valider" && !bloque) a.append(btn("Valider ce devis", async () => {
        if (await confirmer("Valider ce devis ?", "Tu valides le contenu. Rien n'est envoyé : tu l'envoies toi-même, puis tu cliques « Marquer comme envoyé » dans l'onglet Devis (il reçoit alors son numéro).", "Valider")) {
          try { await post("devis_valider", { id: q.id, phrase: "bouton Valider" }); message = "Devis validé. Il reste à l'envoyer toi-même."; await load(true); }
          catch (e) {                                          // refus du serveur : affiché SUR la carte, jamais en haut de page hors écran
            const p = el("p", e.message, "cp-msg", { role: "alert" }); card.insertBefore(p, a); if (p.scrollIntoView) p.scrollIntoView({ block: "nearest" });
          }
        }
      }, "primary"));
      a.append(btn("Supprimer", async () => { if (await confirmer("Supprimer ce brouillon ?", "Pas encore numéroté : aucun trou dans la séquence.", "Supprimer")) { try { await post("doc_supprimer", { id: q.id }); await load(true); } catch (e) { message = e.message; render(); } } }));
      card.append(a); box.append(card);
    }
    return box;
  }
  // Délai manquant : champ sur la carte (plus besoin de passer par le chat). Enregistre la correction du brouillon ; ne valide rien, n'envoie rien.
  function formDelai(q) {
    const f = el("form", null, "cp-form cp-delai"), i = inp("", "text", "delai"); i.placeholder = "ex. 3 semaines après acceptation"; i.setAttribute("aria-label", "Délai du devis");
    const msg = el("p", "", "cp-msg"); msg.hidden = true;
    const ok = btn("Enregistrer le délai", async () => {
      const v = i.value.trim(); if (!v) { msg.textContent = "Écris un délai (ou touche « À convenir à l'acceptation »)."; msg.hidden = false; return; }
      try { await post("devis_corriger", { id: q.id, delai: v }); message = "Délai enregistré. Il reste à valider le devis."; await load(true); }
      catch (e) { msg.textContent = e.message; msg.hidden = false; }
    }, "primary");
    const conv = btn("À convenir à l'acceptation", () => { i.value = "Délai à convenir avec le client à l'acceptation du devis"; i.focus(); });
    f.addEventListener("submit", (e) => { e.preventDefault(); ok.click(); });
    f.append(field("Délai à indiquer sur le devis", i), conv, ok, msg);
    return f;
  }
  function corrigerVoix(q) {
    const input = document.getElementById("text"); if (!input) return;
    const tab = document.querySelector('button[data-view="chat"]'); if (tab) tab.click();
    input.value = "[Compta " + (etat ? etat.nom : "") + "] Corrige le devis n° " + q.id + (demo ? " (démo)" : "") + " : ";
    input.dispatchEvent(new Event("input", { bubbles: true })); input.focus();
  }
  // Le brouillon apparaît tout seul quand GONA le prépare (voix ou chat) : on relit l'état toutes les 4 s tant que l'onglet est ouvert.
  const sigOf = (e) => JSON.stringify((e.a_valider || []).map((x) => [x.id, x.prep, x.total, x.client && x.client.name, x.lignes.length, (x.corrections || []).length]));
  setInterval(async () => {
    const root = $c("compta-root"), v = $c("view-compta");
    if (!root || !v || v.hidden || document.hidden || !entity || (($c("compta-dialog") || {}).open)) return;
    try {
      const e = await api(base() + "?demo=" + (demo ? 1 : 0));
      if (etat && sigOf(e) !== sigOf(etat)) { etat = e; message = ""; render(); }
    } catch (x) { /* réseau : on réessaie au prochain passage */ }
  }, 4000);

  function parler() {
    const input = document.getElementById("text"); if (!input) return;
    const tab = document.querySelector('button[data-view="chat"]'); if (tab) tab.click();
    input.value = "[Compta " + (etat ? etat.nom : "") + "] Prépare-moi un devis de … euros pour … chez … ";
    input.dispatchEvent(new Event("input", { bubbles: true })); input.focus();
  }

  return { load, render };
})();
