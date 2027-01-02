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
      for (const [key, draft] of edits) {
        if (!draft.dirty() && !draft.saving) edits.delete(key);
      }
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
    if (!(cur.apercu && (cur.apercu.video || cur.apercu.image || cur.apercu.texte || (cur.apercu.legendes && cur.apercu.legendes.length) || cur.apercu.legende))) return null;
    // Aperçu : lecteur mobile (MP4 exact), illustration jointe, légendes par canal, ou texte autonome (LinkedIn, sans vidéo)
    const ap = el("div", null, "atoi-apercu");
    ap.append(el("span", "Canal : " + (cur.apercu.canal || "?") + " · version " + (cur.apercu.version || "?"), "atoi-apercu-ver"));
    if (cur.apercu.video) {
      const v = document.createElement("video"); v.controls = true; v.playsInline = true; v.preload = "metadata"; v.setAttribute("playsinline", "");
      v.src = "/api/file?inline=1&path=" + encodeURIComponent(cur.apercu.video);
      if (cur.apercu.affiche) v.poster = "/api/media?path=" + encodeURIComponent(cur.apercu.affiche);
      v.setAttribute("aria-label", "Aperçu : " + (cur.apercu.titre || "montage"));
      ap.append(v);
    }
    if (cur.apercu.image) {
      ap.append(el("span", (cur.apercu.image_legende || "Illustration jointe") + " (telle qu'elle sera publiée)", "atoi-apercu-ver"));
      const img = document.createElement("img");
      img.src = "/api/media?path=" + encodeURIComponent(cur.apercu.image);
      img.alt = cur.apercu.image_legende || "Illustration jointe";
      img.loading = "lazy";
      ap.append(img);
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

  const edits = new Map();
  const dirtyMail = () => [...edits.values()].some(e => e.dirty() || e.saving);
  if (typeof window !== 'undefined') window.addEventListener?.('beforeunload', e => {
    if (dirtyMail()) { e.preventDefault(); e.returnValue = ''; }
  });
  const context = c => c.mail ? (c.aide || '').split('----- MESSAGE COMPLET -----')[0].replace(/^À : .*$/m,'') : c.aide;

  function editor(c, card, choices) {
    const key = keyOf(c);
    card.classList.add('has-mail');
    const previous = edits.get(key);
    if (previous) {
      card.append(previous.box); previous.sync(); return previous;
    }
    const box = el('div', null, 'mail-box');
    const panel = el('div', null, 'mail-panel');
    const state = el('strong'); state.setAttribute('role','status');
    const count = el('span'), error = el('div', null, 'error'); error.setAttribute('role','alert');
    const subject = el('textarea'), body = el('textarea');
    subject.rows = 2; body.rows = 12;
    subject.addEventListener('keydown', e => { if (e.key === 'Enter') e.preventDefault(); });
    const field = (name, input) => {
      const label = el('label',name); label.append(input); return label;
    };
    const row = (...kids) => {const node=el('div',null,'mail-row');node.append(...kids);return node;};
    let saved, loading = false;
    const dirty = () => !!saved && (subject.value !== saved.subject || body.value !== saved.corps);
    const fill = d => {subject.value=d.subject; body.value=d.corps; error.textContent=''; sync();};
    const reset = btn('Annuler', () => fill(saved));
    const restore = btn('Rétablir le texte d’origine', () => fill(saved.original));
    const save = btn('Enregistrer', async () => {
      if (!dirty() || model.saving) return;
      model.saving = true; error.textContent = ''; sync();
      try {
        saved = await api('/api/veille/dossier', {id:c.mail, subject:subject.value, corps:body.value, version:saved.version});
        fill(saved);
      } catch (e) { error.textContent = e.message; }
      finally { model.saving = false; sync(); }
    }, 'mail-save');
    function sync() {
      const changed = dirty(), locked = changed || model.saving;
      const buttons = box.parentElement?.querySelectorAll('[data-choice]') || choices.children;
      for (const b of buttons) b.disabled = b.dataset.choice !== 'modif' && (locked || (!saved && b.dataset.choice === 'oui'));
      if (!saved) return;
      const n = body.value.match(/\S+/g)?.length || 0;
      count.textContent = n + (n > 1 ? ' mots' : ' mot');
      state.textContent = model.saving ? 'Enregistrement…' : changed ? 'Non enregistré' : 'Enregistré';
      state.classList.toggle('changed', changed);
      body.readOnly = subject.readOnly = model.saving;
      save.disabled = model.saving || !changed || !body.value.trim() || !subject.value.trim() || /[\r\n]/.test(subject.value);
      reset.disabled = model.saving || !changed;
      restore.disabled = model.saving || (body.value === saved.original.corps && subject.value === saved.original.subject);
    }
    async function open() {
      if (saved) { body.focus(); return; }
      if (loading) return;
      loading = true; start.disabled = true; error.textContent = '';
      try {
        const d = await api('/api/veille/dossier?id=' + encodeURIComponent(c.mail));
        if (d.set !== c.set || d.item !== c.id) throw new Error('Proposition remplacée. Recharge la page.');
        saved = d;
        start.remove();
        panel.append(row(el('span','À'), el('b',d.to)), field('Objet',subject),
          row(el('span','Pièces jointes'), el('b',d.pj.join(' · ') || 'Aucune')),
          field('Message',body), row(state,count), row(save,reset,restore),
          el('span','Enregistrer ne déclenche aucun envoi. Seul « Oui » envoie ce mail.'));
        box.prepend(panel); fill(d); body.oninput = subject.oninput = sync;
        panel.scrollIntoView({block:'start'});
      } catch(e) { error.textContent=e.message; }
      finally { loading=false; start.disabled=false; }
    }
    const start = btn('Ouvrir le mail',open,'mail-open');
    const model = {box, open, dirty, sync, saving:false, version:()=>saved && !dirty() && !model.saving ? saved.version : null};
    box.append(start,error); card.append(box); sync(); edits.set(key,model);
    return model;
  }

  function carteQuestion(cur, modern = false) {
    const cle = cur.set + "/" + cur.id;
    const carte = el(modern ? "article" : "div", null, "atoi-qcm-carte"); carte.dataset.item = cur.id; carte.dataset.set = cur.set;
    if (!modern) {
    carte.append(el("span", cur.titre + " · " + cur.position + "/" + cur.total + " · ⏱ " + cur.duree, "atoi-quoi"),
      el("span", cur.question, "atoi-qtexte"));
    const docs = Suivi.documents([cur.question,context(cur)].join("\n"));
    if (docs) carte.append(docs);
    if (cur.aide) {
      const det = el("details", null, "atoi-qaide-det");
      det.append(el("summary", "Aide", "atoi-qaide-titre"), aideQuestion(String(context(cur))));
      carte.append(det);
    }
    const ap = apercuQuestion(cur); if (ap) carte.append(ap);
    }
    const choix = el("div", null, "atoi-qcm-choix"); choix.setAttribute("role", "group"); choix.setAttribute("aria-label", "Réponses");
    const msg = el("span", null, "atoi-erreur error"); msg.setAttribute("role", "alert");
    const deverrouiller = () => { for (const x of carte.querySelectorAll("button,textarea,input")) x.disabled = false; };
    const mail = cur.mail && editor(cur, carte, choix);
    const envoyer = async (c, autre) => {
      if (mail && (mail.dirty() || mail.saving || (c.id === 'oui' && !mail.version()))) return;
      for (const x of carte.querySelectorAll("button,textarea,input")) x.disabled = true;
      msg.textContent = ""; qcmMsg = ""; qcmMsgErr = false;
      try {
        const r = await api("/api/qcm/answer", Object.assign({ set: cur.set, item: cur.id, choice: c.id }, mail && c.id === "oui" ? {version:mail.version()} : {}, autre ? { other: autre } : {}));
        brouillons.delete(cle); edits.delete(cle);
        const rep = r && r.reprise;
        const launch = r?.declenchement;
        const task = describe(cur).project;
        qcmMsg = task + ' · Réponse enregistrée : ' + c.label + '. ' +
          (rep?.msg || (r?.restant ? 'Encore ' + r.restant + ' à traiter.' : '')) +
          (launch?.etat === 'lance' ? ' Tâche lancée.' : launch?.etat === 'planifie' ? ' Lancement prévu.' : launch?.etat === 'echec' ? ' Échec du lancement.' : '');
        // Message d'état déjà explicite (« carte encore en cours… », « déjà terminée… », « non reprise : … ») :
        // alerte rouge et « La tâche n’a pas repris. » réservés au vrai échec de reprise.
        qcmMsgErr = rep?.etat === 'echec' || launch?.etat === 'echec';
        if (rep?.etat === 'echec') qcmMsg += ' La tâche n’a pas repris.';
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
        deverrouiller(); if (mail) mail.sync();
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
        if (c.reco) { const t = el("span", modern && describe(cur).gesture && c.id === "oui" ? "Conseil · après le geste" : "Recommandé", "atoi-reco"); b.prepend(t); }
        if (mail) b.textContent = ({oui:'Oui, envoyer', modif:'Modifier', non:'Non, écarter'})[c.id] || c.label;
        b.addEventListener("click", () => mail && c.id === 'modif' ? mail.open() : choose(c));
        if (modern && !mail) {
          const split = c.label.match(/^(.{2,64}?)(?: : | — )(.+)$/);
          if (split) {
            b.lastChild.remove(); b.append(el('strong',split[1]),el('small',split[2]));
          } else if (cur.genre === 'geste' && c.id === 'oui') b.append(el('small','GONA vérifie et reprend l’action validée.'));
          else if (/^(Oui|Non)$/i.test(c.label)) b.append(el('small', c.label.toLowerCase() === 'oui' ? 'Donner mon accord' : 'Ne pas donner mon accord'));
        }
        choix.append(b);
      }
    }
    carte.append(choix, msg);
    if (mail) mail.sync();
    return carte;
  }

  // Accusé durable (incident Sunset 01/01/2027, t_fadbd0f9) : une réponse récente et ce qu'il en est advenu — état
  // réel de la carte (en file, en cours, bloquée, terminée), suite annoncée par l'agent, ou échec à relancer.
  async function relancerReprise(set, bouton) {
    bouton.disabled = true;
    try { const r = await api("/api/qcm/reprendre", { set }); qcmMsg = (r && r.reprise && r.reprise.msg) || "Reprise demandée."; qcmMsgErr = !!(r && r.reprise && r.reprise.etat !== "faite"); }
    catch (e) { qcmMsg = "Reprise refusée : " + e.message; qcmMsgErr = true; }
    await lireQcm(); if (data) render();
  }

  function ligneReponse(r) {
    const c = r.carte || {}, echec = r.etat === "echec";
    const p = el("p", null, echec ? "error atoi-qerreur" : "hint atoi-qok");
    const h = r.ts ? new Date(r.ts * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "";
    let suite;
    if (echec || r.etat === "planifiee") suite = r.msg || (echec ? "La carte n’a pas repris." : "");
    else if (r.etat === "ignoree") suite = r.msg || "";
    else suite = [c.libelle ? "carte " + c.libelle : "", c.suite ? "suite : " + c.suite : ""].filter(Boolean).join(" · ");
    const lab = r.reponse ? String(r.reponse).slice(0, 80) : "";
    p.append((echec ? "⚠ " : "✓ ") + "Ta réponse" + (h ? " de " + h : "") + (lab ? " (« " + lab + " »)" : "")
      + (r.titre ? " · " + String(r.titre).slice(0, 60) : "") + (suite ? " — " + suite : ""));
    if (r.card) {
      const b = el("button", "Ouvrir la carte", "atoi-lien"); b.type = "button"; b.title = "Ouvrir la carte " + r.card;
      b.addEventListener("click", () => ouvrir({ id: r.card })); p.append(" ", b);
    }
    if (echec && r.set) {
      const b = el("button", "Relancer la reprise", "btn ghost atoi-act"); b.type = "button"; b.dataset.reprise = r.set;
      b.addEventListener("click", () => relancerReprise(r.set, b)); p.append(" ", b);
    }
    return p;
  }

  function aCompleter(alertsOnly = false) {
    const items = (qcm && qcm.items) || [];
    const suivis = ((qcm && qcm.lots) || []).filter((l) => l.reprise && (l.reprise.etat === "echec" || l.reprise.etat === "planifiee"));
    const reponses = (qcm && qcm.reprises) || [];   // 3 dernières réponses, état réel de la carte et suite
    const vus = new Set(reponses.map((r) => r.set));
    const lances = lancements();
    if (!items.length && !(qcm && qcm.erreur) && !qcmMsg && !suivis.length && !lances.length && !reponses.length) return null;
    const sec = el("section", null, "atoi atoi-qcm"); sec.id = "atoi-qcm"; sec.setAttribute("aria-labelledby", "atoi-q");
    if (!alertsOnly) {
    const secs = items.reduce((n, x) => n + (parseInt(x.duree, 10) || 20), 0);
    sec.append(titreBloc("atoi-q", "À compléter", items.length ? items.length + (items.length > 1 ? " questions" : " question") + " · ~" + minTxt(Math.max(1, Math.round(secs / 60))) : "tout est rempli"));
    if (qcm && qcm.erreur) sec.append(el("p", qcm.erreur, "hint atoi-qerreur"));
    }
    for (const l of (qcm && qcm.lots) || []) if (l.maj && l.maj.ok === false) sec.append(el("p", "Mise à jour des documents en échec (" + l.titre + ") : " + (l.maj.probleme || l.maj.msg || "voir le journal") , "error atoi-qerreur"));
    for (const l of suivis) {
      if (vus.has(l.id)) continue;   // déjà affiché par la ligne de réponse durable (état + suite)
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
    // Accusé durable : les dernières réponses avec l'état réel de la carte et la suite (ou l'échec à relancer).
    for (const r of reponses) sec.append(ligneReponse(r));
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
  let pending = null, filter = '', listening = null;
  const busy = new Set();
  function describe(c) {
    const q = c.question.trim(), a = c.aide || '';
    const gesture = c.genre === 'geste' || c.choices.some(x => /c[’']est fait/i.test(x.label)) || /peux-tu (?:créer les|reconnecter|rouvrir ta session|connecter|faire le geste)/i.test(q);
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
    const dateDue = /^\d{4}-\d\d-\d\d$/.test(c.echeance) ? c.echeance : '';
    const money = /€|\b(?:paiement|acompte|devis|facture|budget|encaisser|payer|remboursement|euros?)\b/i.test(q+' '+title+' '+why);
    const deadline = dateDue || /\b(?:avant le \d|aujourd’hui|aujourd'hui|demain|échéance|ce soir)\b/i.test(q);
    return {project, gesture, headline, why: why.length <= 240 ? why : '', steps, dateDue, money, deadline,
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
    box.append(el('span', 'Dans 4 s · ' + c.label), undo); card.after(box); card.inert = true;
    pending = {cancel, timer:setTimeout(async () => {
      if (!card.isConnected || card.closest('[hidden]') || document.hidden) return cancel();
      pending = null; box.remove(); card.inert = false; busy.add(card.dataset.set + '/' + card.dataset.item);
      try { await submit(); } finally { busy.clear(); }
    }, 4000)};
    undo.focus(); box.scrollIntoView({block:'nearest'});
  }
  function step(dir) {
    const list = [...document.querySelectorAll('#atoi-qcm article:not([hidden])')];
    const idx = list.indexOf(document.activeElement.closest('article'));
    const target = list[idx < 0 ? (dir > 0 ? 0 : list.length - 1) : (idx + dir + list.length) % list.length];
    target?.focus({preventScroll:true}); target?.scrollIntoView({block:'start'});
  }
  function focusCard(c, info) {
    if (c.mail) {
      c = {...c, aide:context(c)};
      info = {...info, headline:c.question.split(". J'envoie")[0], why:''};
    }
    const card = carteQuestion(c, true);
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
    const etat = el('span',null,'at-pick-etat'); etat.setAttribute('role','status');
    const reporter = btn('Reporter',()=>{
      when.min=tomorrow(); when.required=true;
      if (!when.reportValidity()) return;
      // Report daté côté serveur : la question quitte la liste, la pastille et les alertes jusqu'à cette date.
      defer(when.value);
    });
    const defer = async v => {
      reporter.disabled = true; etat.textContent='Enregistrement…';
      try {
        await api('/api/qcm/report', {set:c.set, item:c.id, date:v});
        qcm.items = (qcm.items || []).filter(x => !(x.set === c.set && x.id === c.id));
        if (typeof Notifs !== 'undefined' && Notifs.refresh) Notifs.refresh();
        render();
      } catch (e) { etat.textContent = (e.message || 'Report non enregistré.') + ' Réessaie.'; reporter.disabled = false; }
    };
    picker.append('Revoir à partir du',when,reporter,etat);
    foot.append(btn('Plus tard',()=>{picker.hidden=!picker.hidden;if(!picker.hidden)when.focus();}),
      btn('Suivante ↓',()=>step(1)));
    card.prepend(body); card.append(foot,picker); card.dataset.search=plain([c.titre,c.question,c.aide,...c.choices.map(x=>x.label)].join(' '));
    return card;
  }
  function inbox(root) {
    const bar=el('div',null,'at-bar'), search=el('input',null,'sv-search');
    search.type='search'; search.placeholder='Rechercher'; search.value=filter; search.setAttribute('aria-label','Rechercher dans les actions');
    const all=(qcm.items || []).map(c=>({c,info:describe(c)}));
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
    bar.append(search,history,settings);
    const main=el('div',null,'at-main');main.id='atoi-qcm';
    root.append(bar,help,hist,main);
    if(qcmMsg) main.append(el('p',qcmMsg,qcmMsgErr?'error':'at-ok'));
    if(lancements().some(d=>d.etat==='echec')) main.append(el('p','Un lancement a échoué. Voir l’historique.','error'));
    for(const error of [qcm.erreur,questions.erreur,data.gestes?.erreur,questions.brut]) if(error) main.append(el('p',error,'error'));
    const alerts=aCompleter(true); if(alerts?.childElementCount) main.append(alerts);
    const cards=all.slice().sort((a,b)=>a.info.rank-b.info.rank || (a.info.dateDue || 'z').localeCompare(b.info.dateDue || 'z')).map(x=>focusCard(x.c,x.info));
    main.append(...cards);
    {
      const ul=el('ul',null,'at-others');
      for(const q of questions.items || []) ul.append(question(q));
      const seen=new Set(all.map(x=>x.c.card));
      for(const group of data.gestes?.groupes || []) for(const g of group.gestes) if(!seen.has(g.id)) {
        const row=geste(g); row.prepend(el('strong','À faire · '+group.libelle)); ul.append(row);seen.add(g.id);
      }
      const projects=Object.values(data.domaines || {}).flatMap(x=>x.projets || []).filter(p=>p.carte?.attend_thibaud).map(p=>({...p.carte,quoi:p.prochaine?.action}));
      for(const d of [...(data.gestes?.decisions || []),...projects]) if(!seen.has(d.id)) { ul.append(decisionCarte(d));seen.add(d.id); }
      if(ul.childElementCount){main.append(ul);cards.push(...ul.children);}
      if(argent){const ag=argentEnAttente();if(ag) main.append(fold('Suivi financier · '+[(argent.relances || 0)+' relances', (argent.dossiers || 0)+' dossiers'].join(' · '), ag));}
    }
    const empty=el('div',null,'at-empty');main.append(empty);
    const apply=()=>{
      filter=search.value;
      for(const card of cards)card.hidden=!plain(card.dataset.search || card.textContent).includes(plain(filter.trim()));
      empty.hidden=cards.some(x=>!x.hidden) || !!main.querySelector('.error');
      empty.textContent=filter?'Aucun résultat':'✓  Aucune réponse en attente.';
    };
    search.oninput=apply;apply();
  }

  // Anciens reports locaux du navigateur (clés localStorage « atoi.<lot>/<item> » = date) : lus une fois et transmis
  // au serveur, sans jamais être modifiés ni supprimés. La source de vérité des reports est désormais le serveur
  // (qcm.py, reports.json) : la question sort de la liste, des compteurs, de la pastille et des alertes jusqu'au jour choisi.
  const reportsSync = (async () => {
    try {
      const envois = [];
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || '';
        const m = /^atoi\.([a-z0-9][a-z0-9_.-]{0,63})\/([a-z0-9][a-z0-9_.-]{0,63})$/.exec(k);
        const v = m ? String(localStorage.getItem(k) || '') : '';
        if (!m || !/^\d{4}-\d\d-\d\d$/.test(v) || v <= today()) continue;
        envois.push([m[1], m[2], v]);
      }
      for (const [set, item, date] of envois) {
        try {
          await fetch('/api/qcm/report', {method:'POST', headers:{'X-Gona':'1','Content-Type':'application/json'},
            body:JSON.stringify({set, item, date, sync:true})});
        } catch (e) { /* réessayé au prochain chargement ; la clé locale reste intacte */ }
      }
    } catch (e) { /* stockage indisponible : rien à transmettre */ }
  })();
  if (typeof window !== 'undefined') window.MCReportsSync = reportsSync;

  // Changement de jour : à l'échéance, une question encore en attente revient sans rechargement (liste et pastille).
  let jourVu = null, minuteurJour = null;
  const prochaineMinuit = () => {
    const d = new Date(), n = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, 0, 0, 2);
    return Math.max(1000, n - d);
  };
  function verifierJour() {
    const t = today();
    if (jourVu === null) { jourVu = t; return false; }
    if (jourVu === t) return false;
    jourVu = t;
    if (typeof Notifs !== 'undefined' && Notifs.refresh) {
      Notifs.refresh();
      setTimeout(() => { try { Notifs.refresh(); } catch (e) {} }, 20000);   // après l'expiration du cache serveur (15 s)
    }
    const page = $p('view-pdca');
    if (qcm && page && !page.hidden) {
      lireQcm().then(() => { if (data) render(); });
    }
    return true;
  }
  function planifierJour(delai) {
    if (minuteurJour) clearTimeout(minuteurJour);
    minuteurJour = setTimeout(() => { verifierJour(); planifierJour(); }, delai == null ? prochaineMinuit() : delai);
    return minuteurJour;
  }
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange',()=>{if(document.hidden){pending?.cancel();listening?.();}});
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)verifierJour();});
    document.addEventListener('notifs:changed',()=>verifierJour());
    document.addEventListener('DOMContentLoaded',()=>{
      planifierJour();
      const page = $p('view-pdca');
      if (page) new MutationObserver(()=>{if(page.hidden){pending?.cancel();listening?.();}}).observe(page,{attributes:true,attributeFilter:['hidden']});
    });
    document.addEventListener('keydown',e=>{
      if(!$p('view-pdca') || $p('view-pdca').hidden || !$p('pdca-root').classList.contains('at') || document.querySelector('dialog[open]') || e.ctrlKey || e.metaKey || e.altKey || e.isComposing)return;
      if(e.key==='Escape' && pending){e.preventDefault();pending.cancel();return;}
      if(e.target.closest('input,textarea,select,[contenteditable]') || pending)return;
      if(e.key==='/' || e.key==='?' || e.key==='j' || e.key==='k'){
        e.preventDefault();
        if(e.key==='/') $p('pdca-root').querySelector('input').focus();
        else if(e.key==='?') $p('pdca-root').querySelector('.at-bar button:last-child').click();
        else step(e.key==='j'?1:-1);
      }
    });
  }
  function render() {
    jourVu = today();
    const root=$p('pdca-root'); pending?.cancel(); listening?.();root.replaceChildren();
    const classic=stored('classic')==='1';root.classList.toggle('at',!classic);root.classList.toggle('sv',!classic);
    if(!classic) { inbox(root); return; }
    const top=el('div',null,'atoi-haut');top.append(btn('Nouvelle vue',()=>{store('classic','');render();}));
    for(const item of [argentEnAttente(),aToi(data.gestes),aCompleter(),aDecider(data.gestes)]) if(item)top.append(item);
    root.append(top);
  }

  async function load() {
    if (typeof window !== 'undefined' && window.MCReportsSync) await window.MCReportsSync.catch(() => {});
    const res = await fetch('/api/pdca').catch(() => null);
    const s = res?.ok ? await res.json().catch(()=>null) : null;
    data = s?.enabled ? s : {domaines:{},gestes:{erreur:'Suivi des gestes indisponible.'}};
    await Promise.all([lireQuestions(), lireQcm(), lireArgent()]);
    render();
  }
  return { dirtyMail, load, render, parseQuestions, _verifierJour: verifierJour, _planifierJour: planifierJour,
    _etatJour() { return {jourVu, minuteur: !!minuteurJour}; },
    _set(d, f, q, c, a) { data = d; questions = q === undefined ? questions : q; if (c !== undefined) qcm = c; if (a !== undefined) argent = a; } };
})();
if (typeof module !== "undefined") module.exports = PdcaUI;
