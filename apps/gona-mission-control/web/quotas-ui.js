"use strict";
// Quotas OpenAI Codex (5 h, semaine) et OpenCode Go (5 h, semaine, mois) dans le menu : jauges « % restant »,
// réinitialisation (heure de Paris) et fraîcheur. Propriétaire seulement : le serveur répond 403 aux autres et la zone
// reste cachée. Aucune estimation : indisponible = dit tel quel.
(function () {
  const box = document.getElementById("quota-box");
  if (!box) return;
  const H = { "X-Arpagona": "1", "X-Gona": "1" };
  let last = null, off = false, busy = false;
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
  const ago = s => s < 45 ? "à l’instant" : s < 3600 ? "il y a " + Math.round(s / 60) + " min" : "il y a " + Math.round(s / 3600) + " h";
  const level = p => p <= 10 ? "bas" : p <= 30 ? "moyen" : "ok";
  const LABELS = { "5h": "5 h", "7j": "Semaine", rolling: "5 h", weekly: "Semaine", monthly: "Mois" };
  const NAMES = { "5h": "5 heures", "7j": "semaine", rolling: "OpenCode 5 heures", weekly: "OpenCode semaine", monthly: "OpenCode mois" };
  const label = w => w.label || LABELS[w.key] || w.key;
  function gauge(w) {
    const g = el("div", "quota-g");
    g.dataset.key = w.key;
    const head = el("div", "quota-head");
    head.appendChild(el("span", "quota-lab", label(w)));
    if (!w.available) {
      g.classList.add("indispo");
      head.appendChild(el("span", "quota-val", "indisponible"));
      g.append(head, el("div", "quota-sub", w.note || "mesure absente"));
      return g;
    }
    head.appendChild(el("span", "quota-val", w.remaining_pct + " % restant"));
    const bar = el("div", "quota-bar");
    bar.setAttribute("role", "meter"); bar.setAttribute("aria-valuemin", "0"); bar.setAttribute("aria-valuemax", "100");
    bar.setAttribute("aria-valuenow", String(w.remaining_pct));
    bar.setAttribute("aria-label", "Quota " + (NAMES[w.key] || label(w)) + " : " + w.remaining_pct + " % restant");
    const fill = el("i", "quota-fill " + level(w.remaining_pct)); fill.style.width = w.remaining_pct + "%";
    bar.appendChild(fill);
    g.append(head, bar, el("div", "quota-sub", "Réinitialisation " + (w.reset_paris || "inconnue") + " (Paris)"));
    return g;
  }
  function fresh(block, name, extra) {
    const age = Math.max(0, (Date.now() - (block.t || Date.now())) / 1000 + (block.age_s || 0));
    const f = el("div", "quota-fresh" + (block.stale ? " stale" : ""));
    f.append(el("span", null, (block.stale ? "Dernière mesure " : "Mesuré ") + ago(age) + (extra ? " · " + extra : "")));
    const b = el("button", "quota-refresh", "↻"); b.type = "button"; b.title = "Relire " + name;
    b.setAttribute("aria-label", "Actualiser " + name);
    b.addEventListener("click", ev => { ev.stopPropagation(); load(true); });
    f.appendChild(b);
    return f;
  }
  function paintSource(block, title, name, extra, staleMsg) {
    box.appendChild(el("p", "quota-title", title));
    if (!block) return;
    if (!block.ok) {
      const g = el("div", "quota-g indispo");
      g.append(el("div", "quota-head", "Indisponible"), el("div", "quota-sub", block.reason || "Source injoignable."));
      box.appendChild(g);
      return;
    }
    for (const w of block.windows) box.appendChild(gauge(w));
    if (block.note) box.appendChild(el("div", "quota-sub", block.note));
    box.appendChild(fresh(block, name, extra));
    if (block.stale) box.appendChild(el("div", "quota-sub", staleMsg));
  }
  function paint() {
    box.textContent = "";
    paintSource(last, "Quotas OpenAI", "le suivi OpenAI", last && last.plan, "Suivi OpenAI injoignable : mesure conservée, non actualisée.");
    box.appendChild(el("div", "quota-sep"));
    paintSource(last && last.opencode, "Quotas OpenCode", "le suivi OpenCode", "OpenCode Go", "Suivi OpenCode injoignable : mesure conservée, non actualisée.");
    box.hidden = false;
  }
  async function load(force) {
    if (off || busy || document.getElementById("app-view")?.hidden) return;
    busy = true;
    try {
      const r = await fetch("/api/quotas" + (force ? "?refresh=1" : ""), { headers: H });
      if (r.status === 401) return;
      if (r.status === 403 || r.status === 404) { off = true; box.hidden = true; return; }
      const d = await r.json();
      const t = Date.now();
      last = Object.assign(d, { t });
      if (last.opencode) last.opencode.t = t;
    } catch (_) {
      if (last && (last.ok || (last.opencode && last.opencode.ok))) {
        last = Object.assign({}, last, { stale: true });
        if (last.opencode && last.opencode.ok) last.opencode = Object.assign({}, last.opencode, { stale: true });
      } else { last = { ok: false, reason: "Serveur injoignable." }; }
    } finally { busy = false; }
    paint();
  }
  load(false);
  const av = document.getElementById("app-view");
  if (av) new MutationObserver(() => { if (!av.hidden && !last) load(false); }).observe(av, { attributes: true, attributeFilter: ["hidden"] });
  setInterval(() => { if (document.hidden) return; if (!last || (Date.now() - last.t) > 240000) load(false); else paint(); }, 30000);
  document.getElementById("nav-toggle")?.addEventListener("click", () => { if (!last || (Date.now() - last.t) > 60000) load(false); else paint(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load(false); });
  window.__quotas = { load, paint: () => paint(), state: () => last };
})();
