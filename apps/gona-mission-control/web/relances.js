/* Relances de devis (GONA personnelle). Données propres à GONA ; rien n'est envoyé d'ici. */
const Relances = (() => {
  const $r = (id) => document.getElementById(id);
  const df = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" });
  let message = "", onRef = null;
  const ADRESSE = /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/;
  async function call(path, body) {
    const r = await fetch(path, { method: "POST", headers: HEADERS, body: JSON.stringify(body) }).catch(() => null);
    const data = r ? await r.json().catch(() => ({})) : {};
    return { ok: !!r && r.status < 300, status: r ? r.status : 0, data };
  }
  function badge(n) {
    const b = $r("relances-badge"); if (!b) return;
    b.hidden = !n; b.textContent = String(n || "");
    b.setAttribute("aria-label", n + " relance(s) à traiter");
  }
  async function refreshBadge() {
    try { const r = await fetch("/api/relances"); if (r.status === 200) badge((await r.json()).a_traiter || 0); } catch (e) {}
  }
  function sourceLine(src) {
    if (!src.configuree) return "Aucune messagerie branchée : sans lecture des réponses, tu confirmes toi-même « aucune réponse reçue » (24 h).";
    if (!src.derniere_lecture) return "Messagerie : pas encore lue.";
    const when = new Date(src.derniere_lecture * 1000).toLocaleString("fr-FR");
    return src.ok ? "Messagerie lue en lecture seule le " + when + "." : "Dernière lecture de la messagerie en échec (" + when + ") : l'absence de réponse n'est pas prouvée.";
  }
  async function load() {
    const res = await fetch("/api/relances").catch(() => null);
    if (!res || res.status !== 200) return;
    const data = await res.json();
    const box = $r("relances-list"); box.replaceChildren();
    badge(data.a_traiter || 0);
    box.append(node("p", sourceLine(data.source || {}), "hint"));
    if (message && !onRef) box.append(node("p", message, "hint"));
    if (!data.devis.length) { box.append(node("p", "Aucun devis enregistré.", "hint")); return; }
    for (const q of data.devis) box.append(card(q));
  }
  function card(q) {
    const el = document.createElement("article"); el.className = "card"; el.dataset.devis = q.ref;
    el.append(node("h3", q.ref + " — " + q.client + " — " + q.objet + (q.fictif ? " (fictif)" : "")));
    if (message && onRef === q.ref) { const m = node("p", message, "notice"); m.setAttribute("role", "status"); el.append(m); }
    const r = q.relance, open = r && ["proposee", "a_verifier"].includes(r.statut);
    const meta = node("p", "", "meta");
    meta.append(node("span", r ? r.libelle : "Avant l’échéance", "tag" + (open ? " wait" : "")),
      " envoyé le " + df.format(new Date(q.envoye_le * 1000)) + " · relance prévue le " + df.format(new Date(q.relance_le * 1000)));
    el.append(meta);
    const rep = q.reponse;
    el.append(node("p", rep.etat === "recue" ? "Réponse reçue le " + df.format(new Date(rep.recue_le * 1000)) + (rep.de ? " (" + rep.de + ")" : "")
      : rep.etat === "aucune" ? "Aucune réponse reçue (vérifié)"
      : "Réponse non vérifiable : aucune source récente. Ce n’est pas une absence de réponse.", "meta"));
    const choose = r && r.statut === "proposee" && r.choix_obligatoire;
    let chosen = null; const list = document.createElement("ul");
    for (const c of q.contacts) {
      const li = document.createElement("li");
      if (choose && c.courriel) {
        const label = document.createElement("label"), radio = document.createElement("input");
        radio.type = "radio"; radio.name = "contact-" + q.id; radio.value = c.id; radio.addEventListener("change", () => { chosen = c.id; });
        label.append(radio, " " + c.nom + " — " + c.courriel + (c.homonyme ? " (même nom que d’autres contacts du dossier)" : "")); li.append(label);
      } else li.textContent = c.nom + " — " + (c.courriel || "adresse manquante") + (c.homonyme ? " (homonyme)" : "");
      list.append(li);
    }
    el.append(node("p", "Destinataire(s) du dossier :", "meta"), list);
    if (choose) el.append(node("p", "Plusieurs contacts : choisis le bon destinataire. Rien n’est choisi à ta place.", "hint"));
    if (r && r.blocage) el.append(node("p", "Blocage : " + r.blocage + ". Complète le dossier, aucune adresse n’est devinée.", "hint"));
    if (r && r.statut === "reportee" && r.reporte_jusqu_au) el.append(node("p", "Reportée jusqu’au " + df.format(new Date(r.reporte_jusqu_au * 1000)) + ".", "meta"));
    if (r && r.brouillon) {
      const d = node("div", "", "relance-brouillon"); d.append(node("p", "À : " + r.brouillon.a, "meta"), node("p", "Objet : " + r.brouillon.objet, "meta"),
        node("pre", r.brouillon.corps, "relance-corps"), node("p", "Texte prêt à copier. Rien n’est envoyé depuis GONA.", "hint")); el.append(d);
    }
    const actions = node("div", "", "actions");
    const act = (label, cls, fn) => { const b = node("button", label, "btn" + (cls ? " " + cls : "")); b.type = "button";
      b.addEventListener("click", async () => { b.disabled = true; await fn(); }); actions.append(b); };
    const done = async (out, okMsg, failMsg) => { message = out.ok ? okMsg : (out.data.error || failMsg); onRef = q.ref; await load(); onRef = null; message = ""; };
    if (r && r.actions.includes("preparer")) act("Préparer le texte", "", async () => done(await call("/api/relances/preparer", { id: r.id, contact_id: chosen }), "Texte préparé ci-dessous. Rien n’est envoyé.", "Préparation impossible."));
    if (r && r.actions.includes("confirmer")) act("Confirmer : aucune réponse reçue", "", async () => done(await call("/api/relances/confirmer", { id: q.id }), "Confirmation enregistrée (valable 24 h).", "Confirmation impossible."));
    if (r && r.actions.includes("reporter")) for (const j of [3, 7, 14]) act("Reporter de " + j + " j", "ghost", async () => done(await call("/api/relances/reporter", { id: r.id, jours: j }), "Relance reportée de " + j + " jours.", "Report impossible."));
    if (rep.etat !== "recue" && (!r || r.statut !== "preparee")) act("Le client a répondu", "ghost", async () => done(await call("/api/relances/reponse", { id: q.id }), "Réponse enregistrée : aucune relance.", "Échec."));
    if (actions.children.length) el.append(actions);
    return el;
  }
  function bind() {
    const f = $r("devis-form"); if (!f) return;
    f.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const contacts = $r("devis-contacts").value.split("\n").map(l => l.trim()).filter(Boolean).map(l => {
        const m = l.match(/^(.*?)\s*<([^>]*)>\s*$/); return m ? { nom: m[1].trim(), courriel: m[2].trim() || null } : { nom: l, courriel: null };
      });
      const at = (v) => new Date(v + "T09:00:00").getTime() / 1000;
      const out = await call("/api/relances/devis", { ref: $r("devis-ref").value, client: $r("devis-client").value, objet: $r("devis-objet").value,
        envoye_le: at($r("devis-envoye").value), relance_le: at($r("devis-relance").value), contacts, fictif: $r("devis-fictif").checked });
      $r("devis-status").textContent = out.ok ? "Devis enregistré." : (out.data.error || "Enregistrement impossible.");
      if (out.ok) { f.reset(); load(); }
    });
  }
  bind(); refreshBadge(); setInterval(refreshBadge, 30000);
  return { load, refreshBadge, ADRESSE };
})();
