"use strict";
// Décisions d'un compte rendu : Oui / Non par question + réponse libre, DANS la fiche (carte terminée, jamais relancée).
// Le serveur détecte les questions (report_decisions.py), mémorise les réponses (même vue sur tous les appareils),
// les note sur la carte d'origine et accuse réception dans le fil. Ici : rendu et envoi seulement.
(function () {
  const H = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1" };
  const acks = {};          // accusés de la session (clé de décision → texte)
  const errs = {};
  let current = null;       // {task, sec}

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
  async function post(body) {
    const r = await fetch("/api/report/answer", { method: "POST", headers: H, body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (_) {}
    if (!r.ok || d.error) throw new Error(d.error || "Réponse refusée");
    return d;
  }
  const sourceText = (a) => {
    if (a.source === "a-toi") return "répondu dans « À toi »";
    if (a.source && a.source.startsWith("acquis:")) return "acquis · " + a.source.slice(7);
    return "enregistré" + (a.ts ? " le " + when(a.ts) : "");
  };

  function item(task, d, sec, opts) {
    opts = opts || {};
    const el = node("article", "", "rd-item"); el.dataset.key = d.key; el.dataset.state = d.answer ? "done" : "open";
    const q = node("p", "", "rd-q");
    q.append(node("span", String(d.n), "rd-n"), node("span", d.question, "rd-qt"));
    el.append(q);
    const choices = Array.isArray(d.choices) ? d.choices : [];
    if (choices.length || d.reco_text) {   // ce que veut dire Oui, ce que veut dire Non, et la recommandation
      const help = node("div", "", "rd-help");
      for (const c of choices) if (c.detail) help.append(node("p", c.label + " : " + c.detail, "rd-choice-detail"));
      if (d.reco) help.append(node("p", "Recommandation : " + (d.reco === "oui" ? "Oui" : "Non") + (d.reco_text ? " — " + d.reco_text : ""), "rd-reco-line"));
      else if (d.reco_text) help.append(node("p", "Recommandation : " + d.reco_text, "rd-reco-line"));
      el.append(help);
    }
    const st = node("p", "", "rd-status"); st.setAttribute("role", "status"); st.setAttribute("aria-live", "polite");
    const err = node("p", errs[d.key] || "", "error rd-err"); err.hidden = !errs[d.key];
    const busy = (on) => el.querySelectorAll("button,textarea").forEach(b => { b.disabled = on; });
    const go = async (choice, text) => {
      busy(true); st.textContent = "Envoi…"; errs[d.key] = ""; err.hidden = true;
      try {
        const r = await post({ task, key: d.key, choice, text: text || "" });
        acks[d.key] = r.ack || "Transmis.";
        if (r.decisions) Sillage.valider(el, () => { paint(sec, task, r.decisions, opts); Sillage.arriver(sec.querySelectorAll('.rd-item[data-key="' + d.key + '"] .rd-status'), "sillage-ecrit"); });
      } catch (e) { errs[d.key] = e.message; st.textContent = ""; err.textContent = e.message; err.hidden = false; busy(false); }
    };
    const free = node("form", "", "rd-free"); free.hidden = true;
    const ta = node("textarea", "", "rd-text"); ta.rows = 3; ta.maxLength = 2000; ta.placeholder = "Ta réponse…"; ta.setAttribute("aria-label", "Ta réponse à la décision " + d.n);
    const send = node("button", "Envoyer", "btn primary rd-send"); send.type = "submit";
    free.append(ta, send);
    free.addEventListener("submit", ev => { ev.preventDefault(); if(ta.value.trim()) go("libre", ta.value); });
    const actions = node("div", "", "rd-actions");
    const mk = (label, cls, fn, reco, detail) => {
      const b = node("button", "", "btn rd-btn " + cls); b.type = "button"; b.onclick = fn;
      b.append(node("span", label, "rd-btn-label"));
      if (reco) { b.classList.add("reco"); b.append(node("small", "recommandé", "rd-reco")); }
      if (detail) b.append(node("small", detail, "rd-btn-detail"));
      return b;
    };
    const open = () => { free.hidden = false; ta.focus(); };
    if (d.closed) actions.append(mk("Oui", "gate-yes", () => go("oui"), d.reco === "oui", ""), mk("Non", "gate-no", () => go("non"), d.reco === "non", ""));
    actions.append(mk(d.closed ? "Autre réponse…" : "Répondre…", "ghost", open));
    if (d.answer) {
      const a = d.answer;
      st.append(node("span", a.choice === "libre" ? "✎ " + a.label : (a.choice === "oui" ? "✔ " : "✖ ") + a.label, "rd-chip rd-chip-" + a.choice),
                node("span", " " + sourceText(a), "rd-when"));
      el.append(st);
      if (acks[d.key]) el.append(node("p", acks[d.key], "hint rd-ack"));
      if (a.source !== "a-toi") {   // « Modifier » rouvre les mêmes boutons ; l'ancienne réponse reste affichée jusqu'au nouvel envoi
        const mod = node("button", "Modifier", "btn ghost rd-mod"); mod.type = "button"; actions.hidden = true;
        mod.onclick = () => { actions.hidden = false; mod.hidden = true; };
        el.append(mod, actions, free, err);
      }
      return el;
    }
    if (d.where) el.append(node("p", "Cette question est aussi dans « À toi » : une seule réponse suffit, elle y est reportée.", "hint rd-where"));
    el.append(actions, free, st, err);
    return el;
  }

  function notes(task, dec, sec) {
    const box = node("details", "", "rd-more");
    box.append(node("summary", "Autre précision sur ce compte rendu"));
    for (const n of dec.notes || []) box.append(node("p", "✎ " + n.text + (when(n.ts) ? " · " + when(n.ts) : ""), "hint rd-oldnote"));
    const f = node("form", "", "rd-free"), ta = node("textarea", "", "rd-text"), b = node("button", "Envoyer", "btn primary rd-send");
    ta.rows = 3; ta.maxLength = 2000; ta.placeholder = "Une précision, une consigne, une autre idée…"; ta.setAttribute("aria-label", "Précision sur ce compte rendu"); b.type = "submit";
    const msg = node("p", "", "hint rd-ack"); msg.setAttribute("role", "status"); msg.setAttribute("aria-live", "polite");
    f.append(ta, b); box.append(f, msg);
    f.addEventListener("submit", async ev => {
      ev.preventDefault(); if (!ta.value.trim()) return;
      ta.disabled = b.disabled = true; msg.textContent = "Envoi…";
      try { const r = await post({ task, note: ta.value }); acks._note = r.ack; if (r.decisions) paint(sec, task, r.decisions); }
      catch (e) { msg.textContent = e.message; ta.disabled = b.disabled = false; }
    });
    if (acks._note) { msg.textContent = acks._note; }
    if ((dec.notes || []).length || acks._note) box.open = true;
    return box;
  }

  function paint(sec, task, dec, opts) {
    opts = opts || {};
    sec._sig = JSON.stringify(dec);
    const left = dec.open, total = dec.items.length;
    sec.replaceChildren();
    const h = node("h3", left ? (left > 1 ? left + " décisions à prendre" : "1 décision à prendre") : (total > 1 ? "Décisions prises ✔" : "Décision prise ✔"), "rd-title");
    sec.dataset.open = String(left);
    if (opts.compact) sec.classList.add("rd-compact");
    sec.append(h);
    if (!opts.compact) sec.append(node("p", left ? "Réponds ici : ta réponse est notée sur cette carte et transmise à GONA. La tâche terminée n’est pas relancée." : "Réponses notées sur cette carte et transmises à GONA. Tu peux encore les modifier ; la tâche n’est pas relancée.", "hint rd-lead"));
    for (const d of dec.items) sec.append(item(task, d, sec, opts));
    if (!opts.compact) sec.append(notes(task, dec, sec));
  }

  function block(task, rp, opts) {
    const dec = rp && rp.decisions;
    if (!dec || !dec.items || !dec.items.length) { current = null; return null; }
    const sec = node("section", "", "rd");
    sec.id = "report-decisions"; sec.setAttribute("aria-label", "Décisions du compte rendu");
    paint(sec, task, dec, opts);
    current = { task, sec, opts };
    return sec;
  }

  // Synchronisation entre appareils : relit la fiche ouverte ; ne touche à rien pendant une saisie.
  async function refresh() {
    if (!current || !current.sec.isConnected) return;
    const { task, sec, opts } = current;
    if (sec.contains(document.activeElement) && document.activeElement.matches("textarea")) return;
    if ([...sec.querySelectorAll("textarea")].some(t => t.value.trim()) || sec.querySelector("[disabled]")) return;
    try {
      const r = await (await fetch("/api/kanban/show?id=" + encodeURIComponent(task), { cache: "no-store" })).json();
      const dec = r && r.task && r.task.report && r.task.report.decisions;
      if (dec && JSON.stringify(dec) !== sec._sig && sec.isConnected) paint(sec, task, dec, opts);
    } catch (_) {}
  }
  setInterval(refresh, 8000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });

  // Pastille de tuile : « 3 décisions à prendre » (ouvre la fiche à l'endroit des décisions).
  function chip(rp) {
    const dec = rp && rp.decisions;
    if (!dec || !dec.items || !dec.items.length) return null;
    return dec.open ? "❓ " + dec.open + (dec.open > 1 ? " décisions à prendre" : " décision à prendre") : "✔ Décisions prises";
  }
  window.ReportDecisions = { block, refresh, chip };
})();
