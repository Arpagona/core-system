/* Onglet « Marché » (Intelligence marché) : espace PRIVÉ de Thibaud. Lecture de la vue calculée par l'observatoire (marche_engine) ;
   rien n'est envoyé d'ici, aucune candidature, aucun positionnement modifié sans geste explicite dans le Laboratoire.
   Tout texte issu d'une annonce (tiers) est inséré par textContent, jamais par innerHTML ; les liens sont limités à http(s). */
const Marche = (() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, cls, attrs) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    if (attrs) for (const k of Object.keys(attrs)) e.setAttribute(k, attrs[k]);
    return e;
  };
  const H = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1" };
  const KEY = "arpagona.marche.section";
  const SECTIONS = [["marche", "Marché"], ["valeur", "Valeur du profil"], ["radar", "Radar"], ["labo", "Laboratoire"], ["reco", "Recommandations"]];
  const STATUT = { ok: ["OK", "ok"], zero: ["Zéro offre", "zero"], panne: ["Panne", "ko"], partiel: ["Partiel", "mid"], suspect: ["Suspect", "ko"] };
  const NIVEAU = { prouve: ["Prouvé", "ok"], partiel: ["Partiel", "mid"], non_prouve: ["Non prouvé", "ko"] };
  let data = null, section = "marche", msg = "", seq = 0, ouvert = {};
  try { section = localStorage.getItem(KEY) || "marche"; } catch (e) {}

  async function call(path, body) {
    let res;
    try { res = await fetch(path, body === undefined ? { headers: { "X-Gona": "1" } } : { method: "POST", headers: H, body: JSON.stringify(body) }); }
    catch (e) { throw new Error("Serveur injoignable"); }
    const j = await res.json().catch(() => ({}));
    if (res.status === 401 && typeof show === "function") show("login");
    if (!res.ok) throw new Error(j.error || "Erreur " + res.status);
    return j;
  }
  const fmt = (v, u) => (v == null ? "—" : Math.round(v).toLocaleString("fr-FR") + (u ? "\u00a0" + u : ""));
  const pct = (v) => (v == null ? "—" : (Math.round(v * 10) / 10).toString().replace(".", ",") + "\u00a0%");
  const jour = (ts) => { if (!ts) return "—"; const d = new Date(ts); return isNaN(d) ? String(ts).slice(0, 16) : d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); };
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : null);
  const badge = (txt, kind) => el("span", txt, "mk-badge mk-" + (kind || "mid"));
  const card = (title, ...kids) => { const c = el("section", null, "card mk-card"); if (title) c.append(el("h3", title)); for (const k of kids) if (k) c.append(k); return c; };
  const note = (t) => el("p", t, "hint mk-note");
  function table(heads, rows, cls) {
    const w = el("div", null, "mk-scroll"), t = el("table", null, "mk-table " + (cls || "")), th = el("thead"), tr = el("tr");
    for (const h of heads) tr.append(el("th", h)); th.append(tr); t.append(th);
    const tb = el("tbody");
    for (const r of rows) { const row = el("tr"); for (const c of r) { const td = el("td"); if (c instanceof Node) td.append(c); else td.textContent = c == null ? "—" : String(c); row.append(td); } tb.append(row); }
    t.append(tb); w.append(t); return w;
  }
  const stat = (s, u) => (!s || !s.n ? "aucune donnée" : fmt(s.mediane, u) + " (n=" + s.n + ")");
  const range = (s, u) => (!s || s.n < 4 ? "—" : fmt(s.p25) + " – " + fmt(s.p75) + (u ? "\u00a0" + u : ""));

  /* ---- 1. Marché ---- */
  function viewMarche(m) {
    const root = el("div"), mt = m.meta;
    const k = el("div", null, "cp-kpis mk-kpis");
    const kp = (t, v, s) => { const c = el("div", null, "cp-kpi"); c.append(el("p", t, "cp-kpi-t"), el("p", String(v), "cp-kpi-v"), el("p", s, "cp-kpi-s")); k.append(c); };
    kp("Missions IA FR freelance", mt.france_freelance_actives, "actives, distinctes");
    kp("Postes IA FR (CDI)", mt.france_emploi_actives, "actifs, distincts");
    kp("Offres IA remote intl.", mt.international_actives, "hors France, séparées");
    kp("Doublons fusionnés", mt.doublons_fusionnes, "republications, multi-intermédiaires");
    kp("Historique de collecte", mt.historique.jours + " j", mt.nb_collectes + " passage(s) · derniers : " + jour(mt.derniere_collecte));
    root.append(k);
    if (!m.classement.etabli) root.append(el("p", m.classement.raison, "mk-warn"));
    // sources
    const rows = m.sources.map((s) => { const st = STATUT[s.statut] || [s.statut, "mid"];
      return [s.source, { freelance: "freelance FR", emploi: "emploi FR", international: "remote intl." }[s.flux] || s.flux, badge(st[0], st[1]), jour(s.derniere_reussite), s.recues + " (" + s.ia + " IA)",
        s.couverture_pct == null ? "non mesurée" : pct(s.couverture_pct), (s.historique || []).slice().reverse().map((x) => ({ ok: "●", zero: "○", panne: "✕", partiel: "◐", suspect: "!" }[x] || "?")).join(" "), s.erreur || ""]; });
    root.append(card("Sources collectées (couverture réelle)", table(["Source", "Flux", "État", "Dernière réussite", "Lues (dont IA)", "Couverture", "7 derniers", "Détail"], rows),
      note("Une panne n'est jamais comptée comme « zéro offre ». Couverture = part du total déclaré par la source effectivement lue ; la part de l'ensemble du marché n'est pas estimable."),
      (() => { const d = el("details", null, "mk-det"); d.append(el("summary", "Sources non couvertes (" + m.sources_non_couvertes.length + ")")); const ul = el("ul");
        for (const s of m.sources_non_couvertes) ul.append(el("li", s.nom + " — " + s.raison + " (testé le " + s.testee_le + ")")); d.append(ul); return d; })()));
    // rémunération : 3 séries séparées
    const r = m.remuneration, g = el("div", null, "mk-grid3");
    const serie = (titre, s, u, nt, div) => { const c = el("div", null, "mk-serie"); c.append(el("h4", titre), el("p", s.n ? fmt(s.mediane / (div || 1), u) : "Aucune donnée", "mk-big"), el("p", s.n ? "P25–P75 : " + (s.n >= 4 ? fmt(s.p25 / (div || 1)) + " – " + fmt(s.p75 / (div || 1)) : "—") + " · n = " + s.n + " · confiance " + s.confiance : "n = 0", "hint"), el("p", nt, "hint")); return c; };
    g.append(serie("TJM annoncés (freelance FR)", r.tjm_annonces, "€/j", r.tjm_annonces.note + (r.tjm_annonces.sans_tjm ? " " + r.tjm_annonces.sans_tjm + " missions sans TJM, " + r.tjm_annonces.exclus_incoherents + " fourchettes incohérentes écartées." : "")),
      serie("TJM négociés (tes échanges)", r.tjm_negocies, "€/j", r.tjm_negocies.note), serie("Salaires annoncés (CDI FR, brut/an)", r.salaires_annonces, "k€", r.salaires_annonces.note, 1000));
    root.append(card("Rémunération : trois séries séparées", g));
    // métiers
    root.append(card("Métiers (France, missions IA actives)", table(["Métier", "Freelance", "CDI", "TJM annoncé (médiane)", "Salaire annoncé (médiane)", "Télétravail (full / partiel / non / ?)"],
      m.metiers.map((x) => [x.label, x.freelance, x.emploi, stat(x.tjm_annonce, "€/j"), x.salaire_annonce.n ? fmt(x.salaire_annonce.mediane / 1000, "k€") + " (n=" + x.salaire_annonce.n + ")" : "aucune donnée",
        [x.teletravail.full, x.teletravail.partiel, x.teletravail.aucun, x.teletravail.inconnu].join(" / ")])),
      note(m.classement.etabli ? "Tri alphabétique." : "Tri alphabétique volontaire : aucun classement tant que l'historique est insuffisant.")));
    // compétences / technologies
    const comp = (type, titre) => { const items = m.competences.filter((c) => c.type === type).slice(0, 12), w = el("div", null, "mk-bars");
      for (const c of items) { const row = el("div", null, "mk-bar"); const b = el("span", null, "mk-fill"); b.style.width = Math.min(100, c.freelance_pct || 0) + "%";
        row.append(el("span", c.label, "mk-bl"), (() => { const t = el("span", null, "mk-bt"); t.append(b); return t; })(), el("span", pct(c.freelance_pct) + " (" + c.freelance_n + ") · CDI " + pct(c.emploi_pct), "mk-bv")); w.append(row); }
      return card(titre, w, note("Part des missions freelance FR qui citent l'élément (détection par mots-clés dans le titre, les compétences et la description).")); };
    root.append(comp("competence", "Compétences demandées"), comp("tech", "Technologies demandées"));
    // géographie
    const geo = m.geographie, tt = geo.teletravail;
    root.append(card("Géographie et télétravail", table(["Région", "Freelance", "CDI"], geo.regions.slice(0, 10).map((x) => [x.region, x.freelance, x.emploi])),
      table(["Flux", "Télétravail complet", "Partiel", "Aucun", "Non précisé"], [["Freelance FR", tt.freelance.full, tt.freelance.partiel, tt.freelance.aucun, tt.freelance.inconnu], ["CDI FR", tt.emploi.full, tt.emploi.partiel, tt.emploi.aucun, tt.emploi.inconnu],
        ["Remote intl.", tt.international.full, tt.international.partiel, tt.international.aucun, tt.international.inconnu]]), note("Régions : lieu déclaré dans l'annonce. « Non précisé » = lieu absent.")));
    // tendances
    const tg = el("div", null, "mk-grid3");
    for (const d of ["7j", "30j", "90j"]) { const t = m.tendances[d], c = el("div", null, "mk-serie");
      c.append(el("h4", d.replace("j", " jours")), el("p", String(t.publiees), "mk-big"), el("p", "missions IA publiées (" + t.publiees_fl + " freelance, " + t.publiees_emploi + " CDI)", "hint"),
        el("p", t.variation_calculee ? "Variation vs période précédente : " + (t.variation_pct > 0 ? "+" : "") + t.variation_pct + " %" : "Tendance non calculée : " + t.raison, t.variation_calculee ? "" : "hint")); tg.append(c); }
    root.append(card("Tendances 7 / 30 / 90 jours", tg, note(m.tendances["7j"].biais)));
    return root;
  }

  /* ---- 2. Valeur du profil ---- */
  function detailValeur(t) {
    const d = el("div", null, "mk-detail");
    d.append(el("p", t.calcul || "Pas assez de données pour calculer une fourchette.", "hint"));
    if (t.exigences && t.exigences.length) d.append(table(["Exigence", "Part des missions", "Ta preuve", "Niveau"], t.exigences.map((e) => [e.label, pct(e.pct) + " (" + e.n + ")", e.preuve || "—", badge((NIVEAU[e.niveau] || [e.niveau, "mid"])[0], (NIVEAU[e.niveau] || [0, "mid"])[1])])));
    if (t.exp_demandee && t.exp_demandee.n) d.append(note("Expérience demandée citée dans " + t.exp_demandee.n + " missions : médiane " + t.exp_demandee.mediane + " ans."));
    return d;
  }
  function viewValeur(v) {
    const root = el("div"), rs = v.profil_resume;
    root.append(el("p", "Profil lu dans les CV du 12/12/2026 : " + rs.competences_prouvees + " compétences prouvées, " + rs.partielles + " partielles ; ~" + rs.annees_ia + " an(s) d'IA documenté(s) (hypothèse à corriger si besoin). Aucune valeur n'est fabriquée : sans effectif suffisant, la fourchette reste « non établie ».", "hint"));
    const lignes = (lst) => lst.map((t) => { const td = t.tjm_defendable;
      const open = !!ouvert[t.id]; const b = el("button", open ? "Masquer" : "Détail", "btn btn-ghost mk-mini"); b.type = "button"; b.addEventListener("click", () => { ouvert[t.id] = !ouvert[t.id]; draw(); });
      return [t.label, t.n_missions + (t.n_titre_ou_texte != null ? " (" + t.n_titre_ou_texte + " en texte)" : ""), t.couverture == null ? "—" : pct(t.couverture), stat(t.tjm, "€/j"),
        td ? fmt(td.bas) + " – " + fmt(td.haut) + " €/j" + (td.sous_plancher ? " ⚠ sous ton plancher " + td.plancher_ligne + " €/j" : "") : "non établi", badge(t.confiance, { bonne: "ok", moyenne: "mid", faible: "ko" }[t.confiance] || "ko"), b]; });
    const addDetails = (c, lst) => { for (const t of lst) if (ouvert[t.id]) { c.append(el("h4", t.label)); c.append(detailValeur(t)); } return c; };
    const heads = ["Intitulé", "Missions FR", "Couverture du profil", "TJM annoncé", "TJM défendable", "Confiance", ""];
    root.append(addDetails(card("Intitulés porteurs testés", table(heads, lignes(v.titres_testes)), note("« Missions FR » = titre explicite ; entre parenthèses : titre ou début du texte. International : " + v.titres_testes.map((t) => t.label + " " + t.international).join(" · ") + ".")), v.titres_testes));
    root.append(addDetails(card("Par famille de métier", table(heads, lignes(v.familles))), v.familles));
    root.append(addDetails(card("Ensemble des missions IA (France)", table(heads, lignes([v.ensemble]))), [v.ensemble]));
    const e = v.ensemble.ecarts || [];
    root.append(card("Écarts principaux (exigences non prouvées ou partielles)", e.length ? table(["Exigence", "Part des missions", "Niveau", "Ta preuve actuelle"], e.map((x) => [x.label, pct(x.pct) + " (" + x.n + ")", badge((NIVEAU[x.niveau] || [x.niveau])[0], (NIVEAU[x.niveau] || [0, "mid"])[1]), x.preuve || "—"])) : note("Aucun écart significatif calculé."),
      note("Jamais une compétence n'est promise sans preuve dans les CV : un écart se comble par une preuve réelle, pas par un mot de plus.")));
    const c = v.comparaison_emploi_freelance;
    root.append(card("Emploi personnel ou freelance ARPAGONA (vue privée)", table(["", "Valeur", "Effectif"], [["TJM médian annoncé", fmt(c.tjm.mediane, "€/j"), c.tjm.n], ["Salaire brut annuel médian annoncé (CDI)", fmt(c.salaire.mediane, "€"), c.salaire.n],
      ["TJM médian × " + c.jours_factures_hypothese + " j (hypothèse)", fmt(c.equivalent_annuel_facture, "€"), "—"], ["Rapport", c.ratio == null ? "—" : c.ratio.toString().replace(".", ","), "—"]]), note(c.lecture)));
    const mt = el("details", null, "mk-det"); mt.append(el("summary", "Méthode de calcul")); const ul = el("ul"); for (const k of Object.keys(v.methode)) ul.append(el("li", k.replace(/_/g, " ") + " : " + v.methode[k])); mt.append(ul); root.append(card(null, mt));
    return root;
  }

  /* ---- 3. Radar ---- */
  function viewRadar(r) {
    const root = el("div");
    root.append(el("p", r.avertissement + " " + r.regle_contact, "hint"));
    const liste = (titre, lst, vide) => {
      if (!lst.length) return card(titre, note(vide));
      return card(titre, table(["Entreprise", "Missions IA actives", "Type", "Régions", "TJM annoncé", "Compétences", "Annonces", "Statut"], lst.map((e) => {
        const ann = el("div"); for (const l of e.liens) { const u = safeUrl(l.url); const x = u ? el("a", l.titre.slice(0, 48), "", { href: u, target: "_blank", rel: "noopener noreferrer" }) : el("span", l.titre.slice(0, 48)); ann.append(x, el("br")); }
        return [e.nom, e.missions + (e.republications ? " (+" + e.republications + " republ.)" : ""), { esn_cabinet: "ESN / cabinet", plateforme: "Plateforme / portage", non_determine: "Non déterminé" }[e.intermediaire],
          e.regions.slice(0, 2).join(", ") || "—", e.tjm.n ? fmt(e.tjm.mediane, "€/j") + " (n=" + e.tjm.n + ")" : "—", e.competences.join(", ") || "—", ann,
          e.deja_contacte ? badge("Déjà contacté", "mid") : badge("Client final : " + e.client_final, "zero")]; })));
    };
    root.append(liste("Entreprises aux besoins récurrents", r.recurrents, "Aucune récurrence observée (≥ 2 missions actives ou republication)."),
      liste("ESN / intermédiaires à cibler (freelance)", r.esn_a_cibler, "Aucun intermédiaire avec ≥ 2 missions freelance IA actives."),
      liste("Employeurs directs possibles (non déterminés comme ESN)", r.employeurs_directs_possibles, "Aucun."));
    root.append(note(r.n_entreprises + " entreprises distinctes vues. Classement ESN/plateforme = heuristique sur le nom et la description de l'entreprise ; « client final » reste non vérifié sans preuve."));
    return root;
  }

  /* ---- 4. Laboratoire ---- */
  function formLab(labo) {
    const d = el("details", null, "mk-det");
    d.append(el("summary", "Enregistrer (positionnement, attribution prouvée, TJM négocié)"));
    const f = (label, name, ph, tag) => { const w = el("label", null, "mk-f"); w.append(el("span", label)); const i = el(tag || "input", null, null, { name, placeholder: ph || "" }); w.append(i); return w; };
    const mk = (titre, champs, action, op) => { const fm = el("form", null, "mk-form"); fm.append(el("h4", titre)); for (const c of champs) fm.append(c);
      const b = el("button", "Enregistrer", "btn", { type: "submit" }); fm.append(b);
      fm.addEventListener("submit", async (ev) => { ev.preventDefault(); const o = {}; for (const i of fm.elements) if (i.name && i.value.trim()) o[i.name] = i.value.trim(); if (op === "negocie") o.tjm = parseFloat(o.tjm);
        b.disabled = true; try { await call("/api/marche/lab/" + action, o); msg = "Enregistré."; await load(true); } catch (e) { msg = e.message; draw(); } });
      return fm; };
    d.append(mk("Nouveau positionnement", [f("Identifiant (minuscules, tirets)", "id", "ex. freelance-ai-architect"), f("Flux (emploi ou freelance)", "flux", "freelance"), f("Intitulé proposé", "intitule"), f("Version de CV", "cv"),
      f("Argumentaire (1 phrase)", "argumentaire"), f("TJM proposé", "tjm_propose", "ex. 650 € HT/j"), f("Depuis (AAAA-MM-JJ)", "depuis")], "positionnement"),
      mk("Attribuer une candidature (preuve obligatoire)", [f("Référence (id de la piste ou de l'offre)", "ref"), f("Positionnement (id)", "positionnement"), f("Preuve (mail envoyé, CV joint…)", "preuve")], "attribuer"),
      mk("Enregistrer un TJM réellement négocié", [f("Référence", "ref"), f("TJM négocié (€/j HT)", "tjm"), f("Note", "note")], "negocie", "negocie"));
    return d;
  }
  function viewLabo(l) {
    const root = el("div");
    root.append(el("p", l.regles, "hint"));
    for (const p of l.positionnements) {
      const c = card(p.intitule), top = el("p", null, "mk-line");
      top.append(badge(p.flux === "emploi" ? "Emploi" : "Freelance", "zero"), " ", el("span", p.cv || "CV non précisé"), el("span", " · TJM proposé : " + (p.tjm_propose || "aucun"), ""), el("span", " · depuis " + (p.depuis || "?")));
      c.append(top, el("p", p.argumentaire || "—", "hint"));
      const g = el("div", null, "cp-kpis mk-kpis"); const kp = (t, v, s) => { const x = el("div", null, "cp-kpi"); x.append(el("p", t, "cp-kpi-t"), el("p", String(v), "cp-kpi-v"), el("p", s, "cp-kpi-s")); g.append(x); };
      kp("Envoyés", p.envoyes, p.non_envoyes + " non envoyés"); kp("Réponses", p.reponses, "sur " + p.envoyes + " envoyés"); kp("Entretiens", p.entretiens, "sur " + p.envoyes); kp("Propositions", p.propositions, "sur " + p.envoyes); kp("Signatures", p.signatures, "sur " + p.envoyes);
      kp("Envois mûrs", p.mures, "≥ " + p.delai_jours + " j · " + p.immatures + " trop récents");
      c.append(g, el("p", p.lecture, "mk-lecture"));
      if (p.lignes && p.lignes.length) { const dd = el("details", null, "mk-det"); dd.append(el("summary", "Candidatures rattachées (" + p.candidatures + ")")); dd.append(table(["Entreprise", "Poste", "État", "Envoi"], p.lignes.map((x) => [x.entreprise, x.poste, x.etat.replace(/_/g, " "), x.date_envoi || "—"]))); c.append(dd); }
      if (p.preuves && p.preuves.length) c.append(note("Preuves : " + p.preuves.join(" ; ")));
      root.append(c);
    }
    if (l.non_attribues.length) root.append(card("Envoyés mais non attribués (aucune preuve de positionnement)", table(["Entreprise", "Poste", "Flux", "État"], l.non_attribues.map((x) => [x.entreprise, x.poste, x.flux, x.etat])), note("Ils restent hors des taux : aucune attribution inventée.")));
    root.append(card("TJM négociés", l.tjm_negocies.length ? table(["Référence", "TJM", "Note"], l.tjm_negocies.map((x) => [x.ref, fmt(x.tjm, "€/j"), x.note || ""])) : note("Aucun TJM négocié enregistré.")));
    root.append(card(null, formLab(l)));
    return root;
  }

  /* ---- 5. Recommandations ---- */
  function viewReco(rc, mk) {
    const root = el("div");
    const plain = (md) => String(md).replace(/\*\*/g, "").replace(/(^|[\s(])\*([^*\n]+)\*/g, "$1$2").replace(/^# /gm, "").replace(/^## /gm, "▸ ");
    const pre = (md) => el("pre", plain(md), "mk-md");
    root.append(card("Recommandations GONA (propositions : rien n'est appliqué automatiquement)", ...rc.items.map((r) => { const d = el("div", null, "mk-reco"); d.append(el("h4", r.titre), el("p", r.texte), el("p", r.action, "hint"), el("p", "Confiance : " + r.confiance + " · source : " + r.sources.join(", "), "hint")); return d; })));
    for (const [k, t] of [["alerte", "Changement significatif"], ["hebdo", "Synthèse hebdomadaire"], ["mensuelle", "Revue mensuelle"]]) {
      const s = rc[k]; root.append(card(t + (s ? " — " + s.periode : ""), s ? pre(s.md) : note(k === "alerte" ? "Aucun changement significatif détecté." : "Pas encore de " + t.toLowerCase() + ".")));
    }
    const rows = rc.planifications.map((p) => [{ collecte: "Collecte (veille 18 h, lun–ven)", hebdo: "Synthèse hebdomadaire (vendredi 19 h 10)", mensuelle: "Revue mensuelle (1er du mois, 7 h 05)" }[p.tache], p.derniere ? jour(p.derniere.ts) : "jamais", p.derniere ? p.derniere.statut : "—", p.derniere ? (p.derniere.detail || "").slice(0, 90) : ""]);
    root.append(card("Planifications", table(["Tâche", "Dernier passage", "Résultat", "Détail"], rows), note("Le brief de 07 h 30 lit cette synthèse ; aucune alerte n'est envoyée en dehors du brief.")));
    return root;
  }

  function draw() {
    const root = $("marche-root"); if (!root) return;
    root.replaceChildren();
    if (!data) { root.append(el("p", msg || "Chargement…", "hint")); return; }
    if (data.vide) { root.append(el("p", data.message, "hint")); return; }
    const bar = el("div", null, "report-filters mk-nav", { role: "tablist" });
    for (const [id, lab] of SECTIONS) { const b = el("button", lab, "chip" + (id === section ? " on" : ""), { type: "button", role: "tab", "aria-selected": String(id === section) }); b.addEventListener("click", () => { section = id; try { localStorage.setItem(KEY, id); } catch (e) {} draw(); }); bar.append(b); }
    const top = el("div", null, "mk-top"); top.append(bar);
    const rf = el("button", "Recalculer", "btn btn-ghost mk-mini", { type: "button", title: "Recalcule la vue à partir de la base (aucune collecte réseau)" });
    rf.addEventListener("click", async () => { rf.disabled = true; try { await call("/api/marche/recalculer", {}); msg = "Vue recalculée."; await load(true); } catch (e) { msg = e.message; draw(); } });
    top.append(rf); root.append(top);
    root.append(el("p", "Vue calculée le " + jour(data.genere_le) + " · " + data.marche.meta.annonces_en_base + " annonces en base · " + data.marche.meta.missions_distinctes + " missions distinctes. " + (msg || ""), "hint mk-fresh"));
    const body = section === "marche" ? viewMarche(data.marche) : section === "valeur" ? viewValeur(data.valeur) : section === "radar" ? viewRadar(data.radar) : section === "labo" ? viewLabo(data.labo) : viewReco(data.recommandations, data.marche);
    root.append(body);
  }

  async function load(keepMsg) {
    const my = ++seq; if (!keepMsg) msg = "";
    try { const d = await call("/api/marche"); if (my !== seq) return; data = d; } catch (e) { data = null; msg = e.message; }
    draw();
  }
  return { load };
})();
