"use strict";
// Règle « À toi » (24/12/2026) : les questions à Thibaud vivent UNIQUEMENT dans l'onglet « À toi ».
// Un compte rendu n'affiche plus ni question ni boutons Oui/Non : seulement un statut neutre et le lien vers « À toi ».
(function () {
  let current = null;       // {task, sec, opts}

  // Le Sillage (Motion Lab, 18/12) : départ retenu, course nette, arrivée douce. Choix de Thibaud : flou ×1,2.
  // Une carte validée part (transform + opacity, flou court), la suivante monte, la réponse s'écrit. Mouvement réduit : fondu seul.
  const Sillage = window.Sillage || (window.Sillage = {
    GAIN: 1.2, PART_MS: 240,
    reduit() { return !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches); },
    // Fait partir `el`, puis appelle `fin()` une seule fois (jamais bloquant : repli minuté).
    valider(el, fin) {
      let fait = false; const un = () => { if (fait) return; fait = true; el.classList.remove("sillage-part"); fin(); };
      if (!el || !el.isConnected) { un(); return; }
      el.classList.add("sillage-part");
      setTimeout(un, this.reduit() ? 150 : this.PART_MS - 50);   // la suite arrive pendant que la traînée finit de s’effacer
    },
    // Fait monter / écrire les éléments passés (stagger 30-80 ms, non uniforme).
    arriver(nodes, cls) {
      const pas = [0, 40, 30, 70, 50, 80];
      Array.from(nodes).filter(Boolean).forEach((n, i) => {
        n.style.setProperty("--sillage-delai", (pas[i % pas.length] + (i > 5 ? 80 : 0)) + "ms");
        n.classList.add(cls || "sillage-monte");
        setTimeout(() => { n.classList.remove(cls || "sillage-monte"); n.style.removeProperty("--sillage-delai"); }, 700);
      });
    }
  });

  const when = (ts) => {
    const d = ts ? new Date(ts) : null;
    return d && !isNaN(d) ? d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
  };

  // Règle « À toi » (24/12/2026) : un compte rendu ne pose JAMAIS de question ni de choix à répondre.
  // Il montre seulement, en statut neutre, qu'une décision attend dans « À toi » (avec le lien), ou qu'elle y est prise.
  function paint(sec, task, dec, opts) {
    opts = opts || {};
    sec._sig = JSON.stringify(dec);
    sec.replaceChildren();
    const att = dec && dec.atoi, n = (dec && dec.answered) || 0;
    sec.dataset.open = att ? "1" : "0";
    if (opts.compact) sec.classList.add("rd-compact");
    if (!att && !n) return sec;
    sec.append(node("h3", att ? "Une question t’attend dans À toi" : "Décision prise dans À toi", "rd-title"));
    if (att) {
      const b = node("button", "Répondre dans À toi", "btn primary rd-atoi"); b.type = "button";
      b.onclick = () => { if (window.MCOpen) window.MCOpen({view: "pdca", item: "qcm"}); else { const t = document.querySelector('.tab[data-view="pdca"]'); if (t) t.click(); } };
      sec.append(b);
    } else if (n) {
      sec.append(node("p", n > 1 ? n + " décisions prises dans À toi." : "Décision prise dans À toi.", "hint"));
    }
    if (!opts.compact && dec && (dec.notes || []).length) {
      const box = node("details", "", "rd-more"); box.append(node("summary", "Précisions déjà notées sur ce compte rendu"));
      for (const x of dec.notes) box.append(node("p", "✎ " + x.text + (when(x.ts) ? " · " + when(x.ts) : ""), "hint rd-oldnote"));
      sec.append(box);
    }
    return sec;
  }

  function block(task, rp, opts) {
    const dec = rp && rp.decisions;
    if (!dec || (!dec.atoi && !dec.answered && !(dec.items && dec.items.length && (dec.notes || []).length))) { current = null; return null; }
    const sec = node("section", "", "rd");
    sec.id = "report-decisions"; sec.setAttribute("aria-label", "Décision dans À toi");
    paint(sec, task, dec, opts);
    current = { task, sec, opts };
    return sec;
  }

  // Synchronisation entre appareils : relit la fiche ouverte ; ne touche à rien pendant une saisie.
  async function refresh() {
    if (!current || !current.sec.isConnected) return;
    const { task, sec, opts } = current;
    try {
      const r = await (await fetch("/api/kanban/show?id=" + encodeURIComponent(task), { cache: "no-store" })).json();
      const dec = r && r.task && r.task.report && r.task.report.decisions;
      if (dec && JSON.stringify(dec) !== sec._sig && sec.isConnected) paint(sec, task, dec, opts);
    } catch (_) {}
  }
  setInterval(refresh, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

  // Pastille de tuile : renvoie vers « À toi » (jamais une question à répondre ici).
  function chip(rp) {
    const dec = rp && rp.decisions;
    if (!dec) return null;
    if (dec.atoi) return "❓ Dans À toi";
    return dec.answered ? "✔ Décision prise dans À toi" : null;
  }
  window.ReportDecisions = { block, refresh, chip };
})();
