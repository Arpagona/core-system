fetch("/api/me").then(r => r.json()).then(me => {
  document.getElementById("qui").textContent = "Connecté : " + me.name;
});
