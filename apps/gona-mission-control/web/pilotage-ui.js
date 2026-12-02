/* Onglet « Pilotage » (GONA personnelle) : lit /api/pilotage (fichier d'état unique), la case du jour écrit dans ce fichier.
   Les points viennent de résultats, jamais du temps passé. Rien n'est envoyé d'ici. */
const Cap = (() => {
  const $c = (id) => document.getElementById(id);
  const df = new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "numeric", month: "short" });
  const jour = (iso) => df.format(new Date(iso + "T12:00:00"));
  const KIND = { message_envoye: "message envoyé", appel_tenu: "appel tenu", devis_envoye: "devis envoyé", jour_facture: "jour facturé", euro_encaisse: "€ encaissés", repos_reel: "repos réel" };
  const TYPE = { contact: "contact humain", travail: "travail (0 pt)", repos: "repos" };
  let message = "";
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const section = (titre, ...kids) => { const s = el("section", null, "card cap-block"); s.append(el("h3", titre)); s.append(...kids); return s; };
  const pct = (v, c) => Math.max(0, Math.min(100, c ? Math.round((100 * v) / c) : 0));
  function bar(v, c) {
    const b = el("div", null, "cap-bar"), i = el("span"); i.style.width = pct(v, c) + "%"; b.append(i);
    b.setAttribute("role", "progressbar"); b.setAttribute("aria-valuemin", "0"); b.setAttribute("aria-valuemax", String(c)); b.setAttribute("aria-valuenow", String(v));
    return b;
  }
  async function cocher(id, fait) {
    const r = await fetch("/api/pilotage/cocher", { method: "POST", headers: HEADERS, body: JSON.stringify({ id, fait }) }).catch(() => null);
    const data = r ? await r.json().catch(() => ({})) : {};
    message = r && r.status < 300 ? (fait ? (data.points ? "+" + data.points + " pts pour ce résultat." : "Noté (cette action ne rapporte pas de points).") : "Case décochée : " + data.points + " pt.") : (data.error || "Échec : la case n'a pas été enregistrée.");
    await load();
  }
  function actionRow(a, today, bareme) {
    const li = el("li", null, "cap-action" + (a.fait ? " fait" : ""));
    const label = el("label"), box = el("input"); box.type = "checkbox"; box.checked = !!a.fait; box.dataset.id = a.id;
    box.disabled = a.date > today;
    box.addEventListener("change", async () => { box.disabled = true; await cocher(a.id, box.checked); });
    label.append(box, " ", el("strong", a.titre));
    li.append(label);
    const meta = el("p", null, "meta");
    meta.append(el("span", TYPE[a.type] || a.type, "tag"), " · " + (a.resultat ? KIND[a.resultat] + " : " + (a.fait ? (a.points_accordes || 0) + " pt gagnés" : "+" + (bareme[a.resultat] || 0) + " pts à la clé") : "aucun point") + (a.date !== today ? " · " + jour(a.date) : ""));
    li.append(meta);
    if (a.pourquoi) li.append(el("p", a.pourquoi, "hint"));
    if (a.prep) li.append(el("p", "Prêt : " + a.prep, "hint"));
    return li;
  }
  function objectifs(o) {
    const wrap = el("div", null, "cap-horizons");
    const H = [["semaine", "Cette semaine"], ["mois", "Décembre"], ["3_mois", "3 mois"], ["6_mois", "6 mois"], ["2_ans", "2 ans"]];
    for (const [k, nom] of H) {
      const list = o[k] || []; if (!list.length) continue;
      const d = el("details", null, "cap-horizon"); d.open = k === "semaine" || k === "3_mois";
      d.append(el("summary", nom + " (" + list.length + ")"));
      for (const x of list) {
        const row = el("div", null, "cap-obj");
        row.append(el("p", x.titre + " — " + x.valeur + " / " + x.cible + " " + x.unite + " · avant le " + x.echeance.split("-").reverse().join("/")), bar(x.valeur, x.cible));
        d.append(row);
      }
      wrap.append(d);
    }
    return wrap;
  }
  function render(s) {
    const root = $c("pilotage-root"); root.replaceChildren();
    const c = s.calcul, n = c.niveau, today = c.aujourdhui;
    const head = el("div", null, "cap-score");
    head.append(el("p", "Niveau " + n.niveau + " · " + n.nom, "cap-niveau"), el("p", c.total + " points · " + c.semaine + " cette semaine", "cap-points"));
    if (n.suivant) head.append(bar(c.total - n.seuil, n.suivant.seuil - n.seuil), el("p", "Encore " + n.suivant.reste + " pts avant « " + n.suivant.nom + " ». Points = résultats, jamais le temps passé.", "hint"));
    else head.append(el("p", "Niveau maximal.", "hint"));
    root.append(head);
    if (message) { const m = el("p", message, "notice"); m.setAttribute("role", "status"); root.append(m); }
    if (c.erreurs_contrat.length) root.append(el("p", "Contrat non respecté : " + c.erreurs_contrat.join(" ; "), "error"));
    const ul = el("ul", null, "cap-actions");
    for (const a of c.actions_du_jour) ul.append(actionRow(a, today, s.bareme || {}));
    const du = section("Aujourd'hui · " + jour(today) + " (3 actions max, au moins 1 contact)");
    du.id = "pilotage-aujourdhui";
    du.append(c.actions_du_jour.length ? ul : el("p", "Aucune action prévue aujourd'hui.", "hint"));
    if (c.en_retard.length) { const r = el("ul", null, "cap-actions"); for (const a of c.en_retard) r.append(actionRow(a, today, s.bareme || {})); du.append(el("p", "En retard (à cocher si c'est fait, sinon la revue du lundi tranche) :", "hint"), r); }
    root.append(du);
    if (c.prochaines.length) { const p = el("ul", null, "cap-actions"); for (const a of c.prochaines) p.append(actionRow(a, today, s.bareme || {})); root.append(section("Les 3 prochains jours", p)); }
    root.append(section("Vision · " + s.vision.horizon, el("p", s.vision.texte), ...s.vision.paliers.map(p => el("p", p.nom + " : " + p.jours_mois + " j/mois ≈ " + p.ca_ht + " € HT ≈ " + p.net_hyp + " € net (hypothèse) · " + p.regle, "meta"))));
    root.append(section("Objectifs par horizon", objectifs(s.objectifs)));
    const ms = el("ul", null, "cap-missions");
    for (const m of s.semaine.missions) { const li = el("li"); li.append(el("strong", m.titre), el("span", " — " + m.statut, "tag"), el("p", m.pourquoi + " Fini quand : " + m.fini_quand + ".", "hint")); ms.append(li); }
    root.append(section("Missions de la semaine du " + jour(s.semaine.debut), ms));
    const dernier = (s.bilans || [])[s.bilans.length - 1];
    const bl = section("Dernier bilan hebdo");
    if (dernier) { bl.append(el("p", "Semaine du " + jour(dernier.semaine) + " · " + dernier.resume, "meta")); for (const d of dernier.decisions || []) bl.append(el("p", d.decision + " — " + d.sujet + " : " + d.raison)); }
    else bl.append(el("p", "Pas encore de bilan. Première revue : " + jour(s.prochaine_revue) + " (lundi matin).", "hint"));
    root.append(bl);
    const ech = el("ul", null, "cap-echeances");
    for (const e of s.echeances.filter(x => x.date >= today).slice(0, 8)) { const li = el("li", jour(e.date) + " — " + e.titre); li.append(" ", el("span", e.type, "tag")); ech.append(li); }
    const opp = el("ul", null, "cap-opps");
    for (const o of s.opportunites) { const li = el("li"); li.append(el("strong", o.nom), " — " + o.etat + " · " + o.valeur + " · prochain : " + o.prochain); opp.append(li); }
    root.append(section("Échéances", ech), section("Opportunités", opp));
    const hist = el("ul", null, "cap-histo");
    for (const h of (s.historique || []).slice(-12).reverse()) hist.append(el("li", h.date.split("-").reverse().join("/") + " · " + (h.points > 0 ? "+" : "") + h.points + " pt · " + h.label + (h.type === "decoche" ? " (décoché)" : h.type === "correction" ? " (correction)" : "")));
    root.append(section("Historique des points", (s.historique || []).length ? hist : el("p", "Aucun point encore : le premier message envoyé en donne.", "hint")));
    root.append(el("p", "Essai jusqu'au " + s.essai.fin.split("-").reverse().join("/") + " : " + s.essai.contrat + " Document : " + s.document + ".", "hint"));
  }
  async function load() {
    const res = await fetch("/api/pilotage").catch(() => null);
    const root = $c("pilotage-root");
    if (!res || res.status !== 200) { root.replaceChildren(el("p", "Pilotage indisponible pour le moment.", "error")); return; }
    const s = await res.json();
    if (!s.enabled) { root.replaceChildren(el("p", "Pilotage non configuré sur cette installation.", "hint")); return; }
    render(s);
    message = "";
  }
  return { load, render };
})();
if (typeof module !== "undefined") module.exports = Cap;
