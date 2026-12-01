/* « Ce que l'agent retient » : écran. Tout le texte affiché passe par textContent. */
let memoireTeam = true, memoireFacts = [], memoireZone = "tout", memoireTarget = null, memoireMode = "";
const memoireEl = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };

async function memoireCall(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: HEADERS, body: JSON.stringify(body) } : {});
  if (res.status === 401) { show("login"); return { status: 401, data: {} }; }
  return { status: res.status, data: await res.json().catch(() => ({})) };
}

async function loadMemoire(note) {
  const status = document.getElementById("memoire-status");
  status.textContent = "Chargement…";
  const { status: code, data } = await memoireCall("/api/memoire");
  if (code !== 200) {
    memoireFacts = [];
    status.textContent = code === 503 ? "La mémoire n'est pas branchée sur cette instance." : (data.error || "Mémoire indisponible.");
    renderMemoire();
    return;
  }
  memoireFacts = data.faits || [];
  memoireTeam = data.equipe !== false;
  if (!memoireTeam) memoireZone = "perso";
  status.textContent = note || (data.alertes && data.alertes.length ? data.alertes.map(a => a.zone + " : " + a.erreur).join(" · ") : "");
  renderMemoire();
}

function renderMemoire() {
  const box = document.getElementById("memoire-list");
  const shown = MemoireView.filterFacts(memoireFacts, memoireZone, document.getElementById("memoire-search").value);
  document.getElementById("memoire-summary").textContent = MemoireView.summary(memoireFacts);
  for (const z of ["tout", "perso", "equipe"]) {
    const b = document.getElementById("memoire-zone-" + z);
    b.hidden = !memoireTeam && z !== "perso";
    b.classList.toggle("on", z === memoireZone); b.setAttribute("aria-pressed", String(z === memoireZone));
  }
  box.replaceChildren();
  if (!shown.length) { box.append(memoireEl("p", memoireFacts.length ? "Aucun souvenir ne correspond." : "L'agent ne retient encore rien ici.", "hint")); return; }
  for (const f of shown) {
    const card = memoireEl("article", "", "card memoire-fact");
    card.dataset.id = f.id; card.dataset.zone = f.zone;
    const head = memoireEl("p", "", "memoire-head");
    head.append(memoireEl("span", (f.zone === "perso" ? "🔒 " : "👥 ") + f.portee, "portee portee-" + f.zone),
      memoireEl("span", [f.date, f.auteur ? "par " + f.auteur : ""].filter(Boolean).join(" · "), "meta"));
    card.append(head, memoireEl("p", f.texte, "memoire-text"));
    const src = memoireEl("p", "", "meta memoire-source");
    src.append(memoireEl("span", "Source : " + f.source.libelle));
    card.append(src);
    if (f.source.extrait_url) {
      const see = memoireEl("button", "Voir la source", "btn ghost"); see.type = "button";
      see.addEventListener("click", async () => {
        see.disabled = true;
        const { status, data } = await memoireCall("/api/memoire/source?id=" + encodeURIComponent(f.id));
        const out = memoireEl("blockquote", status === 200 && data.disponible ? data.extrait : (data.libelle || data.error || "Source indisponible."), "memoire-extrait");
        src.after(out); see.remove();
      });
      src.append(" ", see);
    }
    const actions = memoireEl("div", "", "actions");
    for (const [op, label, right] of [["corriger", "Corriger", f.droits.corriger], ["oublier", "Oublier", f.droits.oublier]]) {
      const b = memoireEl("button", label, "btn" + (op === "oublier" ? " danger" : " ghost")); b.type = "button";
      b.disabled = !right; if (!right) b.title = f.droits.raison;
      b.addEventListener("click", () => openMemoireDialog(f, op));
      actions.append(b);
    }
    card.append(actions);
    if (MemoireView.reasonLine(f)) card.append(memoireEl("p", MemoireView.reasonLine(f), "hint memoire-right"));
    box.append(card);
  }
}

function openMemoireDialog(fact, op) {
  memoireTarget = fact; memoireMode = op;
  const d = document.getElementById("memoire-dialog");
  document.getElementById("memoire-dialog-title").textContent = op === "corriger" ? "Corriger ce souvenir" : "Oublier ce souvenir";
  document.getElementById("memoire-current").textContent = fact.texte;
  document.getElementById("memoire-correct-box").hidden = op !== "corriger";
  document.getElementById("memoire-new").value = op === "corriger" ? fact.texte : "";
  document.getElementById("memoire-forget-box").hidden = op !== "oublier";
  document.getElementById("memoire-warning").textContent = op === "oublier" ? MemoireView.forgetWarning(fact) : "";
  const sources = fact.souvenirs_meme_source || 0;
  document.getElementById("memoire-purge-line").hidden = op !== "oublier" || sources < 1;
  document.getElementById("memoire-purge-label").textContent = "Effacer aussi l'échange d'origine : " + sources + " autre(s) souvenir(s) issu(s) du même échange seront effacés avec lui.";
  document.getElementById("memoire-purge").checked = false;
  document.getElementById("memoire-confirm").checked = false;
  document.getElementById("memoire-confirm-label").textContent = op === "corriger" ? "Je confirme ce nouveau texte." : "Je confirme l'oubli définitif.";
  document.getElementById("memoire-go").textContent = op === "corriger" ? "Corriger" : "Oublier définitivement";
  document.getElementById("memoire-go").disabled = true;
  document.getElementById("memoire-result").replaceChildren();
  document.getElementById("memoire-error").textContent = "";
  d.showModal();
}

function memoireProof(v, op) {
  const out = document.getElementById("memoire-result"); out.replaceChildren();
  for (const [ok, line] of MemoireView.proofLines(v, op)) out.append(memoireEl("p", (ok ? "✔ " : "⚠ ") + line, ok ? "memoire-ok" : "memoire-warn"));
}

function wireMemoire() {
  for (const z of ["tout", "perso", "equipe"]) document.getElementById("memoire-zone-" + z).addEventListener("click", () => { memoireZone = z; renderMemoire(); });
  document.getElementById("memoire-search").addEventListener("input", renderMemoire);
  document.getElementById("memoire-confirm").addEventListener("change", (ev) => { document.getElementById("memoire-go").disabled = !ev.target.checked; });
  document.getElementById("memoire-close").addEventListener("click", () => document.getElementById("memoire-dialog").close());
  document.getElementById("memoire-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const go = document.getElementById("memoire-go"), err = document.getElementById("memoire-error");
    if (!memoireTarget || !document.getElementById("memoire-confirm").checked) return;
    go.disabled = true; err.textContent = ""; document.getElementById("memoire-result").textContent = "Contrôle dans le moteur de mémoire… (jusqu'à 40 s)";
    const body = { zone: memoireTarget.zone, id: memoireTarget.id, empreinte: memoireTarget.empreinte, confirme: true };
    if (memoireMode === "corriger") body.texte = document.getElementById("memoire-new").value;
    else body.purger_source = document.getElementById("memoire-purge").checked;
    const { status, data } = await memoireCall("/api/memoire/" + memoireMode, body);
    if (status !== 200) { document.getElementById("memoire-result").replaceChildren(); err.textContent = data.error || "Échec."; go.disabled = false; return; }
    memoireProof(data.verification, memoireMode);
    memoireTarget = null;
    await loadMemoire(memoireMode === "corriger" ? "Souvenir corrigé." : "Souvenir oublié.");
    document.getElementById("memoire-result").dataset.done = "1";
  });
}
document.addEventListener("DOMContentLoaded", wireMemoire);
