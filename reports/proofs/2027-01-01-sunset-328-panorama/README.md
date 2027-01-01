# Sunset 3D — panorama côtier rétro Miami et cycle horaire local

Captures **synthétiques** (banc jetable `tests/e2e/sunset3d_panorama.mjs`, base et profil Chrome
temporaires, démo explicite `?vue=sunset3d&monde=demo`, aucune donnée réelle). Commit de base :
`5dcfbea` (alpha après la revue 3 et le correctif #335) ; référence « avant » : le même commit sans le
panorama (les captures ont été prises sur la même branche avant le rebasage #335, invisible en démo).

Régénérer : `cd apps/gona-mission-control && BASE=http://127.0.0.1:<port> TOKEN=sandbox-token node tests/e2e/sunset3d_panorama.mjs <dossier>`
(port d’un banc `python3 tests/e2e/sandbox.py <port>`). La vidéo vient d’une capture pas à pas de
24 h en orbite (`figer(heure)`), montée à 12 i/s.

## Vidéo

| Fichier | Ce qu’il montre |
| --- | --- |
| `transition.mp4` | 6 s, orbite à hauteur d’homme : 24 h de cycle horaire en boucle (nuit, matin, jour, coucher, nuit), sans rechargement. Ambiance démo fictive. |
| `apercu.jpg` | Affiche (coucher, 18,7 h). |

## Avant / après

| Capture | Ce qu’elle montre |
| --- | --- |
| `avant-ensemble.png` | Avant (30a9cc0) : vue d’ensemble 1440 × 900, seul le dégradé CSS derrière la villa ; aucun ciel, aucun horizon, aucune mer. |
| `avant-orbite.png` | Avant, caméra abaissée : le fond reste un dégradé plat. |
| `apres-ensemble-reelle.png` | Après, vue d’ensemble à l’heure locale réelle du navigateur (22 h 50 au moment de la capture, donc nuit). |
| `apres-ensemble-jour.png` | Après, vue d’ensemble à 13 h (`figer(13)`). |
| `apres-ensemble-nuit.png` | Après, vue d’ensemble à 23 h. |
| `apres-orbite-reelle.png` | Après, orbite à hauteur d’homme, heure réelle. |

## Quatre ambiances, en orbite

| Capture | Ce qu’elle montre |
| --- | --- |
| `apres-orbite-matin.png` | 7,5 h : ciel bleu pâle à pêche, soleil bas à gauche de l’axe, skyline bleue. |
| `apres-orbite-jour.png` | 13 h : ciel bleu, mer turquoise, skyline claire. |
| `apres-orbite-coucher.png` | 18,8 h : ciel violet-rose à or, disque solaire dans le creux de la skyline, reflet sur l’eau, palmiers en silhouette. |
| `apres-orbite-nuit.png` | 23 h : ciel nuit, croissant de lune, étoiles, fenêtres allumées, reflet froid sur l’eau. |

## Mobile 390 × 844

| Capture | Ce qu’elle montre |
| --- | --- |
| `mobile-ensemble-reelle.png` | Vue d’ensemble mobile à l’heure réelle ; aucun débordement horizontal. |
| `mobile-orbite-coucher.png` | Orbite mobile à 18,8 h : soleil, skyline, palmiers et reflet. |

## Mesures avant / après (bureau 1440 × 900)

Luminance moyenne Y (0–255) sur la zone villa `x 440–1060, y 260–700`, et sur le fond hors villa
dans la scène `y 70–780`. Écart-type = niveau de détail conservé.

| Capture | Villa Y | Villa écart-type | Fond Y | Fond écart-type |
| --- | --- | --- | --- | --- |
| `avant-ensemble.png` | 136,5 | 40,9 | 129,2 | 38,5 |
| `apres-ensemble-jour.png` | 134,2 | 56,3 | 85,1 | 25,4 |
| `apres-ensemble-nuit.png` | 78,9 | 41,9 | 33,7 | 17,0 |
| `avant-orbite.png` | 117,3 | 26,8 | 128,9 | 38,1 |
| `apres-orbite-matin.png` | 121,4 | 61,7 | 151,2 | 76,1 |
| `apres-orbite-jour.png` | 115,6 | 49,8 | 135,2 | 54,4 |
| `apres-orbite-coucher.png` | 99,1 | 64,3 | 130,2 | 72,8 |
| `apres-orbite-nuit.png` | 49,3 | 30,0 | 54,5 | 33,0 |

Lecture : la villa garde son niveau de détail de nuit (écart-type 41,9 contre 40,9 avant, en vue
d’ensemble) ; le fond, lui, suit l’heure (33,7 la nuit, 85,1 le jour). Le contraste villa / fond
augmente de nuit au lieu de baisser.

Coût mesuré sous Chrome headless + SwiftShader (banc synthétique) : première image prête
142–410 ms avant, 303–529 ms après ; coût JS d’un redessin forcé (`allerA(0)`) 0,9–1,6 ms avant,
1,3–1,6 ms après. Cadence de la page avec la boucle du panorama : médiane 16,6 ms (60 i/s),
p95 18,5 ms.
