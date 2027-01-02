# Lot 0 · Audit du 1er janvier 2027, Europe/Paris

Base e6693ae990b5f2560e1a234be80c6867655075a4, branche atelier/sunset-hq. Preuves 883026c. Le dossier Git du worktree est hors de la zone inscriptible. Les commits locaux utilisent une copie Git dans .local/lot.git. Aucun changement de référence dans le dépôt partagé.

## Sources avant dessin

Observation vers 10 h 58. SQLite ouvert par atelier_projection._ro, URI mode=ro et query_only. Les nombres sont ceux de la lecture, sans copie des contenus libres.

| Information visible | Source réelle et disponibilité | Identifiant | Horodatage | Fréquence | Repli |
|---|---|---|---|---|---|
| Mission, statut et zone | disponible, tasks et Registre._classer, 600 cartes | board/id | created_at, started_at, completed_at, scheduled_until | snapshot visible 2,5 s + changements | statut inconnu en exception, aucune validation déduite |
| À toi | partielle, lots QCM et verrous du profil, décisions filtrées | carte et lot | selon document | au snapshot | absence de lot distincte d’une validation |
| Exécution et agent | disponible, 839 task_runs et tasks.current_run_id | task_id + run.id, profile | started_at, ended_at | au snapshot | assignee, modèle configuré par atelier_modeles ou politique, jamais preuve du modèle exécuté |
| Activité | partielle, task_runs.last_heartbeat_at, état, PID local, événements métier | run_id de la carte | dernier battement | 15 403 heartbeat, écarts positifs d’un même run, médiane 60 s, P95 69 s | seuil initial 180 s, PID de l’hôte invisible dans cette session, activité non confirmée |
| Action et reprise | disponible, task_events, 28 408 lignes à la première lecture, SSE /events | id croissant par board et run_id | created_at puis réception navigateur | 1,2 s réel, 350 ms démo, lots de 200, ping 10 s | après coupure relire l’état complet, dédupliquer, sans rejouer les gestes |
| Étapes | partielle, 1 517 heartbeat contenant MC_PLAN_V1 | carte + run + id événement | created_at | déclarative | étapes cochées uniquement, total inconnu sans jauge |
| Résultat et preuve | partielle, 404 cartes done avec texte, 838 commentaires MC_PROOF_V1, completed | carte, commentaire, événement | completed_at, created_at | snapshot et /closes paginé par génération | distinguer référence, contenu, clôture et absence |
| Traces d’outils et sorties CLI | partielles, atelier_cli et atelier_terminal, processus même UID, JSONL ou stdout autorisé, aucun processus rapprochable ici | groupe, carte, clé de fichier et curseur local, pas de lien systématique au run Hermès | lecture, mtime et dates des traces | 2,5 s présence, 1,5 s ouvert, 5 s réduit, 15 s caché | attente, ne jamais rattacher le dernier fichier par défaut à une mission |
| Pièces jointes | absente comme source vérifiée dans l’Atelier, attached ou nom dans une trace insuffisant | task_id et id événement | created_at | à l’événement | aucun lien sans vérification de fichier et de droit |
| B70 | partielle, atelier_b70, carte PCI 8086:e223 pilote xe réellement trouvée, température paquet 51 °C à 10 h 58, VRAM capteur 52 °C. Occupation par delta fdinfo, services vLLM non vérifiés | carte PCI et moteur | releve_at, epoch | cache 1,5 s, client 4 s, périmé après 15 s côté client | mesure datée, inconnu si périmé. Aucun appel réseau à l’inférence |

Les 35 ouvertes se répartissent en 7/1/0/27. L’historique retient les trois dernières done sur 535, plus 30 archivées hors scène. Les 38 dossiers affichables ne mesurent ni les livrables ni le nombre total de cartes. La mission de ce chantier a un run courant, un plan et aucun résultat final lors de la lecture.

## Fonctions et risques

- Onglet Mission Control, iframe même origine, zoom bouton, molette, pincement, glissement, vue globale, salle, suivi agent, étagère par pièce, dossier, panneau et historique court. Sélecteur gona/default selon health, caché sur petit écran. Démo MondeDemo et relais local, réel par snapshot. PixiJS 8.6.6 local.
- GONA humaine et plaque ambre, conversation par postMessage contrôlé par origine, source et onglet, déplacement du nœud chat existant. Fermeture par croix, Échap ou retour. Message seul en autonome. Suivi CLI distinct, terminal réservé à la session humaine, B70, journal de flux, reprise après 2 s et relecture. Des commandes POST existent déjà dans l’historique. Ne pas les importer dans Sunset.
- Risques observés dans le code. Une génération identique conserve un ancien signal. Un plan précédent peut survivre au changement de run. Un titre contenant « reel » peut ouvrir une fiche spontanément. Les données À toi et le dernier CLI demandent une isolation par board. Le résumé expurgé de chemins ne garantit pas la suppression de secrets. Aucune trace brute exportée.
- Repli prévu et conservé au lot 1 par /atelier?monde=reel sans paramètre vue. Aucune migration, aucune modification du chat, aucun déploiement.

## Recette et lancement

Depuis apps/gona-mission-control, sur une machine permettant la boucle locale, lancer python3 tests/e2e/sandbox.py 8765 avec HOME et TMPDIR jetables, bases synthétiques et profil isolé. Ouvrir /atelier?monde=demo en session de banc. Arrêter le processus lancé avec Ctrl+C. Ici le bind est interdit avant démarrage. Aucun port ouvert.

- **Réussi** node --check web/atelier.js. Dix lectures snapshot_reel sur Ryzen 9 8945HX, 75,1 à 101,5 ms, médiane 81,7 ms.
- **Échoué** python3 -m unittest tests.test_atelier tests.test_atelier_cli, 44 en 3,029 s, 20 erreurs réseau. Découverte test_atelier*.py, 84 en 4,376 s, 33 erreurs PermissionError socket et 2 échecs (sonde globale laissée à None après erreur de montage HTTP, chemin de fixture imbriqué dans le workspace réel).
- **Réussi avec limites** trois PNG dans lot0, état démo initial non modifié, SSE fini donc flux interrompu. CDP par tube, Fetch local en mémoire, headless shell et SwiftShader. Page.captureScreenshot bloqué, export Page.printToPDF média écran, toile Pixi figée après rendu, corps fixé pour éviter la pagination puis pdftoppm aux dimensions CSS. Les tests ne valident ni la connexion ni l’authentification. Un essai bureau sans limite de cadence a mesuré 135,1 callbacks rAF/s sur 2 s de molette, non assimilables à des images présentées. Fluidité physique **non testée**.
- Pour rejouer avec Chrome standard et captures natives, créer le répertoire de sortie et exécuter la commande ci-dessous. Le pilote accepte CHROME pour choisir le binaire. Les adaptations locales au bac (profil jetable, tube, compatibilité de fermeture des paires anonymes, sans réseau) ne font pas partie de l’application.

~~~sh
python3 -c 'import atelier_monde,json;print(json.dumps(atelier_monde.MondeDemo().snapshot()))' | node tests/e2e/sunset_avant.mjs ../../atelier-sunset-hq/lot0
~~~
