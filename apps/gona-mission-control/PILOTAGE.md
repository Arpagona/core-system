# Onglet Pilotage (GONA personnelle)

Lit un fichier d'état unique (`GONA_MC_PILOTAGE_FILE`, défaut `<profil>/refonte/pilotage/state.json`). Fichier absent = onglet caché (autre installation, par exemple Atlas) : aucune donnée personnelle n'est dans le dépôt.

- `GET /api/pilotage` : état + calcul (points, niveau, actions du jour, contrat). `POST /api/pilotage/cocher {id, fait}` : écrit dans le fichier (verrou, écriture atomique, droits 0600).
- Points sur résultats seuls (message envoyé, appel tenu, devis, jour facturé, € encaissés, repos réel). Une action de « travail » vaut 0. Décocher retire les points accordés. Le futur ne se coche pas. Repos plafonné à 2 points-repos par semaine.
- Contrat vérifié par `pilotage.py valider` : ≤ 3 actions par jour, ≥ 1 contact humain (hors jour de repos).
- CLI : `python3 pilotage.py today | week | valider | cocher ID [--non] | resultat KIND "libellé" [quantité]`.
- Tests : `tests/test_pilotage.py`, `tests/test_server.py::test_pilotage_endpoints_fixture_only`, banc navigateur `tests/e2e/pilotage_e2e.mjs` (copie du fichier d'état, jamais le vrai).
- Retour arrière : supprimer ou renommer le fichier d'état (l'onglet disparaît) ; le code n'écrit rien d'autre.

## Série de jours, progression par projet, récompense (05/12/2026)
- **Série** (`pilotage.serie`, calcul pur du journal, aucune clé obligatoire en plus dans `state.json`) : un jour compte s'il porte ≥ 1 coche non annulée (repos réel et travail à 0 point compris). 1 jour de grâce par semaine ISO : un seul jour manqué par semaine est pardonné, un second casse la série. Aucune pénalité : une série interrompue repart de zéro, le texte reste neutre (« Nouvelle série : une seule coche la lance », meilleure série rappelée). Les jours futurs et les jours avant la première coche ne comptent pas.
- **Récompense** : `POST /api/pilotage/cocher` renvoie `recompense` (`{niveau:{niveau,nom}}` au passage de niveau, `{serie:N}` au N = multiple de 7). Le navigateur joue des confettis CSS de 1,5 s, sans son, coupés par la case « Petite animation aux paliers » (localStorage `cap.confetti`) et par `prefers-reduced-motion`.
- **Par projet** : `GET /api/pilotage` ajoute `calcul.projets` = étapes faites / total de la `suite` de chaque projet PDCA (action Pilotage cochée via `pilotage:` ou carte terminée), plus `court` (nom court) et `plan.jalon` (libellé du but) lus dans `pdca.json`. PDCA absent ou illisible : liste vide, rien ne casse.
- Bandeau : missions du jour d'abord, puis niveau + série, puis projets. Tests : `tests/test_pilotage.py` (`SerieTests`, `RecompenseTests`), `tests/test_pdca.py` (progression), banc `tests/e2e/cap_serie_e2e.mjs` (desktop, mobile, Fold ouvert ; copie d'état, jamais le vrai fichier).
