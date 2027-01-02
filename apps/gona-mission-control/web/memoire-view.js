/* « Ce que l'agent retient » : consulter, corriger, oublier. Tout le texte affiché passe par textContent. */
const MemoireView = (() => {
  function reasonLine(f) { return f.droits && !f.droits.oublier ? f.droits.raison : ""; }
  function filterFacts(facts, zone, query) {
    const q = String(query || "").trim().toLocaleLowerCase("fr");
    return facts.filter(f => (zone === "tout" || f.zone === zone) && (!q || (f.texte + " " + (f.auteur || "")).toLocaleLowerCase("fr").includes(q)));
  }
  function summary(facts) {
    const perso = facts.filter(f => f.zone === "perso").length, team = facts.length - perso;
    const base = perso + (perso > 1 ? " souvenirs privés" : " souvenir privé"); if (!team) return base;
    return base + " · " + team + (team > 1 ? " souvenirs d'équipe" : " souvenir d'équipe");
  }
  function forgetWarning(f) {
    const where = f.zone === "perso" ? "Ce souvenir est privé : vous seul le voyez." : "Ce souvenir est partagé avec l'équipe : tous les membres cesseront de le retrouver.";
    return where + " Le moteur de mémoire l'efface (le texte est écrasé, puis retiré du rappel). Cette action est définitive.";
  }
  function proofLines(v, op) {
    if (!v) return [];
    const lines = [];
    lines.push([v.verifie, v.verifie ? "Vérifié dans le moteur : l'ancienne valeur n'est plus rappelée."
      : "Non prouvé : le moteur rappelle encore l'ancienne valeur ou une synthèse qui en dérive. Réessayez dans une minute ; sinon prévenez un administrateur."]);
    if (op === "oublier") {
      lines.push([v.source_supprimee, v.source_supprimee ? "Échange d'origine effacé" + (v.souvenirs_emportes_avec_la_source ? " (" + v.souvenirs_emportes_avec_la_source + " autre(s) souvenir(s) effacé(s) avec lui)." : ".")
        : "Échange d'origine " + (v.source_brute || "conservé") ]);
    } else {
      lines.push([!/conservée/.test(v.source_brute || ""), "Texte brut de l'échange d'origine : " + (v.source_brute || "inconnu") + "."]);
    }
    return lines;
  }
  return { reasonLine, filterFacts, summary, forgetWarning, proofLines };
})();
if (typeof module !== "undefined") module.exports = MemoireView;
