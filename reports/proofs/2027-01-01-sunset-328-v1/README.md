# Preuves — Sunset V1 jouable, volumes gris (Three.js)

Preuves du commentaire **[GONA-DEMO-02]** de l'issue #328. **Données 100 % fictives** :
la vue `sunset3d` sert une démo déterministe codée en dur (`GET /api/atelier/sunset3d/demo`,
`fictif: true`) ; aucune base Kanban, aucune donnée réelle, aucun réseau, aucun envoi.

Captures de `/atelier?vue=sunset3d` servie par la branche `feat/atelier-sunset3d-v1`
(PR brouillon #329), sur banc isolé (sandbox de test + base jetable, port local éphémère).
La vue en production (`/atelier` et `/atelier?vue=sunset`) n'est pas modifiée.

## Originaux joints

| Fichier | Contenu | Dimensions | Octets | SHA-256 |
|---|---|---|---|---|
| `bureau-ensemble.png` | 0,5 s — vue d'ensemble : villa en L, patio, axe piéton, quatre postes en deux îlots, local technique, mezzanine | 1440 × 900 | 339561 | `db842dd7…c17b3696` |
| `bureau-orbite.png` | 2,5 s — orbite partielle : la caméra tourne autour de la villa (parallaxe) | 1440 × 900 | 312285 | `955421a0…b8176c98` |
| `bureau-porte.png` | 5,8 s — baie vitrée (vantaux ouverts, meneaux, imposte, seuil) et agent rétro au seuil | 1440 × 900 | 189379 | `ae1d3a9c…408e4c22` |
| `bureau-agent.png` | 7,5 s — l'agent a franchi la baie, entré dans la salle de production | 1440 × 900 | 98828 | `605b5b04…b05dcfcb` |
| `bureau-poste.png` | 8,5 s — approche du poste 1, aucun volet ouvert | 1440 × 900 | 106154 | `cd7ce011…1e067a3d` |
| `bureau-mission.png` | 11 s — gros plan mission : fiche du poste 1 ouverte (mission, responsable, état Bloqué, dernière mise à jour, cause du blocage, échange) | 1440 × 900 | 135528 | `2d462f3c…5de5b42a` |
| `bureau-retour.png` | 13 s — retour au cadrage exact de 8,5 s (même SHA-256 que bureau-poste.png), mission suivie conservée | 1440 × 900 | 106154 | `cd7ce011…1e067a3d` |
| `bureau-gona.png` | 15,6 s — GONA (mannequin provisoire) sur la mezzanine, fil GONA en lecture seule, aucun champ ni bouton d'envoi | 1440 × 900 | 252848 | `18d4dc61…e0608c93` |
| `bureau-final.png` | 19 s — retour au cadrage d'ensemble initial, mission suivie toujours affichée | 1440 × 900 | 350231 | `8495b4a5…5e9ec7f0` |
| `bureau-technique.png` | Local technique : dernière mise à jour « non renseignée », aucun échange associé, aucun blocage (aucune activité inventée) | 1440 × 900 | 149072 | `6c6294e1…ec04f069` |
| `pliable-ensemble.png` | Pliable 390 × 844 — vue d'ensemble, sans débordement horizontal | 780 × 1688 | 321706 | `2f42a78b…dc3434a1` |
| `pliable-mission.png` | Pliable — fiche du poste 1 en panneau bas, texte complet | 780 × 1688 | 198764 | `1071c96d…e7b4e0db` |
| `pliable-gona.png` | Pliable — fil GONA en lecture seule | 780 × 1688 | 248690 | `c083e876…4cd43b15` |
| `repli-sunset.png` | Sans WebGL → repli automatique sur la vue légère /atelier?vue=sunset&monde=demo | 1440 × 900 | 929077 | `271db941…42d43a0a` |
| `parcours-1152.mp4` | Parcours complet de 20 s : ensemble, orbite, entrée, franchissement, poste, fiche, retour, GONA, finale (muet) | 1152 × 720 | 745256 | `4365384f…58f3a300` |

`bureau-poste.png` et `bureau-retour.png` sont octet pour octet identiques : le retour à 13 s
repose exactement le cadrage de 8,5 s (même image) ; la mission suivie reste affichée et un
volet rouvert reste possible sans rien perdre.

## Méthode

- Scène : Three.js 0.170.0 vendorisé (`web/vendor/three.module.min.js`, MIT), volumes gris,
  chargée à la demande par `import()` depuis `web/sunset3d.js`.
- Banc : `tests/e2e/sandbox.py` sur base jetable, session de test, requêtes GET uniquement ;
  le seul appel API de la page est `GET /api/atelier/sunset3d/demo`.
- Captures : Chrome headless (rendu logiciel SwiftShader), CDP `Page.captureScreenshot` en PNG.
  Vidéo : `Page.startScreencast`, échantillonnage recalé sur les horodatages réels des images,
  puis FFmpeg H.264.
- Métadonnées : PNG limités aux blocs `IHDR`, `IDAT`, `IEND` (aucun texte, EXIF ni horodatage) ;
  vidéo remuxée avec `-map_metadata -1 -fflags +bitexact` (seuls les noms génériques de
  conteneur restent).

## Contrôles du run

- `python3 -m unittest tests.test_atelier_sunset3d tests.test_atelier_sunset tests.test_atelier` : 63 tests OK.
- `node --check web/sunset3d.js` et `tests/e2e/sunset3d_parcours.mjs` : OK ; `git diff --check` : OK.
- Recette e2e `tests/e2e/sunset3d_parcours.mjs` : 4/4 (bureau 1440 × 900, pliable 390 × 844,
  paysage 717 × 512, repli sans WebGL), zéro erreur console.
- Recette indépendante GONA (banc, 3 formats + repli) : 80 contrôles OK — six points de vue
  distincts (ensemble, orbite, entrée, poste, mission, GONA), collision agent `false`,
  `retour` = cadrage `poste`, `final` = cadrage `ensemble`, fiche complète, données absentes
  affichées « non renseignées » sans activité inventée, fil GONA sans champ ni bouton d'envoi,
  réseau limité à GET locaux + un seul appel API, aucune écriture.

## Limites (V1)

- Volumes gris, sans décor habillé ; GONA est un **mannequin provisoire**.
- Démo fictive uniquement : la V1 ne lit ni Hermès ni Kanban en réel (mention affichée dans la fiche).
- Rendu Chrome headless sur SwiftShader : aucune mesure de cadence sur appareil, aucun test sur
  pliable physique ; les formats sont émulés.
- Aucun envoi, aucune publication, aucune modification de la vue servie en production.

Aucun chemin local, aucune adresse, aucun secret, aucune donnée réelle ne figure dans ces fichiers.
