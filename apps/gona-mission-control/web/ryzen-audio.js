"use strict";
// Boutons « Lire sur Ryzen » / « Arrêter » des extraits audio : le son sort sur les haut-parleurs du Ryzen, pas sur l'appareil.
// Le lecteur local (<audio>) reste en place. Les boutons n'apparaissent que si le serveur confirme (propriétaire, Ryzen).
(function () {
  const H = { "Content-Type": "application/json", "X-Arpagona": "1", "X-Gona": "1" };
  let playing = null;
  const call = async (path, body) => {
    const r = await fetch(path, { method: "POST", headers: H, body: JSON.stringify(body || {}) });
    let d = {}; try { d = await r.json(); } catch (_) {}
    if (!r.ok) throw new Error(d.error || "Échec");
    return d;
  };
  const paint = () => {
    for (const box of document.querySelectorAll(".msg-audio[data-audio-path]")) {
      const mine = playing && box.dataset.audioPath.split("/").pop() === playing;
      const play = box.querySelector(".ryzen-play"), stop = box.querySelector(".ryzen-stop");
      if (play) play.disabled = !!playing;
      if (stop) stop.disabled = !mine;
    }
  };
  async function refresh() {
    try {
      const r = await fetch("/api/ryzen-audio", { headers: { "X-Arpagona": "1", "X-Gona": "1" } });
      if (!r.ok) return;
      const d = await r.json();
      document.documentElement.classList.toggle("ryzen-ok", !!d.enabled);
      playing = d.playing || null; paint();
    } catch (_) {}
  }
  document.addEventListener("click", async e => {
    const b = e.target && e.target.closest && e.target.closest("button[data-ryzen]");
    if (!b) return;
    const box = b.closest(".msg-audio"), msg = box.querySelector(".ryzen-msg");
    b.disabled = true; msg.textContent = "";
    try {
      if (b.dataset.ryzen === "play") {
        const d = await call("/api/ryzen-audio/play", { path: box.dataset.audioPath });
        playing = d.playing; msg.textContent = "Lecture sur le Ryzen";
      } else {
        await call("/api/ryzen-audio/stop"); playing = null; msg.textContent = "Arrêté";
      }
    } catch (err) { msg.textContent = err.message; }
    await refresh();
  });
  refresh(); setInterval(refresh, 5000);
})();
