# Onglet Pilotage (GONA personnelle)

Lit un fichier d'état unique (`GONA_MC_PILOTAGE_FILE`, défaut `<profil>/refonte/pilotage/state.json`). Fichier absent = onglet caché (autre installation, par exemple Atlas) : aucune donnée personnelle n'est dans le dépôt.

- `GET /api/pilotage` : état + calcul (points, niveau, actions du jour, contrat). `POST /api/pilotage/cocher {id, fait}` : écrit dans le fichier (verrou, écriture atomique, droits 0600).
- Points sur résultats seuls (message envoyé, appel tenu, devis, jour facturé, € encaissés, repos réel). Une action de « travail » vaut 0. Décocher retire les points accordés. Le futur ne se coche pas. Repos plafonné à 2 points-repos par semaine.
- Contrat vérifié par `pilotage.py valider` : ≤ 3 actions par jour, ≥ 1 contact humain (hors jour de repos).
- CLI : `python3 pilotage.py today | week | valider | cocher ID [--non] | resultat KIND "libellé" [quantité]`.
- Tests : `tests/test_pilotage.py`, `tests/test_server.py::test_pilotage_endpoints_fixture_only`, banc navigateur `tests/e2e/pilotage_e2e.mjs` (copie du fichier d'état, jamais le vrai).
- Retour arrière : supprimer ou renommer le fichier d'état (l'onglet disparaît) ; le code n'écrit rien d'autre.
