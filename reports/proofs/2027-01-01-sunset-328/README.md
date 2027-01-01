# Preuves — diagnostic #328 (Atelier Sunset)

Preuves du commentaire **[GONA-RETOUR-01]** de l'issue #328. **Données 100 % synthétiques**,
produites sur banc isolé : aucune base réelle, aucune session, aucun réseau, aucune donnée
métier. Les images sont des captures directes de la page servie par le commit public
`604d6d9309922d7afb93d8103110b0ad6407b7be` (branche `feat/gona-mission-control-alpha`).

## Originaux joints

| Fichier | Contenu | Dimensions | Octets | SHA-256 |
|---|---|---|---|---|
| `vue-entiere-1440.png` | Vue entière, board synthétique (production, réception, reporté, livrable) | 1440 × 900 | 925 107 | `82b4cc0e…45cdb45a6` |
| `production-1440.png` | Démo : Production et mission ouverte (14 / 21, 67 %) | 1440 × 900 | 813 647 | `1b926103…c3ebafd` |
| `gona-rapprochee-1440.png` | Démo : GONA sélectionnée, fiche Direction | 1440 × 900 | 846 980 | `0f201085…4b8224b4e` |
| `mobile-390.png` | Démo : vue téléphone | 390 × 844 | 244 533 | `8e151bb2…0ba92a8` |
| `blocage-1440.png` | Board synthétique : fiche d'un dossier reporté, cause affichée | 1440 × 900 | 937 324 | `e980f452…24a3f31` |
| `parcours-1152.mp4` | Parcours muet : villa, zoom poste, fiche, journal, retour, Archives, résultat | 1152 × 720, 25 i/s, 13,52 s | 968 173 | `ddc42099…d5aa210` |

## Méthode

- Banc `tests/e2e/sunset_pipe.mjs` de l'application : requêtes GET servies en mémoire,
  aucun serveur, aucune session. Les instantanés sont produits par le code Python de
  l'application (`atelier_sunset.reel` sur une base Kanban jetable créée par la fixture de
  test, et `atelier_sunset.demo` pour la démo).
- Captures : Chrome headless, `--use-gl=angle --use-angle=swiftshader`, CDP par tube,
  `Page.captureScreenshot` en PNG. Vidéo : `Page.startScreencast` puis FFmpeg (H.264).
- Métadonnées : les PNG ne contiennent que les blocs `IHDR`, `IDAT`, `IEND` (aucun bloc
  texte, EXIF ou horodatage). La vidéo a été remuxée avec `-map_metadata -1 -fflags +bitexact` :
  seuls les noms d'encodeurs génériques subsistent.
- Contrôles du run : `sunset_parcours.mjs` 15/15 (32 GET, aucune écriture) ;
  `python3 -m unittest tests.test_atelier_sunset` 17 tests OK ; `node --check` sur
  `web/sunset.js` et `web/sunset-scene.js` ; captures ci-dessus relues visuellement avant
  dépôt.
- Ce dépôt de preuves est une branche dédiée : aucun fichier de l'application n'est modifié,
  la branche alpha servie reste `604d6d9`.

Aucun chemin local, aucune adresse, aucun secret, aucune donnée personnelle n'apparaît dans
ces fichiers. Le seul libellé nominatif est le texte d'interface du produit (« Thibaud ·
rien ne t'attend »), déjà présent dans le source public.
