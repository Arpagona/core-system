/* Un geste à la fois. Les textes du profil ne sont jamais interprétés comme HTML. */
let lectureEnCours = 0;
async function ouvrirFormation() {
  const root = $("pratiques"), ticket = ++lectureEnCours;
  root.textContent = "Chargement…";
  let data;
  try { data = await api("/api/formation"); }
  catch { root.textContent = "Impossible de charger les leçons. Rouvre cet onglet."; return; }
  if (ticket !== lectureEnCours) return;
  if (data.absent) {
    document.querySelector('.tab[data-view="formation"]').hidden = true;
    if ($("app-view").dataset.view === "formation") openView("settings");
    return;
  }
  if (data.invalide) { root.textContent = "Les leçons sont illisibles pour le moment."; return; }
  const {lecons, droits} = data;
  function afficher(index, focus) {
    const item = lecons[index];
    const titre = node("h3", item.titre), article = node("article", "");
    titre.tabIndex = -1;
    const etat = node("button", "", "btn"), suite = node("button", "Suivant →", "btn ghost");
    const erreur = node("div", "");
    erreur.setAttribute("role", "status");
    const label = () => { etat.textContent = item.lue ? "✓ Lue · Annuler" : "Marquer comme lue"; };
    label();
    etat.onclick = async () => {
      etat.disabled = true;
      erreur.textContent = "";
      try {
        const res = await api("/api/formation", {id:item.id, lue:!item.lue});
        item.lue = res.lue;
        label();
      } catch { erreur.textContent = "Lecture non enregistrée. Réessaie."; }
      finally { etat.disabled = false; }
    };
    suite.onclick = () => afficher((index + 1) % lecons.length, true);
    const actions = node("div", "", "gestes-lecture");
    actions.append(etat, suite);
    article.append(node("div", `Leçon ${index+1} / ${lecons.length}` + (index === data.index ? " · À découvrir aujourd’hui" : ""), "eyebrow"),
      titre, node("p", item.geste, "geste-jour"), node("p", item.raison), node("blockquote", item.exemple), actions, erreur);
    const liste = node("details", ""), reperes = node("details", "");
    liste.append(node("summary", "Toutes les leçons"));
    lecons.forEach((l,i) => {
      const b = node("button", `${i+1} · ${l.titre}`);
      b.onclick = () => afficher(i, true);
      liste.append(b);
    });
    reperes.append(node("summary", "Où trouver quoi ?"), node("p", "Résumé de 7 h 30 : ta priorité. À toi : tes décisions. Comptes rendus : les résultats. Stratégie : tes objectifs. Mémoire de l’agent : ce que GONA retient."));
    const limites = node("details", "");
    limites.open = item.id === "accord";
    limites.append(node("summary", "Qui fait quoi ?"), node("strong", "GONA seule"), node("p", droits.gona), node("strong", "Avec ton accord"), node("p", droits.toi));
    root.replaceChildren(node("h2", "Bonnes pratiques"), article, liste, limites, reperes);
    if (focus) { titre.focus({preventScroll:true}); root.scrollIntoView({block:"start"}); }
  }
  afficher(data.index, false);
}
