"use strict";
/* Mode démo Laura « Écrin de Nuances » : une couche par-dessus Agent Core, pas une autre application.
   Principes (voir docs/DEMO-LAURA.md) :
   - Données 100 % fictives, fournies par /api/demo/laura/* (moteur demo_laura.py). Rien d'envoyé, rien d'écrit dans les données réelles.
   - Pendant la démo, tout appel réseau hors /api/demo/laura/*, /api/me, /api/logout, /api/login et /api/health est refusé ici,
     avant même de quitter le navigateur : aucune donnée réelle n'est lue ni affichée.
   - Un écran = une fonction de rendu. Le texte passe toujours par textContent (jamais innerHTML). */
const DemoLaura = (() => {
  const API = "/api/demo/laura/";
  const realFetch = window.fetch.bind(window);
  const ALLOWED = [/^\/api\/demo\/laura\//, /^\/api\/me$/, /^\/api\/logout$/, /^\/api\/login$/, /^\/api\/health$/];
  const NBSP = "\u00a0";
  let on = false, available = false, state = null, current = "briefing", cache = {}, chatLog = [], timer = null;
  const net = { allowed: 0, blocked: 0, urls: [] };

  // --- garde-fou réseau ------------------------------------------------------------------------------
  window.fetch = function (input, init) {
    if (!on) return realFetch(input, init);
    let url;
    try { url = new URL(typeof input === "string" ? input : input.url, location.href); } catch (e) { url = null; }
    const permis = url && url.origin === location.origin && ALLOWED.some(r => r.test(url.pathname));
    if (permis) { net.allowed++; return realFetch(input, init); }
    net.blocked++; net.urls.push((url ? url.pathname : String(input)).slice(0, 80)); if (net.urls.length > 50) net.urls.shift();
    return Promise.resolve(new Response(JSON.stringify({ error: "Mode démo : appel réel refusé" }), { status: 403, headers: { "Content-Type": "application/json" } }));
  };
  if (typeof navigator !== "undefined" && navigator.sendBeacon) {
    const beacon = navigator.sendBeacon.bind(navigator);
    navigator.sendBeacon = (...a) => { if (on) { net.blocked++; return false; } return beacon(...a); };
  }

  // --- petits outils d'affichage -----------------------------------------------------------------------
  const nb = (s) => String(s).replace(/ ([:;?!»€%])/g, NBSP + "$1").replace(/« /g, "«" + NBSP);
  const el = (tag, text, cls, attrs) => {
    const e = document.createElement(tag);
    if (text != null) e.textContent = nb(text);
    if (cls) e.className = cls;
    if (attrs) for (const k of Object.keys(attrs)) e.setAttribute(k, attrs[k]);
    return e;
  };
  const add = (parent, ...kids) => { for (const k of kids) if (k != null) parent.append(k); return parent; };
  const eur = (v) => (v == null ? "—" : Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" }).replace("-", "−"));
  const CATS = { a_classer: "À classer", apport_exploitant: "Apport de l’exploitante", assurance: "Assurance", comptable: "Expert-comptable", consommables: "Consommables de service", cotisations_sociales: "Cotisations sociales (URSSAF)",
    energie: "Énergie", frais_bancaires: "Frais bancaires", immobilisation: "Immobilisation", logiciel_planity: "Logiciel Planity", loyer: "Loyer", petit_materiel: "Petit matériel", prelevement_exploitant: "Prélèvement de l’exploitante",
    produits_capillaires: "Produits capillaires", remboursement_pret: "Remboursement de prêt", telecom: "Téléphone et internet", ventes_cb: "Ventes par carte", ventes_cheques: "Ventes par chèque", ventes_especes: "Ventes en espèces" };
  const FAMILLES = { balayage: "Balayage", botox: "Soin botox", boucles: "Boucles", boucles_soin: "Boucles et soin", brushing: "Brushing", brushing_soin: "Brushing et soin", coaching: "Coaching", couleur: "Couleur", coupe_brush: "Coupe et brushing",
    coupe_brush_soin: "Coupe, brushing et soin", enfant: "Enfant", homme: "Homme", homme_long: "Homme, cheveux longs", hydraplex: "Hydraplex", lissage: "Lissage", patine: "Patine", supplement_balayage: "Supplément balayage" };
  const cat = (s) => CATS[s] || (s ? s.replace(/_/g, " ") : "—");
  const num = (v, d = 0) => Number(v).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const day = (iso) => (iso ? new Date(iso + "T12:00:00") : null);
  const fdate = (iso) => (iso ? iso.split("-").reverse().join("/") : "—");
  const fjour = (iso) => { const d = day(iso); return d ? d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }) : "—"; };
  const fcourt = (iso) => { const d = day(iso); return d ? d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" }) : "—"; };
  const fmois = (m) => { const d = new Date(m + "-15T12:00:00"); const s = d.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }); return s.charAt(0).toUpperCase() + s.slice(1); };
  const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
  const MODES = { CB: "Carte bancaire", especes: "Espèces", cheque: "Chèque", virement: "Virement", prlv: "Prélèvement" };
  const mode = (m) => MODES[m] || m || "—";
  const $d = (id) => document.getElementById(id);
  const btn = (label, fn, cls) => { const b = el("button", label, "btn " + (cls || "ghost")); b.type = "button"; b.addEventListener("click", fn); return b; };
  const chip = (text, tone) => el("span", text, "dl-chip" + (tone ? " dl-" + tone : ""));
  const sign = (v) => el("span", (v > 0 ? "+" : "") + eur(v), "dl-amt " + (v < 0 ? "dl-neg" : "dl-pos"));

  function table(cols, rows, cls) {
    const t = el("table", null, "dl-table " + (cls || ""));
    const head = el("tr");
    for (const c of cols) add(head, el("th", c.h, c.num ? "num" : ""));
    add(t, add(el("thead"), head));
    const body = el("tbody");
    for (const r of rows) {
      const tr = el("tr");
      if (r && r._cls) tr.className = r._cls;
      for (const c of cols) {
        const td = el("td", null, c.num ? "num" : "", { "data-label": c.h });
        const v = c.get(r);
        if (v instanceof Node) td.append(v); else td.textContent = nb(v == null ? "—" : v);
        tr.append(td);
      }
      if (r && r._click) { tr.tabIndex = 0; tr.classList.add("dl-click"); tr.addEventListener("click", r._click); tr.addEventListener("keydown", e => { if (e.key === "Enter") r._click(); }); }
      body.append(tr);
    }
    add(t, body);
    const wrap = el("div", null, "dl-tablewrap"); wrap.append(t);
    return wrap;
  }
  function kpi(titre, valeur, sous, tone, lien) {
    const k = el(lien ? "button" : "div", null, "dl-kpi" + (tone ? " dl-" + tone : ""));
    if (lien) { k.type = "button"; k.addEventListener("click", () => open(lien)); }
    add(k, el("span", titre, "dl-kpi-t"), el("strong", valeur, "dl-kpi-v"), sous ? el("span", sous, "dl-kpi-s") : null);
    return k;
  }
  const head = (titre, sous) => add(el("div", null, "dl-head"), el("h2", titre), sous ? el("p", sous, "hint") : null);
  const card = (...kids) => add(el("div", null, "dl-card"), ...kids);
  function empty(texte) { return el("p", texte, "dl-empty"); }

  // --- API de démo ---------------------------------------------------------------------------------------
  async function api(path, body) {
    let res;
    try { res = await fetch(API + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Arpagona": "1" }, body: JSON.stringify(body) }); }
    catch (e) { throw new Error(navigator.onLine ? "Serveur injoignable · nouvel essai possible" : "Hors ligne"); }
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) { cleanup(); neutral("Votre session a expiré."); throw new Error("Session expirée"); }
    if (res.status === 409) { expired(); throw new Error("La démo a expiré"); }
    if (!res.ok) throw new Error(data.error || "Source indisponible");
    return data;
  }
  async function get(nom) { if (!cache[nom]) cache[nom] = await api("section/" + nom); return cache[nom]; }
  const HEAVY = new Set(["ventes", "stocks", "exports", "fournisseurs", "immobilisations", "entreprise"]);
  function refresh() { for (const k of Object.keys(cache)) if (!HEAVY.has(k)) delete cache[k]; }
  let clients = null;
  async function clientName(id) {
    if (!clients) { const v = await get("ventes"); clients = {}; for (const c of v.clients) clients[c.id] = c; }
    const c = clients[id]; return c ? c.prenom + " " + c.nom : id;
  }

  // --- écrans ----------------------------------------------------------------------------------------------
  const VIEWS = [
    { id: "briefing", titre: "Briefing du matin", groupe: "Aujourd’hui" },
    { id: "assistant", titre: "Assistant", groupe: "Aujourd’hui" },
    { id: "agenda", titre: "Agenda", groupe: "Aujourd’hui" },
    { id: "ventes", titre: "Ventes et factures", groupe: "Comptabilité" },
    { id: "planity", titre: "Exports Planity", groupe: "Comptabilité" },
    { id: "reglements", titre: "Règlements", groupe: "Comptabilité" },
    { id: "banque", titre: "Banque et rapprochement", groupe: "Comptabilité" },
    { id: "anomalies", titre: "Anomalies", groupe: "Comptabilité" },
    { id: "fournisseurs", titre: "Fournisseurs", groupe: "Comptabilité" },
    { id: "stocks", titre: "Stocks", groupe: "Comptabilité" },
    { id: "immobilisations", titre: "Immobilisations", groupe: "Comptabilité" },
    { id: "provisions", titre: "Provisions et trésorerie", groupe: "Comptabilité" },
    { id: "brouillons", titre: "Brouillons de mails", groupe: "Courrier" },
    { id: "relances", titre: "Relances", groupe: "Courrier" },
    { id: "journal", titre: "Journal de la démo", groupe: "Garde-fous" },
  ];
  const ALIAS = { rapprochement: "banque", exports: "planity" };
  const RENDER = {};

  RENDER.briefing = async (root) => {
    const [b, prov, ag, rel] = await Promise.all([get("briefing"), get("provisions"), get("agenda"), get("relances")]);
    const h = new Date().getHours();
    add(root, head((h < 18 ? "Bonjour" : "Bonsoir") + " Laura", cap(fjour(b.date)) + ". Voici ce qui demande votre attention."));
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Trésorerie réellement disponible", eur(b.tresorerie_disponible), "après provisions URSSAF et TVA", b.tresorerie_disponible < 500 ? "warn" : "ok", "provisions"),
      kpi("Anomalies à traiter", String(b.exceptions_a_traiter), b.exceptions_a_traiter ? "sur le relevé et les pièces" : "tout est traité", b.exceptions_a_traiter ? "warn" : "ok", "anomalies"),
      kpi("Règlements à suivre", String(b.impayes), eur(rel.impayes.reduce((s, i) => s + i.montant, 0)) + " en attente", b.impayes ? "warn" : "ok", "relances"),
      kpi("Produits à réassortir", String(b.alertes_stock), "Keune et American Crew", b.alertes_stock ? "warn" : "ok", "stocks"),
      kpi("Rendez-vous aujourd’hui", String(b.rdvs_du_jour), b.rdvs_du_jour ? "voir l’agenda" : "salon fermé", "", "agenda"));
    root.append(k);
    const cap_ = card(el("p", "Cap du jour", "eyebrow"), el("h3", b.cap_du_jour || "Rien d’urgent"),
      el("p", "Je l’ai repéré en rapprochant le relevé avec vos pièces. Vous n’avez que ce point à regarder.", "hint"));
    if (b.lien_cap_du_jour) cap_.append(btn("Voir le détail →", () => open(b.lien_cap_du_jour.replace("#demo/", "")), "primary"));
    cap_.classList.add("dl-cap");
    const dates = [...new Set(ag.evenements.map(e => e.date))].sort().slice(0, 2);
    const suite = card(el("p", "À venir", "eyebrow"));
    for (const d of dates) {
      add(suite, el("h4", cap(fjour(d)), "dl-day"));
      const ul = el("ul", null, "dl-list");
      for (const e of ag.evenements.filter(x => x.date === d).slice(0, 5)) add(ul, add(el("li"), el("span", e.debut ? e.debut + " – " + e.fin : "Échéance", "dl-time"), el("span", e.titre)));
      suite.append(ul);
    }
    const cols = el("div", null, "dl-cols");
    const mois = prov.mois, max = Math.max(...mois.map(m => m.ca_ht));
    const chart = card(el("p", "Chiffre d’affaires HT par mois", "eyebrow"));
    const bars = el("div", null, "dl-bars", { role: "img", "aria-label": "Chiffre d’affaires hors taxes par mois" });
    for (const m of mois) {
      const bar = el("div", null, "dl-bar"), fill = el("div", null, "dl-bar-fill");
      fill.style.height = Math.max(6, Math.round(100 * m.ca_ht / max)) + "%";
      add(bar, el("span", eur(m.ca_ht), "dl-bar-v"), add(el("div", null, "dl-bar-col"), fill), el("span", fmois(m.mois).split(" ")[0] + (m.partiel ? " (partiel)" : ""), "dl-bar-l"));
      bars.append(bar);
    }
    add(chart, bars, el("p", "Montants facturés, avoir déduit. Septembre et décembre ne couvrent qu’une partie du mois.", "hint"));
    add(cols, cap_, suite);
    add(root, cols, chart);
  };

  RENDER.assistant = async (root) => {
    add(root, head("Assistant", "Posez une question sur le salon. Il répond avec les chiffres de la démo et ne peut rien envoyer."));
    const box = el("div", null, "dl-chat");
    const log = el("div", null, "dl-log", { role: "log", "aria-live": "polite", "aria-label": "Conversation de démonstration" });
    if (!chatLog.length) chatLog.push({ role: "assistant", text: "Bonjour Laura. Je suis votre assistant de gestion. Demandez-moi par exemple le chiffre d’affaires du mois, les anomalies du relevé, ce que vous devez provisionner pour l’URSSAF ou vos créneaux libres de jeudi." });
    const draw = () => {
      log.replaceChildren();
      for (const m of chatLog) {
        const b = el("div", m.text, "msg " + m.role);
        if (m.lien) b.append(el("br"), btn("Ouvrir l’écran →", () => open(m.lien.replace("#demo/", "")), "ghost"));
        log.append(b);
      }
      log.scrollTop = log.scrollHeight;
    };
    const sugg = el("div", null, "dl-sugg");
    const form = el("form", null, "composer dl-composer");
    const ta = el("textarea", null, null, { rows: 2, maxlength: 400, placeholder: "Une question sur la compta, l’agenda, les stocks…", "aria-label": "Votre question" });
    const send = el("button", "Envoyer ↗", "btn primary"); send.type = "submit";
    const ask = async (text) => {
      text = text.trim(); if (!text) return;
      chatLog.push({ role: "user", text }); draw(); ta.value = ""; send.disabled = true;
      try { const r = await api("chat", { text }); chatLog.push({ role: "assistant", text: r.texte, lien: r.lien }); }
      catch (e) { chatLog.push({ role: "assistant", text: "Je n’ai pas pu répondre : " + e.message }); }
      send.disabled = false; draw(); ta.focus();
    };
    for (const q of ["Catégorise le relevé de novembre", "Chiffre d’affaires du mois ?", "Combien provisionner pour l’URSSAF ?", "Quels produits réassortir ?", "Créneaux libres jeudi ?", "Quels impayés relancer ?"])
      add(sugg, btn(q, () => ask(q), "ghost"));
    form.addEventListener("submit", e => { e.preventDefault(); ask(ta.value); });
    ta.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(ta.value); } });
    add(form, ta, add(el("div", null, "composer-bottom"), send));
    add(box, log, sugg, form); root.append(box); draw();
  };

  RENDER.agenda = async (root) => {
    const ag = await get("agenda");
    add(root, head("Agenda", "Les 14 prochains jours : rendez-vous Planity et échéances de gestion."));
    const jours = [...new Set(ag.evenements.map(e => e.date))].sort();
    const grid = el("div", null, "dl-agenda");
    for (const d of jours) {
      const evs = ag.evenements.filter(e => e.date === d);
      const col = card(el("h3", cap(fjour(d)), "dl-day"), el("p", evs.filter(e => e.type === "rdv").length + " rendez-vous · " + evs.filter(e => e.type !== "rdv").length + (evs.filter(e => e.type !== "rdv").length > 1 ? " échéances" : " échéance"), "hint"));
      const ul = el("ul", null, "dl-list");
      for (const e of evs) {
        const li = add(el("li", null, e.type === "rdv" ? "" : "dl-due"), el("span", e.debut ? e.debut + " – " + e.fin : "Échéance", "dl-time"), el("span", e.titre));
        if (e.ecran && e.type !== "rdv") li.append(btn("Ouvrir →", () => open(e.ecran), "ghost"));
        ul.append(li);
      }
      col.append(ul); grid.append(col);
    }
    root.append(grid);
  };

  // facture imprimable ---------------------------------------------------------------------------------------
  async function showInvoice(f, entreprise) {
    const d = $d("dl-dialog"); d.replaceChildren();
    const nom = await clientName(f.client);
    const doc = el("article", null, "dl-doc");
    add(doc, el("button", "×", "close btn ghost dl-noprint", { "aria-label": "Fermer" }));
    doc.firstChild.addEventListener("click", () => d.close());
    add(doc, add(el("header", null, "dl-doc-head"), logotype(), add(el("div"), el("strong", entreprise.nom), el("br"), el("span", entreprise.adresse), el("br"), el("span", entreprise.forme + " · APE " + entreprise.ape), el("br"), el("span", "SIRET fictif " + entreprise.siret))));
    add(doc, el("h2", (f.numero.includes("AV") ? "Avoir " : "Facture ") + f.numero), el("p", "Date : " + fdate(f.date) + " · Cliente : " + nom, "hint"));
    add(doc, table([{ h: "Désignation", get: l => l.libelle }, { h: "Type", get: l => (l.type === "produit" ? "Produit" : "Prestation") }, { h: "Qté", num: true, get: l => l.qte },
      { h: "PU TTC", num: true, get: l => eur(l.pu_ttc) }, { h: "Total TTC", num: true, get: l => eur(l.ttc) }], f.lignes));
    add(doc, add(el("dl", null, "dl-totals"), el("dt", "Total HT"), el("dd", eur(f.ht)), el("dt", "TVA 20 %"), el("dd", eur(f.tva)), el("dt", "Total TTC"), el("dd", eur(f.ttc), "dl-strong")));
    add(doc, el("p", "Règlement : " + mode(f.mode) + ". Document fictif de démonstration [DEMO] : aucune valeur légale, rien n’a été envoyé.", "hint"));
    add(doc, add(el("div", null, "actions dl-noprint"), btn("Imprimer ou enregistrer en PDF", () => window.print(), "primary"), btn("Fermer", () => d.close(), "ghost")));
    d.append(doc); d.showModal();
  }
  function logotype(petit) {
    const w = el("span", null, "dl-logo" + (petit ? " dl-logo-s" : ""), { "aria-label": "Écrin de Nuances" });
    add(w, el("span", "Écrin", "dl-logo-a"), el("span", "de Nuances", "dl-logo-b"));
    return w;
  }

  RENDER.ventes = async (root) => {
    const [v, ent] = await Promise.all([get("ventes"), get("entreprise")]);
    clients = {}; for (const c of v.clients) clients[c.id] = c;
    add(root, head("Ventes et factures", "Chaque ticket Planity devient une facture numérotée. Les produits vendus à la caisse sont distingués des prestations."));
    const k = el("div", null, "dl-kpis");
    for (const m of v.mois) add(k, kpi(fmois(m.mois) + (m.partiel ? " (partiel)" : ""), eur(m.ca_ttc), m.nb_tickets + " tickets · " + eur(m.ca_ht) + " HT"));
    root.append(k);
    if (v.avoir) add(root, card(el("p", "Avoir du " + fdate(v.avoir.date), "eyebrow"), el("p", v.avoir.numero + " · " + v.avoir.lignes[0].libelle + " · " + eur(v.avoir.ttc) + " TTC. " + v.avoir.motif + ".", "hint"),
      btn("Ouvrir l’avoir", () => showInvoice(v.avoir, ent), "ghost")));
    // filtres
    const bar = el("div", null, "dl-filters");
    const q = el("input", null, null, { type: "search", placeholder: "Numéro ou cliente…", "aria-label": "Rechercher une facture" });
    const sm = el("select", null, null, { "aria-label": "Mois" }), sp = el("select", null, null, { "aria-label": "Mode de règlement" }), st = el("select", null, null, { "aria-label": "Type" });
    for (const [val, lab] of [["", "Tous les mois"], ...v.mois.map(m => [m.mois, fmois(m.mois)])]) sm.append(new Option(lab, val));
    for (const [val, lab] of [["", "Tous les règlements"], ["CB", "Carte bancaire"], ["especes", "Espèces"], ["cheque", "Chèque"], ["virement", "Virement"]]) sp.append(new Option(lab, val));
    for (const [val, lab] of [["", "Prestations et produits"], ["prestation", "Avec prestation"], ["produit", "Avec produit"]]) st.append(new Option(lab, val));
    add(bar, q, sm, sp, st);
    const out = el("div"), foot = el("p", null, "hint");
    let shown = 40, rows = [];
    const draw = () => {
      const needle = q.value.trim().toLowerCase();
      rows = v.factures.filter(f => (!sm.value || f.date.startsWith(sm.value)) && (!sp.value || f.mode === sp.value)
        && (!st.value || f.lignes.some(l => l.type === st.value))
        && (!needle || (f.numero + " " + (clients[f.client] ? clients[f.client].prenom + " " + clients[f.client].nom : "")).toLowerCase().includes(needle))).slice().reverse();
      const part = rows.slice(0, shown).map(f => Object.assign({ _click: () => showInvoice(f, ent) }, f));
      out.replaceChildren(table([{ h: "Facture", get: f => f.numero }, { h: "Date", get: f => fdate(f.date) },
        { h: "Cliente", get: f => (clients[f.client] ? clients[f.client].prenom + " " + clients[f.client].nom : f.client) },
        { h: "Détail", get: f => f.lignes[0].libelle + (f.lignes.length > 1 ? " + " + (f.lignes.length - 1) : "") }, { h: "Règlement", get: f => mode(f.mode) },
        { h: "HT", num: true, get: f => eur(f.ht) }, { h: "TTC", num: true, get: f => eur(f.ttc) }], part, "dl-ventes"));
      foot.replaceChildren(document.createTextNode(nb(rows.length + (rows.length > 1 ? " factures" : " facture") + " · total TTC " + eur(rows.reduce((s, f) => s + f.ttc, 0)) + (rows.length > shown ? " · " + shown + " affichées" : ""))));
      if (rows.length > shown) foot.append(" ", btn("Voir plus", () => { shown += 60; draw(); }, "ghost"));
    };
    for (const c of [q, sm, sp, st]) c.addEventListener("input", () => { shown = 40; draw(); });
    add(root, bar, out, foot); draw();
    const cat = el("details", null, "dl-card"); add(cat, el("summary", "Carte des prestations (tarifs publics du salon)"));
    add(cat, table([{ h: "Code", get: c => c.code }, { h: "Prestation ou produit", get: c => c.libelle }, { h: "Famille", get: c => FAMILLES[c.famille] || c.famille }, { h: "Prix public TTC", num: true, get: c => eur(c.prix_public_ttc) + (c.prix_minimum ? " (dès)" : "") }], v.catalogue));
    root.append(cat);
  };

  function download(nom, texte) {
    const blob = new Blob(["\ufeff" + texte], { type: "text/csv;charset=utf-8" }), a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = nom; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  RENDER.planity = async (root) => {
    const x = await get("exports");
    add(root, head("Exports Planity", "Planity fournit les encaissements en CSV. Voici trois exports simulés : l’assistant les lit et fait le rapprochement à votre place."));
    add(root, el("p", "Colonnes fictives : elles ne présument pas du format officiel de Planity. Le vrai format sera relevé sur votre premier export.", "dl-note"));
    const NOMS = { "rendez_vous.csv": "Rendez-vous", "prestations.csv": "Prestations réalisées", "encaissements.csv": "Encaissements" };
    for (const nom of Object.keys(x.csv)) {
      if (nom === "marque_demo") continue;
      const lignes = x.csv[nom].trim().split("\n"), cols = lignes[0].split(";");
      const c = card(el("h3", NOMS[nom] || nom), el("p", nom + " · " + (lignes.length - 1) + " lignes · " + cols.length + " colonnes", "hint"));
      add(c, table(cols.map((h, i) => ({ h, get: r => r[i] })), lignes.slice(1, 7).map(l => l.split(";")), "dl-csv"));
      c.append(btn("Télécharger le CSV", () => download(nom, x.csv[nom]), "ghost"));
      root.append(c);
    }
  };

  RENDER.reglements = async (root) => {
    const [v, r, rel] = await Promise.all([get("ventes"), get("rapprochement"), get("relances")]);
    add(root, head("Règlements", "Ce que les clientes ont payé, comment, et ce qui reste à encaisser."));
    const parMode = {}; for (const p of v.paiements) { parMode[p.mode] = parMode[p.mode] || { n: 0, t: 0 }; parMode[p.mode].n++; parMode[p.mode].t += p.montant; }
    const k = el("div", null, "dl-kpis");
    for (const m of Object.keys(parMode)) add(k, kpi(mode(m), eur(parMode[m].t), parMode[m].n + " règlements"));
    root.append(k);
    add(root, el("h3", "À suivre"));
    const dues = el("div", null, "dl-cards");
    for (const i of rel.impayes) add(dues, card(add(el("div", null, "dl-row"), chip(i.type === "cheque_non_remis" ? "Chèque non remis" : i.type === "facture_echue" ? "Facture échue" : "Paiement différé", "warn"), el("strong", eur(i.montant))),
      el("h4", i.tiers), el("p", i.detail, "hint"), el("p", "Action proposée : " + i.action_proposee, "dl-action")));
    root.append(dues);
    add(root, el("h3", "Remises en banque"), el("p", "Les encaissements d’une semaine sont regroupés en une remise. L’assistant compare chaque remise au relevé.", "hint"));
    add(root, table([{ h: "Remise", get: l => l.ref }, { h: "Type", get: l => ({ depot_especes: "Dépôt d’espèces", remise_cb: "Remise CB", remise_cheques: "Remise de chèques" })[l.type] || l.type },
      { h: "Date en banque", get: l => fdate(l.date_banque) }, { h: "Pièces", num: true, get: l => l.nb }, { h: "Montant", num: true, get: l => eur(l.montant) }, { h: "État", get: l => (l.envoye ? chip("Remise faite", "ok") : chip("À remettre", "warn")) }], r.lots.slice().reverse().slice(0, 25)));
    add(root, el("h3", "Derniers règlements"));
    const names = {}; for (const c of v.clients) names[c.id] = c.prenom + " " + c.nom;
    const fac = {}; for (const f of v.factures) fac[f.numero] = f;
    add(root, table([{ h: "Date", get: p => fdate(p.date) }, { h: "Facture", get: p => p.facture }, { h: "Cliente", get: p => names[(fac[p.facture] || {}).client] || "—" }, { h: "Mode", get: p => mode(p.mode) }, { h: "Montant", num: true, get: p => eur(p.montant) }],
      v.paiements.slice(-30).reverse()));
  };

  RENDER.banque = async (root) => {
    const b = await get("banque");
    add(root, head("Banque et rapprochement", "Chaque ligne du relevé est rapprochée de sa pièce (facture, remise, ticket). Seules les exceptions demandent votre regard."));
    const l = b.lignes, rap = l.filter(x => x.rapprochement.statut === "rapproche" && x.rapprochement.methode !== "regle").length,
      reg = l.filter(x => x.rapprochement.methode === "regle").length, exc = l.filter(x => x.rapprochement.statut === "exception").length;
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Solde du compte", eur(b.solde), "Ouverture " + eur(b.ouverture)), kpi("Rapprochées à une pièce", String(rap), "montant, date et libellé concordent", "ok"), kpi("Classées par règle", String(reg), "loyer, assurance, abonnements…", "ok"),
      kpi("Exceptions", String(exc), "à regarder", exc ? "warn" : "ok", "anomalies"));
    root.append(k);
    add(root, el("p", "Seuil d’alerte de trésorerie : " + eur(b.seuil_alerte) + ". IBAN fictif.", "hint"));
    const bar = el("div", null, "dl-filters"), mk = (lab, f) => { const bt = btn(lab, () => { filtre = f; for (const x of bar.querySelectorAll("button")) x.classList.toggle("on", x === bt); draw(); }, "ghost"); return bt; };
    let filtre = () => true; const out = el("div");
    const all = mk("Toutes (" + l.length + ")", () => true); all.classList.add("on");
    add(bar, all, mk("Rapprochées (" + rap + ")", x => x.rapprochement.statut === "rapproche" && x.rapprochement.methode !== "regle"), mk("Classées par règle (" + reg + ")", x => x.rapprochement.methode === "regle"), mk("Exceptions (" + exc + ")", x => x.rapprochement.statut === "exception"));
    const draw = () => out.replaceChildren(table([{ h: "Date", get: x => fdate(x.date) }, { h: "Libellé bancaire", get: x => x.libelle }, { h: "Montant", num: true, get: x => sign(x.montant) },
      { h: "Rapproché avec", get: x => x.rapprochement.piece || cat(x.rapprochement.categorie) }, { h: "État", get: x => (x.rapprochement.statut === "exception" ? chip("Exception", "warn") : x.rapprochement.methode === "regle" ? chip("Règle", "info") : chip("Rapprochée", "ok")) },
      { h: "Solde", num: true, get: x => eur(x.solde) }], l.filter(filtre).slice().reverse().map(x => Object.assign({ _cls: x.rapprochement.statut === "exception" ? "dl-warnrow" : "", _click: () => ligneDialog(x) }, x))));
    add(root, bar, out); draw();
  };
  function ligneDialog(x) {
    const d = $d("dl-dialog"); d.replaceChildren();
    const r = x.rapprochement, doc = el("article", null, "dl-doc");
    add(doc, el("button", "×", "close btn ghost", { "aria-label": "Fermer" })); doc.firstChild.addEventListener("click", () => d.close());
    add(doc, el("h2", "Ligne " + x.id), el("p", fdate(x.date) + " · " + x.libelle, "hint"), el("p", eur(x.montant), "dl-big"),
      el("p", r.statut === "exception" ? "Exception" : "Rapprochée", "eyebrow"), el("p", r.motif || "—"));
    if (r.piece) add(doc, el("p", "Pièce : " + r.piece, "hint"));
    if (r.score != null && r.statut !== "exception") add(doc, el("p", "Confiance de l’assistant : " + r.score + " %", "hint"));
    if (r.ecart != null) add(doc, el("p", "Écart constaté : " + eur(r.ecart) + " (attendu " + eur(r.attendu) + ")", "dl-action"));
    d.append(doc); d.showModal();
  }

  RENDER.anomalies = async (root) => {
    const r = await get("rapprochement");
    const rest = r.exceptions.filter(e => !e.traitee).length;
    add(root, head("Anomalies", rest ? (rest > 1 ? rest + " points sortent" : "Un point sort") + " du cadre. Le reste est rapproché sans vous." : "Tout est traité. L’assistant continue de surveiller."));
    const cards = el("div", null, "dl-cards");
    for (const e of r.exceptions) {
      const c = card(add(el("div", null, "dl-row"), chip(e.traitee ? "Traitée" : "À traiter", e.traitee ? "ok" : "warn"), el("span", fdate(e.date), "hint")),
        el("h3", e.titre), el("p", e.libelle + (e.montant != null ? " · " + eur(e.montant) : ""), "dl-mono"), el("p", e.detail), el("p", "Proposition : " + e.action_proposee, "dl-action"));
      if (e.ecart != null) c.append(el("p", "Écart : " + eur(e.ecart), "dl-neg"));
      const acts = el("div", null, "actions");
      if (e.ligne) acts.append(btn("Voir la ligne", () => open("banque"), "ghost"));
      if (!e.traitee) acts.append(btn("Marquer comme traitée", async (ev) => { ev.target.disabled = true; try { await api("exception", { ref: e.id }); refresh(); await render("anomalies"); } catch (er) { ev.target.disabled = false; } }, "primary"));
      c.append(acts); if (e.traitee) c.classList.add("dl-done"); cards.append(c);
    }
    root.append(cards);
  };

  RENDER.fournisseurs = async (root) => {
    const f = await get("fournisseurs");
    add(root, head("Fournisseurs", "Les factures d’achat sont classées par catégorie, rapprochées du relevé et leur TVA déductible est calculée."));
    const valides = f.factures.filter(x => !x.doublon_de);
    const tot = valides.reduce((s, x) => s + x.ttc, 0), tva = valides.reduce((s, x) => s + x.tva, 0), imp = valides.filter(x => !x.payee).reduce((s, x) => s + x.ttc, 0);
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Achats TTC", eur(tot), valides.length + " factures"), kpi("TVA déductible", eur(tva), "hors doublon"), kpi("Reste à payer", eur(imp), valides.filter(x => !x.payee).length + " facture(s)", imp ? "warn" : "ok"));
    root.append(k);
    const par = {}; for (const x of valides) par[x.fournisseur] = (par[x.fournisseur] || 0) + x.ttc;
    add(root, el("h3", "Par fournisseur"), table([{ h: "Fournisseur", get: r => r[0] }, { h: "Total TTC", num: true, get: r => eur(r[1]) }], Object.entries(par).sort((a, b) => b[1] - a[1])));
    add(root, el("h3", "Factures"), table([{ h: "Date", get: x => fdate(x.date) }, { h: "Fournisseur", get: x => x.fournisseur }, { h: "Catégorie", get: x => cat(x.categorie) }, { h: "N° pièce", get: x => x.numero_fournisseur },
      { h: "HT", num: true, get: x => eur(x.ht) }, { h: "TTC", num: true, get: x => eur(x.ttc) },
      { h: "État", get: x => (x.doublon_de ? chip("Doublon de " + x.doublon_de, "warn") : x.payee ? chip("Payée le " + fdate(x.date_paiement), "ok") : chip("À payer", "warn")) }, { h: "Justificatif", get: x => (x.justificatif ? "Joint" : "Manquant") }],
      f.factures.slice().sort((a, b) => b.date.localeCompare(a.date)).map(x => Object.assign({ _cls: x.doublon_de ? "dl-warnrow" : "" }, x))));
  };

  RENDER.stocks = async (root) => {
    const s = await get("stocks");
    add(root, head("Stocks", "Produits de revente et consommables de service, valorisés au coût moyen. Les entrées viennent des factures fournisseurs."));
    const ref = s.references, val = ref.reduce((a, r) => a + r.valeur, 0), alertes = ref.filter(r => r.alerte), ecarts = ref.filter(r => r.ecart_inventaire);
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Valeur du stock", eur(val), ref.length + " références, au coût moyen"), kpi("À réassortir", String(alertes.length), alertes.map(a => a.nom).slice(0, 2).join(", "), alertes.length ? "warn" : "ok"),
      kpi("Écart d’inventaire", String(ecarts.length), ecarts.length ? ecarts[0].nom + " : " + ecarts[0].ecart_inventaire + " au comptage" : "aucun", ecarts.length ? "warn" : "ok"));
    root.append(k);
    const bar = el("div", null, "dl-filters"); let marque = ""; const out = el("div");
    const draw = () => out.replaceChildren(table([{ h: "Référence", get: r => r.sku }, { h: "Produit", get: r => r.marque + " · " + r.nom }, { h: "Usage", get: r => (r.categorie === "revente" ? "Revente" : "Technique") },
      { h: "Stock", num: true, get: r => r.quantite + " / seuil " + r.seuil }, { h: "CMUP", num: true, get: r => eur(r.cmup) }, { h: "Valeur", num: true, get: r => eur(r.valeur) },
      { h: "Alerte", get: r => (r.alerte ? chip("Réassort", "warn") : r.ecart_inventaire ? chip("Écart " + r.ecart_inventaire, "warn") : chip("Ok", "ok")) }],
      ref.filter(r => !marque || r.marque === marque).map(r => Object.assign({ _cls: r.alerte || r.ecart_inventaire ? "dl-warnrow" : "" }, r))));
    for (const m of ["", ...new Set(ref.map(r => r.marque))]) { const b = btn(m || "Toutes les marques", () => { marque = m; for (const x of bar.querySelectorAll("button")) x.classList.toggle("on", x === b); draw(); }, "ghost"); if (!m) b.classList.add("on"); bar.append(b); }
    add(root, bar, out); draw();
    add(root, el("p", "Inventaire du " + fdate(s.date_inventaire) + ". Le brouillon de commande de réassort est dans « Brouillons de mails ».", "hint"));
  };

  RENDER.immobilisations = async (root) => {
    const im = await get("immobilisations"), l = im.immobilisations;
    add(root, head("Immobilisations", "Le matériel du salon, amorti sur sa durée d’usage. Les hypothèses sont affichées pour que votre comptable les valide."));
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Valeur d’acquisition", eur(l.reduce((s, i) => s + i.valeur, 0)), l.length + " biens"), kpi("Dotation " + im.exercice, eur(l.reduce((s, i) => s + i.dotation, 0)), "amortissement linéaire"), kpi("Valeur nette comptable", eur(l.reduce((s, i) => s + i.vnc, 0)), "fin " + im.exercice));
    root.append(k);
    add(root, table([{ h: "Bien", get: i => i.libelle }, { h: "Mise en service", get: i => fdate(i.mise_en_service) }, { h: "Valeur HT", num: true, get: i => eur(i.valeur) }, { h: "Durée", num: true, get: i => i.duree + " ans" },
      { h: "Dotation " + im.exercice, num: true, get: i => eur(i.dotation) }, { h: "Cumul", num: true, get: i => eur(i.cumul) }, { h: "VNC", num: true, get: i => eur(i.vnc) }], l));
    const c = im.charge_sous_seuil;
    add(root, card(el("p", "Achat sous le seuil", "eyebrow"), el("h3", c.libelle), el("p", eur(c.ht) + " HT, sous le seuil de " + eur(c.seuil_ht) + " : traité en charge. " + c.a_confirmer + ".", "hint")),
      el("p", l[0].hypothese + ".", "dl-note"));
  };

  RENDER.provisions = async (root) => {
    const p = await get("provisions"), z = (n) => Math.max(0, n);
    add(root, head("Provisions et trésorerie", "Ce que vous avez sur le compte n’est pas ce que vous pouvez dépenser : l’assistant met de côté l’URSSAF et la TVA."));
    const tot = p.solde_bancaire;
    const k = el("div", null, "dl-kpis");
    add(k, kpi("Solde bancaire", eur(tot), "relevé du jour"), kpi("Réserve URSSAF", eur(p.urssaf_a_provisionner), "taux " + Math.round(p.taux_urssaf * 100) + " % du CA HT, appels déduits", "info"),
      kpi("TVA à provisionner", eur(p.tva_a_provisionner), "mois " + fmois(p.mois_tva).toLowerCase(), "info"), kpi("Réellement disponible", eur(p.tresorerie_disponible), "solde − provisions", p.tresorerie_disponible < 500 ? "warn" : "ok"));
    root.append(k);
    const det = card(el("h3", "Le calcul, ligne à ligne"), table([{ h: "Poste", get: r => r[0] }, { h: "Montant", num: true, get: r => r[1] }], [
      ["Solde bancaire", eur(tot)], ["− Réserve URSSAF (" + eur(p.urssaf_brute) + " moins " + eur(p.urssaf_deja_prelevee) + " déjà prélevés)", eur(-p.urssaf_a_provisionner)],
      ["− TVA collectée " + eur(p.tva_collectee) + " moins déductible " + eur(p.tva_deductible), eur(-p.tva_a_provisionner)], ["= Trésorerie réellement disponible", eur(p.tresorerie_disponible)]]));
    root.append(det);
    add(root, el("h3", "Mois par mois"), table([{ h: "Mois", get: m => fmois(m.mois) + (m.partiel ? " (partiel)" : "") }, { h: "Tickets", num: true, get: m => m.nb_tickets }, { h: "CA HT", num: true, get: m => eur(m.ca_ht) },
      { h: "TVA collectée", num: true, get: m => eur(m.tva_collectee) }, { h: "TVA déductible", num: true, get: m => eur(m.tva_deductible) }, { h: "URSSAF théorique", num: true, get: m => eur(m.urssaf_theorique) }], p.mois));
    add(root, el("p", p.hypothese, "dl-note"));
  };

  const LIENS = { agenda: "l’agenda", provisions: "les provisions", stocks: "les stocks", banque: "le relevé", ventes: "les ventes" };
  const CAT = { reponse_cliente: "Réponse à une cliente", relance_impaye: "Relance d’impayé", relance_devis: "Relance de devis", justificatif: "Justificatif", comptable: "Comptable", reassort: "Réassort", fournisseur: "Fournisseur" };
  RENDER.brouillons = async (root) => {
    const [b, st] = await Promise.all([get("brouillons"), api("etat")]);
    add(root, head("Brouillons de mails", "L’assistant prépare, vous relisez, vous envoyez. Dans la démo, aucun message ne peut partir : « Approuver » ne fait que simuler."));
    const done = new Set(st.brouillons_approuves), cards = el("div", null, "dl-cards");
    for (const m of b.brouillons) {
      const ok = done.has(m.id);
      const c = card(add(el("div", null, "dl-row"), chip(CAT[m.categorie] || m.categorie, "info"), chip(ok ? "Approuvé · rien n’est parti" : "Brouillon", ok ? "ok" : "")), el("h3", m.objet), el("p", "À : " + m.a, "dl-mono"));
      const body = el("details", null, "dl-body"); add(body, el("summary", "Lire le message"), el("pre", m.corps)); if (!ok) body.open = false;
      c.append(body);
      const acts = el("div", null, "actions");
      if (m.lie_a) acts.append(el("span", "Lié à : " + (LIENS[m.lie_a] || m.lie_a), "hint"));
      if (!ok) acts.append(btn("Approuver (simulation)", async (ev) => { ev.target.disabled = true; try { await api("brouillon", { ref: m.id }); refresh(); await render("brouillons"); } catch (e) { ev.target.disabled = false; } }, "primary"));
      c.append(acts); if (ok) c.classList.add("dl-done"); cards.append(c);
    }
    root.append(cards);
  };

  RENDER.relances = async (root) => {
    const r = await get("relances");
    add(root, head("Relances", "Devis sans réponse, factures échues, chèques à remettre. L’assistant prépare chaque relance, vous décidez."));
    const cards = el("div", null, "dl-cards");
    for (const x of r.relances) {
      const c = card(add(el("div", null, "dl-row"), chip(x.type === "devis" ? "Devis" : "Règlement", x.type === "devis" ? "info" : "warn"), el("strong", eur(x.montant))), el("h3", x.tiers), el("p", x.detail), el("p", "Depuis le " + fdate(x.depuis) + " · " + x.reference, "hint"));
      c.append(add(el("div", null, "actions"), x.brouillon ? btn("Voir le brouillon", () => open("brouillons"), "primary") : el("span", "Pas de mail : à faire lors de la prochaine remise.", "hint")));
      cards.append(c);
    }
    root.append(cards);
  };

  RENDER.journal = async (root) => {
    const j = await get("journal");
    add(root, head("Journal de la démo", "Tout ce qui s’est passé pendant cette session. Les données du salon disparaissent à la sortie ; seule la trace de l’entrée et de la sortie reste."));
    const ev = j.evenements.slice().reverse();
    if (!ev.length) return root.append(empty("Rien encore."));
    const LAB = { activation: "Démo ouverte", sortie: "Démo quittée", expiration: "Démo expirée", action_faite: "Anomalie traitée", brouillon_approuve: "Brouillon approuvé (simulation)" };
    add(root, table([{ h: "Heure", get: e => new Date(e.instant * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) }, { h: "Événement", get: e => LAB[e.type] || e.type }, { h: "Référence", get: e => e.reference || "—" }], ev));
    add(root, el("p", "Garde-fous actifs : aucune donnée réelle lue (" + net.blocked + " appel(s) réel(s) refusé(s) par le navigateur), aucun envoi, expiration automatique après 2 h.", "dl-note"));
  };

  function neutral(texte) {
    let o = $d("dl-neutral");
    if (!o) { o = el("div", null, "dl-neutral", { id: "dl-neutral", role: "alertdialog", "aria-label": "Démo terminée" }); document.body.append(o); }
    o.replaceChildren(logotype(), el("p", texte, "dl-neutral-t"), btn("Retourner à mon espace", () => { try { sessionStorage.removeItem("dl-on"); } catch (e) {} location.reload(); }, "primary"));
    o.querySelector("button").focus();
  }
  // --- cadre de la démo ------------------------------------------------------------------------------------
  async function render(id) {
    id = ALIAS[id] || id; if (!RENDER[id]) id = "briefing";
    current = id;
    const root = $d("view-demo"); const token = (render.t = (render.t || 0) + 1);
    for (const t of document.querySelectorAll("#nav [data-demo]")) { if (t.dataset.view) { const o = t.dataset.view === id; t.classList.toggle("on", o); if (o) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current"); } }
    const frag = el("div", null, "dl-view dl-view-" + id);
    try { await RENDER[id](frag); } catch (e) { frag.replaceChildren(el("p", "Impossible d’afficher cet écran : " + e.message, "error")); }
    if (token !== render.t) return;
    root.replaceChildren(frag);
    document.body.classList.remove("nav-open"); $d("nav-toggle")?.setAttribute("aria-expanded", "false");
    window.scrollTo(0, 0); const w = document.querySelector(".workspace"); if (w) w.scrollTop = 0;
    if (id === "assistant") { const t = root.querySelector("textarea"); if (t && !matchMedia("(max-width: 1000px)").matches) t.focus({ preventScroll: true }); else root.focus({ preventScroll: true }); } else root.focus({ preventScroll: true });
  }
  function open(id) { render(id); try { history.replaceState(null, "", "#demo/" + (ALIAS[id] || id)); } catch (e) {} }

  function buildRail() {
    const nav = $d("nav"); nav.querySelectorAll("[data-demo]").forEach(n => n.remove());
    const brand = el("p", "Votre salon", "rail-brand", { "data-demo": "1" }); nav.prepend(brand);
    let g = null; const frag = document.createDocumentFragment();
    for (const v of VIEWS) {
      if (v.groupe !== g) { g = v.groupe; frag.append(el("p", g, "rail-title", { "data-demo": "1" })); }
      const t = el("button", v.titre, "tab", { "data-demo": "1", "data-view": v.id, type: "button" });
      t.addEventListener("click", () => open(v.id)); frag.append(t);
    }
    brand.after(frag);
  }
  function banner() {
    let b = $d("dl-banner");
    if (!b) { b = el("div", null, "dl-banner", { id: "dl-banner", role: "status" }); $d("app-view").prepend(b); }
    const fin = state && state.expire_a ? new Date(state.expire_a * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "";
    b.replaceChildren(el("strong", "MODE DÉMO"), el("span", "Données fictives [DEMO] · aucun envoi réel" + (fin ? " · session jusqu’à " + fin : ""), "dl-banner-t"), btn("Quitter la démo", () => leave(), "ghost"));
  }
  function ensureShell() {
    if (!$d("view-demo")) { const s = el("section", null, "page panel", { id: "view-demo", tabindex: "-1", "aria-live": "polite" }); document.querySelector(".workspace").append(s); }
    if (!$d("dl-dialog")) { const d = el("dialog", null, "dl-dialog", { id: "dl-dialog", "aria-label": "Détail" }); d.addEventListener("click", e => { if (e.target === d) d.close(); }); document.body.append(d); }
    const brand = document.querySelector(".brand");
    if (brand && !brand.querySelector(".brand-demo")) { const b = el("span", null, "brand-demo"); add(b, logotype(true)); brand.append(b); }
  }
  const REAL_LISTS = ["log", "missions-list", "reports-list", "relances-list", "drafts-list", "audit-list", "memoire-list", "engagements-list", "board", "compta-root", "pdca-root", "pilotage-root", "task-steps", "comments", "devis-list"];
  function wipeReal() {
    for (const id of REAL_LISTS) $d(id)?.replaceChildren();
    for (const d of document.querySelectorAll("dialog[open]")) { try { d.close(); } catch (e) {} }
    const t = $d("text"); if (t) t.value = "";
    for (const id of ["tasks-line", "chat-status", "kanban-summary", "budget", "memoire-summary"]) { const n = $d(id); if (n) n.textContent = ""; }
  }
  let prevTheme = null, prevName = null;
  function activate(st) {
    const who = $d("who-name"); if (who && prevName === null) { prevName = who.textContent; }
    if (who) who.textContent = "Laura Godet · démo";   // aucune identité réelle à l'écran pendant la démo
    state = st; on = true; cache = {}; clients = null;
    try { sessionStorage.setItem("dl-on", "1"); } catch (e) {}
    prevTheme = document.documentElement.getAttribute("data-theme");
    document.documentElement.setAttribute("data-theme", "ecrin");
    document.body.classList.add("demo-on"); document.title = "Écrin de Nuances · Démo";
    wipeReal(); ensureShell(); buildRail(); banner(); toggleBtn();
    const m = document.querySelector('meta[name="theme-color"]'); if (m) m.setAttribute("content", "#f6efe7");
    clearInterval(timer); timer = setInterval(() => { if (state && state.expire_a && Date.now() / 1000 >= state.expire_a) expired(); }, 20000);
  }
  function cleanup() {
    on = false; clearInterval(timer);
    try { sessionStorage.removeItem("dl-on"); } catch (e) {}
    document.body.classList.remove("demo-on");
    const who = $d("who-name"); if (who && prevName !== null) { who.textContent = prevName; prevName = null; }
    if (prevTheme) document.documentElement.setAttribute("data-theme", prevTheme); else document.documentElement.removeAttribute("data-theme");
    $d("dl-banner")?.remove(); $d("view-demo")?.remove(); $d("dl-dialog")?.remove();
    document.querySelectorAll("[data-demo], .brand-demo").forEach(n => n.remove());
  }
  function toggleBtn() {
    const b = $d("demo-toggle"); if (!b) return;
    b.hidden = !available; b.textContent = on ? "Quitter la démo" : "Mode démo Laura";
    b.setAttribute("aria-pressed", String(on)); b.classList.toggle("on", on);
  }
  async function enter() {
    const b = $d("demo-toggle"); if (b) b.disabled = true;
    try {
      const st = await realFetch(API + "entrer", { method: "POST", headers: { "Content-Type": "application/json", "X-Arpagona": "1" }, body: "{}" });
      if (!st.ok) throw new Error("refus " + st.status);
      activate(await st.json());
      document.body.classList.remove("user-open"); $d("user-toggle")?.setAttribute("aria-expanded", "false");
      chatLog = []; await render("briefing"); try { history.replaceState(null, "", "#demo/briefing"); } catch (e) {}
    } catch (e) { alert("Impossible d’ouvrir la démo : " + e.message); }
    if (b) b.disabled = false;
  }
  async function leave() {
    try { await realFetch(API + "quitter", { method: "POST", headers: { "Content-Type": "application/json", "X-Arpagona": "1" }, body: "{}" }); } catch (e) {}
    cleanup(); chatLog = []; cache = {}; clients = null; try { history.replaceState(null, "", location.pathname); } catch (e) {}
    location.reload();   // retour à l'espace réel, rechargé proprement
  }
  function expired() {
    if (!on) return;
    cleanup(); chatLog = []; cache = {}; clients = null;
    neutral("La démo a expiré après 2 h. Les données fictives sont effacées.");
  }
  // Appelée par app.js juste après /api/me : si une démo est ouverte, elle reprend avant tout appel réel.
  async function sync(me) {
    available = !!(me && me.demo_laura);
    const b = $d("demo-toggle");
    if (b && !b.dataset.bound) { b.dataset.bound = "1"; b.addEventListener("click", () => (on ? leave() : enter())); }
    const lo = $d("logout");   // quitter la session pendant la démo : on ferme d'abord la démo (données purgées)
    if (lo && !lo.dataset.demoBound) {
      lo.dataset.demoBound = "1";
      lo.addEventListener("click", async (ev) => {
        if (!on) return;
        ev.preventDefault(); ev.stopImmediatePropagation();
        try { await realFetch(API + "quitter", { method: "POST", headers: { "Content-Type": "application/json", "X-Arpagona": "1" }, body: "{}" }); } catch (e) {}
        cleanup(); chatLog = []; cache = {}; clients = null; lo.click();
      }, true);
    }
    toggleBtn();
    if (!available) return false;
    const marque = (() => { try { return sessionStorage.getItem("dl-on") === "1"; } catch (e) { return false; } })();
    try {
      const res = await realFetch(API + "etat", { headers: { "X-Arpagona": "1" } });
      const st = res.ok ? await res.json() : null;
      if (st && st.actif) { activate(st); const h = (location.hash.match(/^#demo\/(\w+)/) || [])[1]; await render(h || "briefing"); return true; }
      if (!res.ok && marque) throw new Error("etat " + res.status);
    } catch (e) {
      if (marque) { neutral("Impossible de vérifier l’état de la démo. Aucune donnée n’est affichée."); return true; }   // jamais d'ouverture de l'espace réel en cas de doute
    }
    try { sessionStorage.removeItem("dl-on"); } catch (e) {}
    return false;
  }
  return { sync, enter, leave, active: () => on, _forTest: (v) => { on = !!v; }, net: () => ({ allowed: net.allowed, blocked: net.blocked, urls: net.urls.slice() }), VIEWS };
})();
if (typeof module !== "undefined") module.exports = DemoLaura;
