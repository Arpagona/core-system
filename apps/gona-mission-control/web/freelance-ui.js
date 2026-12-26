/* Onglet « Freelance » : même tableau que Candidatures (code partagé : makeBoard dans candidatures-ui.js), pour la prospection de missions
   et de clients freelance ARPAGONA. Source unique : cockpit ARPAGONA (freelance.json), relu automatiquement. PRIVÉ, base séparée de
   Candidatures, jamais d'emploi salarié ici. Rien n'est envoyé d'ici : « Envoyé », « Déposé » et « Signée » = preuve de la source ou
   confirmation de Thibaud. */
const CFG_FREE = {
  id: "free", api: "/api/freelance", key: "arpagona.freelance.filtres", sing: "piste", extra: true, cvRequis: false, dossier: true,
  recherche: ["contact_nom", "intermediaire", "tjm", "teletravail"],
  newTitle: "Nouvelle piste freelance", newLabel: "+ Nouvelle piste", importLabel: "Relire le cockpit", posteLabel: "Mission ou sujet",
  vide: "Aucune piste. Le cockpit ARPAGONA n'en contient pas encore, ou la source est absente de cette installation.",
  suiviTitle: "Piste, contact, conditions, suivi", etatTitle: "État de la piste", cvTitle: "CV joint (facultatif)", broTitle: "Brouillon du premier message",
  labels: { poste: "Mission ou sujet", lien: "Lien de l'annonce", ville: "Lieu", contrat: "Type de contrat", entretien_le: "Échange / RDV le", tjm: "TJM", duree: "Durée",
    teletravail: "Télétravail", demarrage: "Démarrage", intermediaire: "Intermédiaire (ESN, portage, plateforme)", flux: "Type", contact_email: "Adresse du contact" },
  filtres: [["tous", "Toutes"], ["a_etudier", "À qualifier"], ["pret", "Prêtes, non envoyées"], ["brouillon", "Brouillon mail"], ["envoye", "Envoyées"], ["depose", "Déposées"],
    ["reponse", "Réponses"], ["entretien", "Échanges / RDV"], ["proposition", "Propositions"], ["signe", "Signées"], ["relance", "À relancer"], ["clos", "Closes"]],
  kpis: (k) => [["Pistes", k.total, "missions et clients suivis", ""], ["Prêtes, non envoyées", k.non_envoyes, "à décider ou envoyer", k.non_envoyes ? "orange" : ""],
    ["En cours", k.en_cours, "envoyées, déposées, réponses, RDV, propositions", ""], ["À relancer", k.relances_echues, "relance échue", k.relances_echues ? "rouge" : "vert"],
    ["Échanges / RDV", k.entretien, "planifiés", ""], ["Signées", k.signe, "missions gagnées", k.signe ? "vert" : ""]],
  meta: (d, CANAL) => [d.flux === "client" ? "Client ciblé" : "Mission", d.ville, d.teletravail && !(d.ville || "").toLowerCase().includes(d.teletravail) ? d.teletravail : null, d.tjm ? "TJM " + d.tjm : null, d.duree ? "durée " + d.duree : null,
    d.demarrage ? "départ " + d.demarrage : null, d.intermediaire, CANAL[d.canal], d.adequation ? "adéquation " + d.adequation + "/5" : null].filter(Boolean).join(" · "),
  etat: (d, act, etat) => {
    const s = d.statut;
    if (!["envoye", "depose", "reponse", "entretien", "proposition", "signe", "refus", "abandon"].includes(s)) {
      etat.append(act("J'ai envoyé le mail", "envoi_confirme", true, "Confirmer que TU as réellement envoyé ce mail ? GONA n'envoie jamais rien."),
        act("J'ai déposé sur la plateforme", "depot_confirme", true, "Confirmer que TU as réellement déposé ta candidature sur la plateforme ?"));
    }
    if (["envoye", "depose", "reponse"].includes(s)) etat.append(act("Réponse reçue", "reponse"));
    if (["envoye", "depose", "reponse", "entretien"].includes(s)) etat.append(act("Échange / RDV fixé", "entretien"));
    if (["reponse", "entretien"].includes(s)) etat.append(act("Proposition en cours", "proposition"));
    if (["reponse", "entretien", "proposition"].includes(s)) etat.append(act("Mission signée", "signe", true, "Confirmer que la mission est réellement SIGNÉE ? GONA ne signe rien."));
    if (!["refus", "abandon", "signe"].includes(s)) etat.append(act("Refus ou pourvue", "refus"), act("Abandonner", "abandon", true, "Abandonner cette piste ? Elle reste consultable dans « Closes »."));
    else if (s !== "signe") etat.append(act("Rouvrir", "reouvrir"));
  },
};
const Free = makeBoard(CFG_FREE);
