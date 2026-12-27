/* Injecté par navigateur_service.py dans un « monde isolé » de chaque page : la page ne voit ni ce code ni ses variables.
   Rôle : repérer les champs secrets, lister les éléments pour GONA, masquer les secrets avant une capture. */
(() => {
  if (globalThis.__gona) return;
  const secrets = new WeakSet(), valeurs = new Set();
  const NOM = /pass(word|wd|phrase|code)|mot.?de.?passe|\bmdp\b|\bpwd\b|\bpin\b|cvv|cvc|\botp\b|one.?time|2fa|secret/i;
  const champ = e => e instanceof HTMLInputElement || e instanceof HTMLTextAreaElement;
  function secret(e) {
    if (!champ(e)) return false;
    if (e.type === "password" || secrets.has(e) || /password|one-time-code|cc-/i.test(e.autocomplete || "") ||
        NOM.test([e.name, e.id, e.placeholder, e.getAttribute("aria-label")].join(" ")) || (e.value && contient(e.value))) { secrets.add(e); return true; }
    return false;
  }
  const contient = t => { for (const v of valeurs) if (t.includes(v)) return true; return false; };
  function caviarder(t) { t = String(t || ""); for (const v of valeurs) t = t.split(v).join("•••"); return t; }
  function suivre(e) { if (secret(e) && e.value && e.value.length >= 4) { if (valeurs.size > 200) valeurs.clear(); valeurs.add(e.value); } }
  function* tout(racine) {
    for (const e of racine.querySelectorAll("*")) { yield e; if (e.shadowRoot) yield* tout(e.shadowRoot); }
  }
  const dire = o => { try { __nav(JSON.stringify(o)); } catch (e) {} };
  function focus(ev) {
    const e = ev.composedPath()[0];
    const texte = (champ(e) && !/^(button|submit|reset|checkbox|radio|file|image|range|color)$/.test(e.type)) || !!(e && e.isContentEditable);
    dire({ texte, secret: secret(e) });
  }
  addEventListener("focusin", focus, true);
  addEventListener("focusout", () => dire({ texte: false, secret: false }), true);
  addEventListener("input", ev => suivre(ev.composedPath()[0]), true);
  new MutationObserver(l => l.forEach(m => { if (m.oldValue === "password") { secrets.add(m.target); suivre(m.target); } }))
    .observe(document, { subtree: true, attributes: true, attributeFilter: ["type"], attributeOldValue: true });

  let refs = [], masques = [];
  const visible = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 1 && r.height > 1 && s.visibility !== "hidden" && s.display !== "none"; };
  function nom(e) {
    const l = e.labels && e.labels[0] ? e.labels[0].innerText : "";
    const par = (e.getAttribute("aria-labelledby") || "").split(/\s+/).map(i => i && document.getElementById(i)).filter(Boolean).map(x => x.innerText).join(" ");
    return caviarder(e.getAttribute("aria-label") || par || l || (champ(e) ? "" : e.innerText) || e.placeholder || e.title || e.name || e.alt || "").replace(/\s+/g, " ").trim().slice(0, 120);
  }
  const ACTIFS = "a[href],button,input:not([type=hidden]),textarea,select,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=tab],[role=menuitem],[role=option],[role=combobox],[contenteditable=''],[contenteditable=true]";
  function dessus(x, y) {
    let d = document, e = d.elementFromPoint(x, y);
    while (e && e.shadowRoot) { const f = e.shadowRoot.elementFromPoint(x, y); if (!f || f === e) break; e = f; }
    return e;
  }
  const options = e => [...e.options].slice(0, 500).map((o, i) => ({ i, t: o.text.slice(0, 200), sel: o.selected, off: o.disabled }));
  let liste = null;
  globalThis.__gona = {
    lire() {
      for (const e of tout(document)) if (champ(e)) suivre(e);
      refs = []; const el = [];
      for (const e of tout(document)) {
        if (el.length >= 300) break;
        if (!e.matches(ACTIFS) || !visible(e)) continue;
        refs.push(e); const o = { ref: refs.length, genre: e.tagName.toLowerCase() + (e.type && e.tagName === "INPUT" ? ":" + e.type : ""), nom: nom(e) };
        if (champ(e)) { if (secret(e)) { o.secret = true; o.rempli = !!e.value; } else if (/checkbox|radio/.test(e.type)) o.coche = e.checked; else o.valeur = caviarder(e.value).slice(0, 2000); }
        if (e.tagName === "SELECT") o.options = options(e).map(x => (x.sel ? "* " : "") + x.t).slice(0, 60);
        if (e.disabled) o.inactif = true;
        el.push(o);
      }
      return { titre: caviarder(document.title), texte: caviarder(document.body ? document.body.innerText : "").slice(0, 20000), elements: el };
    },
    cible(n) {
      const e = refs[n - 1]; if (!e || !e.isConnected) return { erreur: "Élément disparu : relis la page" };
      e.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
      const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, d = dessus(x, y);
      const label = e.labels && [...e.labels].some(l => d && l.contains(d));
      if (!d || !(e === d || e.contains(d) || d.contains(e) && !d.matches("body,html") || label || (e.getRootNode().host && e.getRootNode().host.contains(d)))) return { erreur: "Élément recouvert ou hors écran" };
      return { x, y, secret: secret(e), saisissable: champ(e) || e.isContentEditable, select: e.tagName === "SELECT", fichier: e.type === "file" };
    },
    toutSelectionner(n) { const e = refs[n - 1]; e.focus(); if (e.select) e.select(); else getSelection().selectAllChildren(e); },
    valeur(n) { const e = refs[n - 1]; return e && !secret(e) ? (champ(e) ? e.value : e.innerText) : null; },
    choisir(n, texte) {
      const e = refs[n - 1]; if (!e || e.tagName !== "SELECT") return false;
      const o = [...e.options].find(o => !o.disabled && (o.text.trim() === texte || o.value === texte)); if (!o) return false;
      e.value = o.value; o.selected = true; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true })); return true;
    },
    selectSous(x, y) { const e = dessus(x, y); if (!e || e.tagName !== "SELECT" || e.disabled) return null; liste = e; e.focus(); return { options: options(e), multiple: e.multiple }; },
    choisirListe(i) { if (!liste || !liste.isConnected || !liste.options[i]) return false; const o = liste.options[i]; o.selected = liste.multiple ? !o.selected : true; liste.dispatchEvent(new Event("input", { bubbles: true })); liste.dispatchEvent(new Event("change", { bubbles: true })); return true; },
    selection() {
      let e = document.activeElement; while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
      if (champ(e) && e.selectionStart != null) return secret(e) ? "" : e.value.slice(e.selectionStart, e.selectionEnd);
      return String(getSelection());
    },
    /* Capture pour GONA : champs secrets et cadres d'un autre site rendus transparents, puis remis tels quels. */
    masquer() {
      this.demasquer();
      for (const e of tout(document)) {
        let cache = secret(e);
        if (e.tagName === "IFRAME" || e.tagName === "FRAME") cache = true;
        if (cache) { masques.push([e, e.getAttribute("style")]); e.style.setProperty("transition", "none", "important"); e.style.setProperty("opacity", "0", "important"); }
      }
      return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r(true))));
    },
    demasquer() { for (const [e, s] of masques) { if (s == null) e.removeAttribute("style"); else e.style.cssText = s; } masques = []; }
  };
})();
