/* Onglet « PDCA » : deux projets (LAB3D, ARPAGONA), une seule chose à lire : la tâche suivante et son urgence.
   Le détail Plan / Do / Check / Act est replié. Lecture seule : rien n'est envoyé d'ici. */
const PdcaUI = (() => {
  const $p = (id) => document.getElementById(id);
  const KEY = "arpagona.pdca.onglet";
  const ORDRE = ["lab3d", "arpagona"];
  const NOMS = { lab3d: "LAB3D", arpagona: "ARPAGONA" };
  const df = new Intl.DateTimeFormat("fr-FR", { weekday: "short", day: "numeric", month: "short" });
  const jour = (iso) => df.format(new Date(iso + "T12:00:00"));
  let data = null, courant = null;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const date = (iso) => iso.split("-").reverse().join("/");

  function ouvrir(carte) {
    if (carte && typeof openCard === "function") openCard(carte.id);
  }

  function prochaine(d) {
    const p = d.prochaine;
    const box = el("section", null, "pdca-next");
    if (!p) {
      box.dataset.urgence = "vert";
      box.append(el("p", "Rien à faire pour l'instant.", "pdca-action"));
      return box;
    }
    box.dataset.urgence = p.urgence;
    box.setAttribute("aria-label", "Tâche suivante, urgence " + p.urgence);
    box.append(el("p", "● " + p.urgence_libelle, "pdca-badge"));
    box.append(el("p", p.action, "pdca-action"));
    const meta = el("p", "⏱ " + p.duree + (p.echeance ? (p.echeance < data.aujourdhui ? " · en retard depuis le " : " · pour le ") + jour(p.echeance) : ""), "pdca-meta");
    box.append(meta);
    if (p.carte) {
      const b = el("button", "Ouvrir la carte →", "btn pdca-open");
      b.type = "button"; b.title = p.carte.titre;
      b.addEventListener("click", () => ouvrir(p.carte));
      box.append(b);
    }
    return box;
  }

  function bloc(titre, lettre, ...kids) {
    const s = el("section", null, "pdca-bloc");
    const h = el("h3"); h.append(el("span", lettre, "pdca-lettre"), " " + titre);
    s.append(h, ...kids);
    return s;
  }
  const liste = (items) => { const u = el("ul", null, "pdca-liste"); for (const t of items) u.append(typeof t === "string" ? el("li", t) : t); return u; };

  function detail(d) {
    const det = el("details", null, "pdca-detail");
    det.append(el("summary", "Voir le PDCA (Plan · Do · Check · Act)"));
    const plan = d.plan || {};
    const planKids = [el("p", plan.objectif || "Objectif non renseigné.", "pdca-objectif")];
    for (const c of plan.chiffres || []) planKids.push(el("p", "• " + c));
    if (plan.echeance) planKids.push(el("p", "Échéance : " + date(plan.echeance) + (plan.echeance_passee ? " (dépassée)" : ""), "meta"));
    if (plan.note) planKids.push(el("p", plan.note, "hint"));
    det.append(bloc("Plan", "P", ...planKids));
    const faire = d.do.length ? liste(d.do.map((c) => {
      const li = el("li"); const b = el("button", c.titre, "pdca-lien"); b.type = "button";
      b.addEventListener("click", () => ouvrir(c));
      li.append(b, c.attend_thibaud ? el("span", " · attend ta décision", "tag") : ""); return li;
    })) : el("p", "Aucune carte en focus pour ce projet.", "hint");
    det.append(bloc("Do · en cours", "D", faire));
    const ind = (d.check || []).map((i) => el("li", i.nom + " : " + i.valeur + (i.cible ? " / " + i.cible : "") + (i.maj ? " (relevé du " + date(i.maj) + ")" : "")));
    det.append(bloc("Check · indicateurs", "C", ind.length ? liste(ind) : el("p", "Aucun indicateur relevé.", "hint")));
    det.append(bloc("Act · ajustements", "A", (d.act || []).length ? liste(d.act) : el("p", "Aucun ajustement décidé.", "hint")));
    if (d.ensuite && d.ensuite.length) det.append(bloc("Ensuite", "→", liste(d.ensuite.map((e) => e.action + " · " + e.duree))));
    if (d.erreurs && d.erreurs.length) det.append(el("p", "Source à vérifier : " + d.erreurs.join(" ; "), "hint"));
    return det;
  }

  function render() {
    const root = $p("pdca-root"); root.replaceChildren();
    const doms = ORDRE.filter((k) => data.domaines[k]);
    if (!doms.length) { root.append(el("p", "Aucun PDCA configuré.", "hint")); return; }
    if (!doms.includes(courant)) courant = doms[0];
    const tabs = el("div", null, "pdca-tabs"); tabs.setAttribute("role", "tablist");
    for (const k of doms) {
      const b = el("button", NOMS[k] || k, "pdca-tab" + (k === courant ? " on" : ""));
      b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", String(k === courant)); b.dataset.domaine = k;
      const u = data.domaines[k].prochaine && data.domaines[k].prochaine.urgence;
      if (u) b.dataset.urgence = u;
      b.addEventListener("click", () => { courant = k; try { localStorage.setItem(KEY, k); } catch (e) {} render(); });
      tabs.append(b);
    }
    root.append(tabs);
    const d = data.domaines[courant];
    const panel = el("div", null, "pdca-panel"); panel.setAttribute("role", "tabpanel");
    panel.append(prochaine(d), detail(d));
    root.append(panel);
  }

  async function load() {
    const root = $p("pdca-root");
    const res = await fetch("/api/pdca").catch(() => null);
    if (!res || res.status !== 200) { root.replaceChildren(el("p", "PDCA indisponible pour le moment.", "error")); return; }
    const s = await res.json();
    if (!s.enabled) { root.replaceChildren(el("p", "PDCA non configuré sur cette installation.", "hint")); return; }
    data = s;
    try { courant = courant || localStorage.getItem(KEY); } catch (e) {}
    render();
  }
  return { load, render, _set(d, c) { data = d; courant = c; } };
})();
if (typeof module !== "undefined") module.exports = PdcaUI;
