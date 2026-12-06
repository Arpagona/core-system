// Menu « ＋ » du composeur : regroupe les actions secondaires (dicter, lire la dernière réponse).
// Les boutons gardent leur identifiant et leurs écouteurs d'origine (app.js) : ce fichier ne fait
// qu'ouvrir/fermer le panneau. Fermeture : clic/toucher extérieur, Échap (le focus revient sur ＋), choix d'une action, Tab hors du menu.
(function () {
  "use strict";
  var btn = document.getElementById("morebtn"), menu = document.getElementById("composer-menu");
  if (!btn || !menu) return;
  function items() { return Array.prototype.filter.call(menu.querySelectorAll("button"), function (b) { return !b.hidden && !b.disabled; }); }
  function isOpen() { return !menu.hidden; }
  function open(focusFirst) {
    menu.hidden = false; btn.setAttribute("aria-expanded", "true");
    if (focusFirst) { var it = items(); if (it[0]) it[0].focus(); }
  }
  function close(refocus) {
    if (!isOpen()) return;
    menu.hidden = true; btn.setAttribute("aria-expanded", "false");
    if (refocus) btn.focus();
  }
  // Sans action disponible (navigateur sans dictée ni lecture), le bouton ＋ disparaît.
  function sync() { btn.hidden = items().length === 0; if (btn.hidden) close(false); }
  if (window.MutationObserver) new MutationObserver(sync).observe(menu, { attributes: true, attributeFilter: ["hidden"], subtree: true });
  sync();
  btn.addEventListener("click", function (e) { e.preventDefault(); if (isOpen()) close(false); else open(e.detail === 0); });
  // Un choix dans le menu le ferme ; l'action d'origine s'exécute normalement (écouteurs déjà posés sur le bouton).
  menu.addEventListener("click", function (e) { if (e.target.closest("button")) setTimeout(function () { close(false); }, 0); });
  document.addEventListener("pointerdown", function (e) { if (isOpen() && !menu.contains(e.target) && !btn.contains(e.target)) close(false); }, true);
  document.addEventListener("keydown", function (e) {
    if (!isOpen()) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); return; }
    var it = items(), i = it.indexOf(document.activeElement);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); if (!it.length) return;
      var n = e.key === "ArrowDown" ? (i + 1) % it.length : (i <= 0 ? it.length - 1 : i - 1); it[n].focus();
    } else if (e.key === "Home" && it.length) { e.preventDefault(); it[0].focus(); }
    else if (e.key === "End" && it.length) { e.preventDefault(); it[it.length - 1].focus(); }
    else if (e.key === "Tab") { setTimeout(function () { if (isOpen() && !menu.contains(document.activeElement) && document.activeElement !== btn) close(false); }, 0); }
  }, true);
})();
