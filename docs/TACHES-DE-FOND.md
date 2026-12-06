# Tâches de fond du chat (Atlas)

Issue #103. Portage de « Fil vivant T2 » (GONA #101).

**Principe.** Depuis le chat, l'agent lance un travail long avec `arpagona_tache_lancer(titre, condition_fin, brief)`.
La tâche est un run Hermès sur une session propre `arpagona-task-<id>`, suivie comme une mission (plafonds de coût
mission / jour / mois inchangés). L'agent répond tout de suite ; le résultat arrive dans le fil, attaché à la tâche.

| Élément | Rôle |
|---|---|
| Table `chat_tasks` | `user_id`, `conversation_id`, `origin_message_id`, `title`, `done_when`, `brief`, `hermes_session_id`, `run_id`, `status`, `question`, `result`. Colonnes `task_id` ajoutées à `messages` et `missions` (migration automatique). |
| `arpagona_tache_question(question)` | Depuis la tâche : statut « t'attend », question postée dans le fil. |
| `arpagona_tache_repondre(id, reponse)` | Depuis le chat : nouveau run dans la MÊME session de la tâche. |
| `POST /api/tasks/reply`, `/api/tasks/stop`, `GET /api/tasks`, `/api/tasks/show` | Interface : pastille, fiche, Répondre, Stop. |

## Onglet Tâches

La liste place les confirmations avant les tâches ouvertes et l’historique récent. Le rapport complet reste dans Comptes rendus.
`arpagona_tache_progression(steps, next)` publie un plan complet : `steps` = 1 à 16 objets `{label, done}`, `done` est booléen et ne signifie qu’une étape vérifiée. Le plan est accepté depuis la session de la tâche en cours ; son horodatage est fixé par le serveur. Sans plan, l’API renvoie `progress: null`.

La question accepte `consequences` ; `decision.id` est opaque et transmis lors de la réponse depuis la fiche. Une réponse ciblant une ancienne question ne reprend pas la nouvelle. La migration ajoute les colonnes à `chat_tasks` ; l’ancien serveur ignore ces colonnes. Les données restent bornées au compte.

**Cloisonnement.** Toute requête SQL de tâche filtre `user_id`. Une tâche d'un autre compte renvoie 404 (jamais 403).
Les routes `/internal/tasks*` utilisent le jeton de service du compte + la session Hermès (comme `_service_user`).
Une session de tâche n'appartient qu'à son propriétaire.

**Limites.** 8 tâches ouvertes par compte. Une tâche ne lance pas de tâche. Le seuil d'alerte de coût par mission
reste celui de `costguard` (carte t_425cde24) ; la fiche affiche seulement le coût estimé.

**Coupure.** `ARPAGONA_TASKS=0` désactive routes et consignes (les anciennes tâches restent lisibles).

**Preuves.** `services/arpagona-api/tests/test_tasks.py` (19 tests, dont inter-comptes) ;
`tests/e2e/taches_banc.py` + `taches_browser.mjs` (banc isolé, 40 contrôles desktop + mobile).
