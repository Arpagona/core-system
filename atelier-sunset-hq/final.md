# L’Atelier · dossier de recette Sunset Headquarters

**1er janvier 2027 · Europe/Paris · carte t_aabe4d65 · tenant arpagona**
Pour GONA et Thibaud. Livraison de recette sur atelier/sunset-hq. Aucune mise en production.

[Comparer les trois formats](comparatif.html) · [Voir la visite de 13,52 s](lot4/parcours.mp4) · [Vue générale](lot4/bureau-ensemble.png) · [Poste](lot4/bureau-poste.png) · [Résultat](lot4/mobile-resultat.png)

## Ce que Thibaud peut vérifier

À 12 h 29, la mission de refonte est la seule en Production. Le plan du run 841 indique **8 étapes cochées sur 10**. La dernière trace du plan à 12 h 17 min 52 s concerne le lot 3. La suite annoncée est la finition. Le modèle configuré est DeepSeek. Le titre mentionne Astra CLI. Le signal de 12 h 28 min 55 s est récent, mais le processus n'est pas vérifiable par le banc. L'activité reste non confirmée. Les bornes blanches identifient le poste présenté.

Aucune décision n'attend Thibaud. Parmi les 38 dossiers visibles, les 19 blocages correspondent à 4 causes techniques, 14 arrêts humains et 1 échec. Ils ne s'ajoutent pas aux 7 dossiers en réception, 1 en production, 0 à décider, 27 reportés et 3 derniers terminés. Pour consulter une preuve en deux gestes, ouvrir Livrables puis le premier dossier. La référence de résultat et la clôture Kanban sont disponibles même sans accès au fichier.

**À valider par Thibaud** — montrer la vue générale cinq secondes puis la masquer. Lui demander quelle mission avance, quelle décision lui revient et ce qui est consultable. Consigner ses réponses avant de décider de la suite.

## Référence et périmètre

**Référence exacte du code et des tests à retenir** — bde1d8f0a059db62bf09e6e03bd525ab843fb0de. Le commit suivant ajoute uniquement ce document. Son identifiant est la tête atelier/sunset-hq indiquée par git bundle list-heads. Le bundle incrémental [sunset.bundle](sunset.bundle) requiert 98d6a75a1ddf1cf27074a18b504be6a5e27c98fc, base déjà intégrée par GONA. Le HEAD partagé reste inchangé. Les commits locaux sont dans .local/lot.git.

| Changement de la passe 4 | Effet vérifiable |
|---|---|
| 207ab78a8997e648a1fcb79ab66edc354715a1bf | Sélection, lisibilité, horaires, liste accessible, rendu allégé et priorité au résumé |
| e6e7170ee7abd40224f0cb29c073380002dd8918 | Traces limitées aux tentatives des dossiers affichés, tests du filtrage et du retour sans migration |
| bde1d8f0a059db62bf09e6e03bd525ab843fb0de | Tests de confort, mesures, comparatif et enregistrement du parcours |

Fichiers cumulés depuis e6693ae, regroupés par répertoire. Les fichiers d'application sont sous apps/gona-mission-control.

- Serveur et sources — atelier_projection.py, atelier_sunset.py, atelier_terminal.py, server.py.
- Web — app.js, atelier.js, sunset.html, sunset.css, sunset.js, sunset-scene.js, sunset-gona.svg, sunset.webp, sunset-mini.webp, sunset-terrasse.webp.
- Fabrication — assets/sunset/production.py.
- Tests — tests/test_atelier.py et tests/test_atelier_sunset.py.
- Tests et pilotes dans tests/e2e — atelier_sans_tcp.py, sunset_avant.mjs, sunset_b70_historique.mjs, sunset_captures.mjs, sunset_confort.mjs, sunset_final.mjs, sunset_flux_villa.mjs, sunset_lecture.py, sunset_mesures.mjs, sunset_parcours.mjs, sunset_pilotage.mjs, sunset_pipe.mjs, sunset_video.mjs, sunset_villa.mjs.
- À la racine dans atelier-sunset-hq — .gitignore, [lot0.md](lot0.md), [lot1.md](lot1.md), [lot2.md](lot2.md), [lot3.md](lot3.md), comparatif.html, final.md et les 3 PNG de démo de lot0. Les répertoires lot1 à lot4 et le bundle sont locaux, exclus de Git. Conserver ces répertoires à côté des rapports pour lire les preuves.

## Comparatif et preuves

| Format CSS | Avant, lot 0 | Après, lot 4 | Poste | Fiche | Journal | Résultat |
|---|---|---|---|---|---|---|
| Bureau 1440 × 900 | [Avant](lot0/bureau.png) | [Villa](lot4/bureau-ensemble.png) | [Zoom](lot4/bureau-poste.png) | [Mission](lot4/bureau-fiche.png) | [841](lot4/bureau-journal.png) | [Preuve](lot4/bureau-resultat.png) |
| Pliable 760 × 780 | [Avant](lot0/pliable.png) | [Villa](lot4/pliable-ensemble.png) | [Zoom](lot4/pliable-poste.png) | [Mission](lot4/pliable-fiche.png) | [841](lot4/pliable-journal.png) | [Preuve](lot4/pliable-resultat.png) |
| Téléphone 390 × 844 | [Avant](lot0/mobile.png) | [Villa](lot4/mobile-ensemble.png) | [Zoom](lot4/mobile-poste.png) | [Mission](lot4/mobile-fiche.png) | [841](lot4/mobile-journal.png) | [Preuve](lot4/mobile-resultat.png) |

| Format | Matin | Crépuscule | Nuit | Démo avec décision |
|---|---|---|---|---|
| Bureau | [9 h](lot4/bureau-matin.png) | [Figé](lot4/bureau-ensemble.png) | [23 h](lot4/bureau-nuit.png) | [Démo](lot4/bureau-demo.png) |
| Pliable | [9 h](lot4/pliable-matin.png) | [Figé](lot4/pliable-ensemble.png) | [23 h](lot4/pliable-nuit.png) | [Démo](lot4/pliable-demo.png) |
| Mobile | [9 h](lot4/mobile-matin.png) | [Figé](lot4/mobile-ensemble.png) | [23 h](lot4/mobile-nuit.png) | [Démo](lot4/mobile-demo.png) |

La série avant utilise la démo historique. La série finale utilise les lectures réelles filtrées, sauf les vues Démo. Comparer l'occupation de l'écran et les parcours, sans déduire une évolution des effectifs entre ces jeux. Le bureau réserve l'espace du volet. Le téléphone libère la scène au-dessus de la fiche. Le pliable conserve la sélection pendant le redimensionnement. Le journal reste fermé jusqu'à la demande.

Les 24 PNG finaux ont été contrôlés et inspectés. Ils proviennent du média écran de Chromium via Page.printToPDF sans marges puis pdftoppm. Le transport des captures termine le SSE après la réponse initiale, d'où « Flux · Hors ligne ». La [vidéo muette](lot4/parcours.mp4) utilise le flux continu Page.startScreencast, 201 images horodatées du navigateur, puis FFmpeg, H.264, 1152 × 720, 25 images/s d'encodage. La capture isolée Page.captureScreenshot ne répond pas sur ce banc. La vidéo suit la villa, le poste, la fiche, le journal et la preuve de résultat.

## Retouches R1 à R6 et ambiances

- Sans décision, le nombre de blocages est secondaire et neutre. Avec décision, le compteur concerné prend l'accent ambre. Les filtres restent disponibles. Le libellé de la scène est « Archives 27 reportés ».
- Le compteur « À toi » du résumé est le point d'entrée de référence. Le rappel de la carte nomme Thibaud. Le Bureau vide est atténué. La sélection du poste est indiquée par quatre coins blancs fixes et expliquée dans la fiche.
- Plan et signal sont horodatés. Le plan devient ancien et le signal expiré au-delà du seuil ATELIER_SIGNAL_S, 180 s par défaut. Un signal récent seul ne confirme pas le worker. Le premier état du board devient ancien après 25 s sans nouvel instantané, délai du contrôle du flux. Lors des visites suivantes, le repère des résultats reste celui du lecteur et du board. La sonde B70 a son propre seuil, 15 s par défaut, surcharge b70_s de 1 à 120 s.
- Horloge locale à 6 h, 16 h et 21 h pour passer au matin, au crépuscule et à la nuit. Ciel, astres, reflets, fenêtres et teinte des matériaux varient. Les ombres de géométrie restent prérendues. ☰ puis « Figer le coucher du soleil » conserve la préférence locale. « Suivre l’heure locale » l'annule. Les tests simulent l'heure d'ambiance et conservent les horodatages des sources.

## Mesures et écarts

AMD Ryzen 9 8945HX, Chrome for Testing 161.0.8219.4 headless shell, Linux, CDP par tube, processeur graphique matériel non utilisé, écrans émulés à l'échelle 1. Les réponses de test sont locales en mémoire. Les mesures d'interface excluent la base, le réseau distant et l'attente de l'événement. Premier DOM mesuré une fois par format entre le début de navigation et le premier avancement mesuré après calcul de géométrie. Pour les mises à jour, temps zéro après décodage JSON. Le pilote compare les pixels du premier chiffre d'avancement sur les PNG du compositeur horodatés, animations d'ambiance suspendues pendant ce relevé.

| Format | Premier DOM utile | JSON → DOM, 5 essais | JSON → pixels, 5 essais en ms | Rappels rAF/s |
|---|---:|---:|---|---:|
| Bureau | 191,7 ms | 1,0–1,2 ms | 24,8 · 23,4 · 23,3 · 23,2 · 24,2 | 225,4 |
| Pliable | 99,8 ms | 1,1 ms | 22,5 · 21,6 · 21,6 · 21,9 · 22,1 | 356,4 |
| Mobile | 96,3 ms | 0,9–1,2 ms | 20,3 · 20,5 · 20,4 · 20,5 · 20,3 | 356,8 |

**Mise à jour visible sous 1 s réussie sur ce banc** pour 15 changements sur 15. Le taux rAF correspond à 2 s de molette, animations réactivées, limite de cadence désactivée. Le lot 0 relevait 135,1 rappels/s sur bureau dans un autre scénario. Ces rappels ne mesurent pas la présentation physique. **60 i/s sur ordinateur et 30 i/s sur téléphone physique, non testé.** La cadence du flux distant et celle du worker ne sont pas garanties par ces résultats.

Dix paires de lectures SQLite du même board à la même heure logique, 38 cartes et égalité intégrale des dix paires d'instantanés. Avant optimisation du lot 4, minimum 124,1 ms, médiane 125,2 ms, maximum 178,2 ms. Après sélection des runs avant lecture des traces, minimum 60,8 ms, médiane 61,4 ms, maximum 90,8 ms. Le JSON mesuré occupait 42 928 octets. La médiane de 81,7 ms du lot 0 portait sur une autre projection.

| Ressources statiques locales | Octets sur disque |
|---|---:|
| HTML, CSS, JS de la page, logo et GONA | 114 391 |
| Villa principale | 518 376 |
| Terrasse et garage différés | 121 840 |
| Total en repli image standard | 754 607 |
| Variante légère de la villa | 88 236 |
| Total économie de données | 202 627 |
| Moteur PixiJS local si chargé | 665 775 |

Tailles avant compression HTTP et sans JSON. Le résumé et les objets de mission sont renseignés avant de demander le décor, la terrasse suit son décodage. Le panorama est réutilisé entre les mouvements. La texture Pixi est rendue une fois sur une voie WebGL compatible. L'image prend le relais en cas de perte du contexte. Pas de Pixi avec mouvement réduit, en économie ou sur le moteur logiciel détecté. Le mode économie omet la terrasse, les palmes animées et les reflets. En arrière-plan, le flux est fermé, les animations mises en pause et le rendu suspendu. La reprise relit le board. Le chemin WebGL matériel reste à contrôler sur un appareil dédié.

Aucune migration ni variante 3D temps réel proposée ou évaluée. Le comparatif de moteurs est donc sans objet. Le rendu orthographique prérendu garde un repère commun pour les pièces, la caméra et les dossiers. La variante légère perd du détail au zoom. Les [vues rapprochées](lot4/bureau-poste.png) documentent la résolution standard.

## Données, droits et limites

**Réel disponible.** Kanban gona par SQLite URI mode=ro et query_only, plans, exécutions, battements, événements, références de preuve et de clôture. Les titres tiers sont masqués dans les captures. La fiche du résultat expose sa référence. La sonde locale du lot 3 fournit température, ventilateur et capacité. Les chiffres TCP communiqués par GONA restent ses propres observations.

**Simulation séparée.** Démo de Charente, décision fictive, 14 fiches sur 21, double événement, changement de tentative, arrêt du flux, autre board, fichiers refusés et B70 expirée. Les exercices d'anomalies injectent des réponses en mémoire sur la voie Réel de test. Aucune activité artificielle dans Hermès.

**Dépendances et limites.** Le terminal historique ne donne pas une clé de run Hermès fiable pour toutes les sorties CLI. Aucune jonction au seul nom du modèle. La preuve réelle d'un outil, le corps de fichiers privés et une vue de navigateur ne sont pas disponibles sur la mission de référence. Aucun shell dans Sunset. Le modèle local et la charge ne sont pas toujours remontés par la sonde. Une mesure ancienne ne permet aucune conclusion d'arrêt. Le repère de visite requiert un lecteur identifié et le stockage local. Les résultats se limitent aux dossiers ouverts et aux trois derniers terminés. Une modification du texte seul sans changement de repère de clôture peut passer inaperçue. Pas de régression bloquante constatée dans les tests exécutés.

## Section 9 · grille de recette

Les statuts ci-dessous portent sur les preuves indiquées. Les contrôles automatisés ne valent pas validation ergonomique humaine.

| N° | Cas | Statut | Preuve |
|---|---|---|---|
| 1 | Référence 7 / 1 / 0 / 27 / 3 | Réussi | sunset_parcours.mjs, doublon volontaire, 38 clés distinctes, aucune décision fictive. [Vue réelle](lot4/bureau-ensemble.png). |
| 2 | Flux connecté et worker silencieux | Réussi | État indépendant du flux, activité non confirmée et signal daté dans [la reprise](lot3/mobile-demo-reprise.png). |
| 3 | 14/21 puis total absent | Réussi | sunset_parcours.mjs, 67 % puis disparition de la jauge et conservation du nombre. |
| 4 | Même modèle pour deux agents, carte partagée | Réussi | test_isolation_et_preuve sépare les runs et leurs traces. sunset_parcours.mjs injecte deux attributions de la même clé et compte la carte une fois. Le Kanban ne fournit qu'un run courant par carte. |
| 5 | Blocage puis reprise | Réussi | Cause de test et worker vérifiés dans la fiche puis retrait du blocage après lecture confirmée. |
| 6 | B70 à 63 °C puis expiration | Réussi | sunset_flux_villa.mjs, seuil de 2 s. [Mesure expirée](lot3/bureau-demo-expiree.png), état courant inconnu. |
| 7 | Coupure, doublons, désordre | Réussi | Reprise après 51 dans sunset_parcours.mjs, trou et retard dans sunset_flux_villa.mjs, [preuves du lot 3](lot3.md). |
| 8 | CLI inactif puis démarrage et trace du bon run | Non testé | Lecteur CLI historique et filtrage unitaire réussis, journal 841 vérifié. Le démarrage réel corrélé de bout en bout reste sans source fiable. |
| 9 | Résultat absent, accès refusé ou pièce perdue | Réussi | test_villa_livrable, test_reference_indisponible_seule et réponse 404 du pilote Pilotage. Message explicite et retrait du total en l'absence de preuve. |
| 10 | Démo puis Réel, changement de board | Réussi | sunset_parcours.mjs et [board isolé](lot3/mobile-demo-board.png). Ancien flux fermé et données purgées. |
| 11 | Téléphone, pliable, bureau | Réussi | 24 contrôles par format, captures vérifiées, volet conservé à chaud et recadré en rotation 844 × 390. Cibles contrôlées à 44 px CSS minimum. |
| 12 | Mouvement réduit, clavier et scène indisponible | Réussi | sunset_confort.mjs, arbre d'accessibilité Chromium, liste de missions, décision et résultat avec villa masquée, Échap, retour, pincement et glissement simulés. Lecteur d'écran vocal et gestes physiques non testés. |
| 13 | Retour à l'historique | Réussi | test_retour_historique_sans_migration compare le HTML historique et les octets de la base jetable avant et après. Retour par Ancienne vue et accès direct testés en navigateur. |
| 14 | Épreuve humaine des cinq secondes | Non testé | **À valider par Thibaud.** |

## Fabrication, provenance et licence

Villa, mobilier, petit ordinateur, véhicule et végétation modélisés par script original assets/sunset/production.py, Blender 5.2 LTS et Cycles. Décor et terrasse transparents de 2560 × 1600, 16 échantillons, WebP qualité 94. Variante de 1024 × 640, 12 échantillons, qualité 83. Ciel, eau et lumières d'ambiance en Canvas et CSS. Logo existant, silhouette de GONA adaptée de web/gona-source.svg selon les conventions de l'Atelier. Aucun nouvel asset graphique tiers, aucune musique.

PixiJS 8.6.6 déjà présent dans web/vendor/pixi.min.js sous licence MIT. Blender est un outil de fabrication sous GPL, FFmpeg un outil de conversion et d'encodage. Aucune licence de redistribution distincte n'a été accordée pour les créations du projet. Conserver leur usage interne et vérifier les droits avant toute diffusion externe. Python applicatif limité à la bibliothèque standard.

~~~sh
# Depuis apps/gona-mission-control, sortie dans le dossier temporaire du worktree
for couche in villa terrasse; do
  LAYER="$couche" SCALE=100 SAMPLES=16 OUTPUT="$TMPDIR/$couche.png" blender -b --factory-startup -noaudio -P assets/sunset/production.py
  ffmpeg -i "$TMPDIR/$couche.png" -c:v libwebp -quality 94 "$TMPDIR/$couche.webp"
done
LAYER=villa SCALE=40 SAMPLES=12 OUTPUT="$TMPDIR/mini.png" blender -b --factory-startup -noaudio -P assets/sunset/production.py
ffmpeg -i "$TMPDIR/mini.png" -c:v libwebp -quality 83 "$TMPDIR/sunset-mini.webp"
~~~

## Lancer, activer et revenir

Banc de démo jetable depuis la racine, sur un poste autorisant la boucle TCP locale. Ne pas brancher le banc de simulation aux sources réelles.

~~~sh
mkdir -p .local
export TMPDIR="$PWD/.local" PYTHONDONTWRITEBYTECODE=1
export HOME="$(mktemp -d "$TMPDIR/recette.XXXXXX")"
cd apps/gona-mission-control
python3 tests/e2e/sandbox.py 8765
~~~

Utiliser la session habituelle du banc et http://127.0.0.1:8765/atelier?vue=sunset&monde=demo. Ctrl+C arrête le processus lancé. En session Mission Control autorisée, ouvrir **/?atelier=sunset** puis Atelier, ou **/atelier?vue=sunset&monde=reel&board=gona**. La conversation réutilise le parent existant. Aucun envoi de test.

**Retour immédiat** par Ancienne vue en haut ou dans ☰ sur téléphone. Le mode et le board restent transmis. Retirer atelier=sunset du parent ou ouvrir /atelier sans option. Aucune migration à inverser. L'historique conserve ses propres commandes et droits préexistants. Le parcours de recette reste en lecture seule.

## Reproduire les tests

Depuis le dossier de l'application, même environnement jetable, après arrêt du banc. Les 105 tests Atelier ont utilisé le Handler réel avec transport HTTP local par tubes anonymes. Les tests historiques de commandes travaillent sur fixtures jetables. Le banc TCP de GONA est distinct.

~~~sh
for f in web/atelier.js web/app.js web/sunset*.js tests/e2e/sunset*.mjs; do node --check "$f" || exit 1; done
PYTHONPATH=. python3 tests/e2e/atelier_sans_tcp.py
# Variante sur un poste autorisant TCP
python3 -m unittest discover -s tests -p 'test_atelier*.py'
~~~

Sur Chrome standard, laisser CHROME et PRINT_CDP non définis. Sur cette session, le pilote utilise CHROME="$TMPDIR/ch2", lanceur local de headless shell isolé sans réseau, et PRINT_CDP=1 pour les clics DOM et l'export média écran. FREE_RAF=1 désactive la limite de cadence pour les mesures et la vidéo. Les entrées natives de ce banc ne renvoient pas leur accusé CDP. La suite de confort envoie des événements DOM et inspecte l'arbre d'accessibilité et les zones sûres émulées.

~~~sh
node tests/e2e/sunset_parcours.mjs
node tests/e2e/sunset_flux_villa.mjs
node tests/e2e/sunset_b70_historique.mjs
PRINT_CDP= FREE_RAF=1 node tests/e2e/sunset_confort.mjs
FREE_RAF=1 node tests/e2e/sunset_mesures.mjs
~~~

Pour les captures et la vidéo uniquement, définir ATELIER_GONA_DB et ATELIER_QCM_DIR sur les sources autorisées en lecture seule. La mission de référence doit toujours être visible en Production et le board sans décision pour reproduire exactement la recette. Le pilote envoie les données filtrées en mémoire. Utiliser un répertoire neuf et contrôler les textes avant toute diffusion.

~~~sh
dir="$(mktemp -d "$TMPDIR/vues.XXXXXX")"
for f in bureau pliable mobile; do
  PYTHONPATH=. python3 tests/e2e/sunset_lecture.py t_aabe4d65 |
    node tests/e2e/sunset_final.mjs "$dir" "$f" || exit 1
done
PYTHONPATH=. python3 tests/e2e/sunset_lecture.py t_aabe4d65 |
  FREE_RAF=1 node tests/e2e/sunset_video.mjs "$dir/parcours.mp4"
# Sous PRINT_CDP=1, convertir chaque .png.pdf aux dimensions du tableau
# pdftoppm -scale-to-x 1440 -scale-to-y 900 -singlefile -png fichier.png.pdf fichier
~~~

Sorties constatées sur cette passe, dont deux nouveaux tests après la première suite de 103.

~~~text
Ran 105 tests in 7.660s
OK
15 contrôles validés, 33 GET, aucune écriture
16 contrôles villa, 2 traversées confirmées sur 8 changements de zone
26 contrôles confort, arbre accessible, économie et retour
mobile 24 contrôles et 8 captures
bureau 24 contrôles et 8 captures
pliable 24 contrôles et 8 captures
~~~

16 fichiers validés par node --check. Vérification du comparatif sur les 24 combinaisons. Les preuves de Pilotage, y compris les refus et les reprises, figurent dans [lot3.md](lot3.md). Contrôle de livraison depuis la racine du worktree sans déplacer la branche partagée.

~~~sh
git bundle verify atelier-sunset-hq/sunset.bundle
git bundle list-heads atelier-sunset-hq/sunset.bundle
git --git-dir="$PWD/.local/lot.git" --work-tree="$PWD" log --oneline 98d6a75..HEAD
git --git-dir="$PWD/.local/lot.git" --work-tree="$PWD" diff --name-only e6693ae..HEAD
~~~

**Décisions restantes.** GONA contrôle la livraison puis Thibaud valide la lisibilité et les éventuels écarts. La publication, une instrumentation CLI nouvelle et toute commande en écriture sont hors mandat. Aucun push, aucune PR, aucune fusion, aucun déploiement.
