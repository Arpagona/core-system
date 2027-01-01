# Lot 1 · Production · 1er janvier 2027, Europe/Paris

**Pour la recette de GONA.** Branche atelier/sunset-hq à partir de e6693ae. Projection e2f57c9, décor 8f97601, intégration 969ddd4f4a46ac988d414d87e5135d3dd87b5157, nettoyage 57f1df8. État initial et sources dans [lot0.md](lot0.md), commits 883026c et d4acb1c.

Le gitdir du worktree est extérieur à la zone inscriptible. Les fichiers sont dans le worktree demandé, son HEAD reste e6693ae. Les commits existent sur la branche homonyme de la copie locale .local/lot.git. Le bundle incrémental atelier-sunset-hq/sunset.bundle contient les changements depuis e6693ae et les rapports. Les preuves du lot 1 restent localement dans lot1, hors Git et hors bundle. Aucun push, PR, déploiement, changement de permission ou écriture Hermès.

~~~sh
# Depuis la racine, inspection sans modifier les références du worktree
git --git-dir="$PWD/.local/lot.git" --work-tree="$PWD" log --oneline e6693ae..HEAD
git bundle verify atelier-sunset-hq/sunset.bundle
git bundle list-heads atelier-sunset-hq/sunset.bundle
~~~

## Ce que montre la salle

La mission de refonte est la seule en Production lors des captures. Son plan indique trois étapes cochées sur dix. La dernière décrit la création du worktree et du fil de mission. La fiche donne l’heure de mise à jour, la référence de preuve de la carte, le dernier battement, la suite déclarée et le journal court de cette tentative. Le résultat final est absent. Le processus worker de l’hôte est invisible dans la session cloisonnée, d’où « activité non confirmée ». Le profil affecté et le modèle configuré sont affichés séparément. Le texte Astra CLI dans un titre n’atteste aucune exécution.

Le compteur Résultats mène en deux gestes à une autre mission réellement close, avec référence de résultat textuel, agent, dates, signal et événement de clôture. Les titres des autres missions sont masqués dans les captures. La démo autonome de Charente est le seul cas simulé présenté dans les vues après. Elle montre 14 fiches sur 21, 67 % et trois profils. La perte du signal est limitée à cette démo.

| Format | Ensemble | Poste | Fiche | Silence simulé |
|---|---|---|---|---|
| 1440 × 900 | [large](lot1/bureau-large.png) | [zoom](lot1/bureau-zoom.png) | [fiche](lot1/bureau-fiche.png) | [silence](lot1/bureau-silence.png) |
| 760 × 780 | [large](lot1/pliable-large.png) | [zoom](lot1/pliable-zoom.png) | [fiche](lot1/pliable-fiche.png) | [silence](lot1/pliable-silence.png) |
| 390 × 844 | [large](lot1/mobile-large.png) | [zoom](lot1/mobile-zoom.png) | [fiche](lot1/mobile-fiche.png) | [silence](lot1/mobile-silence.png) |

[Résultat réel et journal ouvert](lot1/bureau-resultat.png). Les 16 PNG avant et après ont les dimensions vérifiées. Rendu Chromium via CDP hors réseau, mêmes limites d’export que le lot 0. Le pilote fournit le vrai snapshot par tube, filtre les dossiers étrangers et termine le SSE. La pastille Hors ligne des vues réelles correspond à ce transport. La simulation de perte avance uniquement l’horloge du navigateur. Les captures sont des exports écran via Page.printToPDF sans marges puis pdftoppm. La capture native, les ports TCP et la vidéo du compositeur sont indisponibles ici.

## Activation et retour

Dans Mission Control authentifié du worktree, ouvrir /?atelier=sunset puis l’onglet Atelier. En autonome, utiliser /atelier?vue=sunset&monde=reel&board=gona ou /atelier?vue=sunset&monde=demo. Menu de la démo pour simuler la perte de signal. Le bouton Ancienne vue est dans la barre ou dans ☰ sur téléphone. Il conserve le mode et le board. Le chemin /atelier?monde=reel et l’onglet sans option restent historiques. Aucune migration à inverser. La conversation utilise le même postMessage et le chat parent existant. En autonome elle explique comment y accéder. L’ancienne interface conserve ses commandes préexistantes, à ne pas actionner sur des données réelles.

Banc jetable en boucle locale sur un poste autorisant TCP, depuis la racine. Il suffit pour la démo autonome. Ne jamais le brancher à un profil réel. Arrêt par Ctrl+C.

~~~sh
mkdir -p .local
export TMPDIR="$PWD/.local" PYTHONDONTWRITEBYTECODE=1
export HOME="$(mktemp -d "$TMPDIR/sunset-banc.XXXXXX")"
cd apps/gona-mission-control
python3 tests/e2e/sandbox.py 8765
~~~

Établir la session de test habituelle du banc puis ouvrir http://127.0.0.1:8765/atelier?vue=sunset&monde=demo. Pour les lectures réelles, utiliser exclusivement le chemin de lecture isolé ci-dessous avec les droits existants.

## Contrat et provenance

- server.py et web/app.js choisissent la page et servent les ressources locales. web/atelier.js reprend le board demandé au retour. Aucune nouvelle commande. GET /api/atelier/snapshot?vue=sunset conserve authentification, filtres, monde et board. Les clients sans vue gardent le contrat historique.
- atelier_sunset.py construit une projection minimale dans la transaction de atelier_projection.py, en mode=ro et query_only. Champs de tête monde, board, temps, curseur, seuil, closes, taches et empreinte de lecteur en réel. Une tâche par clé board/id. Profil de la tentative puis responsable si inconnu. Rattachement par carte et run, ou par completed pour une clôture. Le journal contient au plus six types traduits, dates et identifiants. Les preuves MC_PROOF_V1 sont des références de carte sans attribution au run. Aucun corps de résultat réel, commentaire brut, PID, commande ou lien de fichier transmis par Sunset. Le titre et les libellés de plan sont des textes filtrés, jamais du HTML.
- Un battement frais, un run courant running sans fin, le PID vivant et un plan validé ou worker_result sur cette tentative sont requis pour confirmer l’activité. ATELIER_SIGNAL_S de 1 à 3600, défaut 180 s. Le navigateur vérifie aussi l’expiration sans requête. La projection historique renouvelle les signaux et le curseur à génération de tri stable. atelier_terminal.py retient le workspace le plus proche dans un chemin imbriqué, cas reproduit par la fixture existante.
- web/sunset.html, sunset.css, sunset.js et sunset-scene.js séparent données, panneau et caméra. Un SSE par vue réelle, invalidation sur événement, relecture complète toutes les 2,5 s en premier plan, reprise au curseur du dernier état complet. Annulation lors d’une bascule. Dernier repère local par lecteur et board. Premier accès daté. À toi, blocages et Production sont les stocks présents. Résultats compte les textes signalés comme nouveaux dans le périmètre visible, limité aux ouvertes et aux trois dernières clôtures. Aucun calcul exhaustif des visites longues.
- assets/sunset/production.py est la source de modélisation originale Blender 5.2 Cycles. Sortie 2560 × 1600, 18 échantillons, conversion ffmpeg -i production.png -c:v libwebp -quality 93 web/sunset.webp, 469 Kio. Panorama Canvas 2D original. PixiJS local conservé, texture unique, sans ticker au repos. Image statique en économie, mouvement réduit ou échec WebGL. Logo existant, web/sunset-gona.svg dérivé de web/gona-source.svg. Silhouette humaine conservée conformément à ATELIER-CONVENTIONS.md avec regard et barrette colorés. Aucun asset tiers ajouté, aucune dépendance Python applicative.

## Vérification

Depuis apps/gona-mission-control, HOME et TMPDIR jetables comme ci-dessus. Les tests ajoutés se trouvent dans tests/test_atelier.py, tests/test_atelier_sunset.py et tests/e2e/{atelier_sans_tcp.py,sunset_*.mjs,sunset_lecture.py}. Le banc sans TCP remplace uniquement le transport HTTP des tests par deux tubes anonymes. Le vrai Handler et les assertions restent actifs.

~~~sh
for f in web/atelier.js web/app.js web/sunset*.js tests/e2e/sunset*.mjs; do node --check "$f" || exit 1; done
python3 -m unittest tests.test_atelier_sunset tests.test_atelier_cli
PYTHONPATH=. python3 tests/e2e/atelier_sans_tcp.py
node tests/e2e/sunset_parcours.mjs
git diff --check
~~~

Sorties constatées, y compris le contrôle rapide standard avant adaptation du transport.

~~~text
python3 -m unittest tests.test_atelier tests.test_atelier_cli
Ran 45 tests in 2.888s
FAILED (errors=21)
21 PermissionError: [Errno 1] Operation not permitted
Ran 12 tests in 0.588s
OK
Ran 91 tests in 8.586s
OK
14 contrôles validés, 33 GET, aucune écriture
~~~

Les 12 sont inclus dans les 91. Le nombre de GET dépend de la cadence. Sur Ryzen 9 8945HX, dix lectures directes Sunset de 105,4 à 135 ms, médiane 106,35 ms. La suite existante sur 600 tâches et 4 000 événements a mesuré 63 ms pour son snapshot historique et 3 ms pour la pagination lors d’un passage.

Pour rejouer les vues, le pilote accepte CHROME et produit des PNG natifs sur un Chrome standard. Utiliser uniquement une mission interne vérifiée toujours en Production. Définir MISSION avec son identifiant, ATELIER_GONA_DB et ATELIER_QCM_DIR avec les chemins autorisés en lecture seule. La commande ne sérialise pas de base sur disque. Ici le navigateur lancé est Chromium headless shell 1260 en mode monoprocédé hors réseau, profil jetable, tube CDP et adaptation locale de la fermeture des paires anonymes. PRINT_CDP=1 utilise le clic DOM et l’export média écran. Ces options de test ne changent aucun droit du serveur.

~~~sh
mkdir -p ../../atelier-sunset-hq/lot1
for format in bureau pliable mobile; do
  PYTHONPATH=. python3 tests/e2e/sunset_lecture.py "$MISSION" |
    node tests/e2e/sunset_captures.mjs ../../atelier-sunset-hq/lot1 "$format"
done
~~~

| Critère | État et preuve |
|---|---|
| 7/1/0/27/3, unicité, activité identifiable | **Réussi** sur la fixture avec doublon et liste de 38. Aucune décision fictive. |
| Flux connecté et worker silencieux | **Réussi** via EventSource simulé et test de seuil 10 s. Silence montré en démo, sans statut d’arrêt. |
| 14/21 puis total absent | **Réussi** dans sunset_parcours, disparition de la jauge. |
| Deux profils sous le même modèle | **Réussi** pour l’isolation des journaux, test_isolation_et_preuve. Partage multiagent d’une seule carte non testé. |
| Blocage, reprise, doublons, reconnexion et changement de board | **Réussi** pour les compteurs, le retour au curseur, la déduplication et la séparation en simulation. **Non testé** sur réseau réel, attribution métier complète reportée. |
| Résultat absent ou référencé | **Réussi** sur les deux fiches réelles. **Non testé** pour les fichiers privés, aucun lien proposé. |
| Terminal, B70 expirée et discussion dans le parent | **Non testé** dans Sunset, accès historique conservé. Tests Python des anciens senseurs inclus. |
| Écrans, liste, fermeture, redimensionnement, Échap et retour historique | **Réussi** par CDP, captures inspectées. Image en mouvement réduit testée. **Non testé** sur téléphone physique, pincement réel, lecteur d’écran et encoches. |
| Serveur TCP et anciens e2e sur port | **Échoué** au lancement du serveur local, sockets interdites. Aucun serveur déployé. |
| Fluidité 30/60 i/s et délai visible sous une seconde | **Non testé** en conditions représentatives. |
| Épreuve des cinq secondes | **Non testé**, à valider par Thibaud. |

Arrêt au lot 1. Le poste principal unique ne représente pas encore plusieurs workers simultanés. Les autres pièces, les transitions, le bilan exhaustif, le terminal par exécution, la télémétrie intégrée et les ambiances restent à traiter dans les lots suivants. Aucun accord graphique ou produit présumé.
