# Onglet Tâches GONA

## Défaut DeepSeek, Opus et Astra sur choix explicite

Cartes gpt5 : le chat et les décisions appellent `worker_policy.choose` à chaque création. Sans alias, le défaut est DeepSeek V4.1 Flash à toute date (décision Thibaud du 29/12/2026). Opus et Astra ne s’obtiennent que par choix explicite (`mc_task.py start --model opus|astra`, `model` facultatif sur `/api/task/start`), pour les tâches à valeur ajoutée : audit, architecture, conception délicate, rédaction stratégique ; aucune réécriture à la reprise. La fiche (`worker_route`) distingue demande et reçus des sessions principales, toutes tentatives confondues. Les appels auxiliaires ne comptent pas.

Installation GONA : après sauvegarde, installer le module et appliquer `deploy/gona/kanban-worker-policy.patch` au worker privé Hermes (base a6a7059). Les scripts créateurs utilisent `choose()`. Pour les cartes natives du board gona, la lecture de l’événement de création distingue le défaut SQL historique de DeepSeek d’un choix explicite. Le worker applique alors le défaut, sans modifier la base. Toute épingle explicite ultérieure reste prioritaire. Le moteur gère les erreurs dans la même tentative : Opus sur abonnement uniquement, puis Astra et DeepSeek. Un contrôle de quota indisponible, une limite proche ou un supplément activé écarte Opus. Le repli est affiché dès réception de la consommation. Après mise à jour Hermes, contrôler le patch avant de réactiver Opus. Retour arrière : inverse du patch puis restauration MC.

La liste, la pastille et la fiche s'appuient sur les cartes déjà liées au chat dans `bg_tasks`. La liste reprend les confirmations, les tâches ouvertes et l’historique récent ; le texte complet reste dans Comptes rendus.

La ligne d’état sépare la file (`ready`, `todo`), les pauses (`triage`, revue, planification ou garde du dispatcher) et l’activité non confirmée (carte `running` sans worker déclaré et battement récent). Seul un run avec un worker déclaré et un battement de moins de 3 min compte comme « en cours ». Aucun de ces états ne clôt ni ne relance la carte.

Le worker publie son plan via `kanban_heartbeat(note=…)`, dans sa propre carte. La note contient `MC_PLAN_V1 ` suivi de JSON : `{"steps":[{"label":"Lire la source","done":true},{"label":"Relire","done":false}],"next":"Relire"}`. Toujours republier le plan complet. `done` est strictement booléen, après vérification ; aucune interprétation du statut ni du heartbeat normal. Sans plan valide, `progress` vaut `null`.

Une décision vient d’un blocage humain (`needs_input`, ou blocage historique sans type), avec question et ligne facultative `Conséquences : …`. La fiche transmet l'identifiant de l'événement `blocked` avec la réponse : une décision périmée ne débloque pas une autre demande. Le commentaire natif et la reprise de la carte restent les effets du canal historique ; l’annotation `[Confirmation #…]` évite de doubler le commentaire lors d’un nouvel essai. Aucun nouveau stockage.
