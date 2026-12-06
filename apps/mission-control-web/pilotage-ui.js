/* Onglet « Stratégie » (module personnel du compte) : lit /api/pilotage (état propre au compte), la case du jour écrit dans cet état.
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
  // Saisie d'une action du jour (3 par jour au plus, dont un contact : le serveur refuse le reste).
  function nouvelleAction(today) {
    const d = el("details", null, "card cap-nouvelle");
    d.id = "pilotage-nouvelle";
    d.append(el("summary", "Ajouter une action"));
    const f = el("form", null, "stack");
    const champ = (label, input) => { const l = el("label"); l.append(label + " ", input); f.append(l); return input; };
    const titre = champ("Action", el("input")); titre.required = true; titre.maxLength = 200; titre.placeholder = "Envoyer un message à un client…";
    const jourI = champ("Jour", el("input")); jourI.type = "date"; jourI.required = true; jourI.value = today;
    const type = champ("Type", el("select"));
    for (const [k, t] of Object.entries(TYPE)) { const o = el("option", t); o.value = k; type.append(o); }
    const res = champ("Résultat qui donne des points", el("select"));
    const none = el("option", "Aucun (0 point)"); none.value = ""; res.append(none);
    for (const [k, t] of Object.entries(KIND)) { const o = el("option", t); o.value = k; res.append(o); }
    const b = el("button", "Ajouter", "btn"); b.type = "submit"; f.append(b);
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault(); b.disabled = true;
      const r = await fetch("/api/pilotage/action", { method: "POST", headers: HEADERS, body: JSON.stringify({ titre: titre.value, date: jourI.value, type: type.value, resultat: res.value || null }) }).catch(() => null);
      const data = r ? await r.json().catch(() => ({})) : {};
      message = r && r.ok ? "Action ajoutée." : (data.error || "Ajout impossible.");
      await load(); b.disabled = false;
    });
    d.append(f);
    return d;
  }
  // Import volontaire d'un état complet (JSON) : le contrat est vérifié par le serveur ; il remplace l'état de CE compte seulement.
  function importBloc() {
    const d = el("details", null, "card cap-import");
    d.append(el("summary", "Importer un état de pilotage"));
    d.append(el("p", "Colle un fichier JSON (actions, historique, vision, objectifs…). Le serveur vérifie le contrat avant d'écrire.", "hint"));
    const f = el("form", null, "stack"); const lab = el("label"); lab.append("État JSON ");
    const ta = el("textarea"); ta.rows = 8; ta.required = true; ta.maxLength = 400000; ta.spellcheck = false; lab.append(ta);
    const b = el("button", "Importer", "btn"); b.type = "submit"; const out = el("p", null, "hint"); out.setAttribute("role", "status");
    f.append(lab, b, out);
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault(); out.textContent = "";
      let state; try { state = JSON.parse(ta.value); } catch (e) { out.textContent = "JSON illisible."; return; }
      const r = await fetch("/api/pilotage/importer", { method: "POST", headers: HEADERS, body: JSON.stringify({ state }) }).catch(() => null);
      const data = r ? await r.json().catch(() => ({})) : {};
      if (r && r.ok) { message = "État importé."; await load(); } else out.textContent = data.error || "Import impossible.";
    });
    d.append(f);
    return d;
  }
  function render(s) {
    const root = $c("pilotage-root"); root.replaceChildren();
    const c = s.calcul, n = c.niveau, today = c.aujourdhui;
    // Un état vide ou importé partiellement s'affiche sans erreur : chaque bloc absent prend une valeur neutre.
    s = Object.assign({ vision: { horizon: "", texte: "", paliers: [] }, objectifs: {}, semaine: { debut: today, missions: [] }, bilans: [], echeances: [], opportunites: [], historique: [] }, s);
    s.vision = Object.assign({ horizon: "", texte: "", paliers: [] }, s.vision);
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
    if (c.prochaines.length) { const p = el("ul", null, "cap-actions"); for (const a of c.prochaines) p.append(actionRow(a, today, s.bareme || {})); root.append(section("Les 3 prochains jours", p)); }
    root.append(section("Vision · " + s.vision.horizon, el("p", s.vision.texte), ...s.vision.paliers.map(p => el("p", p.nom + " : " + p.jours_mois + " j/mois ≈ " + p.ca_ht + " € HT ≈ " + p.net_hyp + " € net (hypothèse) · " + p.regle, "meta"))));
    const obj = objectifs(s.objectifs);
    root.append(section("Objectifs par horizon", obj.children.length ? obj : el("p", "Aucun objectif saisi pour ce compte.", "hint")));
    const ms = el("ul", null, "cap-missions");
    for (const m of s.semaine.missions) { const li = el("li"); li.append(el("strong", m.titre), el("span", " — " + m.statut, "tag"), el("p", m.pourquoi + " Fini quand : " + m.fini_quand + ".", "hint")); ms.append(li); }
    root.append(section("Missions de la semaine du " + jour(s.semaine.debut), ms.children.length ? ms : el("p", "Aucune mission cette semaine.", "hint")));
    const dernier = (s.bilans || [])[s.bilans.length - 1];
    const bl = section("Dernier bilan hebdo");
    if (dernier) { bl.append(el("p", "Semaine du " + jour(dernier.semaine) + " · " + dernier.resume, "meta")); for (const d of dernier.decisions || []) bl.append(el("p", d.decision + " — " + d.sujet + " : " + d.raison)); }
    else bl.append(el("p", "Pas encore de bilan." + (s.prochaine_revue ? " Première revue : " + jour(s.prochaine_revue) + " (lundi matin)." : ""), "hint"));
    root.append(bl);
    const ech = el("ul", null, "cap-echeances");
    for (const e of s.echeances.filter(x => x.date >= today).slice(0, 8)) { const li = el("li", jour(e.date) + " — " + e.titre); li.append(" ", el("span", e.type, "tag")); ech.append(li); }
    const opp = el("ul", null, "cap-opps");
    for (const o of s.opportunites) { const li = el("li"); li.append(el("strong", o.nom), " — " + o.etat + " · " + o.valeur + " · prochain : " + o.prochain); opp.append(li); }
    root.append(section("Échéances", ech), section("Opportunités", opp));
    const hist = el("ul", null, "cap-histo");
    for (const h of (s.historique || []).slice(-12).reverse()) hist.append(el("li", h.date.split("-").reverse().join("/") + " · " + (h.points > 0 ? "+" : "") + h.points + " pt · " + h.label + (h.type === "decoche" ? " (décoché)" : h.type === "correction" ? " (correction)" : "")));
    root.append(section("Historique des points", (s.historique || []).length ? hist : el("p", "Aucun point encore : le premier message envoyé en donne.", "hint")));
    if (s.essai && s.essai.fin) root.append(el("p", "Essai jusqu'au " + s.essai.fin.split("-").reverse().join("/") + " : " + (s.essai.contrat || "") + (s.document ? " Document : " + s.document + "." : ""), "hint"));
    root.append(nouvelleAction(today), importBloc());
  }
  async function load() {
    const res = await fetch("/api/pilotage").catch(() => null);
    const root = $c("pilotage-root");
    if (!res || res.status !== 200) { root.replaceChildren(el("p", "Pilotage indisponible pour le moment.", "error")); return; }
    const s = await res.json();
    if (!s.enabled) { root.replaceChildren(el("p", "Stratégie indisponible pour ce compte.", "hint")); return; }
    render(s);
    message = "";
  }
  return { load, render };
})();
if (typeof module !== "undefined") module.exports = Cap;
