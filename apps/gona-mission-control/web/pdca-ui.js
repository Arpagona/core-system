/* À toi : le nom interne reste stable pour Android et les notifications. */
const PdcaUI = (() => {
  const $p = (id) => document.getElementById(id);
  let data = null;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const date = (iso) => iso.split("-").reverse().join("/");
  const ouvrir = (carte) => { if (carte && typeof openCard === "function") openCard(carte.id); };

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

  const answerLabel = c => c.id === 'non' ? c.label.replace(/^Pas maintenant(?= : | — )/i,'Refuser') : c.label;
  function carteQuestion(cur, modern = false) {
    const cle = cur.set + "/" + cur.id;
    const carte = el(modern ? "article" : "div", null, "atoi-qcm-carte"); carte.dataset.item = cur.id; carte.dataset.set = cur.set;
    if (!modern) {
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
    }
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
        const launch = r?.declenchement;
        const task = describe(cur).project;
        qcmMsg = task + ' · Réponse enregistrée : ' + answerLabel(c) + '. ' +
          (rep?.msg || (r?.restant ? 'Encore ' + r.restant + ' à traiter.' : '')) +
          (launch?.etat === 'lance' ? ' Tâche lancée.' : launch?.etat === 'planifie' ? ' Lancement prévu.' : launch?.etat === 'echec' ? ' Échec du lancement.' : '');
        qcmMsgErr = (sansEffet && rep.etat !== 'planifiee') || launch?.etat === 'echec';
        if (sansEffet && rep.etat !== 'planifiee') qcmMsg += ' La tâche n’a pas repris.';
        await lireQcm();
        if (data) {
          render();
          const status = document.querySelector('#atoi-qcm > p');
          if (status) {status.tabIndex=-1; status.focus(); status.scrollIntoView({block:'nearest'});}
        }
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
    const choose = (c, text) => modern ? stage(carte, c, () => envoyer(c, text)) : envoyer(c, text);
    for (const c of [...cur.choices].sort((a,b)=>Number(b.reco)-Number(a.reco))) {
      if (c.other) {
        const f = el("form", null, "atoi-qcm-autre"); f.hidden = true;
        const inp = el("textarea"); inp.rows = 3; inp.maxLength = 600; inp.placeholder = c.hint || "Ta réponse (600 caractères max)"; inp.setAttribute("aria-label", "Autre réponse");
        inp.value = brouillons.get(cle) || "";
        inp.addEventListener("input", () => { brouillons.set(cle, inp.value); });
        const ok = el("button", "Valider", "btn atoi-act"); ok.type = "submit";
        f.append(inp, ok);
        if (modern) f.append(btn('Dicter',e=>dictate(inp,msg,e.currentTarget)));
        f.addEventListener("submit", (ev) => { ev.preventDefault(); const v = inp.value.trim(); if (!v) { msg.textContent = "Écris ta réponse."; return; } brouillons.set(cle, inp.value); choose(c, v); });
        const b = el("button", c.label, "btn ghost atoi-choix"); b.type = "button"; b.dataset.choice = c.id;
        b.addEventListener("click", () => { f.hidden = !f.hidden; if (!f.hidden) inp.focus(); else listening?.(); });
        choix.append(b, f);
      } else {
        const b = el("button", c.label, "btn atoi-choix" + (c.reco ? " reco" : "")); b.type = "button"; b.dataset.choice = c.id;
        const done = modern && describe(cur).gesture && c.id === 'oui' && /^(?:Oui(?:, c[’']est fait)?|C[’']est fait)(?: : | — |$)/i.test(c.label);
        if (c.reco && !done) b.prepend(el('span','Recommandé','atoi-reco'));
        b.addEventListener("click", () => choose(c));
        if (modern) {
          const split = answerLabel(c).match(/^(.{2,64}?)(?: : | — )(.+)$/);
          if (done) {
            b.replaceChildren(el('strong','C’est fait, continue →'));
            if (split) b.append(el('small',split[2]));
          } else if (split) {
            b.lastChild.remove(); b.append(el('strong',split[1]),el('small',split[2]));
          } else if (cur.genre === 'geste' && c.id === 'oui') b.append(el('small','GONA vérifie et reprend l’action validée.'));
          else if (/^(Oui|Non)$/i.test(c.label)) b.append(el('small', c.label.toLowerCase() === 'oui' ? 'Donner mon accord' : 'Ne pas donner mon accord'));
        }
        choix.append(b);
      }
    }
    carte.append(choix, msg);
    return carte;
  }

  function aCompleter(alertsOnly = false) {
    const items = (qcm && qcm.items) || [];
    const suivis = ((qcm && qcm.lots) || []).filter((l) => l.reprise && (l.reprise.etat === "echec" || l.reprise.etat === "planifiee"));
    const lances = lancements();
    if (!items.length && !(qcm && qcm.erreur) && !qcmMsg && !suivis.length && !lances.length) return null;
    const sec = el("section", null, "atoi atoi-qcm"); sec.id = "atoi-qcm"; sec.setAttribute("aria-labelledby", "atoi-q");
    if (!alertsOnly) {
    const secs = items.reduce((n, x) => n + (parseInt(x.duree, 10) || 20), 0);
    sec.append(titreBloc("atoi-q", "À compléter", items.length ? items.length + (items.length > 1 ? " questions" : " question") + " · ~" + minTxt(Math.max(1, Math.round(secs / 60))) : "tout est rempli"));
    if (qcm && qcm.erreur) sec.append(el("p", qcm.erreur, "hint atoi-qerreur"));
    }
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
    if (alertsOnly) { sec.removeAttribute("id"); sec.removeAttribute("aria-labelledby"); return sec; }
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

  const btn = (label, run, cls = '') => {
    const b = el('button', label, 'sv-btn ' + cls); b.type = 'button'; b.onclick = run; return b;
  };
  const fold = (label, ...kids) => {
    const d = el('details'); d.append(el('summary', label), ...kids); return d;
  };
  const stored = k => { try { return localStorage.getItem('atoi.' + k) || ''; } catch { return ''; } };
  const store = (k, v) => { try { localStorage.setItem('atoi.' + k, v); return true; } catch { return false; } };
  const today = () => new Date().toLocaleDateString('sv-SE');
  const plain = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const keyOf = c => c.set + '/' + c.id;
  let selected = '', step = () => {};
  let pending = null, filter = '', later = false, listening = null;
  const busy = new Set();
  function describe(c) {
    const q = c.question.trim(), a = c.aide || '';
    const gesture = ['geste','publication'].includes(c.genre) || c.choices.some(x => /c[’']est fait/i.test(x.label)) || /peux-tu (?:créer les|reconnecter|rouvrir ta session|connecter|faire le geste)/i.test(q);
    const title = (c.titre || '').replace(/^(Décision|Action validée)\s*[—:-]\s*/i, '').replace(/\bt_[a-f0-9]{8,32}\b/gi, '').trim();
    const project = title && title !== q && title !== c.set ? title.split(' — ')[0] : q.match(/\b(GitHub|TikTok|Etsy|LAB3D|ARPAGONA|UIMM|Matchers)\b/i)?.[0] || 'GONA';
    const [request, purpose] = q.replace(/\s*\?$/, '').split(/,? pour que je (.*)/);
    let headline = q, steps = [], why = a.split(/(?<=[.!?])\s/)[0];
    if (!why && c.card && c.origine === 'carte') why = 'Ta réponse sera transmise à la tâche liée.';
    if (gesture && purpose) {
      headline = request + ' ?'; why = 'Pour que je ' + purpose + '.';
    }
    const mode = a.split(/Mode d’emploi : |Mode d'emploi : /)[1];
    if (gesture && /^1[.)] /.test(a)) {
      steps = a.split(/ Pourquoi : /)[0].split(/(?:^|\s)\d[.)] /).filter(Boolean);
    } else if (gesture && mode) {
      steps = mode.split(/, puis | ; /); headline = headline.replace(/ \(double-clic .*\) \?$/, ' ?');
      why = a.match(/Le geste [^.]+\./)?.[0] || why;
    } else if (gesture && /^Ouvre /.test(a)) {
      steps = a.split(/ Réponds /)[0].split(/(?<=\.) (?=[A-ZÉ])/);
    } else if (gesture && /peux-tu /i.test(request)) {
      const [place, task] = request.split(/peux-tu /i);
      if (place && task && !task.includes('?')) {
        steps = task.split(/, (?:et )?(?=(?:passer|reconnecter) )| et (?=enregistrer )/);
        headline = place.replace(/[, :]+$/, '') + ' : ' + (/compte|accès|connect/i.test(task) ? 'préparer les accès' : 'à faire');
        if (!purpose && title.includes(' — ')) why = title.split(' — ').slice(1).join(' — ') + '. ' + why;
      }
    }
    const ryzen = gesture && /\bRyzen\b/i.test(q);
    let order = 4, subject = headline;
    if (gesture && /faire le geste du coffre/i.test(q) && /coffre et mots de passe/i.test(q)) {
      order = 0; subject = 'Protéger les mots de passe'; headline = 'Mettre tes mots de passe à l’abri';
      if (mode && /Garde la phrase [^.]+\./.test(a)) {
        steps.push(a.match(/Garde la phrase [^.]+\./)[0]);
        why = 'Le coffre et les sauvegardes seront chiffrés. Rien ne sera effacé.';
      }
    } else if (gesture && /^Peux-tu reconnecter GitHub sur le Ryzen/i.test(q)) {
      order = 1; subject = 'GitHub · Reconnecter le compte'; headline = 'Rétablir l’accès à GitHub sur le Ryzen';
    } else if (gesture && /reconnecter YouTube et TikTok/i.test(q)) {
      order = 2; subject = /GP-06/.test(a) ? 'GP-06 · YouTube et TikTok' : 'YouTube et TikTok';
      headline = 'Rétablir l’accès à YouTube et TikTok';
    } else if (gesture && /connecter ton compte TikTok/i.test(q) && /IND-05/.test(q)) {
      order = 3; subject = 'IND-05 · TikTok'; headline = 'Reconnecter TikTok pour IND-05';
      if (/nouvelle validation/.test(a)) why = 'La vidéo a changé. Il faudra la valider à nouveau avant publication.';
      steps = [request.split(/ : peux-tu /i)[0], 'Connecte ton compte TikTok dans cette fenêtre.'];
    } else if (gesture && /sur ton iMac, peux-tu créer les 3 comptes/i.test(q) && /Free-Work/.test(q)) {
      headline = 'Rétablir les accès pour tes candidatures'; subject = 'iMac · Comptes de candidature';
    }
    const dateDue = /^\d{4}-\d\d-\d\d$/.test(c.echeance) ? c.echeance : '';
    const money = /€|\b(?:paiement|acompte|devis|facture|budget|encaisser|payer|remboursement|euros?)\b/i.test(q+' '+title+' '+why);
    const deadline = dateDue || /\b(?:avant le \d|aujourd’hui|aujourd'hui|demain|échéance|ce soir)\b/i.test(q);
    return {project, gesture, headline, subject, ryzen, order, why: why.length <= 240 ? why : '', steps, dateDue, money, deadline,
      rank: money || deadline ? 0 : c.card || /bloqu/i.test(a) ? 1 : 2};
  }
  function dictate(input, msg, button) {
    if (listening) { listening(button); return; }
    let stream, recorder, timer, cancelled = false;
    const submit = input.form.querySelector('[type=submit]');
    const release = () => {
      clearTimeout(timer);
      stream?.getTracks().forEach(t => t.stop());
      if (listening === stop) listening = null;
      submit.disabled = false; button.disabled = false; button.textContent = 'Dicter';
    };
    const stop = source => {
      cancelled = source !== button || recorder?.state !== 'recording';
      clearTimeout(timer);
      if (recorder?.state === 'recording') recorder.stop();
      if (cancelled) release();
    };
    submit.disabled = true; listening = stop; button.textContent = 'Arrêter'; msg.textContent = '';
    (async () => {
      stream = await navigator.mediaDevices.getUserMedia({audio:true});
      if (cancelled || !input.isConnected) { stream.getTracks().forEach(t => t.stop()); return; }
      recorder = new MediaRecorder(stream); const chunks = [];
      recorder.ondataavailable = e => chunks.push(e.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach(t => t.stop());
        if (cancelled || document.hidden || !input.isConnected || input.closest('[hidden]')) return release();
        button.disabled = true; button.textContent = 'Transcription…';
        try {
          const blob = new Blob(chunks, {type:recorder.mimeType});
          const res = await fetch('/api/voice/transcribe', {method:'POST', body:blob,
            headers:{'X-Arpagona':'1','X-Gona':'1','Content-Type':blob.type.split(';')[0]}});
          const text = (await res.json()).text;
          if (!res.ok || !text || text.length + input.value.length + 1 > 601) throw Error();
          if (cancelled || !input.isConnected || input.closest('[hidden]')) return;
          input.value = (input.value + ' ' + text).trim(); input.dispatchEvent(new Event('input')); input.focus();
        } catch { msg.textContent = 'Dictée non ajoutée. Réessaie ou écris ta réponse.'; }
        finally { release(); }
      };
      recorder.start(); timer = setTimeout(() => stop(button), 45000);
    })().catch(() => { stop(); msg.textContent = 'Micro indisponible. Tu peux écrire ta réponse.'; });
  }
  function stage(card, c, submit) {
    if (pending || busy.size || card.inert || document.hidden) return;
    if (listening) { listening(); return; }
    const box = el('div', null, 'at-undo'); box.setAttribute('role','status');
    const cancel = () => { clearTimeout(pending?.timer); pending = null; box.remove(); card.inert = false; card.focus(); };
    if (document.activeElement?.matches(':focus-visible')) box.classList.add('from-keys');
    const undo = btn('Annuler', cancel);
    box.append(el('span', 'Dans 4 s · ' + answerLabel(c)), undo); card.after(box); card.inert = true;
    pending = {cancel, timer:setTimeout(async () => {
      if (!card.isConnected || card.closest('[hidden]') || document.hidden) return cancel();
      pending = null; box.remove(); card.inert = false; busy.add(card.dataset.set + '/' + card.dataset.item);
      try { await submit(); } finally { busy.clear(); }
    }, 4000)};
    undo.focus(); box.scrollIntoView({block:'nearest'});
  }
  function focusCard(c, info) {
    const card = carteQuestion(c, true), key = keyOf(c);
    card.classList.add('at-card',info.gesture ? 'iris' : 'cyan'); card.tabIndex = 0;
    const head = el('div', null, 'at-head'), body = el('div',null,'at-copy');
    head.append(el('strong',info.gesture ? 'À faire' : 'À décider'),el('span',info.project.charAt(0).toUpperCase()+info.project.slice(1)));
    if (info.money || info.deadline) head.append(el('b', [info.money && 'Budget', info.dateDue ? date(info.dateDue) : info.deadline && 'Échéance'].filter(Boolean).join(' · ')));
    body.append(head,el('h3',info.headline));
    if (info.why) body.append(aideQuestion(info.why));
    for (const match of (c.aide || '').matchAll(/https:\/\/[^\s<>"'`]+/g)) {
      const url = match[0].replace(/[.,;:!?)\]»]+$/, '');
      if (info.why.includes(url)) continue;
      try {
        const link = el('a','Ouvrir '+new URL(url).hostname+' ↗','sv-btn');
        link.href=url; link.target='_blank'; link.rel='noopener noreferrer';
        const line=el('div',null,'sv-tools');line.append(link);body.append(line);
      } catch { /* adresse incomplète : reste dans le contexte */ }
    }
    if (info.steps.length) {
      const ol = el('ol'); for (const s of info.steps) ol.append(el('li',s)); body.append(ol);
    }
    const docs = Suivi.documents(c.question+'\n'+c.aide); if (docs) body.append(docs);
    const more = fold('Contexte',el('p',c.question),aideQuestion(c.aide || ''));
    if (c.card) more.append(btn('Ouvrir la tâche',()=>ouvrir({id:c.card})));
    if (c.aide || c.card || info.headline !== c.question) body.append(more);
    const preview = apercuQuestion(c); if (preview) body.append(preview);
    const foot = el('div',null,'at-foot');
    const tomorrow = () => { const d = new Date(); d.setDate(d.getDate()+1); return d.toLocaleDateString('sv-SE'); };
    const when = el('input'); when.type='date'; when.min=tomorrow(); when.setAttribute('aria-label','Revoir à partir du');
    const picker = el('div',null,'at-picker'); picker.hidden=true;
    const defer = v => {
      if (!store(key,v)) { picker.hidden=false; picker.append('Stockage indisponible.'); return; }
      render();
    };
    picker.append('Sur cet appareil',when,btn('Reporter',()=>{when.min=tomorrow();when.required=true;if(when.reportValidity()) defer(when.value);}));
    foot.append(later ? btn('Revoir maintenant · '+date(stored(key)),()=>defer('')) : btn('Reporter sur cet appareil',()=>{picker.hidden=!picker.hidden;if(!picker.hidden)when.focus();}));
    card.prepend(body); card.append(foot,picker);
    return card;
  }
  function inbox(root) {
    const bar=el('div',null,'at-bar'), search=el('input',null,'sv-search');
    search.type='search'; search.placeholder='Rechercher'; search.value=filter; search.setAttribute('aria-label','Rechercher dans les actions');
    const all=(qcm.items || []).map(c=>({c,info:describe(c),deferred:stored(keyOf(c))>today()}));
    const n=all.filter(x=>x.deferred).length;
    if (!n) later=false;
    const hist=el('div',null,'at-history'); hist.hidden=true;
    for (const h of qcm.historique || []) hist.append(el('p',date(String(h.ts).slice(0,10))+' · '+h.question),el('strong',h.label));
    const list=el('ul'); for(const d of lancements()) list.append(ligneLancement(d));
    if(list.childElementCount) hist.append(list);
    if(!hist.childElementCount) hist.append('Pas encore de réponse.');
    const help=el('div',null,'at-history'); help.hidden=true;
    help.append(el('p','J / K · suivante / précédente   —   / · rechercher   —   Tab puis Entrée · choisir   —   Échap · annuler avant envoi   —   ? · aide'),
      btn('Afficher l’ancienne vue',()=>{if(store('classic','1')) render();}));
    const toggle = (label,what) => { const b=btn(label,()=>{what.hidden=!what.hidden;b.setAttribute('aria-expanded',String(!what.hidden));});b.setAttribute('aria-expanded','false');return b; };
    const history=toggle('Historique',hist), settings=toggle('?',help);settings.setAttribute('aria-label','Raccourcis et réglages');
    const compact = all.length < 9;
    const lens = btn('',()=>{ search.hidden=false; lens.hidden=true; search.focus(); },'at-lens');
    lens.setAttribute('aria-label','Rechercher');
    search.hidden=compact && !filter; lens.hidden=!search.hidden;
    search.onblur=()=>{if(compact && !search.value){search.hidden=true;lens.hidden=false;}};
    bar.append(lens,search,history,settings);
    const main=el('div',null,'at-main');main.id='atoi-qcm';
    root.append(bar,help,hist,main);
    if(qcmMsg) main.append(el('p',qcmMsg,qcmMsgErr?'error':'at-ok'));
    if(lancements().some(d=>d.etat==='echec')) main.append(el('p','Un lancement a échoué. Voir l’historique.','error'));
    for(const error of [qcm.erreur,questions.erreur,data.gestes?.erreur,questions.brut]) if(error) main.append(el('p',error,'error'));
    const alerts=aCompleter(true); if(alerts?.childElementCount) main.append(alerts);
    if(n)main.append(btn(later?'← Maintenant ('+(all.length-n)+')':'Reportées ('+n+')',()=>{later=!later;render();}));
    const entries=all.filter(x=>x.deferred===later).sort((a,b)=>a.info.rank-b.info.rank ||
      (a.info.dateDue || 'z').localeCompare(b.info.dateDue || 'z') || Number(b.info.ryzen)-Number(a.info.ryzen) || a.info.order-b.info.order)
      .map(({c,info})=>({key:keyOf(c),info,build:()=>focusCard(c,info),
        text:[info.headline,info.subject,c.titre,c.question,c.aide,...c.choices.map(x=>x.label)].join(' ')}));
    const deck=el('div',null,'at-deck'); main.append(deck);
    if(!later){
      const add=(key,li,subject,gesture)=>entries.push({key,text:li.textContent,info:{subject,gesture},build:()=>{
        const ul=el('ul',null,'at-others');ul.tabIndex=0;ul.append(li);return ul;
      }});
      for(const q of questions.items || []) add('q:'+q.num,question(q),q.texte,false);
      const seen=new Set(all.map(x=>x.c.card));
      for(const group of data.gestes?.groupes || []) for(const g of group.gestes) if(!seen.has(g.id)) {
        add('g:'+g.id,geste(g),group.libelle+' · '+g.geste,true);seen.add(g.id);
      }
      const projects=Object.values(data.domaines || {}).flatMap(x=>x.projets || []).filter(p=>p.carte?.attend_thibaud).map(p=>({...p.carte,quoi:p.prochaine?.action}));
      for(const d of [...(data.gestes?.decisions || []),...projects]) if(!seen.has(d.id)) {add('d:'+d.id,decisionCarte(d),d.titre,false);seen.add(d.id);}
      if(argent){const ag=argentEnAttente();if(ag) main.append(fold('Suivi financier · '+[(argent.relances || 0)+' relances', (argent.dossiers || 0)+' dossiers'].join(' · '), ag));}
    }
    const apply=(target)=>{
      if(busy.size && deck.childElementCount){search.value=filter;return;}
      pending?.cancel();listening?.();filter=search.value;
      const visible=entries.filter(x=>plain(x.text).includes(plain(filter.trim())));
      deck.replaceChildren();step=()=>{};
      const active=visible.find(x=>x.key===(target || selected)) || visible[0];
      if(!active){
        if(!main.querySelector('.error')) deck.append(el('div',filter?'Aucun résultat':n?'Rien d’autre pour le moment.':'✓  Aucune réponse en attente.','at-empty'));
        return;
      }
      selected=active.key;
      const group=visible.filter(x=>x.info.ryzen), label='Tant que tu es devant le Ryzen';
      const heading=()=>el('h3',label+' · ordre conseillé','at-group');
      if(active.info.ryzen && group.length>1) deck.append(heading());
      const card=active.build();deck.append(card);
      if(active.info.ryzen && group.length>1)card.querySelector('.at-head strong').textContent='À faire · '+(group.indexOf(active)+1)+'/'+group.length;
      const queue=el('div',null,'at-queue');
      for(const x of visible){
        if(x===active)continue;
        if(!active.info.ryzen && x===group[0] && group.length>1)queue.append(heading());
        const row=btn('',()=>apply(x.key),'at-row');
        const prefix=x.info.ryzen && group.length>1 ? (group.indexOf(x)+1)+' · ' : '';
        row.append(el('span',prefix+x.info.subject),el('small',x.info.gesture?'À faire':'À décider'));
        queue.append(row);
      }
      if(queue.childElementCount)deck.append(queue);
      if(group.some(x=>x.info.subject.startsWith('GP-06')) && group.some(x=>x.info.subject.startsWith('IND-05')))
        deck.append(el('p','GP-06 et IND-05 partagent la connexion TikTok. Réponds séparément pour chaque vidéo.','at-note'));
      step=dir=>apply(visible[(visible.indexOf(active)+dir+visible.length)%visible.length].key);
      if(target){card.focus({preventScroll:true});root.scrollIntoView({block:'start'});}
    };
    search.oninput=()=>apply();apply();
  }
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange',()=>{if(document.hidden){pending?.cancel();listening?.();}});
    document.addEventListener('DOMContentLoaded',()=>{
      const page = $p('view-pdca');
      if (page) new MutationObserver(()=>{if(page.hidden){pending?.cancel();listening?.();}}).observe(page,{attributes:true,attributeFilter:['hidden']});
    });
    document.addEventListener('keydown',e=>{
      if(!$p('view-pdca') || $p('view-pdca').hidden || !$p('pdca-root').classList.contains('at') || document.querySelector('dialog[open]') || e.ctrlKey || e.metaKey || e.altKey || e.isComposing)return;
      if(e.key==='Escape' && pending){e.preventDefault();pending.cancel();return;}
      if(e.target.closest('input,textarea,select,[contenteditable]') || pending)return;
      if(e.key==='/' || e.key==='?' || e.key==='j' || e.key==='k'){
        e.preventDefault();
        if(e.key==='/') $p('pdca-root').querySelector('.at-lens').click();
        else if(e.key==='?') $p('pdca-root').querySelector('.at-bar button:last-child').click();
        else step(e.key==='j'?1:-1);
      }
    });
  }
  function render() {
    const root=$p('pdca-root'); pending?.cancel(); listening?.();root.replaceChildren();
    const classic=stored('classic')==='1';root.classList.toggle('at',!classic);root.classList.toggle('sv',!classic);
    if(!classic) { inbox(root); return; }
    const top=el('div',null,'atoi-haut');top.append(btn('Nouvelle vue',()=>{store('classic','');render();}));
    for(const item of [argentEnAttente(),aToi(data.gestes),aCompleter(),aDecider(data.gestes)]) if(item)top.append(item);
    root.append(top);
  }

  async function load() {
    const res = await fetch('/api/pdca').catch(() => null);
    const s = res?.ok ? await res.json().catch(()=>null) : null;
    data = s?.enabled ? s : {domaines:{},gestes:{erreur:'Suivi des gestes indisponible.'}};
    await Promise.all([lireQuestions(), lireQcm(), lireArgent()]);
    render();
  }
  return { load, render, parseQuestions, _set(d, f, q, c, a) { data = d; questions = q === undefined ? questions : q; if (c !== undefined) qcm = c; if (a !== undefined) argent = a; } };
})();
if (typeof module !== "undefined") module.exports = PdcaUI;