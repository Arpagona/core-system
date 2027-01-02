/* Onglet « Candidatures » : espace PRIVÉ de Thibaud. Rien n'est envoyé d'ici, jamais :
   « Brouillon » = message enregistré dans la boîte mail ; « Envoyé » et « Déposé » = Thibaud l'atteste lui-même (confirmation). */
// Tableau de suivi générique : « Candidatures » (emploi) et « Freelance » (missions) partagent ce code ; seule la configuration change.
const makeBoard = (cfg) => {
  const $c = (id) => document.getElementById(id);
  const el = (tag, text, cls, attrs) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (cls) e.className = cls;
    if (attrs) for (const k of Object.keys(attrs)) e.setAttribute(k, attrs[k]);
    return e;
  };
  const H = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1" };
  const KEY = cfg.key;
  const CANAL = { portail: "Portail", mail: "Mail", formulaire: "Formulaire", approche: "Approche directe", inconnu: "Canal à préciser" };
  let pendingOk = null, data = null, f = { statut: "tous", q: "", ville: "", tri: "adequation", flux: "", tt: "" }, fiche = null, message = "", brouillon = null, seq = 0;
  try { Object.assign(f, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}

  // api() de l'application masque le corps des erreurs : on a besoin de la fiche courante lors d'un conflit (409).
  async function call(path, body) {
    let res;
    try { res = await fetch(path, body === undefined ? { headers: { "X-Gona": "1" } } : { method: "POST", headers: H, body: JSON.stringify(body) }); }
    catch (e) { throw Object.assign(new Error("Serveur injoignable"), { status: 0 }); }
    const j = await res.json().catch(() => ({}));
    if (res.status === 401 && typeof show === "function") show("login");
    if (!res.ok) throw Object.assign(new Error(j.error || "Erreur " + res.status), { status: res.status, body: j });
    return j;
  }
  const fd = (ts, h) => {
    if (!ts) return "—";
    const d = new Date(ts * 1000);
    return d.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit", year: "numeric" }) + (h ? " " + d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "");
  };
  const iso = (ts) => (ts ? new Date(ts * 1000).toLocaleDateString("sv-SE") : "");
  const btn = (label, fn, cls) => { const b = el("button", label, "btn " + (cls || "ghost")); b.type = "button"; b.addEventListener("click", () => fn(b)); return b; };
  const field = (label, input) => { const l = el("label", null, "cp-field"); l.append(el("span", label), input); return l; };
  const inp = (v, type, extra) => { const i = el("input"); i.type = type || "text"; i.value = v == null ? "" : v; if (extra) for (const k in extra) i.setAttribute(k, extra[k]); return i; };
  const say = (t, ok) => { message = t ? { t, ok: !!ok } : ""; const m = $c(cfg.id + "-msg"); if (m) { m.textContent = t || ""; m.className = ok ? "cp-ok" : "cp-msg"; } };

  async function load(keep) {
    const n = ++seq;
    try {
      const d = await call(cfg.api);
      if (n !== seq) return;
      data = d; if (!keep) message = "";
    } catch (e) { data = null; message = { t: e.status === 403 || e.status === 404 ? "Cet onglet est privé." : e.message }; }
    render();
  }

  const FILTRES = cfg.filtres;
  const match = (d) => {
    if (f.statut === "relance" && !d.relance_echue) return false;
    if (f.statut === "clos" && !["refus", "abandon"].includes(d.statut)) return false;
    if (!["tous", "relance", "clos"].includes(f.statut) && d.statut !== f.statut) return false;
    if (f.statut === "tous" && ["refus", "abandon"].includes(d.statut) && !f.q) return false;
    if (f.ville && (d.ville || "").toLowerCase().indexOf(f.ville.toLowerCase()) < 0) return false;
    if (cfg.extra && f.flux && d.flux !== f.flux) return false;
    if (cfg.extra && f.tt && (d.teletravail || "") !== f.tt) return false;
    const q = f.q.trim().toLowerCase();
    return !q || [d.entreprise, d.poste, d.ville, d.prochaine_action, d.contrat].concat((cfg.recherche || []).map((k) => d[k])).join(" ").toLowerCase().includes(q);
  };
  const save = () => { try { localStorage.setItem(KEY, JSON.stringify(f)); } catch (e) {} };

  function render() {
    const root = $c(cfg.id + "-root");
    if (!root) return;
    root.replaceChildren();
    const msg = el("p", message ? message.t : "", message && message.ok ? "cp-ok" : "cp-msg"); msg.id = cfg.id + "-msg"; msg.setAttribute("role", "status");
    if (!data) { root.append(msg); return; }
    const k = data.compteurs;
    root.append(el("p", "Un brouillon reste un brouillon tant que tu n'as pas toi-même envoyé ou déposé.", "hint cand-rule"));
    const kp = el("div", null, "cp-kpis");
    for (const [t, v, s, u] of cfg.kpis(k)) {
      const c = el("div", null, "cp-kpi"); if (u) c.dataset.urgence = u;
      c.append(el("p", t, "cp-kpi-t"), el("p", String(v), "cp-kpi-v"), el("p", s, "cp-kpi-s")); kp.append(c);
    }
    root.append(kp);
    if (cfg.extra && data.source) {
      const so = el("p", data.source.configuree ? "Source unique : " + data.source.nom + (data.source.maj ? " · lue le " + fd(data.source.maj, true) : "") : "Source cockpit absente sur cette installation.", "hint cand-source");
      root.append(so);
      if ((data.source.problemes || []).length) root.append(el("p", "À corriger dans la source : " + data.source.problemes.join(" · "), "cp-msg"));
    }
    if (data.prochaines.length) {
      const box = el("div", null, "cp-relances"); box.append(el("h3", "Prochaines actions"));
      for (const p of data.prochaines) {
        const r = el("div", null, "cp-rel"); if (p.echue) r.dataset.urgence = "rouge";
        r.append(el("span", fd(p.date), "cp-chip"), el("span", p.entreprise + " — " + (p.action || (p.echue ? "Relance à préparer" : "")), "cp-rel-t"),
          btn("Ouvrir", () => open(p.id)));
        box.append(r);
      }
      root.append(box);
    }
    const tools = el("div", null, "cp-tools");
    const q = inp(f.q, "search", { placeholder: "Entreprise, poste, ville…", "aria-label": "Rechercher", id: cfg.id + "-q" });
    q.addEventListener("input", () => { f.q = q.value; save(); list(); });
    const v = inp(f.ville, "search", { placeholder: "Ville", "aria-label": "Filtrer par ville", list: cfg.id + "-villes" });
    v.addEventListener("input", () => { f.ville = v.value; save(); list(); });
    const dl = el("datalist"); dl.id = cfg.id + "-villes";
    for (const x of [...new Set(data.dossiers.map((d) => d.ville).filter(Boolean))].sort()) dl.append(el("option", x));
    const tri = el("select"); tri.setAttribute("aria-label", "Trier");
    for (const [a, b] of [["adequation", "Adéquation"], ["entreprise", "Entreprise"], ["action", "Prochaine action"], ["maj", "Dernière activité"]]) { const o = el("option", b); o.value = a; tri.append(o); }
    tri.value = f.tri; tri.addEventListener("change", () => { f.tri = tri.value; save(); list(); });
    tools.append(q, v, dl);
    if (cfg.extra) {
      const sel = (label, key, opts) => { const x = el("select"); x.setAttribute("aria-label", label); for (const [a, b] of opts) { const o = el("option", b); o.value = a; x.append(o); } x.value = f[key] || ""; x.addEventListener("change", () => { f[key] = x.value; save(); list(); }); return x; };
      tools.append(sel("Filtrer par type", "flux", [["", "Missions et clients"], ["mission", "Missions"], ["client", "Clients ciblés"]]),
        sel("Filtrer par télétravail", "tt", [["", "Tout lieu"], ["remote", "Remote"], ["hybride", "Hybride"], ["sur site", "Sur site"]]));
    }
    tools.append(tri, btn(cfg.newLabel, create, "ghost"), btn(cfg.importLabel, importer, "ghost"));
    root.append(tools);
    const chips = el("div", null, "report-filters"); chips.setAttribute("role", "group"); chips.setAttribute("aria-label", "Filtrer par statut");
    for (const [id, label] of FILTRES) {
      const n = id === "tous" ? k.total : id === "relance" ? k.relances_echues : id === "clos" ? k.refus + k.abandon : k[id];
      const c = el("button", label + " · " + n, "chip" + (f.statut === id ? " on" : "")); c.type = "button"; c.setAttribute("aria-pressed", f.statut === id ? "true" : "false");
      c.addEventListener("click", () => { f.statut = id; save(); render(); }); chips.append(c);
    }
    root.append(chips, msg);
    const l = el("div", null, cfg.id + "-list"); l.id = cfg.id + "-list"; root.append(l);
    list();
  }

  function list() {
    const l = $c(cfg.id + "-list");
    if (!l) return;
    l.replaceChildren();
    const rows = data.dossiers.filter(match);
    const cmp = { adequation: (a, b) => (b.adequation || 0) - (a.adequation || 0), entreprise: (a, b) => a.entreprise.localeCompare(b.entreprise, "fr"),
      action: (a, b) => (a.prochaine_date || a.relance_prevue_le || 9e12) - (b.prochaine_date || b.relance_prevue_le || 9e12), maj: (a, b) => b.maj - a.maj }[f.tri];
    rows.sort(cmp);
    if (!rows.length) { l.append(el("p", data.compteurs.total ? "Aucun dossier avec ces filtres." : cfg.vide, "cp-rien")); return; }
    for (const d of rows) {
      const c = el("article", null, "card cand-card"); c.dataset.statut = d.statut; c.dataset.id = d.id;
      const top = el("div", null, "cand-top");
      top.append(el("strong", d.entreprise, "cand-ent"), el("span", d.statut_libelle, "cand-st"));
      const b = el("button", d.poste, "cand-poste"); b.type = "button"; b.addEventListener("click", () => open(d.id));
      const meta = cfg.meta(d, CANAL);
      c.append(top, b, el("p", meta, "hint"));
      if (d.prochaine_action) c.append(el("p", "→ " + d.prochaine_action + (d.prochaine_date ? " (" + fd(d.prochaine_date) + ")" : ""), "cand-next"));
      if (d.relance_echue) c.append(el("p", "Relance échue depuis le " + fd(d.relance_prevue_le), "cp-msg"));
      const a = el("div", null, "cp-actions");
      a.append(btn("Ouvrir la fiche", () => open(d.id), "primary"));
      if (d.lien) { const lk = el("a", "Offre ↗", "btn ghost", { href: d.lien, target: "_blank", rel: "noopener noreferrer" }); a.append(lk); }
      c.append(a); l.append(c);
    }
  }

  async function importer(b) {
    b.disabled = true;
    try { const r = await call(cfg.api + "/importer", {}); say("Import : " + r.crees + " nouveau(x), " + r.mis_a_jour + " mis à jour, " + r.inchanges + " inchangé(s). Tes modifications sont conservées." + ((r.problemes || []).length ? " À corriger dans la source : " + r.problemes.join(" · ") : ""), true); await load(true); }
    catch (e) { say(e.message); } finally { b.disabled = false; }
  }

  function create() {
    const dlg = $c(cfg.id + "-dialog"); dlg.replaceChildren();
    const form = el("div", null, "cp-form");
    const e = inp("", "text", { maxlength: 200 }), p = inp("", "text", { maxlength: 300 }), vi = inp(), li = inp("", "url", { placeholder: "https://…" });
    form.append(field("Entreprise", e), field(cfg.posteLabel, p), field("Ville", vi), field("Lien de l'offre", li));
    let tj = null, fx = null;
    if (cfg.extra) {
      fx = el("select"); for (const [a, b] of [["mission", "Mission"], ["client", "Client ciblé"]]) { const o = el("option", b); o.value = a; fx.append(o); }
      tj = inp("", "text", { maxlength: 200, placeholder: "ex. 600–650 €/j HT" });
      form.append(field("Type", fx), field("TJM", tj));
    }
    const err = el("p", "", "cp-msg");
    dlg.append(head(cfg.newTitle), form, err, el("div", null, "cp-actions"));
    dlg.lastChild.append(btn("Créer", async () => {
      try { const r = await call(cfg.api, Object.assign({ entreprise: e.value, poste: p.value, ville: vi.value, lien: li.value }, tj ? { flux: fx.value, tjm: tj.value } : {})); await load(true); show(r); }
      catch (x) { err.textContent = x.message; }
    }, "primary"), btn("Annuler", () => dlg.close()));
    if (!dlg.open) dlg.showModal();
  }
  const head = (t) => { const h = el("div", null, "cp-dlg-h"); h.append(el("h3", t), btn("Fermer", () => $c(cfg.id + "-dialog").close())); return h; };

  async function open(id) {
    try { show(await call(cfg.api + "/" + id)); } catch (e) { say(e.message); }
  }

  async function show(fc) {
    fiche = fc; brouillon = null;
    const dlg = $c(cfg.id + "-dialog");
    if (!dlg.open) dlg.showModal();
    await drawFiche();
    if (fc.brouillons.some((b) => b.genre === "candidature" && b.etat === "ouvert")) loadBrouillon("candidature");
  }

  async function drawFiche(note) {
    const dlg = $c(cfg.id + "-dialog"), d = fiche;
    const keepScroll = dlg.scrollTop;
    dlg.replaceChildren();
    dlg.append(head(d.entreprise + " — " + d.poste));
    const top = el("div", null, "cp-detail-top");
    top.append(el("span", d.statut_libelle, "cand-st"), el("span", "rev. " + d.rev, "hint"));
    if (d.statut === "brouillon") top.append(el("span", "Non envoyé : brouillon seulement", "hint"));
    dlg.append(top);
    const out = el("p", note ? note.t : "", note && note.ok ? "cp-ok" : "cp-msg"); out.id = cfg.id + "-fmsg"; out.setAttribute("role", "status"); dlg.append(out);

    // Offre & suivi
    const form = el("div", null, "cp-form"), I = {};
    I.entreprise = inp(d.entreprise); I.poste = inp(d.poste); I.ville = inp(d.ville); I.contrat = inp(d.contrat); I.lien = inp(d.lien, "url"); I.ref = inp(d.ref);
    if (cfg.extra) {
      I.tjm = inp(d.tjm, "text", { placeholder: "ex. 600–650 €/j HT" }); I.duree = inp(d.duree, "text", { placeholder: "ex. 6 mois" });
      I.teletravail = el("select"); for (const [a, b] of [["", "Inconnu"], ["remote", "Remote"], ["hybride", "Hybride"], ["sur site", "Sur site"]]) { const o = el("option", b); o.value = a; I.teletravail.append(o); }
      I.teletravail.value = d.teletravail || "";
      I.demarrage = inp(d.demarrage, "text", { placeholder: "ex. 30/12/2026" }); I.intermediaire = inp(d.intermediaire, "text", { placeholder: "ESN, portage, plateforme" });
      I.flux = el("select"); for (const [a, b] of [["mission", "Mission"], ["client", "Client ciblé"]]) { const o = el("option", b); o.value = a; I.flux.append(o); } I.flux.value = d.flux || "mission";
    }
    I.contact_nom = inp(d.contact_nom); I.contact_email = inp(d.contact_email, "email", { placeholder: "Aucune adresse connue — rien n'est inventé" });
    I.canal = el("select"); for (const k in CANAL) { const o = el("option", CANAL[k]); o.value = k; I.canal.append(o); } I.canal.value = d.canal;
    I.prochaine_action = inp(d.prochaine_action); I.prochaine_date = inp(iso(d.prochaine_date), "date");
    I.relance_prevue_le = inp(iso(d.relance_prevue_le), "date"); I.entretien_le = inp(iso(d.entretien_le), "date"); I.reponse_le = inp(iso(d.reponse_le), "date");
    const L = { entreprise: "Entreprise", poste: "Poste", ville: "Ville", contrat: "Contrat", lien: "Lien de l'offre", ref: "Référence", contact_nom: "Contact", contact_email: "Adresse du contact",
      canal: "Canal", prochaine_action: "Prochaine action", prochaine_date: "Pour le", relance_prevue_le: "Relance prévue le", entretien_le: "Entretien le", reponse_le: "Réponse reçue le" };
    Object.assign(L, cfg.labels || {});
    for (const k in I) form.append(field(L[k], I[k]));
    const notes = el("textarea"); notes.rows = 3; notes.value = d.notes || ""; notes.setAttribute("aria-label", "Notes");
    dlg.append(el("h4", cfg.suiviTitle), form, field("Notes", notes));
    if (d.notes_import) dlg.append(el("p", "Source : " + d.notes_import, "hint"));
    const acts = el("div", null, "cp-actions");
    acts.append(btn("Enregistrer la fiche", async (b) => {
      const ch = {};
      for (const k in I) { const v = I[k].value.trim(); const old = k.endsWith("_le") || k === "prochaine_date" ? iso(d[k]) : (d[k] || (k === "flux" ? "mission" : "")); if (v !== old) ch[k] = v; }
      if ((notes.value || "") !== (d.notes || "")) ch.notes = notes.value;
      if (!Object.keys(ch).length) return drawFiche({ t: "Rien à enregistrer." });
      b.disabled = true;
      try { fiche = await call(cfg.api + "/" + d.id, { rev: d.rev, champs: ch }); await load(true); drawFiche({ t: "Fiche enregistrée.", ok: true }); }
      catch (e) { conflict(e); } finally { b.disabled = false; }
    }, "primary"));
    if (d.lien) acts.append(el("a", "Ouvrir l'offre ↗", "btn ghost", { href: d.lien, target: "_blank", rel: "noopener noreferrer" }));
    let pre0 = null;
    if (cfg.dossier && d.dossier_fichier) {
      const pre = el("pre", "", "cand-dossier"); pre.hidden = true; pre.tabIndex = 0; pre.setAttribute("aria-label", "Dossier de la piste");
      acts.append(btn("Lire le dossier", async (b) => {
        if (!pre.hidden) { pre.hidden = true; b.textContent = "Lire le dossier"; return; }
        try { const r = await call(cfg.api + "/" + d.id + "/dossier"); pre.textContent = r.texte + (r.tronque ? "\n[…suite tronquée]" : ""); pre.hidden = false; b.textContent = "Masquer le dossier"; }
        catch (e) { drawFiche({ t: e.message }); }
      }));
      pre0 = pre;
    } else if (d.dossier_fichier) acts.append(btn("Ouvrir le dossier local", async () => { try { await call(cfg.api + "/" + d.id + "/ouvrir", {}); drawFiche({ t: "Dossier ouvert sur le poste.", ok: true }); } catch (e) { drawFiche({ t: e.message }); } }));
    dlg.append(acts);
    if (pre0) dlg.append(pre0);

    // État : attestation humaine
    dlg.append(el("h4", cfg.etatTitle));
    const etat = el("div", null, "cp-actions");
    const act = (label, action, conf, txt) => btn(label, async () => {
      if (conf && !window.confirm(txt)) return;
      try { fiche = await call(cfg.api + "/" + d.id + "/etat", { rev: d.rev, action, confirme: conf ? true : undefined }); await load(true); drawFiche({ t: "État mis à jour.", ok: true }); }
      catch (e) { conflict(e); }
    });
    cfg.etat(d, act, etat);
    dlg.append(etat);
    dlg.append(el("p", "Envoyé : " + fd(d.envoye_le) + " · Déposé : " + fd(d.depose_le) + " · Dernière relance : " + fd(d.derniere_relance_le), "hint"));

    // CV
    dlg.append(el("h4", cfg.cvTitle));
    const cvBox = el("div", null, "cp-form"), sel = el("select"); sel.setAttribute("aria-label", "CV");
    const none = el("option", "— choisir un CV —"); none.value = ""; sel.append(none);
    let cat = [];
    try { cat = (await call(cfg.api + "/cv")).cv; } catch (e) {}
    for (const c of cat) { const o = el("option", c.nom + " (" + Math.round(c.taille / 1024) + " Ko)"); o.value = c.key; sel.append(o); }
    sel.value = d.cv_key || "";
    cvBox.append(field("CV de cette " + cfg.sing, sel));
    const up = inp("", "file", { accept: "application/pdf", "aria-label": "Ajouter un CV PDF" });
    up.addEventListener("change", async () => {
      const file = up.files[0]; if (!file) return;
      const buf = new Uint8Array(await file.arrayBuffer()); let s = ""; for (let i = 0; i < buf.length; i += 8192) s += String.fromCharCode.apply(null, buf.subarray(i, i + 8192));
      try { const r = await call(cfg.api + "/cv", { nom: file.name, donnees: btoa(s) }); fiche = await call(cfg.api + "/" + d.id, { rev: d.rev, champs: { cv_key: r.key } }); drawFiche({ t: "CV ajouté et choisi : " + r.nom + ". Enregistre le brouillon pour le joindre.", ok: true }); }
      catch (e) { conflict(e); }
    });
    cvBox.append(field("Ajouter un autre CV (PDF, 5 Mo max)", up));
    dlg.append(cvBox);
    const cva = el("div", null, "cp-actions");
    if (d.cv && !d.cv.absent) cva.append(el("a", "Prévisualiser le CV ↗", "btn ghost", { href: cfg.api + "/cv/" + d.cv.key, target: "_blank", rel: "noopener" }));
    cva.append(btn("Utiliser ce CV", async () => {
      if (!sel.value) return drawFiche({ t: "Choisis un CV." });
      try { fiche = await call(cfg.api + "/" + d.id, { rev: d.rev, champs: { cv_key: sel.value } }); await load(true); drawFiche({ t: "CV choisi. Pour la pièce jointe réelle, enregistre le brouillon.", ok: true }); } catch (e) { conflict(e); }
    }));
    dlg.append(cva);

    // Brouillon
    dlg.append(el("h4", cfg.broTitle), (() => { const s = el("div"); s.id = cfg.id + "-bro"; return s; })());
    drawBrouillon("candidature");

    // Relance
    dlg.append(el("h4", "Relance"));
    const rel = el("div", null, "cp-actions");
    const rb = btn("Relancer", async (b) => {
      b.disabled = true;
      try {
        const r = await call(cfg.api + "/" + d.id + "/relancer", {}); fiche = r.fiche; await load(true);
        await drawFiche({ t: r.deja ? "Un brouillon de relance existe déjà : le voici, sans doublon." : "Brouillon de relance préparé. Rien n'est envoyé.", ok: true });
        await loadBrouillon("relance");
        $c(cfg.id + "-bro-relance")?.scrollIntoView({ block: "nearest" });
      } catch (e) { drawFiche({ t: e.message }); }
    }, "primary");
    rb.disabled = !d.peut_relancer; rel.append(rb);
    if (!d.peut_relancer) rel.append(el("span", d.raison_relance, "hint"));
    dlg.append(rel);
    const rs = el("div"); rs.id = cfg.id + "-bro-relance"; dlg.append(rs);
    if (d.brouillons.some((b) => b.genre === "relance" && b.etat === "ouvert")) loadBrouillon("relance");

    // Historique
    dlg.append(el("h4", "Historique"));
    const ul = el("ul", null, "cp-pays");
    for (const h of d.historique) ul.append(el("li", fd(h.ts, true) + " — " + h.texte));
    dlg.append(ul);
    dlg.scrollTop = keepScroll;
  }

  function conflict(e) {
    if (e.status === 409 && e.body && e.body.courant) { fiche = e.body.courant; return drawFiche({ t: e.message + " Fiche rechargée avec l'état actuel." }); }
    return drawFiche({ t: e.message });
  }

  async function loadBrouillon(genre) {
    try { const v = await call(cfg.api + "/" + fiche.id + "/brouillon?genre=" + genre); brouillon = brouillon || {}; brouillon[genre] = v; drawBrouillon(genre); }
    catch (e) { const t = $c(genre === "relance" ? cfg.id + "-bro-relance" : cfg.id + "-bro"); if (t) t.replaceChildren(el("p", e.message, "cp-msg")); }
  }

  function drawBrouillon(genre) {
    const host = $c(genre === "relance" ? cfg.id + "-bro-relance" : cfg.id + "-bro");
    if (!host) return;
    host.replaceChildren();
    const d = fiche, v = brouillon && brouillon[genre];
    if (!v) {
      if (genre === "relance") return;
      if (!v) {
        host.append(el("p", d.contact_email ? "Aucun brouillon enregistré dans la boîte." : "Aucune adresse de contact connue : rien n'est inventé. Ouvre l'offre pour le portail, ou saisis l'adresse du contact ci-dessus.", "hint"));
        if (d.contact_email) host.append(btn("Préparer le brouillon dans la boîte", () => { brouillon = brouillon || {}; brouillon[genre] = Object.assign({ existe: false }, { defaut: undefined }); prefill(genre); }, "primary"));
        else host.append(btn("Préparer quand même (saisir l'adresse)", () => prefill(genre)));
      }
      return;
    }
    if (v.introuvable) host.append(el("p", v.raison, "cp-msg"));
    const hdr = el("p", genre === "relance" ? "Relance — " : "", "hint");
    hdr.textContent += v.local ? "Texte local (aucune adresse connue) : non enregistré dans une boîte mail." : "Enregistré dans la boîte « " + (v.boite || "") + " » (dossier Brouillons) — non envoyé.";
    host.append(hdr);
    const to = inp(v.a || d.contact_email || "", "email", { multiple: "multiple", placeholder: "destinataire@…" });
    if (v.local) to.value = d.contact_email || "";
    const subj = inp(v.objet != null ? v.objet : (v.defaut || {}).objet || "");
    const body = el("textarea"); body.rows = 12; body.value = v.corps != null ? v.corps : (v.defaut || {}).corps || ""; body.setAttribute("aria-label", "Corps du message");
    host.append(field("À", to), field("Objet", subj), field("Message", body));
    if (genre === "candidature") {
      const pj = el("div", null, "cand-pj");
      pj.append(el("strong", "Pièces jointes réelles du brouillon : "));
      if (v.pieces && v.pieces.length) v.pieces.forEach((p, i) => {
        const a = el("a", p.nom + " (" + Math.round(p.taille / 1024) + " Ko" + (p.cv ? ", CV" : "") + ")", "chip", { href: cfg.api + "/" + d.id + "/piece?n=" + i, target: "_blank", rel: "noopener" });
        pj.append(a);
      });
      else pj.append(el("span", cfg.cvRequis === false ? "aucune pièce jointe (CV facultatif : choisis-le plus haut si tu veux le joindre)" : "aucune — choisis un CV puis enregistre", "hint"));
      host.append(pj);
    }
    const out = el("p", "", "cp-ok"); out.setAttribute("role", "status");
    const bar = el("div", null, "cp-actions");
    bar.append(btn(v.local ? "Enregistrer le texte" : "Enregistrer dans la boîte", async (b) => {
      b.disabled = true;
      try {
        let r;
        if (v.local) { await call(cfg.api + "/" + d.id + "/brouillon", { local: true, genre, objet: subj.value, corps: body.value }); r = null; }
        else r = await call(cfg.api + "/" + d.id + "/brouillon", { rev: genre === "candidature" ? d.rev : undefined, genre, a: to.value, objet: subj.value, corps: body.value, cv_key: genre === "candidature" ? d.cv_key : undefined, etag: v.etag });
        if (r) { fiche = r.fiche; brouillon[genre] = r.vue; }
        await load(true);
        pendingOk = { genre, t: v.local ? "Texte enregistré. Non envoyé." : "Enregistré et relu dans la boîte : objet, destinataire, corps et pièce jointe vérifiés. Non envoyé." };
        if (v.local) await loadBrouillon(genre); else await drawFiche();
      } catch (e) {
        if (e.status === 409 && e.body && e.body.courant && !e.body.courant.dossier) { brouillon[genre] = Object.assign({}, v, e.body.courant, { existe: true }); drawBrouillon(genre); const o = host.querySelector("p[role=status]"); if (o) { o.className = "cp-msg"; o.textContent = e.message; } }
        else if (e.status === 409 && e.body && e.body.courant) { fiche = e.body.courant; drawFiche({ t: e.message }); }
        else { out.className = "cp-msg"; out.textContent = e.message; }
      } finally { b.disabled = false; }
    }, "primary"));
    if (!v.local && v.existe) bar.append(btn("Rouvrir depuis la boîte", () => loadBrouillon(genre)));
    if (genre === "relance" && v.existe !== false) bar.append(btn("J'ai envoyé cette relance", async () => {
      if (!window.confirm("Confirmer que TU as réellement envoyé cette relance ? GONA n'envoie jamais rien.")) return;
      try { fiche = await call(cfg.api + "/" + d.id + "/relance-faite", { rev: fiche.rev, confirme: true }); brouillon.relance = null; await load(true); drawFiche({ t: "Relance enregistrée comme envoyée par toi.", ok: true }); } catch (e) { conflict(e); }
    }));
    if (v.existe) bar.append(btn("Détacher du suivi", async () => { try { fiche = await call(cfg.api + "/" + d.id + "/brouillon", { op: "detacher", genre }); brouillon[genre] = null; await load(true); drawFiche({ t: "Détaché du suivi. Le message reste dans la boîte.", ok: true }); } catch (e) { conflict(e); } }));
    host.append(bar, out);
    if (pendingOk && pendingOk.genre === genre) { out.textContent = pendingOk.t; pendingOk = null; }
  }

  function prefill(genre) {
    brouillon = brouillon || {};
    call(cfg.api + "/" + fiche.id + "/brouillon?genre=" + genre).then((v) => { brouillon[genre] = Object.assign({}, v, { existe: false, a: fiche.contact_email || "", objet: v.defaut.objet, corps: v.defaut.corps }); drawBrouillon(genre); }).catch((e) => say(e.message));
  }

  return { load, render, _f: f };
};

const CFG_CAND = {
  id: "cand", api: "/api/candidatures", key: "arpagona.candidatures.filtres", sing: "candidature", extra: false, cvRequis: true,
  newTitle: "Nouvelle candidature", newLabel: "+ Nouvelle", importLabel: "Importer les dossiers", posteLabel: "Poste",
  vide: "Aucun dossier. Importe les dossiers existants ou crée-en un.", suiviTitle: "Offre, contact, suivi", etatTitle: "État de la candidature",
  cvTitle: "CV joint", broTitle: "Brouillon de candidature",
  filtres: [["tous", "Tous"], ["pret", "Prêts, non envoyés"], ["brouillon", "Brouillon mail"], ["a_etudier", "À étudier"], ["depose", "Déposés"], ["envoye", "Envoyés"], ["reponse", "Réponses"], ["entretien", "Entretiens"], ["relance", "À relancer"], ["clos", "Clos"]],
  kpis: (k) => [["Dossiers", k.total, "suivis", ""], ["Prêts, non envoyés", k.non_envoyes, "à décider ou envoyer", k.non_envoyes ? "orange" : ""],
    ["En cours", k.en_cours, "déposés, envoyés, réponses, entretiens", ""], ["À relancer", k.relances_echues, "relance échue", k.relances_echues ? "rouge" : "vert"],
    ["Entretiens", k.entretien, "prévus", ""]],
  meta: (d, CANAL) => [d.ville, d.contrat, CANAL[d.canal], d.adequation ? "adéquation " + d.adequation + "/5" : null].filter(Boolean).join(" · "),
  etat: (d, act, etat) => {
    if (!["envoye", "depose", "reponse", "entretien", "refus", "abandon"].includes(d.statut)) {
      etat.append(act("J'ai envoyé le mail", "envoi_confirme", true, "Confirmer que TU as réellement envoyé ce mail ? GONA n'envoie jamais rien."),
        act("J'ai déposé sur le portail", "depot_confirme", true, "Confirmer que TU as réellement déposé la candidature sur le portail ?"));
    }
    if (["envoye", "depose"].includes(d.statut)) etat.append(act("Réponse reçue", "reponse"), act("Entretien fixé", "entretien"));
    if (!["refus", "abandon"].includes(d.statut)) etat.append(act("Refus", "refus"), act("Abandonner", "abandon", true, "Abandonner cette candidature ? Elle reste consultable dans « Clos »."));
    else etat.append(act("Rouvrir", "reouvrir"));
  },
};
const Cand = makeBoard(CFG_CAND);
