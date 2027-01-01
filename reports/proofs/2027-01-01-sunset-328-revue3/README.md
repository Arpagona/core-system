# Sunset 3D — revue 3 : reprise après panne, identité de la mission suivie, visite guidée

Captures **synthétiques** (banc jetable `tests/e2e/sunset3d_revue3.mjs`, base et profil Chrome temporaires,
aucune donnée réelle, aucune capture de production). Commit testé : `1eca74eb52aaa8cdb7f2373a56035ef7f4b16e9e`.

Régénérer : `cd apps/gona-mission-control && node tests/e2e/sunset3d_revue3.mjs <dossier>`.

## Reprise après panne (point 1)

| Capture | Ce qu'elle montre |
| --- | --- |
| `bureau-perime.png` | 1440 × 900, actualisation en 503 après un chargement réussi : l'instantané reste affiché, en-tête rose « Source réelle · lecture seule · données périmées · dernier succès 21:59:xx », bouton **Réessayer** revenu dans la barre, message « Données périmées : dernier succès à … Relance toutes les 20 s, ou bouton Réessayer. », aucun passage en démo. |
| `bureau-reprise.png` | Même page, après clic sur **Réessayer** (503 → 200) sans rechargement : en-tête « Source réelle · lecture seule · instantané … », bouton caché, message retiré. |
| `mobile-perime.png` | 390 × 844 : mêmes libellés, barre de navigation repliée sur deux lignes, aucun débordement horizontal. |
| `mobile-reprise.png` | 390 × 844 après reprise : alerte retirée, compteurs inchangés. |

## Identité de la mission suivie (point 2)

| Capture | Ce qu'elle montre |
| --- | --- |
| `bureau-hors-scene.png` | Mission A (« Dossier en cours A ») suivie, ouverte au poste 2, puis passée **hors scène** pendant qu'une mission B occupe le même poste : après **Retour**, la fiche est celle de A (« Hors scène · gona/c »), le bandeau dit « Mission suivie · Dossier en cours A · hors scène », jamais B. |
| `bureau-absente.png` | Mission A **retirée du tableau** : la fiche dit « Mission absente de l'instantané » et rappelle son dernier titre ; bandeau « Mission suivie · Dossier en cours A · absente de l'instantané ». |

## Visite guidée en mode réel (point 3)

| Capture | Ce qu'elle montre |
| --- | --- |
| `bureau-parcours-poste-libre.png` | Une seule mission active, au poste 2 ; « Rejouer » en réel : bandeau « Visite guidée · Poste 1 · libre », fiche « Poste libre · aucun agent ne travaille à ce poste », résumé « Mission en cours » qui désigne bien la mission du poste 2. |
| `bureau-agent-poste-libre.png` | Panneau « Agent rétro · Production » : la visite guidée est annoncée comme visite, le poste 1 est dit libre, l'activité réelle est citée au poste 2. |
| `mobile-parcours-poste-libre.png` | Même étape sur 390 × 844 : bandeau lisible, panneau en bas, aucun débordement. |
| `bureau-parcours-tableau-vide.png` | Tableau vide : « Poste libre » + « Source réelle vide », en-tête « Source réelle · aucune tâche ». |
