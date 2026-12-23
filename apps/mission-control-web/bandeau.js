"use strict";
// Bandeau : horloge (heure + date sur deux lignes) et, sur téléphone, bouton 👤 qui ouvre compte, heure et déconnexion.
(function () {
  const c = document.getElementById("clock");
  if (c) {
    const hh = document.createElement("strong"), dd = document.createElement("span");
    hh.className = "clock-time"; dd.className = "clock-date"; c.replaceChildren(hh, dd);
    const tick = () => {
      const d = new Date();
      hh.textContent = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
      dd.textContent = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
    };
    tick(); setInterval(tick, 10000);
  }
  const ut = document.getElementById("user-toggle");
  if (ut) {
    const close = () => { document.body.classList.remove("user-open"); ut.setAttribute("aria-expanded", "false"); };
    ut.addEventListener("click", () => { const open = document.body.classList.toggle("user-open"); ut.setAttribute("aria-expanded", String(open)); });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && document.body.classList.contains("user-open")) { close(); ut.focus(); } });
    document.addEventListener("pointerdown", e => {
      if (document.body.classList.contains("user-open") && !e.target.closest("#bar-right") && !ut.contains(e.target)) close();
    }, true);
  }
})();
