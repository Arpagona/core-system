/* Onglet « À toi » (rubrique Cap). Test des 10 secondes : en haut, trois blocs seulement — 1) À toi : les gestes groupés par contexte
   (@maison, @ordi, @téléphone, @atelier) avec durée et lien vers la carte ; 2) À décider : ce qui attend sa décision ; 3) Projets cette
   semaine : bougé / bloqué / calme. Dessous, le PDCA : une ligne par projet, tous domaines, tâche suivante en grand, détail Plan / Do /
   Check / Act replié. Le filtre de domaine ne joue que sur ces lignes. Lecture seule. */
const PdcaUI = (() => {
  const $p = (id) => document.getElementById(id);
  const KEY = "arpagona.pdca.domaine";
  const TOUS = "tous";
  const RANG = { rouge: 0, orange: 1, vert: 2 };
  const df = new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "numeric", month: "short" });
  const jour = (iso) => df.format(new Date(iso + "T12:00:00"));
  let data = null, filtre = TOUS;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const date = (iso) => iso.split("-").reverse().join("/");
  const ouvrir = (carte) => { if (carte && typeof openCard === "function") openCard(carte.id); };

  function boutonCarte(carte, texte, cls) {
    const b = el("button", texte, cls); b.type = "button"; b.title = carte.titre;
    b.addEventListener("click", () => ouvrir(carte));
    return b;
  }

  function bloc(titre, lettre, ...kids) {
    const s = el("section", null, "pdca-bloc");
    const h = el("h4"); h.append(el("span", lettre, "pdca-lettre"), " " + titre);
    s.append(h, ...kids);
    return s;
  }
  const liste = (items) => { const u = el("ul", null, "pdca-liste"); for (const t of items) u.append(typeof t === "string" ? el("li", t) : t); return u; };

  function detail(p) {
    const det = el("details", null, "pdca-detail");
    det.append(el("summary", "Plan · Do · Check · Act"));
    const grille = el("div", null, "pdca-grille");
    const plan = p.plan || {};
    const planKids = [el("p", plan.objectif || "Objectif non renseigné.", "pdca-objectif")];
    for (const c of plan.chiffres || []) planKids.push(el("p", "• " + c));
    if (plan.echeance) planKids.push(el("p", "Échéance : " + date(plan.echeance) + (plan.echeance_passee ? " (dépassée)" : ""), "meta"));
    if (plan.note) planKids.push(el("p", plan.note, "hint"));
    grille.append(bloc("Plan", "P", ...planKids));
    const faire = p.do.length ? liste(p.do.map((c) => {
      const li = el("li"); li.append(boutonCarte(c, c.titre, "pdca-lien"), c.attend_thibaud ? el("span", " · attend ta décision", "tag") : "");
      return li;
    })) : el("p", "Aucune carte en cours pour ce projet.", "hint");
    grille.append(bloc("Do · en cours", "D", faire));
    const ind = (p.check || []).map((i) => el("li", i.nom + " : " + i.valeur + (i.cible ? " / " + i.cible : "") + (i.maj ? " (relevé du " + date(i.maj) + ")" : "")));
    grille.append(bloc("Check · indicateurs", "C", ind.length ? liste(ind) : el("p", "Aucun indicateur relevé.", "hint")));
    grille.append(bloc("Act · ajustements", "A", (p.act || []).length ? liste(p.act) : el("p", "Aucun ajustement décidé.", "hint")));
    det.append(grille);
    if (p.ensuite && p.ensuite.length) det.append(bloc("Ensuite", "→", liste(p.ensuite.map((e) => e.action + " · " + e.duree))));
    if (p.erreurs && p.erreurs.length) det.append(el("p", "Source à vérifier : " + p.erreurs.join(" ; "), "hint"));
    return det;
  }

  function ligne(p) {
    const n = p.prochaine;
    const row = el("article", null, "pdca-ligne");
    row.dataset.projet = p.id; row.dataset.domaine = p.domaine; row.dataset.urgence = n ? n.urgence : "aucune";
    row.setAttribute("aria-label", p.domaine_nom + " · " + p.nom + (n ? " · urgence " + n.urgence : ""));
    const tete = el("div", null, "pdca-tete");
    tete.append(el("span", p.domaine_nom, "pdca-dom"), el("h3", p.nom, "pdca-nom"));
    if (p.carte) tete.append(boutonCarte(p.carte, "Carte projet", "pdca-lien pdca-projet-carte"));
    const corps = el("div", null, "pdca-corps");
    corps.append(tete);
    if (!n) {
      corps.append(el("p", "Rien à faire pour l'instant.", "pdca-action pdca-vide"));
    } else {
      corps.append(el("p", n.action, "pdca-action"));
      const meta = el("p", null, "pdca-meta");
      meta.append(el("span", "● " + n.urgence_libelle, "pdca-badge"),
        " ⏱ " + n.duree + (n.echeance ? (n.echeance < data.aujourdhui ? " · en retard depuis le " : " · pour le ") + jour(n.echeance) : ""));
      corps.append(meta);
    }
    row.append(corps);
    const act = el("div", null, "pdca-acte");
    if (n && n.carte) act.append(boutonCarte(n.carte, "Ouvrir la carte →", "btn pdca-open"));
    else if (n) act.append(el("p", "Pas de carte liée", "hint pdca-sans-carte"));
    row.append(act, detail(p));
    return row;
  }

  const ICONES = { "@maison": "🏠", "@ordi": "💻", "@téléphone": "📱", "@atelier": "🛠" };

  function geste(g) {
    const li = el("li", null, "atoi-geste"); li.dataset.carte = g.id;
    const b = el("button", g.geste, "atoi-lien"); b.type = "button"; b.title = g.titre + " — ouvrir la carte";
    b.addEventListener("click", () => ouvrir({ id: g.id }));
    li.append(b, el("span", "⏱ " + g.duree, "atoi-duree"));
    return li;
  }

  const minTxt = (mn) => mn < 60 ? mn + " min" : Math.floor(mn / 60) + " h" + (mn % 60 ? String(mn % 60).padStart(2, "0") : "");
  const titreBloc = (id, titre, compte) => { const h = el("h3", null, "atoi-titre"); h.id = id; h.append(titre + " ", el("span", compte, "atoi-compte")); return h; };

  // 1. Quoi faire maintenant, là où je suis : gestes par contexte + durée
  function aToi(g) {
    const sec = el("section", null, "atoi"); sec.id = "atoi"; sec.setAttribute("aria-labelledby", "atoi-h");
    const groupes = ((g && g.groupes) || []).filter((gr) => gr.gestes.length);
    const total = groupes.reduce((n, gr) => n + gr.gestes.length, 0), mn = groupes.reduce((n, gr) => n + gr.minutes, 0);
    sec.append(titreBloc("atoi-h", "À toi", total ? total + (total > 1 ? " gestes" : " geste") + (mn ? " · ~" + minTxt(mn) : "") : "rien en attente"));
    if (g && g.erreur) sec.append(el("p", g.erreur, "hint"));
    if (!total) { sec.append(el("p", "Aucun geste en attente. Pour en ajouter : carte Pilotage bloquée avec « Contexte : @maison » et « Durée : 5 min ».", "hint")); return sec; }
    for (const gr of groupes) {
      const bloc_ = el("div", null, "atoi-groupe"); bloc_.dataset.contexte = gr.contexte;
      const t = el("h4", null, "atoi-contexte"); t.append(el("span", (ICONES[gr.contexte] || "•") + " " + gr.contexte, "atoi-ctx"), " " + gr.libelle);
      const ul = el("ul", null, "atoi-liste"); for (const x of gr.gestes) ul.append(geste(x));
      bloc_.append(t, ul); sec.append(bloc_);
    }
    return sec;
  }

  // 2. Ce qui attend ma décision
  function aDecider(g) {
    const liste_ = (g && g.decisions) || [];
    const sec = el("section", null, "atoi atoi-decider"); sec.id = "atoi-decider"; sec.setAttribute("aria-labelledby", "atoi-d");
    sec.append(titreBloc("atoi-d", "À décider", liste_.length ? liste_.length + (liste_.length > 1 ? " décisions" : " décision") : "rien en attente"));
    if (!liste_.length) { sec.append(el("p", "Aucune décision ne t'attend.", "hint")); return sec; }
    const ul = el("ul", null, "atoi-liste");
    for (const d of liste_) {
      const li = el("li", null, "atoi-geste atoi-decision"); li.dataset.carte = d.id;
      const b = el("button", d.titre, "atoi-lien"); b.type = "button"; b.title = "Ouvrir la carte";
      b.addEventListener("click", () => ouvrir({ id: d.id }));
      li.append(b); if (d.quoi) li.append(el("span", d.quoi, "atoi-quoi"));
      ul.append(li);
    }
    sec.append(ul);
    return sec;
  }

  // 3. Mes projets avancent-ils ? bougé / bloqué cette semaine (PDCA, toutes les lignes)
  const ORDRE_MV = { bloque: 0, bouge: 1, calme: 2 };
  const SIGNE_MV = { bloque: "■ ", bouge: "▲ ", calme: "● " };
  function versLigne(p) {
    if (filtre !== TOUS && p.domaine !== filtre) { filtre = TOUS; render(); }
    const r = document.querySelector('#pdca-root .pdca-ligne[data-projet="' + p.id + '"]');
    if (r) r.scrollIntoView({ block: "center" });
  }
  function avance(projets) {
    const sec = el("section", null, "atoi atoi-avance"); sec.id = "atoi-avance"; sec.setAttribute("aria-labelledby", "atoi-a");
    const n = (e) => projets.filter((p) => p.mouvement && p.mouvement.etat === e).length;
    sec.append(titreBloc("atoi-a", "Projets cette semaine", n("bouge") + " bougé · " + n("bloque") + " bloqué" + (n("bloque") > 1 ? "s" : "") + (n("calme") ? " · " + n("calme") + " calme" + (n("calme") > 1 ? "s" : "") : "")));
    const ul = el("ul", null, "atoi-liste");
    const tri = projets.filter((p) => p.mouvement).sort((a, b) => ORDRE_MV[a.mouvement.etat] - ORDRE_MV[b.mouvement.etat]);
    for (const p of tri) {
      const m = p.mouvement, li = el("li", null, "atoi-projet"); li.dataset.etat = m.etat; li.dataset.projet = p.id;
      const b = el("button", p.court || p.nom, "atoi-lien"); b.type = "button"; b.title = "Voir la ligne PDCA du projet";
      b.addEventListener("click", () => versLigne(p));
      li.append(el("span", SIGNE_MV[m.etat] + m.libelle, "atoi-etat"), b, el("span", m.raison, "atoi-quoi"));
      ul.append(li);
    }
    sec.append(ul);
    return sec;
  }

  function render() {
    const root = $p("pdca-root"); root.replaceChildren();
    const cles = Object.keys(data.domaines);
    const tous = cles.flatMap((k) => data.domaines[k].projets);
    // Haut de l'écran : trois blocs, rien d'autre. Vue personnelle, tous domaines ; le filtre de domaine ne joue que sur les lignes PDCA en dessous.
    const haut = el("div", null, "atoi-haut");
    haut.append(aToi(data.gestes), aDecider(data.gestes), avance(tous));
    root.append(haut);
    if (!cles.length) { root.append(el("p", "Aucun PDCA configuré.", "hint")); return; }
    if (filtre !== TOUS && !cles.includes(filtre)) filtre = TOUS;
    const puces = el("div", null, "pdca-tabs"); puces.setAttribute("role", "tablist"); puces.setAttribute("aria-label", "Domaine");
    const puce = (k, nom, nb, urg) => {
      const b = el("button", nom + " · " + nb, "pdca-tab" + (k === filtre ? " on" : ""));
      b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === filtre)); b.dataset.domaine = k;
      if (urg) b.dataset.urgence = urg;
      b.addEventListener("click", () => { filtre = k; try { localStorage.setItem(KEY, k); } catch (e) {} render(); });
      puces.append(b);
    };
    const urgTous = tous.map((p) => p.urgence).filter(Boolean).sort((a, b) => RANG[a] - RANG[b])[0];
    puce(TOUS, "Tous", tous.length, urgTous);
    for (const k of cles) puce(k, data.domaines[k].nom, data.domaines[k].projets.length, data.domaines[k].urgence);
    root.append(el("h3", "Projets · Plan Do Check Act", "atoi-titre atoi-projets"), puces);
    const vus = (filtre === TOUS ? tous : data.domaines[filtre].projets).slice();
    vus.sort((a, b) => (a.urgence ? RANG[a.urgence] : 3) - (b.urgence ? RANG[b.urgence] : 3));   // tri stable : le plus urgent d'abord
    const liste_ = el("div", null, "pdca-lignes");
    for (const p of vus) liste_.append(ligne(p));
    root.append(liste_);
  }

  async function load() {
    const root = $p("pdca-root");
    const res = await fetch("/api/pdca").catch(() => null);
    if (!res || res.status !== 200) { root.replaceChildren(el("p", "PDCA indisponible pour le moment.", "error")); return; }
    const s = await res.json();
    if (!s.enabled) { root.replaceChildren(el("p", "PDCA non configuré sur cette installation.", "hint")); return; }
    data = s;
    try { filtre = filtre !== TOUS ? filtre : (localStorage.getItem(KEY) || TOUS); } catch (e) {}
    render();
  }
  return { load, render, _set(d, f) { data = d; filtre = f || TOUS; } };
})();
if (typeof module !== "undefined") module.exports = PdcaUI;
