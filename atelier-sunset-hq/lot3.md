# Pilotage · lot 3 · 1er janvier 2027 · Europe/Paris

**Carte t_aabe4d65 · pour la recette de GONA**

Branche atelier/sunset-hq de la copie .local/lot.git. Base partagée 594c75c8c999a1234670224a86e4d79f45a115a1, dernier code et tests 0a12ad3d6e9a6fb00d7ac4f4567f09d3c341331a. Le commit suivant ajoute ce rapport. Le bundle incrémental contient les commits de cette passe. Les 27 PNG restent dans le worktree hors Git. Aucun push, PR, déploiement, changement de permission ou écriture dans les sources Hermès.

## À inspecter en premier

[Villa](lot3/bureau-ensemble.png) · [Journal du run 841](lot3/bureau-journal.png) · [Sonde réelle](lot3/mobile-b70.png) · [Reprise simulée](lot3/pliable-demo-reprise.png)

La mission Atelier donne sept étapes cochées sur dix. La dernière trace du plan à 12 h 06 annonce la passe 3. La fiche distingue DeepSeek, le modèle configuré, du titre qui mentionne Astra CLI. Le cadre cyan désigne le poste de la carte vedette, sans certifier que le processus travaille. Les relevés réels du banc ne confirment pas cette activité. Il n'y a aucune décision répondable à l'instant de la capture. Les 19 blocages se ventilent en 4 techniques, 14 arrêts humains et 1 échec.

| Format CSS | Vue réelle | Exécution réelle | B70 réelle | Expiration simulée |
|---|---|---|---|---|
| 1440 × 900 | [Villa](lot3/bureau-ensemble.png) | [Journal](lot3/bureau-journal.png) | [Sonde](lot3/bureau-b70.png) | [63 °C](lot3/bureau-demo-expiree.png) |
| 760 × 780 | [Villa](lot3/pliable-ensemble.png) | [Journal](lot3/pliable-journal.png) | [Sonde](lot3/pliable-b70.png) | [63 °C](lot3/pliable-demo-expiree.png) |
| 390 × 844 | [Villa](lot3/mobile-ensemble.png) | [Journal](lot3/mobile-journal.png) | [Sonde](lot3/mobile-b70.png) | [63 °C](lot3/mobile-demo-expiree.png) |

| Scénario isolé | Coupure | Reprise | Changement de board | Source absente | Accès GONA |
|---|---|---|---|---|---|
| Bureau | [100](lot3/bureau-demo-coupure.png) | [103](lot3/bureau-demo-reprise.png) | [default](lot3/bureau-demo-board.png) | [503](lot3/bureau-demo-indisponible.png) | [Parent](lot3/bureau-demo-gona.png) |
| Pliable | [100](lot3/pliable-demo-coupure.png) | [103](lot3/pliable-demo-reprise.png) | [default](lot3/pliable-demo-board.png) | [503](lot3/pliable-demo-indisponible.png) | [Parent](lot3/pliable-demo-gona.png) |
| Mobile | [100](lot3/mobile-demo-coupure.png) | [103](lot3/mobile-demo-reprise.png) | [default](lot3/mobile-demo-board.png) | [503](lot3/mobile-demo-indisponible.png) | [Parent](lot3/mobile-demo-gona.png) |

Les vues réelles utilisent les lectures du registre SQLite en mode=ro avec query_only et la sonde locale. Les titres tiers sont masqués par le pilote. Son transport SSE se ferme après la réponse initiale, d'où « Flux · Hors ligne ». Les tests de panne reproduisent la branche de code Réel sur des réponses en mémoire, avec un bandeau permanent « DÉMO · Banc de flux simulé ». Aucun accès au vrai board default. L'expiration à 63 °C utilise le mode Démo de la villa.

## Changements et contrat

- 5b2ac6d · atelier_sunset.py et tests/test_atelier_sunset.py. Les 60 derniers événements reconnus du couple task_id et run_id dans le board sont incorporés à l'instantané existant. La tentative active vient de current_run_id, une clôture de completed, un blocage sans run courant de la dernière tentative terminée de cette carte. La fin est explicite dans fin_run. Un modèle observé reconnu dans worker_result est séparé du modèle configuré. Le journal n'exporte ni le profil ni le PID.
- 8917f42 · web/sunset.html, sunset.css, sunset-scene.js, sunset.js et tests/e2e/sunset_captures.mjs. Lisibilité, fiche, suivi, pause et reprise, conversation existante et gestion des téléchargements refusés. Aucun changement de moteur ni nouvelle ressource graphique. Le repère statique du poste et l'atténuation du soleil et du bassin sont réalisés en CSS et Canvas.
- c1f7292 · validation de l'instantané avant adoption du curseur, maintien du board choisi, exclusion des pièces refusées sans autre preuve, tests des zéros B70 et extraction bornée des quantités unittest. Les traces utilisent des catégories fixes, codes numériques, quantités, extensions autorisées et modèles connus. Les arguments, sorties brutes, chemins, noms de fichiers, identités et textes d'erreur arbitraires restent privés. Affichage par textContent. Aucun terminal, export brut ni image de navigateur.
- 0a12ad3 · tests/e2e/sunset_pipe.mjs, sunset_b70_historique.mjs, sunset_pilotage.mjs et atelier-sunset-hq/.gitignore. Relecture du vrai module historique, tests du gestionnaire parent et des anomalies de transport.

Le journal ne crée aucune connexion. Une seule source SSE par vue invalide la lecture de l'instantané, avec contrôle périodique toutes les 2,5 s. La pause immobilise les lignes et leur position, le reste de la villa reste actualisé. La reprise rejoint les 60 dernières traces. Le silence concerne l'âge de la dernière trace selon ATELIER_SIGNAL_S, indépendamment du dernier battement. Un changement de tentative ferme le suivi au lieu de mélanger les journaux.

La carte réelle ne fournit pas de trace d'outil liée au run 841. Le lecteur historique de Codex rattache une carte à un processus, sans identifiant de tentative Hermès vérifiable. Aucun rapprochement par proximité horaire. Il faudrait publier les événements structurés tool_call, tool_result ou file_changed avec board, carte, run, identifiant stable et heure source pour accroître le détail. Ces formats sont exercés sur fixtures. Le journal réel montre les prises en charge et changements de plan effectivement présents.

## Diagnostic B70

Le capteur local atelier_b70 lit la carte PCI et les valeurs matérielles. Les lectures isolées donnent 27 °C, la vitesse mesurée du ventilateur et 32 768 Mio de capacité. Charge et utilisation indisponibles lors des captures. Les requêtes d'inférence sont désactivées dans le pilote de capture. Le modèle local n'est donc pas documenté sur ces vues. L'interface conserve les zéros lorsqu'ils sont fournis. Le relevé à 145 tr/min de 11 h 40 appartient au constat de GONA.

GET /api/atelier/b70?vue=sunset ajoute le ventilateur en tr/min au sous-ensemble sans URL ni processus. Lecture toutes les 4 s tant que Technique est ouverte. Validité 15 s par défaut, b70_s entre 1 et 120 s. Âge fourni par le serveur, durée de la requête et temps local écoulé sont pris en compte. Un échec ou une expiration laisse le dernier relevé daté et l'état courant inconnu.

**Ancienne vue** — web/atelier-b70.js initialise l'afficheur à « DONNÉES INDISPONIBLES ». mode('reel') lance demander(), avec garde de 3,5 s. lecture() retourne cette mention en l'absence de courbe. Une première requête échouée peut laisser exactement ce texte. majAffichage() accepte la réponse valide suivante. Sur le même module et la même page, un HTTP 503 puis un HTTP 200 simulés donnent les deux lignes reproduites ci-dessous. Le chemin de rendu fonctionne donc avec un relevé valide reçu. Le symptôme est compatible avec une première lecture absente, tardive ou refusée côté navigateur. Un GET séparé qui répond ne suffit pas à identifier la cause en production. Pour la trancher, relever le statut et le délai du GET dans l'iframe concernée et les seuls champs actif, erreur, recu et afficheur de AtelierB70.etat(). Aucun changement de l'ancienne vue.

## Recette

| Critère | État | Preuve et portée |
|---|---|---|
| L1 | Réussi | Compteur neutre, ventilation, « aucun ne te concerne », filtre cliquable, mise en évidence de la décision uniquement dans À toi. |
| L2, L3 | Réussi | Production partout. Les listes distinguent Livrables, derniers terminés, et Résultats, preuves nouvelles y compris sur les ouverts. Dossiers et reports affichés sur bureau, précisions au toucher et par libellé accessible sur petit écran. |
| L4, L5 | Réussi | Halo immobile, étiquettes agrandies, modèle à gauche du poste, couleurs du décor atténuées. Diagnostic du flux séparé de l'activité du worker. |
| B1 | Réussi sur sources disponibles | Journal réel du run 841. Sur fixture, déduplication, ordre, texte littéral, pause, reprise, silence, remplacement 701 → 702 sans transfert des lignes. Sorties CLI non corrélées exclues. |
| B2 | Réussi sur parent de test | Vrai gestionnaire de web/app.js extrait à l'exécution, DOM vide sans composeur. Contrôle de l'origine, de la fenêtre et de la vue. Deux ouvertures acceptées, une demande issue de la mauvaise fenêtre refusée, zéro envoi. |
| B3 | Réussi | Sonde réelle et expiration simulée. Seuil de 2 s exercé par sunset_flux_villa.mjs. L'incident précis de production demeure non attribué. |
| B4 | Réussi | Fichier perdu après vérification, retour 404, retrait du total en l'absence d'autre preuve. Session refusée 403, board illisible 503, compteurs inconnus et purge du volet. Aucun lien privé affiché. |
| B5 | Réussi sur transport simulé | Reprise après 100, saut à 103, doublons et événement 99, reconstruction, un seul abonnement, bascule default au curseur 5. Réel et Démo isolés. |
| B6, B7 | Réussi | 27 PNG et contrôles GET uniquement. Ancienne vue disponible. Aucune opération externe. |
| TCP de production, vrai chat privé, écrans physiques | Non testé | Chromium headless hors réseau, dimensions CSS émulées, clic DOM par CDP, impression média écran puis rasterisation PNG. |
| Épreuve humaine des cinq secondes | Non testé | **À valider par Thibaud.** |

### Sorties des contrôles

~~~text
Ran 19 tests in 2.489s
OK
14 contrôles validés, 34 GET, aucune écriture
16 contrôles villa, 2 traversées confirmées sur 8 changements de zone
Premier affichage { l1: '— °C', l2: 'DONNÉES INDISPONIBLES' }
Relevé accepté { l1: '27.0 °C', l2: 'INCONNU' } 2 GET B70
bureau 25 contrôles · curseur 100 → 103 · default 5 · 2 ouvertures GONA · 1 refus · 0 envoi
mobile 25 contrôles · curseur 100 → 103 · default 5 · 2 ouvertures GONA · 1 refus · 0 envoi
pliable 25 contrôles · curseur 100 → 103 · default 5 · 2 ouvertures GONA · 1 refus · 0 envoi
~~~

19 tests Python dont 16 de projection et 3 routes du vrai Handler via tubes anonymes. Dix fichiers contrôlés par node --check. Les 25 contrôles par format incluent la largeur du document et de la barre sur les vues capturées.

## Lancer, reproduire et revenir

Banc de démo sur un hôte permettant TCP, depuis la racine du worktree, avec un profil jetable.

~~~sh
mkdir -p .local
export TMPDIR="$PWD/.local" PYTHONDONTWRITEBYTECODE=1
export HOME="$(mktemp -d "$TMPDIR/pilotage.XXXXXX")"
cd apps/gona-mission-control
python3 tests/e2e/sandbox.py 8765
~~~

Utiliser la session de test habituelle et http://127.0.0.1:8765/atelier?vue=sunset&monde=demo. Ctrl+C pour arrêter. Ne pas brancher ce banc sur des données de production. Dans Mission Control authentifié du worktree, /?atelier=sunset puis Atelier. Accès direct par /atelier?vue=sunset&monde=reel&board=gona. Toucher le poste puis Journal. Direction et la fiche ouvrent le chemin de conversation existant en iframe. L'accès autonome indique où le retrouver.

**Retour immédiat** par Ancienne vue dans la barre ou dans ☰ sur téléphone. Le mode et le board sont conservés. Retirer atelier=sunset du parent ou ouvrir /atelier?monde=reel&board=gona. Aucune migration.

Depuis l'application avec le même environnement jetable, après arrêt du banc, lancer les contrôles suivants. Sur cette session hors réseau, CHROME pointe sur le lanceur local .local/ch2 avec PRINT_CDP=1. Un Chrome standard avec compositeur produit directement les PNG sans ces deux variables.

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
node tests/e2e/sunset_b70_historique.mjs
~~~

Pour les captures, définir ATELIER_GONA_DB et ATELIER_QCM_DIR sur les sources autorisées en lecture seule. Le jeu de recette suppose la mission Atelier en Production, sans décision ouverte. L'instantané est transmis en mémoire. Utiliser un dossier neuf pour conserver la série de recette.

~~~sh
dir="$(mktemp -d "$TMPDIR/captures.XXXXXX")"
for f in bureau mobile pliable; do
  PYTHONPATH=. python3 tests/e2e/sunset_lecture.py t_aabe4d65 --villa |
    node tests/e2e/sunset_pilotage.mjs "$dir" "$f" || exit 1
done
# PRINT_CDP=1 produit des .png.pdf à convertir selon le tableau
# pdftoppm -scale-to-x 1440 -scale-to-y 900 -singlefile -png fichier.png.pdf fichier
~~~

Contrôle depuis la racine sans déplacer le HEAD partagé.

~~~sh
git bundle verify atelier-sunset-hq/sunset.bundle
git bundle list-heads atelier-sunset-hq/sunset.bundle
git --git-dir="$PWD/.local/lot.git" --work-tree="$PWD" log --oneline 594c75c..HEAD
~~~
