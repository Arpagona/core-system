# Preuves synthétiques — continuité du travail (Sunset 3D, #328)

Banc jetable (`avant_apres.mjs`, `tests/e2e/sunset3d_revue3.mjs`), base et Chrome propres, **aucune donnée réelle**.
Scénario : dossier A ouvert à 450 px de lecture, A passe du poste 2 au poste 4 sur l’instantané, puis quitte la scène ; enfin paysage 844 × 390, volet ouvert et `Ensemble`.

| Fichier | Ce que montre la preuve |
| --- | --- |
| `avant-poste4.png` / `avant-etat.txt` | Avant (`f8bc871`) : A est au poste 4, la fiche et la surbrillance suivent, **la caméra reste à x = −3,65** (cadrage du poste 2), z = 1,6. |
| `apres-poste4.png` / `apres-etat.txt` | Après : **caméra x = 6,35, y = 2,6, z = 2,75** (cadrage manuel du poste 4), surbrillance déplacée, lecture toujours à 450 px. |
| `avant-hors-scene.png` | Avant : A hors scène, fiche « Hors scène · gona/t_cont_a », caméra figée à −3,65. |
| `apres-hors-scene.png` | Après : même fiche, **plan large** (8,004 · 19 · 22,626). |
| `avant-paysage.png` | Avant, 844 × 390, volet à x = 478 : le local technique se projette à **x = 477** (1 px de marge, visuellement sous le volet). |
| `apres-paysage.png` | Après : local technique à **x = 309** (169 px de marge), `elementFromPoint` = `scene3d`, clic réel → fiche du local technique. |
| `avant_apres.mjs` | Script des deux séries (même scénario rejoué sur l’ancienne et la nouvelle version). |

Contrôles du banc e2e (`sunset3d_revue3.mjs`, fonctions `continuite` et `paysagePointeur`, bureau 1440 × 900 + paysage 844 × 390) :
recadrage au changement de poste puis retour au plan large puis recadrage au retour ; surbrillance du poste sélectionné et extinction du poste quitté ; autre dossier modifié → aucun recadrage, défilement et focus conservés (fiche et Liste) ;
Rejouer interrompu par Retour à 3 s, par Échap à 3 s, par Retour à 9 s, par Échap à 9 s, et mené jusqu’à 20 s → dans les cinq cas même référence suivie, même fiche, même cadrage et 450 px de lecture ; à 9 s la cible de visite (`refVue`) vaut celle du Poste 1 sans changer `suivi` ; le point de retour d’avant la visite reste dépilable.
Banc `sunset3d_parcours.mjs` réécrit sur le nouveau contrat (la visite ne change plus `suivi`).
