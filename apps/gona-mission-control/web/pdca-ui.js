/* Onglet « À toi » (rubrique Cap). Test des 10 secondes : en haut, trois blocs seulement — 1) À toi : les gestes groupés par contexte
   (@maison, @ordi, @téléphone, @atelier) avec durée et lien vers la carte ; 2) À décider : ce qui attend sa décision ; 3) Projets cette
   semaine : bougé / bloqué / calme. « À décider » réunit les questions GONA (ask.py) et les cartes qui attendent une décision. Dessous, le PDCA : une ligne par projet, tous domaines, tâche suivante en grand, détail Plan / Do /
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
      const li = el("li"); li.append(boutonCarte(c, c.titre, "pdca-lien"), c.attend_thibaud ? el("span", " · décision dans À toi", "tag") : "");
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

  // 1 bis. À compléter : QCM. TOUTES les questions ouvertes en liste (aucune n'est cachée derrière « Passer »).
  // Nombre annoncé = nombre affiché. Texte court, aide repliée. Une réponse s'enregistre, se rattache à la carte
  // d'origine et met à jour les documents côté serveur (qcm.py). Jamais d'envoi. Un refus affiche sa raison, garde la
  // question ouverte et conserve le texte tapé ; une page périmée recharge la liste et le dit.
  let qcm = null, qcmMsg = "", qcmMsgErr = false;
  const brouillons = new Map();   // texte tapé par question, gardé même si la liste est rechargée
  async function lireQcm() {
    try {
      const r = await fetch("/api/qcm");
      if (r.status !== 200) throw new Error("HTTP " + r.status);
      qcm = await r.json();
    } catch (e) { qcm = { items: [], lots: [], erreur: "Questions à compléter indisponibles pour le moment." }; }
  }
  // Suivi des lancements : chaque validation démarre sa tâche (declencheur.py) ; on montre ce qui est parti, sur 24 h.
  const STATUTS = { ready: "en file", todo: "en attente", running: "en cours", done: "terminée", blocked: "bloquée", archived: "archivée" };
  function lancements() {
    const lim = Date.now() - 24 * 3600 * 1000;
    return ((qcm && qcm.declenchements) || []).filter((d) => ["lance", "planifie", "attente_lancement", "echec", "carte", "direct"].includes(d.etat)
      && (!d.ts || new Date(d.ts).getTime() >= lim)).slice(0, 4);
  }
  function ligneLancement(d) {
    const echec = d.etat === "echec";
    const li = el("li", null, "atoi-lance" + (echec ? " error" : ""));
    li.dataset.etat = d.etat; if (d.card) li.dataset.carte = d.card;
    const quoi = (d.titre || d.question || d.msg || "").slice(0, 90);
    const etat = d.etat === "lance" ? "▶ Lancé" + (d.statut ? " · " + (STATUTS[d.statut] || d.statut) : "")
      : d.etat === "echec" ? "⚠ Non lancé" : d.etat === "direct" ? "✓ Action directe" : d.etat === "carte" ? "↪ La carte repart" : "… En préparation";
    li.append(el("span", etat, "atoi-lance-etat"), " " + quoi + " ");
    if (d.card) { const b = el("button", d.card, "atoi-lien"); b.type = "button"; b.title = "Ouvrir la carte"; b.addEventListener("click", () => ouvrir({ id: d.card })); li.append(b); }
    if (echec) {
      li.append(" " + (d.msg || ""));
      const r = el("button", "Relancer", "btn ghost atoi-act"); r.type = "button"; r.dataset.relancer = d.ref || "";
      r.addEventListener("click", async () => {
        r.disabled = true;
        try { const x = await api("/api/qcm/reprendre", { set: d.ref }); qcmMsg = "Relance faite" + (x && x.declenchements_repris ? " (" + x.declenchements_repris + ")" : "") + "."; qcmMsgErr = false; }
        catch (e) { qcmMsg = "Relance refusée : " + e.message; qcmMsgErr = true; }
        await lireQcm(); if (data) render();
      });
      li.append(" ", r);
    }
    return li;
  }

  function aideQuestion(texte) {
    // URL https:// de la consigne -> lien cliquable, nœuds DOM uniquement (jamais innerHTML)
    const aide = el("span", null, "atoi-qaide");
    let pos = 0;
    for (const m of String(texte).matchAll(/https:\/\/[^\s<>"'`]+/g)) {
      let url = m[0];
      while (/[.,;:!?)\]»]$/.test(url)) url = url.slice(0, -1);
      if (url.length < 9) continue;
      if (m.index > pos) aide.append(document.createTextNode(texte.slice(pos, m.index)));
      const a = document.createElement("a"); a.href = url; a.textContent = url; a.target = "_blank"; a.rel = "noopener noreferrer";
      aide.append(a);
      pos = m.index + url.length;
    }
    if (pos < texte.length) aide.append(document.createTextNode(texte.slice(pos)));
    return aide;
  }

  function apercuQuestion(cur) {
    if (!(cur.apercu && (cur.apercu.video || cur.apercu.texte || (cur.apercu.legendes && cur.apercu.legendes.length) || cur.apercu.legende))) return null;
    // Aperçu : lecteur mobile (MP4 exact), légendes par canal, ou texte autonome (LinkedIn, sans vidéo)
    const ap = el("div", null, "atoi-apercu");
    ap.append(el("span", "Canal : " + (cur.apercu.canal || "?") + " · version " + (cur.apercu.version || "?"), "atoi-apercu-ver"));
    if (cur.apercu.video) {
      const v = document.createElement("video"); v.controls = true; v.playsInline = true; v.preload = "metadata"; v.setAttribute("playsinline", "");
      v.src = "/api/file?inline=1&path=" + encodeURIComponent(cur.apercu.video);
      if (cur.apercu.affiche) v.poster = "/api/media?path=" + encodeURIComponent(cur.apercu.affiche);
      v.setAttribute("aria-label", "Aperçu : " + (cur.apercu.titre || "montage"));
      ap.append(v);
    }
    const hs = cur.apercu.horaires || {}, hk = Object.keys(hs);
    if (hk.length) ap.append(el("span", "Horaires proposés : " + hk.map(k => k + " " + hs[k]).join(" · ") + " (Europe/Paris)", "atoi-apercu-ver"));
    const legs = Array.isArray(cur.apercu.legendes) ? cur.apercu.legendes : [];
    if (legs.length) {
      for (const g of legs) {
        if (!g || !g.texte) continue;
        ap.append(el("span", "Légende " + (g.canal || "") + " (telle qu'elle sera publiée)", "atoi-apercu-ver"));
        ap.append(el("pre", g.texte, "atoi-apercu-legende"));
      }
    } else if (cur.apercu.texte) {
      ap.append(el("span", "Texte intégral (tel qu'il sera publié)", "atoi-apercu-ver"));
      ap.append(el("pre", cur.apercu.texte, "atoi-apercu-legende"));
    } else if (cur.apercu.legende) {
      ap.append(el("pre", cur.apercu.legende, "atoi-apercu-legende"));
    }
    return ap;
  }

  function carteQuestion(cur) {
    const cle = cur.set + "/" + cur.id;
    const carte = el("div", null, "atoi-qcm-carte"); carte.dataset.item = cur.id; carte.dataset.set = cur.set;
    carte.append(el("span", cur.titre + " · " + cur.position + "/" + cur.total + " · ⏱ " + cur.duree, "atoi-quoi"),
      el("span", cur.question, "atoi-qtexte"));
    const docs = Suivi.documents([cur.question,cur.aide].join("\n"));
    if (docs) carte.append(docs);
    if (cur.aide) {
      const det = el("details", null, "atoi-qaide-det");
      det.append(el("summary", "Aide", "atoi-qaide-titre"), aideQuestion(String(cur.aide)));
      carte.append(det);
    }
    const ap = apercuQuestion(cur); if (ap) carte.append(ap);
    const choix = el("div", null, "atoi-qcm-choix"); choix.setAttribute("role", "group"); choix.setAttribute("aria-label", "Réponses");
    const msg = el("span", null, "atoi-erreur error"); msg.setAttribute("role", "alert");
    const deverrouiller = () => { for (const x of carte.querySelectorAll("button,textarea,input")) x.disabled = false; };
    const envoyer = async (c, autre) => {
      for (const x of carte.querySelectorAll("button,textarea,input")) x.disabled = true;
      msg.textContent = ""; qcmMsg = ""; qcmMsgErr = false;
      try {
        const r = await api("/api/qcm/answer", Object.assign({ set: cur.set, item: cur.id, choice: c.id }, autre ? { other: autre } : {}));
        brouillons.delete(cle);
        const rep = r && r.reprise;
        const sansEffet = !!(rep && rep.etat && rep.etat !== "faite");
        qcmMsg = "Enregistré : « " + c.label + (autre ? " : " + autre : "") + " ». Les documents se mettent à jour."
          + (r && r.restant ? "" : " C'est tout pour ce lot.")
          + (rep && rep.msg ? " " + rep.msg : "")
          + (sansEffet ? " La réponse est enregistrée mais la carte n’a pas repris." : "")
          + (r && r.declenchement && r.declenchement.etat === "lance" ? " Tâche lancée" + (r.declenchement.card ? " (" + r.declenchement.card + ")" : "") + "."
            : r && r.declenchement && r.declenchement.etat === "planifie" ? " La tâche démarre dès que le lot est à jour."
            : r && r.declenchement && r.declenchement.etat === "echec" ? " Tâche non lancée : " + (r.declenchement.msg || "reprise automatique") : "");
        qcmMsgErr = sansEffet;
        const suite = async () => { await lireQcm(); if (data) { render(); if (window.Sillage) Sillage.arriver(document.querySelectorAll("#atoi-qcm .atoi-qcm-carte"), "sillage-monte"); } };
        if (window.Sillage) Sillage.valider(carte, suite); else await suite();
      } catch (e) {
        if (e.code === "question_inconnue") {
          qcmMsg = "Cette question n’est plus ouverte : la liste a été rechargée."; qcmMsgErr = true;
          await lireQcm(); if (data) render();
          return;
        }
        msg.textContent = e.message || "Réponse refusée, réessaie.";
        deverrouiller();
      }
    };
    for (const c of cur.choices) {
      if (c.other) {
        const f = el("form", null, "atoi-qcm-autre"); f.hidden = true;
        const inp = el("textarea"); inp.rows = 3; inp.maxLength = 600; inp.placeholder = c.hint || "Ta réponse (600 caractères max)"; inp.setAttribute("aria-label", "Autre réponse");
        inp.value = brouillons.get(cle) || "";
        inp.addEventListener("input", () => { brouillons.set(cle, inp.value); });
        const ok = el("button", "Valider", "btn atoi-act"); ok.type = "submit";
        f.append(inp, ok);
        f.addEventListener("submit", (ev) => { ev.preventDefault(); const v = inp.value.trim(); if (!v) { msg.textContent = "Écris ta réponse."; return; } brouillons.set(cle, inp.value); envoyer(c, v); });
        const b = el("button", c.label, "btn ghost atoi-choix"); b.type = "button"; b.dataset.choice = c.id;
        b.addEventListener("click", () => { f.hidden = !f.hidden; if (!f.hidden) inp.focus(); });
        choix.append(b, f);
      } else {
        const b = el("button", c.label, "btn atoi-choix" + (c.reco ? " reco" : "")); b.type = "button"; b.dataset.choice = c.id;
        if (c.reco) { const t = el("span", "Recommandé", "atoi-reco"); b.prepend(t); }
        b.addEventListener("click", () => envoyer(c));
        choix.append(b);
      }
    }
    carte.append(choix, msg);
    return carte;
  }

  function aCompleter() {
    const items = (qcm && qcm.items) || [];
    const suivis = ((qcm && qcm.lots) || []).filter((l) => l.reprise && (l.reprise.etat === "echec" || l.reprise.etat === "planifiee"));
    const lances = lancements();
    if (!items.length && !(qcm && qcm.erreur) && !qcmMsg && !suivis.length && !lances.length) return null;
    const sec = el("section", null, "atoi atoi-qcm"); sec.id = "atoi-qcm"; sec.setAttribute("aria-labelledby", "atoi-q");
    const secs = items.reduce((n, x) => n + (parseInt(x.duree, 10) || 20), 0);
    sec.append(titreBloc("atoi-q", "À compléter", items.length ? items.length + (items.length > 1 ? " questions" : " question") + " · ~" + minTxt(Math.max(1, Math.round(secs / 60))) : "tout est rempli"));
    if (qcm && qcm.erreur) sec.append(el("p", qcm.erreur, "hint atoi-qerreur"));
    for (const l of (qcm && qcm.lots) || []) if (l.maj && l.maj.ok === false) sec.append(el("p", "Mise à jour des documents en échec (" + l.titre + ") : " + (l.maj.probleme || l.maj.msg || "voir le journal") , "error atoi-qerreur"));
    for (const l of suivis) {
      const echec = l.reprise.etat === "echec";
      const p = el("p", (echec ? "Reprise de la carte non faite (" + l.titre + ") : " : "En cours (" + l.titre + ") : ") + (l.reprise.msg || ""), echec ? "error atoi-qerreur" : "hint atoi-qok");
      p.setAttribute("role", echec ? "alert" : "status");
      if (echec) {
        const b = el("button", "Relancer la reprise", "btn ghost atoi-act"); b.type = "button"; b.dataset.reprise = l.id;
        b.addEventListener("click", async () => {
          b.disabled = true;
          try { const r = await api("/api/qcm/reprendre", { set: l.id }); qcmMsg = (r && r.reprise && r.reprise.msg) || "Reprise demandée."; qcmMsgErr = !!(r && r.reprise && r.reprise.etat !== "faite"); }
          catch (e) { qcmMsg = "Reprise refusée : " + e.message; qcmMsgErr = true; }
          await lireQcm(); if (data) render();
        });
        p.append(" ", b);
      }
      sec.append(p);
    }
    if (qcmMsg) { const m = el("p", qcmMsg, qcmMsgErr ? "error atoi-erreur" : "hint atoi-qok"); m.setAttribute("role", qcmMsgErr ? "alert" : "status"); sec.append(m); }
    if (lances.length) { const ul = el("ul", null, "atoi-lances"); ul.setAttribute("aria-label", "Tâches lancées par tes validations"); for (const d of lances) ul.append(ligneLancement(d)); sec.append(ul); }
    if (!items.length) return sec;
    const listeQ = el("div", null, "atoi-qcm-liste"); listeQ.setAttribute("aria-label", "Questions ouvertes");
    for (const cur of items) listeQ.append(carteQuestion(cur));
    sec.append(listeQ);
    return sec;
  }

  // 2. Ce qui attend ma décision : questions GONA (ask.py, mêmes actions qu'avant l'onglet Décisions) puis cartes Kanban en attente.
  // Jamais d'envoi : une réponse enregistre seulement la décision (ask.py decide). Au-delà de 4 lignes (2 sur téléphone) : « Voir tout ».
  const limite = () => (window.matchMedia && window.matchMedia("(max-width: 760px)").matches ? 2 : 4);   // téléphone : 2 lignes, pour que les 3 blocs restent dans le premier écran
  const ACTIONS = [["accept", "Accepter"], ["refuse", "Refuser"], ["defer", "Plus tard"], ["seen", "Vu"]];
  let questions = null, toutVoir = false;   // questions : null = pas encore lues, { items, brut, erreur }

  // Sortie de « ask.py list » : « N. [genre] question (date ; fichier) », puis « N question(s) ouverte(s) ... ».
  function parseQuestions(texte) {
    const out = { items: [], brut: "" };
    const t = String(texte || "");
    for (const ligne of t.split("\n")) {
      const m = /^(\d+)\.\s+(?:\[([^\]]*)\]\s+)?(.*?)(?:\s+\((\d{4}-\d{2}-\d{2})(?:\s*;\s*([^)]*))?\))?\s*$/.exec(ligne);
      if (m) out.items.push({ num: m[1], genre: m[2] || "", texte: m[3], date: m[4] || "", fichier: (m[5] || "").trim() });
    }
    if (!out.items.length && t.trim() && !/^\s*0 question/.test(t)) out.brut = t.trim();   // format inconnu : rien ne se perd, le texte brut s'affiche
    return out;
  }

  async function lireQuestions() {
    try {
      const r = await fetch("/api/decisions");
      if (r.status !== 200) throw new Error("HTTP " + r.status);
      questions = parseQuestions((await r.json()).text);
    } catch (e) { questions = { items: [], brut: "", erreur: "Questions GONA indisponibles pour le moment." }; }
  }

  function question(q) {
    const li = el("li", null, "atoi-geste atoi-question"); li.dataset.question = q.num;
    li.append(el("span", q.texte, "atoi-qtexte"));
    const meta = ["Question GONA"]; if (q.genre) meta.push(q.genre); if (q.date) meta.push(date(q.date)); if (q.fichier) meta.push(q.fichier);
    li.append(el("span", meta.join(" · "), "atoi-quoi"));
    const act = el("div", null, "atoi-actions"); act.setAttribute("role", "group"); act.setAttribute("aria-label", "Répondre à la question " + q.num);
    const msg = el("span", null, "atoi-erreur error"); msg.setAttribute("role", "alert");
    for (const [action, libelle] of ACTIONS) {
      const b = el("button", libelle, "btn atoi-act"); b.type = "button"; b.dataset.action = action;
      b.addEventListener("click", async () => {
        if (!confirm(libelle + " la question " + q.num + " ?")) return;
        for (const x of act.querySelectorAll("button")) x.disabled = true;
        msg.textContent = "";
        try { await api("/api/decisions/decide", { target: q.num, action }); await lireQuestions(); if (data) render(); }
        catch (e) { msg.textContent = e.message; for (const x of act.querySelectorAll("button")) x.disabled = false; }
      });
      act.append(b);
    }
    li.append(act, msg);
    return li;
  }

  function decisionCarte(d) {
    const li = el("li", null, "atoi-geste atoi-decision"); li.dataset.carte = d.id;
    const b = el("button", d.titre, "atoi-lien"); b.type = "button"; b.title = "Ouvrir la carte";
    b.addEventListener("click", () => ouvrir({ id: d.id }));
    li.append(b); if (d.quoi) li.append(el("span", d.quoi, "atoi-quoi"));
    return li;
  }

  function aDecider(g) {
    const cartes = (g && g.decisions) || [];
    const qs = (questions && questions.items) || [];
    const lignes = [...qs.map(question), ...cartes.map(decisionCarte)], LIMITE = limite();
    const n = lignes.length;
    const sec = el("section", null, "atoi atoi-decider"); sec.id = "atoi-decider"; sec.setAttribute("aria-labelledby", "atoi-d");
    sec.append(titreBloc("atoi-d", "À décider", n ? n + (n > 1 ? " décisions" : " décision") : (questions && questions.brut ? "à lire" : "rien en attente")));
    if (questions && questions.erreur) sec.append(el("p", questions.erreur, "hint atoi-qerreur"));
    if (questions && questions.brut) { const pre = el("pre", questions.brut, "decision-text"); sec.append(pre); }
    if (!n) { if (!(questions && questions.brut)) sec.append(el("p", "Aucune décision ouverte.", "hint")); return sec; }
    const ul = el("ul", null, "atoi-liste");
    lignes.forEach((li, i) => { if (!toutVoir && i >= LIMITE) li.hidden = true; ul.append(li); });
    sec.append(ul);
    if (n > LIMITE) {
      const plus = el("button", toutVoir ? "Voir moins" : "Voir tout (" + n + ")", "btn ghost atoi-voirtout"); plus.type = "button"; plus.setAttribute("aria-expanded", String(toutVoir));
      plus.addEventListener("click", () => { toutVoir = !toutVoir; render(); });
      sec.append(plus);
    }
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

  // 0. Argent en attente : ce qui bloque l'argent, en tête d'À toi. Nombres réels (compteurs des onglets privés), lien.
  let argent = null;
  async function lireArgent() {
    try {
      const r = await fetch("/api/argent");
      if (r.status !== 200) throw new Error("HTTP " + r.status);
      const a = await r.json();
      argent = a && a.enabled && ((a.relances || 0) + (a.dossiers || 0)) ? a : null;
    } catch (e) { argent = null; }
  }
  function argentEnAttente() {
    const a = argent; if (!a) return null;
    const sec = el("section", null, "atoi-argent"); sec.id = "atoi-argent"; sec.setAttribute("aria-label", "Argent en attente");
    sec.append(el("span", "Argent en attente :", "atoi-argent-t"));
    const morceaux = [];
    if (a.relances) morceaux.push(["relances en retard", a.relances]);
    if (a.dossiers) morceaux.push(["dossiers prêts à envoyer", a.dossiers]);
    morceaux.forEach(([quoi, n], i) => {
      const s = el("span", null, "atoi-argent-item"); if (i) s.append("· ");
      s.append(el("strong", String(n), "atoi-argent-n"), " " + quoi); sec.append(s);
    });
    const liens = el("span", null, "atoi-argent-liens");
    for (const src of a.sources || []) {
      const b = el("button", src.libelle + " →", "atoi-lien atoi-argent-lien"); b.type = "button";
      const det = [src.relances ? src.relances + (src.relances > 1 ? " relances" : " relance") : "",
        src.dossiers ? src.dossiers + (src.dossiers > 1 ? " dossiers" : " dossier") : ""].filter(Boolean).join(" · ");
      b.title = src.libelle + (det ? " : " + det : "");
      b.setAttribute("aria-label", "Ouvrir " + b.title);
      b.addEventListener("click", () => { if (typeof openView === "function") openView(src.cle); });
      liens.append(b);
    }
    sec.append(liens);
    return sec;
  }

  function render() {
    const root = $p("pdca-root"); root.replaceChildren();
    const cles = Object.keys(data.domaines);
    const tous = cles.flatMap((k) => data.domaines[k].projets);
    // Haut de l'écran : trois blocs, rien d'autre. Vue personnelle, tous domaines ; le filtre de domaine ne joue que sur les lignes PDCA en dessous.
    const haut = el("div", null, "atoi-haut");
    const ag = argentEnAttente(); if (ag) haut.append(ag);
    haut.append(aToi(data.gestes)); const qc = aCompleter(); if (qc) haut.append(qc);
    haut.append(aDecider(data.gestes), avance(tous));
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
    await Promise.all([lireQuestions(), lireQcm(), lireArgent()]);
    try { filtre = filtre !== TOUS ? filtre : (localStorage.getItem(KEY) || TOUS); } catch (e) {}
    render();
  }
  return { load, render, parseQuestions, _set(d, f, q, c, a) { data = d; filtre = f || TOUS; questions = q === undefined ? questions : q; if (c !== undefined) qcm = c; if (a !== undefined) argent = a; } };
})();
if (typeof module !== "undefined") module.exports = PdcaUI;
