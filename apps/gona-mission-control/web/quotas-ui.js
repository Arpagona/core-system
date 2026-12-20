"use strict";
// Quotas OpenAI Codex (5 h et semaine) dans le menu : deux jauges « % restant », réinitialisation (heure de Paris) et fraîcheur.
// Propriétaire seulement : le serveur répond 403 aux autres et la zone reste cachée. Aucune estimation : indisponible = dit tel quel.
(function () {
  const box = document.getElementById("quota-box");
  if (!box) return;
  const H = { "X-Arpagona": "1", "X-Gona": "1" };
  let last = null, off = false, busy = false;
  const el = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
  const ago = s => s < 45 ? "à l’instant" : s < 3600 ? "il y a " + Math.round(s / 60) + " min" : "il y a " + Math.round(s / 3600) + " h";
  const level = p => p <= 10 ? "bas" : p <= 30 ? "moyen" : "ok";
  function gauge(w) {
    const g = el("div", "quota-g");
    g.dataset.key = w.key;
    const head = el("div", "quota-head");
    head.appendChild(el("span", "quota-lab", w.key === "5h" ? "5 h" : "Semaine"));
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
    bar.setAttribute("aria-label", (w.key === "5h" ? "Quota 5 heures" : "Quota semaine") + " : " + w.remaining_pct + " % restant");
    const fill = el("i", "quota-fill " + level(w.remaining_pct)); fill.style.width = w.remaining_pct + "%";
    bar.appendChild(fill);
    g.append(head, bar, el("div", "quota-sub", "Réinitialisation " + (w.reset_paris || "inconnue") + " (Paris)"));
    return g;
  }
  function paint() {
    box.textContent = "";
    box.appendChild(el("p", "quota-title", "Quotas OpenAI"));
    if (!last) return;
    if (!last.ok) {
      const g = el("div", "quota-g indispo");
      g.append(el("div", "quota-head", "Indisponible"), el("div", "quota-sub", last.reason || "Source injoignable."));
      box.appendChild(g);
    } else {
      for (const w of last.windows) box.appendChild(gauge(w));
      const age = Math.max(0, (Date.now() - last.t) / 1000 + (last.age_s || 0));
      const f = el("div", "quota-fresh" + (last.stale ? " stale" : ""));
      f.append(el("span", null, (last.stale ? "Dernière mesure " : "Mesuré ") + ago(age) + (last.plan ? " · " + last.plan : "")));
      const b = el("button", "quota-refresh", "↻"); b.type = "button"; b.title = "Relire le suivi OpenAI"; b.setAttribute("aria-label", "Actualiser les quotas");
      b.addEventListener("click", ev => { ev.stopPropagation(); load(true); });
      f.appendChild(b);
      box.appendChild(f);
      if (last.stale) box.appendChild(el("div", "quota-sub", "Suivi OpenAI injoignable : mesure conservée, non actualisée."));
    }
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
      last = Object.assign(d, { t: Date.now() });
    } catch (_) {
      last = last && last.ok ? Object.assign(last, { stale: true }) : { ok: false, reason: "Serveur injoignable." };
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
