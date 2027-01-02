# Sunset Headquarters · lot 2 · 1er janvier 2027 · Europe/Paris

**Pour GONA · carte t_aabe4d65 · recette ouverte**
Branche atelier/sunset-hq dans la copie .local/lot.git. Départ 48b34a14cbf33a704671648daeb7668d47e71ddb, dernier code 2454cb144b494d93f4d2d4cc6a49e9ebbb8aa191. Le commit suivant ajoute ce rapport. Le HEAD du dépôt partagé reste à 48b34a1. Aucun push, aucune PR, aucune fusion, aucun déploiement. Fichier témoin créé, relu et supprimé dans .local. Les captures restent dans le worktree, hors Git et hors bundle.

## Pour la première inspection

[Ensemble](lot2/bureau-large.png) · [poste](lot2/bureau-zoom.png) · [preuve sur téléphone](lot2/mobile-resultat.png) · [décision en démo](lot2/pliable-demo-decision.png)

La mission Atelier affiche DeepSeek selon le modèle configuré. Le titre mentionne Astra CLI. Le titre et la configuration ne prouvent pas quel processus travaille à cet instant. Le plan annonce six étapes cochées sur dix, dont la première salle Production, et la mise à jour de 11 h 33 min 54 s. La suite déclarée concerne la passe 2. La carte ne réclame aucune décision à Thibaud. Le dernier battement reste daté, l'activité n'est pas confirmée dans cette session isolée.

À 11 h 55 environ, les 38 dossiers visibles se répartissent en 7 à la Réception, 1 en Production, 0 À toi, 27 reports et 3 derniers terminés. Les 19 blocages recoupent les dossiers existants, avec 0 décision répondable, 4 techniques, 14 arrêts humains et 1 échec. La [seconde lecture à 11 h 58](lot2/bureau-evolution.png) affiche 2 en Production et 26 reports. Ce sont deux observations indépendantes. Elles ne prouvent aucun trajet individuel.

| Format CSS | Villa | Réception | Production | À toi | Archives | Livrables | Résultat |
|---|---|---|---|---|---|---|---|
| 1440 × 900 | [large](lot2/bureau-large.png) | [7](lot2/bureau-reception.png) | [fiche](lot2/bureau-production.png) | [0](lot2/bureau-a-toi.png) | [27](lot2/bureau-archives.png) | [3](lot2/bureau-livrables.png) | [preuve](lot2/bureau-resultat.png) |
| 760 × 780 | [large](lot2/pliable-large.png) | [7](lot2/pliable-reception.png) | [fiche](lot2/pliable-production.png) | [0](lot2/pliable-a-toi.png) | [27](lot2/pliable-archives.png) | [3](lot2/pliable-livrables.png) | [preuve](lot2/pliable-resultat.png) |
| 390 × 844 | [large](lot2/mobile-large.png) | [7](lot2/mobile-reception.png) | [fiche](lot2/mobile-production.png) | [0](lot2/mobile-a-toi.png) | [27](lot2/mobile-archives.png) | [3](lot2/mobile-livrables.png) | [preuve](lot2/mobile-resultat.png) |

| Format | Poste | Direction | B70 réelle | Simulation | Décision simulée | B70 simulée | Après expiration |
|---|---|---|---|---|---|---|---|
| Bureau | [zoom](lot2/bureau-zoom.png) | [GONA](lot2/bureau-direction.png) | [sonde](lot2/bureau-technique.png) | [14/21](lot2/bureau-demo-production.png) | [1](lot2/bureau-demo-decision.png) | [63 °C](lot2/bureau-demo-b70.png) | [inconnu](lot2/bureau-demo-expiree.png) |
| Pliable | [zoom](lot2/pliable-zoom.png) | [GONA](lot2/pliable-direction.png) | [sonde](lot2/pliable-technique.png) | [14/21](lot2/pliable-demo-production.png) | [1](lot2/pliable-demo-decision.png) | [63 °C](lot2/pliable-demo-b70.png) | [inconnu](lot2/pliable-demo-expiree.png) |
| Mobile | [zoom](lot2/mobile-zoom.png) | [GONA](lot2/mobile-direction.png) | [sonde](lot2/mobile-technique.png) | [14/21](lot2/mobile-demo-production.png) | [1](lot2/mobile-demo-decision.png) | [63 °C](lot2/mobile-demo-b70.png) | [inconnu](lot2/mobile-demo-expiree.png) |

## Changements et contrat de lecture

- fc7e0de · atelier_sunset.py, server.py, tests/test_atelier_sunset.py. Adaptation dans la transaction de lecture du registre, modèle via atelier_modeles.nom_worker, classe de blocage exclusive, priorité, arrivée, origine Kanban, dépendances, reprise, outil et pièces. L'identité de la tentative reste associée à la carte et au run. Aucun coût estimé.
- 5900dca · assets/sunset/production.py, web/sunset.webp et web/sunset-terrasse.webp. Géométrie originale Blender 5.2 Cycles, deux rendus transparents 2560 × 1600, 16 échantillons, WebP qualité 94, 518 376 et 121 840 octets. Terrasse différée après les données et le décor, omise en économie de données. Le coupé électrique est un dessin original sans marque. PixiJS local, panorama et palmes Canvas, reflet CSS, logo et silhouette GONA du lot 1 selon les conventions. Aucune nouvelle dépendance applicative.
- 4f1e418 · web/sunset.html, sunset.css, sunset-scene.js, sunset.js, atelier_sunset.py et tests Python. Caméra, ancrages, fiche unique, compteurs, repère local par lecteur et board, ambiances, flux et télémétrie.
- ca75f81 et 2454cb1 · tests/e2e/sunset_lecture.py, sunset_parcours.mjs, sunset_villa.mjs, sunset_flux_villa.mjs, web/sunset.js et atelier-sunset-hq/.gitignore. Pilote de capture, lectures masquées et tests de transition. À confirmation égale, la carte vedette privilégie un avancement renseigné.

GET /api/atelier/snapshot?vue=sunset garde l'authentification existante. Les trois derniers dossiers terminés complètent les ouverts. Le compteur Résultats suit les résultats visibles nouveaux ou modifiés selon présence, date de fin et identifiant de clôture. Les autres compteurs sont des stocks. Une réécriture du seul texte sans changement de ces repères n'est pas détectable. Le repère dépend de la présence du lecteur et du stockage local.

GET /api/atelier/piece?board=…&ref=… est réservé à la session humaine. Les pièces de task_attachments et annonces de fichiers reconnues de completed sont vérifiées par download_file à la projection puis de nouveau à l'ouverture. Aucune URL privée ni chemin transmis. Une référence non accessible reste signalée et ne suffit pas à compter un résultat. Le pilote de captures ne dispose d'aucune autorisation de téléchargement. Les preuves textuelles exposent leur référence et leur date. Les fichiers refusés et absents partagent le même message.

GET /api/atelier/b70?vue=sunset fournit les mesures filtrées de la sonde existante, sans processus, adresse ni déduction d'arrêt. Interrogation toutes les 4 s dans Technique, validité 15 s par défaut, surcharge b70_s de 1 à 120 s. L'âge inclut le cache et le temps écoulé côté client. Le seuil du worker reste configurable par ATELIER_SIGNAL_S. Le flux SSE unique invalide une lecture complète, seul l'instantané cohérent fait avancer le curseur. Une traversée exige un événement contigu du bon board, récent de moins de 5 s, compatible avec les deux zones et hors rattrapage. Une lecture arrivée avant le SSE peut donc supprimer une animation.

## Recette et écarts

| Critère | État | Preuve et réserves |
|---|---|---|
| A1, A4 | Réussi | DeepSeek sur le poste, la carte, la liste et la fiche. GONA en capitales, clé technique inchangée. Deux runs de même modèle restent séparés. |
| A2, A3 | Réussi | Période, ventilation, dernière étape, action datée, suite, À toi et même compteur Production. Test de retour sans recompter un résultat déjà vu. |
| A5, A6 | Réussi | Cartouche hors panorama, deux écrans dégagés, animation des palmes indépendante. Démo permanente et « Simulation » sur le signal frais. |
| B1 · pièces | Réussi | Sept espaces interactifs et terrasse. La Direction synthétise les données du board et les objectifs documentés. Les questions restent dans À toi. Aucune parole attribuée artificiellement à GONA. |
| B1 · sonde | Réussi | Lecture PCI via atelier_b70, 27 °C et 32 768 Mio. Charge et utilisation indisponibles, interrogation réseau du modèle désactivée sur ce banc. Démo 63 °C puis « état courant inconnu ». |
| B2 | Réussi sur fixture | Deux animations déclenchées et comptées sur huit changements synthétiques. Aucun rejeu sur trou, retard ou mouvement réduit. Icône terminal corrélée à tool_call du même run, arguments exclus. |
| B2 · transition Hermès en direct | Non testé | Aucun événement artificiel sur le board. Pas de tool_call exploitable pour cette mission. Les sorties CLI sans lien de run restent séparées. La fluidité de la traversée reste à observer sur un compositeur actif. |
| B3, B4 | Réussi | Piles fixes et liste de 27. Mesure des panneaux, étiquettes progressives, aller-retour du zoom, tiroir, accès direct, clavier et liste. Les avertissements de fichiers refusés sont regroupés et les balises recadrées aux bords. |
| B5 | Réussi pour l'amorce | Heure locale, matin de 6 à 16 h, crépuscule jusqu'à 21 h puis nuit. Gel par le menu testé. Les PNG utilisent le coucher de soleil figé. Finition au lot 4. |
| B6 | Réussi sur banc isolé | Silence avec connexion, 14/21 puis total absent, absence de jauge, blocage et reprise, doublons, retard, trou, reconnexion, isolation, refus et disparition de fichier, retour historique. |
| B7 · navigation | Réussi | 43 PNG, dont 14 par format et une seconde vue bureau. Les vues réelles utilisent des titres tiers masqués. La fixture fait passer une même clé de la Réception à la Production, puis par À toi jusqu'au résultat. |
| B7 · décision réelle suivie jusqu'à sa clôture | Non testé | Zéro décision réelle lors des lectures. Les différentes pièces réelles ne constituent pas une chronologie d'un dossier unique. |
| B8 | Réussi | SQLite en mode=ro avec query_only, navigation GET, bases synthétiques isolées, aucun changement Hermès. |
| Épreuve humaine des cinq secondes | Non testé | **À valider par Thibaud.** |
| Appareils physiques, vidéo, chat parent et ouverture d'une pièce réelle | Non testé | Émulation Chromium. Aucun message envoyé. Téléchargement testé uniquement sur fichier synthétique. |

## Contrôles de cette passe

Sorties des contrôles ciblés après corrections, sans reprise du banc TCP de GONA.

~~~text
Ran 14 tests in 0.933s
OK
16 contrôles villa, 2 traversées confirmées sur 8 changements de zone
14 contrôles validés, 34 GET, aucune écriture
~~~

Huit fichiers validés par node --check. Les 14 tests Python comprennent 11 tests de projection et 3 du vrai Handler sur tubes anonymes. Trois parcours CDP de capture, puis une nouvelle lecture bureau avec deux missions. Dimensions contrôlées dans les en-têtes PNG. Inspection des vues et planches de contrôle. Chromium headless shell 1260 hors réseau via tube CDP, clic DOM et média écran imprimé sans marges puis rasterisé par pdftoppm. Le transport des captures ferme le SSE, d'où « Hors ligne ». Les tests de flux emploient un EventSource local synthétique. Aucune mesure de cadence physique ou de TCP déduite de ces captures.

## Lancement et retour immédiat

Depuis la racine du worktree, sur une machine autorisant le port local, employer uniquement le banc jetable et sa session de test habituelle.

~~~sh
mkdir -p .local
export TMPDIR="$PWD/.local" PYTHONDONTWRITEBYTECODE=1
export HOME="$(mktemp -d "$TMPDIR/villa.XXXXXX")"
cd apps/gona-mission-control
python3 tests/e2e/sandbox.py 8765
~~~

Ouvrir http://127.0.0.1:8765/atelier?vue=sunset&monde=demo ou /?atelier=sunset puis l'onglet Atelier dans Mission Control. La route de lecture est /atelier?vue=sunset&monde=reel&board=gona. Ne jamais connecter le banc de simulation aux données de production. Ctrl+C arrête le banc.

**Retour** par Ancienne vue dans la barre ou dans ☰ sur téléphone, avec le board et le mode conservés. Enlever atelier=sunset du parent ou ouvrir /atelier?monde=reel&board=gona. Aucune migration. Les commandes historiques restent hors du parcours de lecture.

Pour reproduire les tests depuis le dossier de l'application avec le même HOME jetable, hors réseau dans cette session, employer CHROME pointant vers le lanceur local .local/ch2 et PRINT_CDP=1. Un Chrome standard sur une machine avec compositeur utilise la capture PNG native sans ces deux variables.

~~~sh
for f in web/sunset*.js tests/e2e/sunset*.mjs; do node --check "$f" || exit 1; done
PYTHONPATH=.:tests/e2e python3 - <<'PY'
from atelier_sans_tcp import *
with patch.object(http.server,'ThreadingHTTPServer',Banc),patch.object(http.client.HTTPConnection,'connect',connect):
    suite=unittest.defaultTestLoader.loadTestsFromNames(['tests.test_atelier_sunset']+
        ['tests.test_atelier.AtelierDansMissionControl.test_'+name for name in ['sunset_optionnel_et_authentifie','villa_technique','villa_livrable']])
    raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
PY
node tests/e2e/sunset_parcours.mjs
node tests/e2e/sunset_flux_villa.mjs
~~~

Pour la capture en lecture seule, définir ATELIER_GONA_DB et ATELIER_QCM_DIR sur les sources autorisées, et MISSION sur une carte interne vérifiée toujours en Production. Le tube transmet l'instantané en mémoire. Les titres tiers sont écartés. Le pilote suppose au moins un dossier terminé.

~~~sh
dir="$PWD/../../atelier-sunset-hq/lot2"
mkdir -p "$dir"
for f in bureau pliable mobile; do
  PYTHONPATH=. python3 tests/e2e/sunset_lecture.py "$MISSION" --villa |
    node tests/e2e/sunset_villa.mjs "$dir" "$f"
done
# Avec PRINT_CDP=1, convertir chaque .png.pdf aux dimensions du tableau
# en passant sa largeur et sa hauteur à pdftoppm -scale-to-x et -scale-to-y.
~~~

Depuis la racine, vérifier le bundle incrémental sans déplacer la branche partagée.

~~~sh
git bundle verify atelier-sunset-hq/sunset.bundle
git bundle list-heads atelier-sunset-hq/sunset.bundle
git --git-dir="$PWD/.local/lot.git" --work-tree="$PWD" log --oneline 48b34a1..HEAD
~~~
