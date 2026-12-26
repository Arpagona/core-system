// Horloge du bandeau + croix de fermeture (visible seulement dans le kiosque iMac).
(function () {
  var c = document.getElementById("clock");
  // Date et heure sur deux lignes (la colonne de droite est étroite) ; le texte complet reste lisible par un lecteur d'écran.
  var hh = document.createElement("strong"), dd = document.createElement("span");
  hh.className = "clock-time"; dd.className = "clock-date"; c.replaceChildren(hh, dd);
  function tick() {
    var d = new Date();
    hh.textContent = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    dd.textContent = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  }
  tick(); setInterval(tick, 10000);
  // Mobile : le compte, la date et la déconnexion s'ouvrent sous l'en-tête compact (bouton 👤).
  var ut = document.getElementById("user-toggle");
  if (ut) ut.addEventListener("click", function () {
    var open = document.body.classList.toggle("user-open");
    ut.setAttribute("aria-expanded", String(open));
  });
  var x = document.getElementById("kiosk-close");
  if (location.port === "18710") {
    x.hidden = false;
    x.addEventListener("click", function () {
      if (!confirm("Fermer Agent Core et revenir au bureau ?")) return;
      fetch("/api/kiosk/close", { method: "POST", headers: { "X-Gona": "1", "Content-Type": "application/json" }, body: "{}" });
    });
  }
})();
