# Preuves — Sunset V1 3D après revues [REVUE-01] et [REVUE-02]

Preuves du commentaire **[GONA-REVUE-02]** de l'issue #328, sur la branche `feat/atelier-sunset3d-v1`
(PR **brouillon** #329). **Données 100 % fictives** : la vue `sunset3d` sert une démo déterministe
codée en dur (`GET /api/atelier/sunset3d/demo`, `fictif: true`) ; aucune base Kanban, aucune donnée
réelle, aucun réseau externe, aucun envoi. Badge « Démo fictive » visible sur tous les formats et
aucune mention « Réel » dans la démo.

Captures de `/atelier?vue=sunset3d` sur banc isolé (sandbox de test + base jetable, port local
éphémère). La vue en production (`/atelier` et `/atelier?vue=sunset`) n'est pas modifiée.

## Originaux joints

| Fichier | Contenu | Dimensions | Octets | SHA-256 |
|---|---|---|---|---|
| `bureau-initial.png` | 1440 × 900 — chargement manuel : vue d'ensemble, 4 filtres (1/1/1/2), résumé de mission, badge « Démo fictive » | 1440 × 900 | 349806 | `6b99cca7…85ddc566` |
| `bureau-orbite.png` | Orbite obtenue par glisser réel (caméra déplacée, aucune sélection) | 1440 × 900 | 310262 | `f64c9b45…1e25a306` |
| `bureau-blocage.png` | Filtre **Blocages** : poste 1 localisé, fiche ouverte — cause métier (catégorie Technique) + action utile, échange, mention fictive | 1440 × 900 | 172186 | `677008ec…3ab32119` |
| `bureau-agent-suivi.png` | Agent sélectionné par clic dans la scène (mis en évidence), panneau « Suivre jusqu'au poste » | 1440 × 900 | 152603 | `9ddb55a8…9c52ba9e` |
| `bureau-agent-poste.png` | Fin du suivi : l'agent est à son poste, la fiche mission du poste 1 s'ouvre | 1440 × 900 | 175071 | `02060e23…db109635` |
| `bureau-gona.png` | GONA ouvert à la demande (clic dans la scène) : fil fictif en lecture seule, aucun champ ni bouton d'envoi | 1440 × 900 | 269284 | `1483517b…e1c7414c` |
| `bureau-mur-poste-1.png` | Orbite à hauteur d'homme : le poste 1 est masqué par un mur opaque ; clic à ses coordonnées → aucune sélection, aucun panneau | 1440 × 900 | 270936 | `7f8794bb…5d90155` |
| `bureau-cause-manquante.png` | Variante « cause manquante » (réponse démo sans détail ni action) : « Cause détaillée indisponible », pas de ligne action | 1440 × 900 | 161026 | `bccd860d…bc8ec4c6` |
| `bureau-final.png` | Fin du parcours guidé déclenché par **Rejouer** (20 s) : retour au cadrage d'ensemble, mission suivie conservée | 1440 × 900 | 358069 | `9f0fde11…ac7ada49` |
| `mobile-initial.png` | 390 × 844 (×2) — cadrage initial **rapproché** : entrée (baie + allée), Production, escalier, GONA ; badge fictif | 780 × 1688 | 247005 | `93ddf2eb…52a7f55b` |
| `mobile-ensemble.png` | Bouton **Ensemble** : vue complète de la villa en accès immédiat | 780 × 1688 | 341319 | `1eb02b25…521633ff` |
| `mobile-blocage.png` | Filtre Blocages au toucher : panneau bas, cause métier + catégorie, résumé et filtres intacts | 780 × 1688 | 218421 | `cd7796f8…aaf3d7d2` |
| `mobile-blocage-bas.png` | Même fiche défilée jusqu'à la mention « Données fictives » (contenu présent, aucun débordement) | 780 × 1688 | 223102 | `1852a1ff…d9d6c531` |
| `mobile-agent-suivi.png` | Agent touché dans la scène : suivi en cours, panneau agent | 780 × 1688 | 177834 | `21afb27b…cfd82b62` |
| `mobile-agent-poste.png` | Arrivée au poste 1 et fiche mission | 780 × 1688 | 213228 | `b5881628…88bb4953` |
| `mobile-gona.png` | Fil GONA ouvert au toucher, lecture seule | 780 × 1688 | 272842 | `c28d10d6…01a5cd39` |
| `mobile-mur-poste-1.png` | Objet masqué par un mur : toucher sans sélection | 780 × 1688 | 82747 | `5a0e120e…a94eafb2` |
| `mobile-cause-manquante.png` | Variante cause manquante sur mobile | 780 × 1688 | 210726 | `a5d0a2e2…03ce615c` |
| `mobile-final.png` | Fin du parcours guidé (Rejouer) sur mobile : vue d'ensemble, mission suivie | 780 × 1688 | 347667 | `6af9c9c4…829735cd` |
| `repli-sunset.png` | Sans WebGL → repli automatique sur la vue légère `/atelier?vue=sunset&monde=demo` | 1440 × 900 | 929610 | `c42681af…0b1dd08c` |
| `prise-manuelle-bureau.mp4` | Prise **manuelle** ordinateur (15 s) : orbite par glisser, clic sur l'agent, suivi jusqu'au poste 1, Échap (retour au cadrage), GONA dans la scène, Échap, filtre Blocages | 1152 × 720 | 970138 | `d66c1138…8c281e86` |
| `prise-manuelle-mobile.mp4` | Prise **manuelle** mobile (15 s, tactile émulé) : mêmes gestes au doigt, retour par les boutons | 390 × 844 | 657716 | `ebe35bf2…b6743b3d` |

Les deux vidéos sont produites sans « Rejouer » et sans aucun appel de test à `allerA()`, `selectionner()`,
`rejouer()` ou `fermer()` : seuls des événements d'entrée réels (glisser souris/toucher, clic, Échap) sont émis.

## Ce qui change par rapport à la V1 (5bf0cfc)

- **Chargement manuel stable** : la vue s'ouvre sans lecture automatique (bureau : ensemble ; mobile ≤ 660 px :
  cadrage rapproché sur l'entrée et la Production) ; un bouton **Ensemble** ramène à la vue complète.
  Le parcours guidé de 20 s ne part que par **Rejouer** et rend la main à la fin.
- **Jeu libre** : 8 cibles sélectionnables distinctes (6 postes, Agent, GONA) par la scène, la **Liste** et le
  clavier (Tab + Entrée) ; sélectionner l'agent le suit jusqu'à son poste puis ouvre la mission ; GONA ouvre
  son fil fictif à la demande ; les murs opaques interceptent le survol et le clic (le premier volume opaque
  rencontré décide, les vitrages laissent passer) ; la fermeture restaure le point de vue, la mission suivie
  et le panneau précédents.
- **Pilotage** : les quatre compteurs du pied de page redeviennent des boutons filtres (`decision`, `blocage`,
  `resultat`, `active`) avec les compteurs 1/1/1/2 ; un **résumé de mission** permanent (charte de la vue
  légère) ouvre la fiche du poste 1 ; Blocages localise le poste 1.
- **Fiche de blocage** : catégorie lisible, **cause métier** filtrée et **action utile** quand la source les
  fournit ; sinon « Cause détaillée indisponible » (sans ligne action).
- **Espaces** : îlots de postes décalés, comptoir d'accueil en L, escalier dégagé, contrastes renforcés
  (sol, murs, mobilier, marches, baie) pour une lecture sans légende.

## Méthode

- Scène : Three.js 0.170.0 vendorisé (inchangé), volumes gris, `import()` dynamique.
- Banc : `tests/e2e/sandbox.py` sur base jetable, session de test, requêtes GET uniquement ; seul appel API
  de la page : `GET /api/atelier/sunset3d/demo`.
- Captures : Chrome headless (rendu logiciel SwiftShader), CDP `Page.captureScreenshot` en PNG.
  Vidéos : `Page.startScreencast`, échantillonnage recalé sur les horodatages réels des images, puis FFmpeg H.264.
- Métadonnées : PNG limités aux blocs `IHDR`, `IDAT`, `IEND` ; vidéos remuxées avec
  `-map_metadata -1 -fflags +bitexact`.
- Formats : bureau 1440 × 900 (souris réelle), mobile 390 × 844 émulé (tactile émulé,
  `Emulation.setTouchEmulationEnabled`).

## Contrôles du run

- `python3 -m unittest tests.test_atelier_sunset3d tests.test_atelier_sunset tests.test_atelier` : **63 tests OK**.
- `node --check` (sunset3d.js, e2e parcours, e2e manuel, recette) et `git diff --check` : OK.
- Recette e2e guidée `tests/e2e/sunset3d_parcours.mjs` : **4/4** (bureau 1440 × 900, pliable 390 × 844,
  paysage 717 × 512, repli sans WebGL), zéro erreur console.
- Recette e2e manuelle `tests/e2e/sunset3d_manuel.mjs` (entrées CDP réelles) : **bureau, mobile, repli OK**.
- **Recette indépendante GONA** (banc séparé, script propre) : **51 contrôles OK** — chargement manuel stable,
  badge « Démo fictive » et aucune mention « Réel », 4 filtres ≥ 42 px sans débordement + résumé de mission,
  cadrage mobile rapproché (13,1 m contre 30,0 m) et bouton Ensemble, non-régression [REVUE-01] (Blocages puis
  salle → même dossier `démo/FICT-02`, même cause, cadrage initial retrouvé exactement), filtres À toi /
  Résultats / Production, résumé cliquable, agent suivi (t = 8,0 s, fiche poste 1), GONA (fil lecture seule,
  aucun champ d'envoi), Liste à 8 cibles, clavier (Tab + Entrée + Échap), orbite réelle, mur opaque (clic sans
  sélection), parcours Rejouer 20 s (9 étapes), variante cause manquante, réseau GET locaux + zéro erreur
  console, repli sans WebGL.
- Captures et deux vidéos relues avant dépôt.

## Limites (V1 après revue)

- **Passe artistique GONA non commencée** : GONA reste le **mannequin provisoire** (directrice 3D originale
  articulée = finition, accord humain attendu).
- **Chemin « Réel » non testé** : la V1 lit uniquement la démo fictive (`fictif: true`) ; la mention
  « Données fictives · référence Hermès/Kanban non connectée en V1 » reste affichée dans chaque fiche.
- Téléphone testé en **émulation Chrome** (tactile émulé) : aucun appareil physique, aucune mesure de cadence
  (rendu logiciel SwiftShader).
- Aucun envoi, aucune fusion, aucun déploiement ; `/atelier` et `/atelier?vue=sunset` inchangées.

Aucun chemin local, aucune adresse, aucun secret, aucune donnée réelle ne figure dans ces fichiers.
