# Onglet Tâches GONA

La liste, la pastille et la fiche s'appuient sur les cartes déjà liées au chat dans `bg_tasks`. La liste reprend les confirmations, les tâches ouvertes et l’historique récent ; le texte complet reste dans Comptes rendus.

La ligne d’état sépare la file (`ready`, `todo`), les pauses (`triage`, revue, planification ou garde du dispatcher) et l’activité non confirmée (carte `running` sans worker déclaré et battement récent). Seul un run avec un worker déclaré et un battement de moins de 3 min compte comme « en cours ». Aucun de ces états ne clôt ni ne relance la carte.

Le worker publie son plan via `kanban_heartbeat(note=…)`, dans sa propre carte. La note contient `MC_PLAN_V1 ` suivi de JSON : `{"steps":[{"label":"Lire la source","done":true},{"label":"Relire","done":false}],"next":"Relire"}`. Toujours republier le plan complet. `done` est strictement booléen, après vérification ; aucune interprétation du statut ni du heartbeat normal. Sans plan valide, `progress` vaut `null`.

Une décision vient d’un blocage humain (`needs_input`, ou blocage historique sans type), avec question et ligne facultative `Conséquences : …`. La fiche transmet l'identifiant de l'événement `blocked` avec la réponse : une décision périmée ne débloque pas une autre demande. Le commentaire natif et la reprise de la carte restent les effets du canal historique ; l’annotation `[Confirmation #…]` évite de doubler le commentaire lors d’un nouvel essai. Aucun nouveau stockage.
