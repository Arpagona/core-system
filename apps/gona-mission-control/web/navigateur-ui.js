/* Onglet « Navigateur » : l'écran du Chrome partagé, et les gestes de Thibaud vers lui.
   Le serveur décide qui a la main ; cette page l'affiche. Aucune frappe ni image n'est gardée ici.
   Tout texte venu d'un site (titre, adresse, boîte de dialogue) est inséré par textContent. */
const Navigateur = (() => {
  const R = "/api/navigateur/";
  const el = (tag, cls, text, attrs) => {
    const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text;
    for (const k in attrs || {}) e.setAttribute(k, attrs[k]);
    return e;
  };
  const btn = (cls, text, label, f) => { const b = el("button", cls, text, { type: "button" }); if (label) { b.setAttribute("aria-label", label); b.title = label; } b.addEventListener("click", f); return b; };
  let ui = null, flux = null, v = "", etat = {}, image = null, ouvert = false, demarrage = false, vueEnvoyee = "", modale = "";

  async function poster(op, corps, brut) {
    const r = await fetch(R + op, { method: "POST", headers: brut ? Object.assign({ "X-Gona": "1", "Content-Type": "application/octet-stream" }, brut) : { "Content-Type": "application/json", "X-Gona": "1" }, body: brut ? corps : JSON.stringify(corps || {}) });
    const d = await r.json().catch(() => ({ error: "Serveur momentanément indisponible" }));
    if (!r.ok) throw Object.assign(new Error(d.error || "Refusé"), { code: d.code });
    return d;
  }
  const faire = (op, corps) => poster(op, corps).catch(e => dire(e.message));
  let tDire = 0;
  function dire(t) { ui.avis.textContent = t || ""; ui.avis.hidden = !t; clearTimeout(tDire); if (t) tDire = setTimeout(() => { ui.avis.hidden = true; }, 6000); }

  // ---- gestes : file ordonnée, un envoi à la fois ; les survols et défilements en attente sont fusionnés ----
  let file = [], enCours = false;
  function envoyer(e) {
    if (!etat.marche) return;
    const der = file[file.length - 1];
    if (der && der.t === e.t && e.t === "m") Object.assign(der, e);
    else if (der && der.t === "w" && e.t === "w") { der.dx += e.dx; der.dy += e.dy; der.x = e.x; der.y = e.y; }
    else file.push(e);
    vider();
  }
  async function vider() {
    if (enCours || !file.length) return;
    enCours = true;
    const ev = file.splice(0, 100);
    try { await poster("entree", { tid: image ? image.tid : etat.actif, ev }); }
    catch (e) { file = []; if (e.code !== "onglet") dire(e.message); }
    enCours = false;
    if (file.length) vider();
  }

  // ---- image ----
  let accuse = 0, accuseEnCours = false;
  async function accuser(n) {      // toujours le dernier numéro affiché, un seul accusé en vol
    accuse = n; if (accuseEnCours) return; accuseEnCours = true;
    let dit = 0; while (dit !== accuse) { dit = accuse; try { await poster("vu", { v, n: dit }); } catch (e) { break; } }
    accuseEnCours = false;
  }
  function peindre(m) {
    const im = new Image();
    im.onload = () => {
      if (image && m.n < image.n) return;
      const c = ui.toile; if (c.width !== im.naturalWidth || c.height !== im.naturalHeight) { c.width = im.naturalWidth; c.height = im.naturalHeight; }
      c.getContext("2d").drawImage(im, 0, 0);
      image = { n: m.n, w: m.w, h: m.h, tid: m.tid }; ui.toile.dataset.n = m.n; ui.attente.hidden = true;
      accuser(m.n);
    };
    im.onerror = () => accuser(m.n);
    im.src = "data:image/jpeg;base64," + m.d;
  }
  const point = ev => { const r = ui.toile.getBoundingClientRect(); return { x: Math.max(0, Math.min(image.w - 1, (ev.clientX - r.left) / r.width * image.w)), y: Math.max(0, Math.min(image.h - 1, (ev.clientY - r.top) / r.height * image.h)) }; };

  function envoyerVue() {
    if (!ouvert || !flux) return;
    const s = ui.scene.getBoundingClientRect(); if (s.width < 50 || s.height < 50) return;
    const t = { w: Math.round(Math.max(320, s.width)), h: Math.round(Math.max(300, s.height)), k: Math.min(2, window.devicePixelRatio || 1) };
    const c = JSON.stringify(t); if (c === vueEnvoyee) return; vueEnvoyee = c;
    faire("vue", t);
  }

  // ---- état ----
  function appliquer(e) {
    const avant = etat; etat = e;
    const fin = e.connexion === "fermeture", fen = fin || e.connexion === "ouverte"; if (fen) demarrage = false;
    if (!e.marche && !fen && !demarrage && !avant.type) return demarrer();
    if (e.marche) demarrage = false;
    if (avant.actif !== e.actif) { image = null; file = []; }
    const moi = e.main === "thibaud";
    ui.racine.dataset.main = e.marche ? e.main : "arret";
    ui.etat.textContent = fen ? "Connexion sur le Ryzen" : !e.marche ? (demarrage ? "Démarrage…" : "Navigateur arrêté") : moi ? "Thibaud a la main" : e.action || "GONA peut agir";
    ui.main.textContent = moi ? "Rendre la main à GONA" : "Prendre la main"; ui.main.hidden = !e.marche; ui.main.classList.toggle("primary", moi);
    ui.message.textContent = e.message ? "GONA : " + e.message : ""; ui.message.hidden = !e.message;
    ui.attente.hidden = !!(e.marche && image);
    ui.attenteTexte.textContent = fin ? "Enregistrement de la connexion, moins d’une minute…" : fen ? "Une fenêtre Chrome est ouverte sur l’écran du Ryzen. Connecte-toi à Google dedans, puis ferme-la. La page revient ici toute seule." : e.marche || demarrage ? "Ouverture du navigateur…" : "Le navigateur est arrêté. Tes sessions sont gardées.";
    ui.relancer.hidden = !!(e.marche || demarrage || fen); ui.fini.hidden = !fen || fin;
    ui.google.hidden = !(e.marche && e.connexion);
    ui.googleTexte.textContent = e.connexion === "refusee" ? "Google refuse la connexion ici, car ce navigateur est piloté par un logiciel." : "Google n’accepte pas la connexion dans cet onglet. Passe par une fenêtre Chrome normale, sur l’écran du Ryzen.";
    ui.arreter.hidden = !e.marche;
    if (document.activeElement !== ui.adresse) ui.adresse.value = e.url === "about:blank" ? "" : e.url || "";
    ui.recharger.textContent = e.charge ? "×" : "↻"; ui.recharger.setAttribute("aria-label", e.charge ? "Arrêter le chargement" : "Recharger");
    if (e.avis && e.avis !== avant.avis) dire(e.avis);
    const cle = JSON.stringify([e.onglets, e.actif]);
    if (ui.onglets.dataset.cle !== cle) {
      ui.onglets.dataset.cle = cle;
      ui.onglets.replaceChildren(...(e.onglets || []).map(o => {
        const d = el("div", "nav-onglet" + (o.id === e.actif ? " actif" : ""));
        const nom = o.titre || o.url.replace(/^https?:\/\/(www\.)?/, "") || "Nouvel onglet", b = btn("nav-onglet-nom", nom === "about:blank" ? "Nouvel onglet" : nom, "", () => faire("onglet", { op: "activer", id: o.id }));
        if (o.id === e.actif) b.setAttribute("aria-current", "true");
        d.append(b, btn("nav-onglet-x", "×", "Fermer l’onglet", () => faire("onglet", { op: "fermer", id: o.id })));
        return d;
      }), btn("nav-plus", "+", "Nouvel onglet", () => faire("onglet", { op: "nouveau" })));
    }
    // Champ de saisie : type mot de passe quand le champ distant en est un (pas de suggestion ni d'apprentissage du clavier).
    const f = e.focus || {};
    if (ui.saisie.type !== (f.secret ? "password" : "text")) { ui.saisie.type = f.secret ? "password" : "text"; videSaisie(); }
    if (f.texte && !(avant.focus || {}).texte && moi && Date.now() - dernierGeste < 1500) ui.saisie.focus({ preventScroll: true });
    fenetre(e);
  }

  function fenetre(e) {
    const quoi = e.dialogue ? "d" + JSON.stringify(e.dialogue) : e.fichier ? "f" + e.fichier.cle : e.liste ? "l" + JSON.stringify(e.liste) : "";
    if (quoi === modale) return; modale = quoi;
    const p = ui.fenetre; p.replaceChildren(); p.hidden = !quoi; if (!quoi) return;
    if (e.dialogue) {
      p.append(el("p", "nav-fen-titre", "La page demande"), el("p", "", e.dialogue.genre === "beforeunload" ? "Quitter cette page ? Les saisies non enregistrées seront perdues." : e.dialogue.texte));
      const champ = e.dialogue.genre === "prompt" ? el("input", "", null, { type: "text", "aria-label": "Réponse" }) : null; if (champ) { champ.value = e.dialogue.defaut; p.append(champ); }
      const a = el("div", "actions"); a.append(btn("btn primary", "OK", "", () => faire("dialogue", { ok: true, texte: champ ? champ.value : "" })));
      if (e.dialogue.genre !== "alert") a.append(btn("btn ghost", "Annuler", "", () => faire("dialogue", { ok: false }))); p.append(a);
    } else if (e.fichier) {
      const i = el("input", "", null, { type: "file", "aria-label": "Fichier à envoyer" }), cle = e.fichier.cle;
      i.addEventListener("change", () => { const f = i.files[0]; if (f) { dire("Envoi du fichier…"); poster("fichier", f, { "X-Cle": cle, "X-Filename": encodeURIComponent(f.name) }).then(() => dire("Fichier ajouté"), x => dire(x.message)); } });
      const a = el("div", "actions"); a.append(btn("btn ghost", "Annuler", "", () => faire("fichier_annuler")));
      p.append(el("p", "nav-fen-titre", "La page demande un fichier"), el("p", "hint", "Depuis cet appareil, 20 Mo au plus."), i, a);
    } else {
      const l = el("div", "nav-liste");
      e.liste.options.forEach(o => { const b = btn("nav-option" + (o.sel ? " choisi" : ""), o.t || "—", "", () => faire("choisir", { i: o.i })); b.disabled = o.off; l.append(b); });
      p.append(el("p", "nav-fen-titre", "Choisir"), l, btn("btn ghost", "Fermer", "", () => faire("choisir", {})));
    }
  }

  // ---- saisie : un champ invisible reçoit clavier, accents, dictée et collage ; seule la différence est envoyée ----
  const TEMOIN = "\u200b\u200b"; let dernierGeste = 0, compose = false;
  function videSaisie() { ui.saisie.value = TEMOIN; try { ui.saisie.setSelectionRange(2, 2); } catch (e) {} }
  function differe() {
    if (compose) return;
    const s = ui.saisie.value; let i = 0; while (i < TEMOIN.length && s[i] === TEMOIN[i]) i++;
    for (let k = i; k < TEMOIN.length; k++) envoyer({ t: "k", k: "Backspace" });
    const t = s.slice(i).replace(/\u200b/g, ""); if (t) envoyer({ t: "t", v: t });
    videSaisie();
  }
  async function copier() {
    try { const d = await poster("copier", {}); if (!d.texte) return dire("Rien de sélectionné"); await navigator.clipboard.writeText(d.texte); dire("Copié sur cet appareil"); }
    catch (e) { dire(e.code ? e.message : "Copie refusée par cet appareil"); }
  }
  const TOUCHES = ["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Home", "End", "PageUp", "PageDown"];
  function touche(ev) {
    if (ev.isComposing || compose || ev.key === "Dead" || ev.key === "Process" || ev.key === "Unidentified") return;
    const ctrl = ev.ctrlKey || ev.metaKey, k = ev.key.length === 1 ? ev.key.toLowerCase() : ev.key;
    if (ctrl && !ev.altKey && (k === "c" || k === "x")) { ev.preventDefault(); copier().then(() => { if (k === "x") envoyer({ t: "k", k: "Delete" }); }); return; }
    if (ctrl && !ev.altKey && "azy".includes(k)) { ev.preventDefault(); envoyer({ t: "k", k, ctrl: true }); return; }
    if (TOUCHES.includes(k)) { ev.preventDefault(); ev.stopPropagation(); envoyer({ t: "k", k, maj: ev.shiftKey, ctrl }); }
  }

  // ---- souris et doigt ----
  function brancherPointeur() {
    const c = ui.toile; let doigt = null, clics = 0, tClic = 0, pClic = { x: 0, y: 0 }, presse = false;
    const compter = p => { const n = Date.now(); clics = n - tClic < 450 && Math.hypot(p.x - pClic.x, p.y - pClic.y) < 8 ? clics % 3 + 1 : 1; tClic = n; pClic = p; return clics; };
    c.addEventListener("contextmenu", ev => ev.preventDefault());
    c.addEventListener("pointerdown", ev => {
      if (!image) return; ev.preventDefault(); c.setPointerCapture(ev.pointerId); dernierGeste = Date.now();
      const p = point(ev);
      if (ev.pointerType === "touch") {
        if (doigt) return;
        doigt = { id: ev.pointerId, x: ev.clientX, y: ev.clientY, p, mode: "", t: setTimeout(() => { if (doigt && !doigt.mode) { doigt.mode = "glisse"; envoyer(Object.assign({ t: "d", b: 0, c: 1 }, doigt.p)); ui.racine.classList.add("nav-glisse"); } }, 450) };
        return;
      }
      presse = true; ui.saisie.focus({ preventScroll: true });
      envoyer(Object.assign({ t: "d", b: ev.button, c: compter(p) }, p));
    });
    c.addEventListener("pointermove", ev => {
      if (!image) return; const p = point(ev);
      if (ev.pointerType === "touch") {
        if (!doigt || ev.pointerId !== doigt.id) return;
        const dx = ev.clientX - doigt.x, dy = ev.clientY - doigt.y;
        if (!doigt.mode && Math.hypot(dx, dy) > 8) { doigt.mode = "defile"; clearTimeout(doigt.t); }
        if (doigt.mode === "defile") { doigt.v = -dy; envoyer(Object.assign({ t: "w", dx: -dx, dy: -dy }, doigt.p)); doigt.x = ev.clientX; doigt.y = ev.clientY; }
        else if (doigt.mode === "glisse") envoyer(Object.assign({ t: "m", p: 1 }, p));
        return;
      }
      if (presse || etat.main === "thibaud") envoyer(Object.assign({ t: "m", p: presse ? 1 : 0 }, p));
    });
    const lever = ev => {
      if (!image) { doigt = null; presse = false; return; } const p = point(ev);
      if (ev.pointerType === "touch") {
        if (!doigt || ev.pointerId !== doigt.id) return; clearTimeout(doigt.t);
        if (!doigt.mode && ev.type === "pointerup") { const n = compter(p); dernierGeste = Date.now(); envoyer(Object.assign({ t: "d", b: 0, c: n }, p)); envoyer(Object.assign({ t: "u", b: 0, c: n }, p)); }
        else if (doigt.mode === "glisse") envoyer(Object.assign({ t: "u", b: 0, c: 1 }, p));
        ui.racine.classList.remove("nav-glisse"); doigt = null; return;
      }
      if (presse) { presse = false; envoyer(Object.assign({ t: "u", b: ev.button < 0 ? 0 : ev.button, c: clics }, p)); }
    };
    c.addEventListener("pointerup", lever); c.addEventListener("pointercancel", lever);
    c.addEventListener("wheel", ev => { if (!image) return; ev.preventDefault(); const u = ev.deltaMode === 1 ? 32 : ev.deltaMode === 2 ? 600 : 1; envoyer(Object.assign({ t: "w", dx: ev.deltaX * u, dy: ev.deltaY * u }, point(ev))); }, { passive: false });
  }

  function construire() {
    const racine = document.getElementById("nav-root"); if (ui) return;
    ui = { racine, onglets: el("div", "nav-onglets", null, { "aria-label": "Onglets du navigateur" }) };
    ui.adresse = el("input", "nav-adresse", null, { type: "text", inputmode: "url", autocomplete: "off", autocapitalize: "off", spellcheck: "false", "aria-label": "Adresse ou recherche", placeholder: "Adresse ou recherche", enterkeyhint: "go" });
    const form = el("form", "nav-barre");
    ui.recharger = btn("btn ghost nav-ic", "↻", "Recharger", () => faire("nav", { sens: etat.charge ? "stop" : "recharger" }));
    form.append(btn("btn ghost nav-ic", "←", "Page précédente", () => faire("nav", { sens: "precedent" })), btn("btn ghost nav-ic", "→", "Page suivante", () => faire("nav", { sens: "suivant" })), ui.recharger, ui.adresse);
    form.addEventListener("submit", ev => { ev.preventDefault(); const u = ui.adresse.value; ui.adresse.blur(); faire("aller", { url: u }); });
    ui.adresse.addEventListener("focus", () => ui.adresse.select());
    ui.etat = el("span", "nav-etat", "", { role: "status" });
    ui.main = btn("btn nav-main", "Prendre la main", "", () => faire(etat.main === "thibaud" ? "rendre" : "prendre"));
    ui.arreter = btn("btn ghost", "Arrêter", "Arrêter le navigateur (les sessions sont gardées)", () => faire("arreter"));
    const bas = el("div", "nav-mains"), outils = el("div", "nav-outils");
    outils.append(btn("btn ghost nav-clavier", "Clavier", "Ouvrir le clavier", () => { dernierGeste = Date.now(); ui.saisie.focus({ preventScroll: true }); }), btn("btn ghost", "Copier", "Copier la sélection", copier), ui.arreter);
    bas.append(ui.etat, ui.main, outils);
    ui.message = el("p", "nav-message", "", { role: "status" }); ui.message.hidden = true;
    ui.google = el("div", "nav-google", null, { role: "status" }); ui.google.hidden = true; ui.googleTexte = el("p", "");
    const ouvrir = btn("btn primary", "Se connecter sur le Ryzen", "", async () => { ouvrir.disabled = true; await faire("connexion"); ouvrir.disabled = false; });
    const texte = el("div", ""); texte.append(ui.googleTexte, el("p", "hint", "Les onglets se ferment puis se rouvrent : un formulaire non envoyé serait perdu."));
    ui.google.append(texte, ouvrir);
    ui.scene = el("div", "nav-scene"); ui.toile = el("canvas", "nav-toile", null, { role: "img", "aria-label": "Page du navigateur partagé" });
    ui.saisie = el("input", "nav-saisie", null, { type: "text", autocomplete: "off", autocapitalize: "off", autocorrect: "off", spellcheck: "false", "aria-label": "Saisie dans la page", "data-lpignore": "true" });
    ui.attente = el("div", "nav-attente"); ui.attenteTexte = el("p", "", "Ouverture du navigateur…"); ui.relancer = btn("btn primary", "Ouvrir le navigateur", "", demarrer); ui.relancer.hidden = true; ui.fini = btn("btn", "J’ai terminé", "Fermer la fenêtre de connexion", () => faire("connexion_finie")); ui.fini.hidden = true; ui.attente.append(ui.attenteTexte, ui.relancer, ui.fini);
    ui.fenetre = el("div", "nav-fenetre", null, { role: "dialog", "aria-label": "Demande de la page" }); ui.fenetre.hidden = true;
    ui.avis = el("p", "nav-avis", "", { role: "alert" }); ui.avis.hidden = true;
    ui.scene.append(ui.toile, ui.saisie, ui.attente, ui.fenetre, ui.avis);
    racine.append(ui.onglets, form, bas, ui.message, ui.google, ui.scene);
    ui.saisie.addEventListener("keydown", touche); ui.saisie.addEventListener("input", differe);
    ui.saisie.addEventListener("compositionstart", () => { compose = true; }); ui.saisie.addEventListener("compositionend", () => { compose = false; differe(); });
    ui.saisie.addEventListener("paste", ev => { ev.preventDefault(); const t = ev.clipboardData.getData("text/plain"); if (t) envoyer({ t: "t", v: t.slice(0, 100000) }); });
    ui.saisie.addEventListener("focus", videSaisie);
    videSaisie(); brancherPointeur();
    let tv = 0; new ResizeObserver(() => { if (document.activeElement === ui.saisie && matchMedia("(pointer:coarse)").matches) return; clearTimeout(tv); tv = setTimeout(envoyerVue, 200); }).observe(ui.scene);
    document.addEventListener("visibilitychange", () => { if (document.hidden) fermer(); else if (ouvert) connecter(); });
  }

  function demarrer() { demarrage = true; appliquer(Object.assign({ onglets: [] }, etat, { marche: false, type: "etat" })); poster("demarrer").catch(e => { demarrage = false; appliquer(etat); dire(e.message); }); }
  function fermer() { if (flux) { flux.close(); flux = null; } image = null; vueEnvoyee = ""; }
  function connecter() {
    if (flux) return;
    flux = new EventSource(R + "flux");
    flux.onmessage = ev => {
      const m = JSON.parse(ev.data);
      if (m.type === "bonjour") { v = m.v; accuse = 0; image = null; vueEnvoyee = ""; envoyerVue(); }
      else if (m.type === "image") peindre(m);
      else appliquer(m);
    };
    flux.onerror = () => { if (flux && flux.readyState === 2) { fermer(); ui.attente.hidden = false; ui.attenteTexte.textContent = "Connexion au navigateur perdue. Nouvel essai…"; setTimeout(() => { if (ouvert && !document.hidden) connecter(); }, 3000); } };
  }
  function load() { ouvert = true; construire(); etat = {}; connecter(); }
  function quitter() { if (ouvert) { ouvert = false; fermer(); } }
  return { load, quitter };
})();
