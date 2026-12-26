# Parité Telegram — Mission Control

Branche : `feat/telegram-parity`  
Worktree : `/home/thibaud/projects/gona-mission-control-parity`  
Production : `/home/thibaud/projects/gona-mission-control` — non modifiée pendant le chantier.

## Résultat

Le chat Mission Control utilise désormais le flux natif du gateway Hermes : streaming des tokens, progression des outils, boutons d'approbation/clarify, `/model`, `/reasoning`, `/stop`, menu de commandes et rendu Markdown avec images `MEDIA:`. Le polling reste le repli automatique si le flux SSE tombe.

## Parité fonction par fonction

| Fonction Telegram | Mission Control | Statut | Détail |
|---|---|---|---|
| Réponse affichée au fil de l'eau | SSE `GET /api/stream?id=…` | Fait | `gateway_live.py` s'abonne via `session.resume` + flux d'événements, `server.py` relaie en `text/event-stream`, avec heartbeat. |
| « GONA écrit… » | Événement `writing` puis `delta` | Fait | Bulle de streaming avec curseur ; le libellé « GONA travaille… » est aussi utilisé pendant l'envoi. |
| Progression des outils | `tool.start` / `tool.complete` | Fait | Ligne outil + aperçu court (40 caractères max), même niveau de détail que le profil Telegram, sans args ni résultats. |
| Reprise après coupure SSE | `EventSource` + polling | Fait | Reconnexion automatique ; repli sur `/api/channel/messages` toutes les 5 s après erreur. |
| Markdown | `web/markdown.js` | Fait | Titres, listes, citations, code inline/bloc, gras, italique, barré, liens `http(s)`. Échappement HTML systématique, pas de HTML brut. |
| Images `MEDIA:/chemin` | `GET /api/media?path=…` | Fait | Images PNG/JPEG/GIF/WebP/BMP, extension et racine autorisées, taille max 12 Mo, noms sensibles refusés. |
| Menu `/` cliquable | `GET /api/commands` + menu | Fait | `/status /model /reasoning /goal /seuil /stop /new /restart /help`, filtrage à la frappe, Tab/Entrée/clic. |
| `/model` | Boutons fournisseur/modèle | Fait | Données `model.options`, changement par la commande native `/model <id>`, confirmation si requise. |
| `/reasoning` | Boutons low/medium/high/xhigh/reset | Fait | Niveaux exposés par `/api/command` et état courant affiché. |
| Clarify | Cartes de choix + RPC natif | Fait (code + tests) | `clarify.respond(session_id, execution_generation, prompt_id, answer)`. Pas de clarify réel observé pendant la capture. |
| Approbations | Boutons Approuver/Refuser | Fait (code + tests) | `approval.respond(session_id, execution_generation, prompt_id, choice)`, choix limités à `once/deny/session/always`. Pas d'approbation réelle observée pendant la capture. |
| `/stop` | `session.interrupt` | Fait | Bouton Stop + commande native, lié à la génération du tour courant. |
| `/goal` | `session.automation` (`kind=goal`) | Fait (26/12/2026) | Objectif persistant natif Hermes : définir, état, pause, reprise, effacement ; tours de relance visibles dans le fil, Stop efficace. Voir « Objectif persistant » ci-dessous. |
| Voix, Kanban, portail de décision | Routes existantes | Fait | Aucune route ni interaction modifiée ; tests de non-régression verts. |

## Architecture

```text
Navigateur
  ├─ EventSource /api/stream?id=<session>
  │    └─ server.py → gateway_live.py (op=stream)
  │         └─ hermes_cli.gateway_client → session.resume()
  │              ├─ session.info()
  │              └─ events.get() → sanitize_event() → JSONL → SSE
  ├─ POST /api/control/respond → gateway_live.py (op=respond)
  │    └─ approval.respond / clarify.respond
  ├─ POST /api/command → serveur local → session.interrupt via gateway_live.py
  └─ GET /api/media?path=… → image locale contrôlée
```

Le flux SSE est composé d'événements JSON, un par ligne :

```text
data: {"type":"snapshot","session":"…","running":false,"info":{…}}

data: {"type":"writing"}
data: {"type":"delta","text":"Bonjour"}
data: {"type":"tool","name":"terminal","preview":"…"}
data: {"type":"tool_done","name":"terminal","is_error":false}
data: {"type":"control","prompt":{"kind":"approval","choices":["once","deny"],…}}
data: {"type":"complete","status":"complete","text":"…"}
```

Types relayés : `snapshot`, `ready`, `writing`, `delta`, `tool`, `tool_done`, `control`, `control_settled`, `info`, `notice`, `complete`, `gap`.

## Format réel des événements observés

Capture en lecture seule via `session.events.since(session_id, last_sequence=0, replay_epoch=…)`, le 20 novembre 2026. Les frames du gateway contiennent :

```text
session.info        payload : api_mode, archived, credential_hint, desktop_protocol,
                              fast, last_active_at, lazy, model, profile_id,
                              profile_name, reasoning_effort, reasoning_effort_wire,
                              service_tier, source, started_at, title, tool_count, yolo

message.start       payload : {}

message.delta       payload : offset, segment, text, turn_id

message.complete    payload : admission_id, content, outcome, persisted_turn, status, text
                              status = complete | interrupted | error

agent.step          payload : iteration

tool.start          payload : args, context, name, tool_call_id, tool_id, tool_name

tool.complete       payload : args, context, is_error, name, result, tool_call_id,
                              tool_id, tool_name
```

Frames avec `admission_id`, `authority_epoch`, `execution_generation`, `replay_epoch`, `seq`, `session_id`, `type`. Les événements d'approbation/clarify suivent le même enveloppement avec un payload de la forme :

```text
approval.request    {kind, prompt_id, execution_generation, command, description, choices, timeout_s?}
clarify.request     {kind, prompt_id, execution_generation, question, choices, multi_select, timeout_s?}
```

`session.resume` ne renvoie qu'un `info` minimal (`desktop_protocol`). L'adaptateur appelle donc `session.info` pour obtenir le modèle, le raisonnement, le titre et `yolo`.

## Sécurité

- Aucun `prompt.submit`, `session.mutate`, interrupt ou reset n'est exécuté pendant la capture.
- L'adaptateur ne transmet jamais `args` ni `result` d'outil : seulement le nom et un aperçu de `context` (ou d'un champ texte autorisé), tronqué à 40 caractères.
- Les motifs de secrets sont redactés : `*api_key`, `*token`, `secret`, `password`, `Authorization`, `Bearer …`, `sk-…`.
- Le snapshot ne contient pas les messages historiques ; l'historique reste servi par la route existante.
- `/api/media` n'accepte que des fichiers image existants, sous des racines autorisées, et refuse les noms de credentials (`.env`, `token`, clés SSH, etc.).
- Les erreurs du sous-processus ne sont jamais renvoyées au navigateur ; aucun secret n'est journalisé.
- `gateway_live.py` valide strictement les ops et les champs de contrôle ; les champs inconnus sont rejetés.

## Tests

Commande :

```text
python3 -m unittest discover -s tests -v
```

Sortie exacte du 20 novembre 2026 :

```text
test_items_and_decide_idempotent (test_gate.GateTest.test_items_and_decide_idempotent) ... ok
test_refuse_bad_input (test_gate.GateTest.test_refuse_bad_input) ... ok
test_approval_and_clarify_prompts (test_gateway_live.GatewayLiveTests.test_approval_and_clarify_prompts) ... ok
test_authorization_and_long_tokens (test_gateway_live.GatewayLiveTests.test_authorization_and_long_tokens) ... ok
test_delta_and_writing (test_gateway_live.GatewayLiveTests.test_delta_and_writing) ... ok
test_real_capture_fixture (test_gateway_live.GatewayLiveTests.test_real_capture_fixture) ... ok
test_snapshot_redacts_prompt_and_hides_messages (test_gateway_live.GatewayLiveTests.test_snapshot_redacts_prompt_and_hides_messages) ... ok
test_tool_never_exposes_args (test_gateway_live.GatewayLiveTests.test_tool_never_exposes_args) ... ok
test_validate_rejects_injection (test_gateway_live.GatewayLiveTests.test_validate_rejects_injection) ... ok
test_escapes_html (test_markdown.MarkdownTests.test_escapes_html) ... ok
test_markdown_blocks_and_links (test_markdown.MarkdownTests.test_markdown_blocks_and_links) ... ok
test_media_path_is_encoded (test_markdown.MarkdownTests.test_media_path_is_encoded) ... ok
test_rejects_javascript_links (test_markdown.MarkdownTests.test_rejects_javascript_links) ... ok
test_ask_script_list_and_decide_fixture_only (test_server.AlphaTests.test_ask_script_list_and_decide_fixture_only) ... ok
test_auth_and_brand (test_server.AlphaTests.test_auth_and_brand) ... ok
test_backend_failure_does_not_leak (test_server.AlphaTests.test_backend_failure_does_not_leak) ... ok
test_chat_bridge_same_session_fixture_only (test_server.AlphaTests.test_chat_bridge_same_session_fixture_only) ... ok
test_commands_and_native_stop (test_server.AlphaTests.test_commands_and_native_stop) ... ok
test_control_respond_forwards_only_allowed_fields (test_server.AlphaTests.test_control_respond_forwards_only_allowed_fields) ... ok
test_create_mock_cli_no_assignee (test_server.AlphaTests.test_create_mock_cli_no_assignee) ... ok
test_csrf (test_server.AlphaTests.test_csrf) ... ok
test_forbid_existing_mutations (test_server.AlphaTests.test_forbid_existing_mutations) ... ok
test_login_logout (test_server.AlphaTests.test_login_logout) ... ok
test_media_allowlist_and_content_type (test_server.AlphaTests.test_media_allowlist_and_content_type) ... ok
test_read_connection_is_mode_ro (test_server.AlphaTests.test_read_connection_is_mode_ro) ... ok
test_read_only_cards (test_server.AlphaTests.test_read_only_cards) ... ok
test_real_snapshot_count (test_server.AlphaTests.test_real_snapshot_count) ... ok
test_sse_relays_sanitized_lines (test_server.AlphaTests.test_sse_relays_sanitized_lines) ... ok

----------------------------------------------------------------------
Ran 28 tests in 7.752s

OK
```

Vérifications complémentaires : `node --check web/app.js`, `node --check web/markdown.js`, `python3 -m py_compile server.py gateway_live.py` — OK.

Smoke réel sur le port `8719` (jamais la production) :

```text
/api/me                 200
/api/commands           200
/api/channel/messages   200, 57 messages
/api/stream             200, text/event-stream; charset=utf-8
snapshot                running=false, model=claude-opus-5-5, reasoning=medium
/api/command /status    200, model=claude-opus-5-5, reasoning=medium
/api/command /reasoning 200, levels=low,medium,high,xhigh,reset
/api/command /model     200, 9 fournisseurs
```

Le code `124` observé en fin de smoke est le timeout volontaire du serveur de test.

## Objectif persistant (`/goal`) — 26/12/2026

`/goal` du chat Mission Control réutilise **le `/goal` natif de Hermes** : Hermes parse la commande, garde l'état de l'objectif (`state_meta`, clé `goal:<session_id>`) et exécute le juge (modèle auxiliaire du profil). Mission Control n'écrit jamais cet état et ne tient aucune boucle d'objectif parallèle.

| Élément | Fichier | Rôle |
|---|---|---|
| Menu `/` | `server.py` (`COMMANDS`), `web/app.js` (`selectCommand`) | Entrée `/goal` (« Objectif poursuivi tour après tour (pause, reprise, effacement) »). La choisir laisse le champ ouvert avec `/goal ` pour taper l'objectif. |
| Validation | `server.py` (`valid_command`) | `/goal` accepte un texte libre (accents, ponctuation, 1 000 caractères max, une ligne) ; les autres commandes gardent leur filtre strict. |
| Commande | `backend_api.py` (`_goal_command`, `_goal_parse`) | Sous-commandes acceptées : état (`/goal`, `status`, `show`), `pause`, `resume` (`continue`, `unpause`), `clear` (`stop`, `done`), texte libre, `/goal -- texte`. Refusées avec message clair : `gate` (lance une commande shell), `wait`, `draft` (modèle auxiliaire), `add`/`remove`/`subgoals` (réservés à Telegram). |
| Passerelle | `goal_client.py`, `goal_rpc.py` | Sous-processus dans l'environnement du gateway (`HERMES_HOME` du profil, `PYTHONPATH` source Hermes) : `session.resume(omit_messages=True)` puis RPC `session.automation` `kind=goal` (`command`, `state`, `evaluate_after_turn`). Erreurs rendues en phrases françaises (passerelle injoignable, délai, refus). |
| Tours d'objectif | `backend_api.py` (`_goal_turn`) | Le prompt fourni par Hermes devient une soumission normale (`origin='goal'`) : le tour passe par `/v1/runs`, s'affiche en streaming dans le fil, et le bouton **Stop** l'interrompt comme un autre tour. |
| Conversation vierge | `backend_api.py` (`_goal_fresh`, `_goal_boot`) | Une conversation MC n'a de session Hermes qu'après son premier tour (`not_found` avant). Sur une conversation vierge : `/goal` répond « Aucun objectif actif », pause/clear « Aucun objectif actif », resume « Aucun objectif à reprendre » ; un texte libre devient le premier tour, puis Hermes pose l'objectif sur la session créée par ce tour et juge (même état, même juge). Un Stop pendant ce premier tour n'enregistre aucun objectif. |
| Juge après tour | `backend_api.py` (`_goal_after_turn`), boucle `_worker` | Après un tour **réussi** (état `done`, texte non vide), `evaluate_after_turn` est appelé. `should_continue` → tour de relance ; `done` → ligne « ✓ Objectif atteint (n / m tours) » ; `needs_user/blocked` ou budget atteint → ligne « ⏸ Objectif en pause… /goal resume ». Un tour interrompu, en échec ou sans texte ne relance jamais. Un message de Thibaud en attente passe avant la relance. |
| Stop et course | `backend_api.py` (`_goal_epoch`) | `/stop` et toute commande `/goal` incrémentent un compteur par conversation : une vérification de juge déjà en cours ne peut pas relancer un tour après un Stop, une pause ou un effacement. |
| Fil | `web/app.js` (`goalCard`), `web/alpha.css` | Carte d'état (actif / en pause / atteint, compteur de tours) avec boutons Pause, Reprendre, État, Effacer. Lignes d'objectif `role=notice`, `kind=goal` : affichées dans le fil, conservées au rechargement, jamais envoyées à l'agent comme contexte (`_notices_for_agent` exclut `kind='goal'`). |
| Rotation | `backend_api.py` (`_maybe_rotate`) | Pas de rotation de session tant que l'objectif est actif ou en pause (il vit dans sa session Hermes). |
| Coupure | `GONA_MC_GOAL=0`, `HERMES_PY` absent | Désactive le crochet `/goal` (bancs de test, diagnostic). En mode api sans crochet, `/goal` disparaît du menu `/` (`server.menu_commands`) et répond une erreur honnête, jamais un faux succès. |

Limites connues : les sous-objectifs, portes (`gate`), attentes (`wait`) et brouillons de contrat (`draft`) restent à Telegram ; `/new` ouvre un fil sans objectif (l'objectif appartient à la session Hermes) ; en mode passerelle (Telegram), `/goal` est transmis tel quel au gateway qui le traite nativement.

Tests : `tests/test_goal.py` (20 tests : client, refus, boucle, Stop pendant le juge, erreurs lisibles, rotation bloquée, conversation vierge), `tests/e2e/goal_menu_e2e.mjs` (menu, carte, boucle à deux tours, pause en plein tour, reprise, effacement, rechargement ; bureau 1440×900, Pixel Fold ouvert 841×900, mobile 390×844), banc `tests/e2e/sandbox.py` avec `FakeGoal` en mémoire (aucun appel au vrai gateway), `node --check web/app.js`.

## Déploiement

Aucune migration de données ni changement de schéma. Le déploiement consiste à remplacer le code puis à redémarrer le service utilisateur qui sert Mission Control.

1. Fusionner ou cherry-picker le commit de `feat/telegram-parity` dans le checkout de production `/home/thibaud/projects/gona-mission-control`.
2. Vérifier que `gateway_live.py` est présent à côté de `server.py`, ainsi que `web/markdown.js`.
3. Redémarrer le service de production :
   ```bash
   systemctl --user restart arpagona-mission-control-alpha.service
   ```
4. Vérifier le service et le journal :
   ```bash
   systemctl --user status arpagona-mission-control-alpha.service
   journalctl --user -u arpagona-mission-control-alpha.service -n 50 --no-pager
   ```
5. Ouvrir Mission Control, vérifier `/status`, puis un tour réel : streaming, ligne d'outil, Stop, `/model` et `/reasoning`.
6. Si le gateway est indisponible, le chat doit continuer en polling ; le SSE se reconnecte seul.

Le service de production est `arpagona-mission-control-alpha.service` (`WorkingDirectory=/home/thibaud/projects/gona-mission-control`, `server.py`, port par défaut `8710`). Le service `gona-mission-control-ui.service` sur `8790` est l'ancien backend, pas la cible de ce déploiement.

## Retour arrière

Pas de données migrées : le rollback est un retour de code suivi d'un redémarrage.

1. Revenir au commit précédent le chantier (ou `git revert` du commit de fusion) dans le checkout de production.
2. Redémarrer `arpagona-mission-control-alpha.service`.
3. Vérifier que la page et `/api/channel/messages` répondent à nouveau.

Le polling existant reste le filet de sécurité : une panne du flux SSE ne bloque pas l'envoi des messages ni l'historique. Les routes voix, Kanban et décision n'ont pas été modifiées.

## Décision réelle dans « À toi » uniquement (26/12/2026)

Chantier : plus aucune mention « t’attend » hors de l’onglet « À toi ». Une carte n’affiche « décision dans À toi »
que si une décision est RÉELLEMENT ouverte et répondable dans « À toi » ; sinon statut neutre « en pause » avec sa
raison en français simple.

| Sujet | Où | Comportement |
|---|---|---|
| Source unique | `tasks.py` (`pill_state`, `view`) | `waiting` exige `atoi.decision_ouverte` (lot QCM ouvert non répondu pour board gona ; carte blocked+needs_input listée dans « À décider » pour board default). Un `needs_input` sans décision rend `paused` + `reason` (« Arrêtée sur un contrôle interne, sans décision dans À toi : … »). |
| Libellés | `tasks.py`, `web/app.js`, `web/pdca-ui.js`, `web/report-decisions.js`, `web/proto.css`, `web/index.html`, `mc_task.py` | « t’attend / attend ta réponse / t’attendent » supprimés ; libellé neutre « décision dans À toi » (lien vers À toi), raison affichée dans la pastille (title) et la fiche (`task-question`). Android = WebView, donc couvert. |
| Fil et notifications | `feed.py` (`kanban_notice`) | Board gona : `blocked` + `needs_input` sans décision ouverte → « ⛔ Carte bloquée » avec la raison, pas « waiting ». Comptes rendus : `server.with_decisions` → « Décision ouverte dans À toi ». |
| Source du blocage | `plugins/arpagona-closure-gate` (hook `pre_tool_call` sur `kanban_block`) | `needs_input` sans décision ouverte → requalifié `kind='capability'` (blocage technique) avec motif utile au worker. `needs_input` avec décision ouverte → inchangé. |
| Refus de preuves | `plugins/arpagona-closure-gate` | Preuves acceptées par `metadata.proofs` OU par commentaire `MC_PROOF_V1 {"step": N, "refs": [...]}` posté pendant le run (vérifié : fichier/comment/événement du run). Après 4 refus identiques dans un run : la carte passe en blocage technique `capability` pour GONA, message statique ensuite (aucune boucle). Message de refus réécrit (plus de renvoi vers `needs_input`, qui exige une décision À toi). |
| Pastille fausse | `closure.py` | Une clôture par un run sans worker (coordinateur, revue, humain) d’un plan COMPLET reste `done`, jamais « clôturée · plan incomplet ». Seule une clôture par un run worker sans plan propre reste `partial`. |
| Fichiers de rapport cités | `server.py` (`FILE_ROOTS`) | `~/reports` et `PROFILE/refonte/reports` ajoutés : un rapport cité dans un compte rendu s’ouvre au geste depuis le téléphone. Refus existants conservés (mots sensibles, extensions). |

Tests : `tests/test_tasks.py` (source unique needs_input sans/avec décision, rejeu t_6d937a03, clôture coordinateur 7/7),
`tests/test_feed.py` (notification neutre), `tests/test_server.py` (rapports `~/reports` et `refonte/reports` + refus),
`tests/test_atoi_affichage.py`, `tests/test_report_net.py`, `plugins/arpagona-closure-gate/tests/test_blocage_et_boucle.py`
(10 tests : décision ouverte/fermée, requalification needs_input, preuves par commentaire pendant le run, boucle stoppée).

## Argent en attente et chargement d'« À toi » (26/12/2026)

Chantier : rendre visibles l'argent en attente et les actions validées qui attendent un geste de Thibaud ; alléger le
chargement de l'onglet et de `/api/pilotage` (la cause était commune : le PDCA relisait le compte rendu complet de chaque carte).

| Sujet | Où | Comportement |
|---|---|---|
| Ligne « Argent en attente » | `server.py` (`argent_attente`, route `/api/argent`), `web/pdca-ui.js`, `web/pdca.css` | En tête d'À toi : « Argent en attente : N relances en retard · N dossiers prêts à envoyer » + un lien par source (Candidatures, Freelance →). Nombres repris des compteurs déjà calculés par `Candidatures.liste()` et `Free.liste()`, jamais recalculés ; sources filtrées par `cand_owner_quiet` (un jeton d'agent seul reçoit `enabled:false`). Ligne masquée si total 0. Coupure : `GONA_MC_ARGENT=0`. |
| Questions « geste » | `atoi.py` (`DELAI_GESTE_H=24`, `MAX_QUESTIONS_GESTE=3`, `actions_avec_geste`, `balayer_gestes`, `question_geste`, `genre='geste'`) | Une carte bloquée dont l'action a été validée par Thibaud depuis plus de 24 h ET dont le blocage demande un geste de lui (coffre, session, anti-robot, contrôle humain) reçoit UNE question dans « À compléter », 3 au maximum par board, les plus rentables d'abord (salaire estimé, puis ancienneté/priorité). Panne technique (`PANNES`) : jamais de question. Verrou de sécurité ou arrêt humain : jamais. Carte déjà déposée (preuve de dépôt dans un commentaire) : jamais. Déjà servie ou réponse donnée : pas de seconde question. |
| Lecteur léger PDCA | `server.py` (`_pdca_lecteur_leger`, `pdca_snapshot`, route `/api/pdca`) | Ne lit que 7 colonnes des cartes (sans compte rendu, sans activité, sans décisions) ; les colonnes absentes d'une base ancienne sont ignorées. Réponse JSON identique à l'ancien lecteur (vérifié 10 appels sur données réelles). Coupure : `GONA_MC_PDCA_LEGER=0`. `/api/pilotage` profite du même gain (progression des projets). |
| Cartes déjà déposées | `atoi.py` (`depot_prouve`) | Unikalo (`t_843fde3b`) et BCA (`t_13bbe8c6`) ne sont jamais proposées à la question ; clôture seulement après relecture de la preuve de dépôt. |
| Banc visuel | `tests/e2e/pdca_e2e.mjs` | Contrôle la ligne « Argent en attente » (exactitude, ordre, lien vers l'onglet) ; le test des 10 secondes porte sur les 3 premiers blocs du haut, la liste des projets suit. |

Tests : `tests/test_atoi_gestes.py` (13 tests : 24 h, plafond 3, rentabilité, panne jamais, verrou/arrêt jamais, dépôt jamais,
réponse sans seconde question, inventaire), `tests/test_server.py` (`test_pdca_leger_meme_reponse_et_coupure`,
`test_argent_attente_ligne_et_route`), `tests/e2e/pdca_e2e.mjs` (bureau + mobile). Mesures : `/api/pdca` 1,8–2,1 s → ~0,02 s ;
`/api/pilotage` 1,7–3,4 s → ~0,03 s.
