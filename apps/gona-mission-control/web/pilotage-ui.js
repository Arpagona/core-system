/* Onglet « Pilotage » (GONA personnelle) : lit /api/pilotage (fichier d'état unique), la case du jour écrit dans ce fichier.
   Les points viennent de résultats, jamais du temps passé. Rien n'est envoyé d'ici. */
const Cap = (() => {
  const $c = (id) => document.getElementById(id);
  const df = new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "numeric", month: "short" });
  const jour = (iso) => { const d = new Date(iso + "T12:00:00"); return isNaN(d) ? String(iso) : df.format(d); };   // bilan daté en clair (« 30/11 – 06/12 ») : affiché tel quel, la page ne plante plus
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
    if (r && r.status < 300 && fait && data.recompense) { message += " " + recompenseTexte(data.recompense); await load(); fete(); return; }
    await load();
  }
  // Récompense : confettis CSS 1,5 s, jamais de son. Désactivable (case) et coupée si le système demande moins d'animation.
  const confettiOn = () => { try { return localStorage.getItem("cap.confetti") !== "off"; } catch { return true; } };
  const reduit = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  function recompenseTexte(r) {
    const t = [];
    if (r.niveau) t.push("Niveau " + r.niveau.niveau + " « " + r.niveau.nom + " » atteint.");
    if (r.serie) t.push(r.serie + " jours de suite.");
    return t.join(" ");
  }
  function fete() {
    if (!confettiOn() || reduit()) return;
    const zone = el("div", null, "cap-confetti"); zone.setAttribute("aria-hidden", "true");
    const couleurs = ["#4cd7f6", "#3ecf8e", "#f5c451", "#ff8a65", "#b39ddb"];
    for (let i = 0; i < 28; i++) {
      const c = el("i"); c.style.left = (4 + (i * 92) / 27) + "%"; c.style.background = couleurs[i % couleurs.length];
      c.style.animationDelay = ((i % 7) * 40) + "ms"; c.style.setProperty("--dx", ((i % 5) - 2) * 18 + "px");
      zone.append(c);
    }
    document.body.append(zone);
    setTimeout(() => zone.remove(), 1700);
  }
  function serieBloc(se) {
    const p = el("p", null, "cap-serie"), jours = se ? se.jours : 0;
    p.append(el("span", jours ? "🔥" : "·", "cap-flamme"), " ");
    p.append(el("strong", jours ? "Série : " + jours + (jours > 1 ? " jours" : " jour") : "Série : à commencer"));
    const note = !se ? "" : jours === 0 ? (se.meilleure ? "Nouvelle série : une seule coche aujourd'hui la lance. Meilleure : " + se.meilleure + " j." : "Une coche par jour, repos réel compris.")
      : (se.aujourdhui_fait ? "Aujourd'hui est compté." : "Une coche aujourd'hui la prolonge.") + (se.grace_utilisee ? " Jour de grâce utilisé cette semaine." : " 1 jour de grâce par semaine.") + (se.meilleure > jours ? " Meilleure : " + se.meilleure + " j." : "");
    if (note) p.append(el("span", " " + note, "hint"));
    return p;
  }
  function projetsBloc(list) {
    if (!list || !list.length) return null;
    const ul = el("ul", null, "cap-projets");
    for (const x of list) {
      const li = el("li", null, "cap-projet" + (x.fait >= x.total ? " fini" : ""));
      li.dataset.id = x.id;
      li.append(el("strong", x.nom, "cap-projet-nom"), bar(x.fait, x.total), el("span", x.fait + "/" + x.total + (x.jalon ? " · " + x.jalon : ""), "cap-projet-etat"));
      ul.append(li);
    }
    return section("Par projet", ul);
  }
  // Revue quotidienne (21/12/2026) : lit state.revue_quotidienne ; texte seulement (textContent), liens https uniquement.
  const hms = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleDateString("fr-FR") + " " + d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }); };
  const lien = (u, txt) => { try { const x = new URL(u); if (x.protocol !== "https:") throw 0; const a = el("a", txt || u); a.href = x.href; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; } catch { return el("span", txt || String(u)); } };
  const VERDICT = { maintenir: "On maintient", changer: "On change", "arrêter": "On arrête" };
  function axeCarte(a) {
    const d = el("details", null, "cap-axe cap-axe-" + ({ maintenir: "maintenir", changer: "changer", "arrêter": "arreter" }[a.verdict] || "maintenir")); d.open = a.verdict !== "maintenir";
    const s = el("summary"); s.append(el("strong", a.nom), " ", el("span", VERDICT[a.verdict] || a.verdict, "tag"));
    d.append(s);
    for (const [k, v] of [["Objectif", a.objectif], ["Signal nouveau", a.signal], [(VERDICT[a.verdict] || "Décision") + ", pourquoi", a.pourquoi], ["Prochaine action", a.action], ["Indicateur", a.indicateur], ["Prochaine revue", a.revue ? jour(a.revue) : ""]]) {
      if (!v) continue;
      const p = el("p", null, "cap-axe-l"); p.append(el("b", k + " : "), v); d.append(p);
    }
    return d;
  }
  function revueBloc(rq) {
    if (!rq || !rq.derniere) return null;
    const d = rq.derniere, v = rq.verification || {};
    const b = section("Revue du jour · " + jour(d.date));
    b.id = "cap-revue";
    b.append(el("p", "Revue réelle du " + hms(d.ts) + (v.ts && v.ts !== d.ts ? " · dernière vérification " + hms(v.ts) + " : " + (v.statut === "sans_changement" ? "aucun fait nouveau, stratégies inchangées" : v.statut === "degradee" ? "données manquantes, dernier état fiable conservé" : "revue réelle") : "") + ". Revue automatique chaque jour avant le brief de 07:30.", "meta"));
    b.append(el("p", d.resume));
    const manq = (v.manquantes && v.manquantes.length ? v.manquantes : d.manquantes) || [];
    if (manq.length) b.append(el("p", "Données manquantes ce jour : " + manq.join(", ") + ". Le dernier état fiable est conservé.", "error"));
    const axes = el("div", null, "cap-axes");
    for (const a of d.axes || []) axes.append(axeCarte(a));
    b.append(axes);
    if ((d.decisions || []).length) { const u = el("ul", null, "cap-actions"); for (const x of d.decisions) u.append(el("li", x.question + " (recommandation : " + x.reco + ")")); b.append(el("h4", "Décisions utiles"), u); }
    const det = (titre, kids) => { if (!kids.length) return; const x = el("details", null, "cap-horizon"); x.append(el("summary", titre + " (" + kids.length + ")")); const u = el("ul", null, "cap-histo"); for (const k of kids) u.append(k); x.append(u); b.append(x); };
    det("Actualité vérifiée", (d.actualite || []).map(n => { const li = el("li"); li.append(lien(n.url, n.titre), " — " + n.source + ", " + jour(n.date) + ". " + n.pertinence); return li; }));
    det("Ajustements faits au suivi", (d.ajustements || []).filter(x => x.applique).map(x => el("li", x.cible.replace(/^[a-z_]+:/, "") + " — " + x.raison)));
    det("Limites et données manquantes", (d.limites || []).map(x => el("li", x)));
    return b;
  }
  function reglageConfetti() {
    const l = el("label", null, "cap-reglage"), c = el("input"); c.type = "checkbox"; c.id = "cap-confetti"; c.checked = confettiOn();
    c.addEventListener("change", () => { try { localStorage.setItem("cap.confetti", c.checked ? "on" : "off"); } catch {} });
    l.append(c, " Petite animation aux paliers (niveau, 7 jours de série). Jamais de son.");
    return l;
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
    if (n.suivant) head.append(bar(c.total - n.seuil, n.suivant.seuil - n.seuil), el("p", (c.total - n.seuil) + "/" + (n.suivant.seuil - n.seuil) + " XP · encore " + n.suivant.reste + " pts avant « " + n.suivant.nom + " ». Points = résultats, jamais le temps passé.", "hint"));
    else head.append(el("p", "Niveau maximal.", "hint"));
    head.append(serieBloc(c.serie));
    if (message) { const m = el("p", message, "notice"); m.setAttribute("role", "status"); root.append(m); }
    if (c.erreurs_contrat.length) root.append(el("p", "Contrat non respecté : " + c.erreurs_contrat.join(" ; "), "error"));
    const ul = el("ul", null, "cap-actions");
    for (const a of c.actions_du_jour) ul.append(actionRow(a, today, s.bareme || {}));
    const du = section("Missions du jour · " + jour(today) + " (3 max, au moins 1 contact)");
    du.id = "pilotage-aujourdhui";
    du.append(c.actions_du_jour.length ? ul : el("p", "Aucune action prévue aujourd'hui.", "hint"));
    if (c.en_retard.length) { const r = el("ul", null, "cap-actions"); for (const a of c.en_retard) r.append(actionRow(a, today, s.bareme || {})); du.append(el("p", "En retard (à cocher si c'est fait, sinon la revue du lundi tranche) :", "hint"), r); }
    const bandeau = el("div", null, "cap-bandeau"); bandeau.id = "cap-bandeau";
    bandeau.append(du, head);
    const pj = projetsBloc(c.projets); if (pj) { pj.id = "cap-projets"; bandeau.append(pj); }
    bandeau.append(reglageConfetti());
    root.append(bandeau);
    const rv = revueBloc(s.revue_quotidienne); if (rv) root.append(rv);
    if (c.prochaines.length) { const p = el("ul", null, "cap-actions"); for (const a of c.prochaines) p.append(actionRow(a, today, s.bareme || {})); root.append(section("Les 3 prochains jours", p)); }
    root.append(section("Vision · " + s.vision.horizon, el("p", s.vision.texte), ...s.vision.paliers.map(p => el("p", p.nom + " : " + p.jours_mois + " j/mois ≈ " + p.ca_ht + " € HT ≈ " + p.net_hyp + " € net (hypothèse) · " + p.regle, "meta"))));
    root.append(section("Objectifs par horizon", objectifs(s.objectifs)));
    const ms = el("ul", null, "cap-missions");
    for (const m of s.semaine.missions) { const li = el("li"); li.append(el("strong", m.titre), el("span", " — " + m.statut, "tag"), el("p", (m.pourquoi ? m.pourquoi + " " : "") + (m.prochaine_action ? "Prochaine action : " + m.prochaine_action + " " : "") + (m.fini_quand ? "Fini quand : " + m.fini_quand : ""), "hint")); ms.append(li); }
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
