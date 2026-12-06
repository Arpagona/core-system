/* Comptes rendus : ce que l'agent du compte a produit seul (tâches de fond terminées). Lecture seule, par compte. */
const ComptesRendus = (() => {
  const $c = (id) => document.getElementById(id);
  const LABEL = { terminee: "Terminée", echouee: "En échec", arretee: "Arrêtée" };
  const TS = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" });
  let before = null;
  const make = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
  function card(item) {
    const el = make("article", "", "card"); el.dataset.cle = item.cle;
    el.append(make("h3", item.titre));
    const meta = make("p", "", "meta");
    meta.append(make("span", LABEL[item.statut] || item.statut, "tag" + (item.statut === "echouee" ? " bad" : "")), " " + TS.format(new Date(item.ts * 1000)));
    el.append(meta);
    const body = make("div", "", "compte-rendu-texte");
    if (window.MC && MC.renderMarkdown) body.innerHTML = MC.renderMarkdown(item.texte); else body.textContent = item.texte;   // markdown.js échappe tout le texte
    el.append(body);
    return el;
  }
  async function load(more) {
    const box = $c("reports-list"), status = $c("reports-status"), next = $c("reports-more");
    const res = await fetch("/api/comptes-rendus?limite=20" + (more && before ? "&avant=" + encodeURIComponent(before) : "")).catch(() => null);
    if (!res || res.status !== 200) { status.textContent = "Comptes rendus indisponibles pour l'instant."; return; }
    const data = await res.json();
    if (!more) box.replaceChildren();
    status.textContent = "";
    if (data.vide) {
      box.append(make("p", "Aucun compte rendu pour l'instant. Quand l'agent termine un travail de fond lancé depuis la Conversation, son compte rendu apparaît ici.", "hint"));
    }
    for (const item of data.items) box.append(card(item));
    before = data.suite; next.hidden = !data.suite;
  }
  function bind() { const n = $c("reports-more"); if (n) n.addEventListener("click", () => load(true)); }
  bind();
  return { load: () => load(false) };
})();
if (typeof module !== "undefined") module.exports = ComptesRendus;
