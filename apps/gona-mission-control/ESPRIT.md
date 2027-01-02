# Esprit de GONA — présence dans l’en-tête du chat

À côté de « Votre copilote », le bouton `#spirit` sert de plaque blanche au logo ARPAGONA. Hauteur : 38 px ; zone tactile ≥ 44 px. Le SVG de 30 × 26 px affiche `logo.png` de même origine, sans redessiner le triangle. Le `viewBox="2 22 252 212"` conserve les proportions. Les coordonnées des lumières sont celles du PNG 256 × 256, depuis son coin supérieur gauche : T (126.5, 93), R (160.4, 144), C (126.7, 164), L (66, 194).

| `data-state` | Signal réel | Rendu |
|---|---|---|
| `rest` | Rien d’ouvert | Halo cyan et quatre points respirent en 5,8 s, sans zoom ni nombre. |
| `thinking` | Tour de chat en cours, sans travail ni attente prioritaire | Les cinq arêtes transmettent des impulsions décalées, sans nombre. |
| `working` | Carte `running` avec run, PID et battement < 180 s ; cartes du chat et hors chat dédoublonnées | `data-n` : 1 = T→C→R ; 2 ajoute L→C ; 3 ajoute T→R. Le compteur reste indépendant du plafond de trois chaînes. |
| `waiting` | Carte bloquée en attente de ta réponse | Halo ambre de 4,8 s, sans impulsion ; compteur visible. |
| `queued` | `ready`, `todo`, `triage`, `review` ou `scheduled` | Logo tamisé, un point fixe par tâche dans l’ordre L, C, R (trois maximum). |
| `stale` | `running` sans signal frais | Logo gris immobile, jamais présenté comme un travail actif. |
| `unknown` | Échec de l’actualisation | Logo gris plus pâle, immobile ; annonce « état inconnu ». |

`app.js` utilise `presence` de `/api/tasks` : working > waiting > stale > queued > rest. Pendant un tour, thinking remplace seulement stale, queued ou rest. Une attente simultanée ajoute le point ambre `[data-also~=waiting]`. Les cartes archivées, terminées ou arrêtées ne comptent pas.

## Lecture du signal

`.sp-network` : cycle de 3,8 s. Départs T→C à 0,22 s, T→L à 0,81 s (réflexion seule), C→R à 1,24 s, L→C à 1,86 s, T→R à 2,66 s. Chaque trajet dure 760 ms. Le point d’arrivée monte ensuite en 342 ms. Les traits et les lumières utilisent uniquement `stroke-dashoffset` et `opacity` ; le flou du halo reste fixe.

Les groupes parents assurent le fondu de 280 ms. Leurs enfants gardent leur phase en pause, y compris au retour en veille. `[data-paused]` suspend les animations lorsque l’onglet est masqué. En mouvement réduit, les halos restent à intensité moyenne ; les arêtes et les points des chaînes actives restent allumés sans défilement.

Toucher, clic ou Entrée/Espace révèle `#tasks-line` et `#tasks-panel`. Échap referme. Le nom accessible du bouton décrit l’état et l’action ; `#spirit-live` annonce les changements, jamais les impulsions. Atlas n’est pas modifié.

Test local : `python3 -m unittest tests/test_esprit.py` depuis `apps/gona-mission-control`.
