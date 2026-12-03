# PDCA — LAB3D et ARPAGONA

Onglet « PDCA » (GONA personnelle). Une seule chose à lire : la **tâche suivante** de chaque projet, en grand, avec une urgence **rouge / orange / vert** (couleur + mot), la durée estimée et un bouton vers la carte Kanban. Le Plan / Do / Check / Act est replié.

- Source de vérité : les cartes Kanban (titre, statut, tenant). Rien n'est recopié.
- Fichier de configuration : `GONA_MC_PDCA_FILE` (défaut `<profil>/refonte/pdca/pdca.json`). Absent = onglet caché (autre installation, dont Atlas).
- Contenu du fichier : `plan` (objectif chiffré, échéance), `suite` (ordre des prochaines actions : `carte`, `pilotage`, `action`, `duree`, `echeance`), `check` (indicateurs relevés à la main, avec date et source), `act` (ajustements), `do_exclure`.
- Une action liée à Pilotage (`pilotage: <id>`) prend son titre et sa date dans l'état de Pilotage et disparaît quand elle est cochée. Sans lien, elle disparaît quand sa carte est terminée.
- Urgence : rouge si l'échéance est passée, aujourd'hui ou demain ; orange dans les 7 jours ; vert au-delà ou sans échéance.
- Cloisonnement : une carte n'apparaît que dans le domaine de son tenant ; l'action liée à une carte d'un autre tenant est écartée et signalée dans `erreurs`.
- Lecture seule : aucun envoi, aucune écriture dans les cartes ni dans Pilotage.
- Tests : `tests/test_pdca.py`, `tests/test_server.py`, `tests/e2e/pdca_e2e.mjs`.
