# Carte arrêtée par son budget — reprise automatique (sans modèle)

Une carte que le worker laisse en `blocked` + `block_kind=transient` sur un motif de budget épuisé repart seule, deux
fois au plus ; ensuite une alerte, jamais une question à Thibaud. Code : `reprise_transient.py`. Cron Hermes `no_agent`
toutes les 10 min (retour arrière : désactiver le cron suffit, rien d'autre n'est modifié).

| Carte | Reprise ? | Geste |
|---|---|---|
| `blocked` + `block_kind=transient`, dernier événement = `blocked` transient, motif de budget, sans worker, avec responsable | oui, 2 fois au plus | commentaire `gona-reprise` (point de reprise = dernier commentaire), puis `hermes kanban unblock --reason …` |
| `triage` causé par `block_loop_detected` transient (le disjoncteur Hermes après la 1re reprise), même motif de budget | oui, 2e reprise au plus | `reprise_transient.py triage <db> <carte> <événement>` (venv Hermes) : `specify_triage_task` sans réécriture, puis `ready` |
| deux reprises déjà faites, même motif | non : une alerte, une seule fois | commentaire `gona-reprise` + ligne sur la sortie du cron (Telegram) |
| arrêt humain (motif « arrêtée par Thibaud », pause de Thibaud, commentaire d'arrêt de Thibaud) | jamais | — |
| verrou de sécurité (`verrous-securite.json`, « arrêt de sécurité », « STOP SÉCURITÉ ») | jamais | — |
| mouvement machine (imprimante, G-code, firmware, CNC…) | jamais | — |
| effet externe déjà réalisé ou probable (publication, envoi, dépôt, fusion, `depot_prouve`) | jamais | — |
| blocage passager hors budget (délai, quota, provider, worker), `capability`, `needs_input`, sans responsable, worker actif | jamais | — |

- **Pourquoi un script séparé n'est pas un doublon** (vérifié le 27/12/2026) : le noyau Hermes ne relance jamais une carte
  bloquée (`unblock_task` garde `block_recurrences`, `BLOCK_RECURRENCE_LIMIT = 2` → triage) ; `atoi.balayer` ne traite que
  `block_kind=needs_input` ; le superviseur Kanban v2 ne surveille que les cartes `running` ; le reaper ne fait que la
  rétention des ateliers. Aucun autre mécanisme ne reprend une carte `transient`.
- **Négations respectées** : « rien publié, rien poussé ni fusionné », « aucun contact machine » ne déclenchent aucune
  exclusion (fenêtre par phrase, `_positif`).
- **État local** : `qcm/reprise-transient.json` (`cartes.<id> = {n, evenements, alertes}`), écrit sous le verrou d'« À toi »,
  rejouable sans doublon (clé = identifiant de l'événement de blocage). Journal : `logs/reprise-transient.jsonl`.
- **Sortie du cron** : silence total quand il n'y a rien à dire (stdout vide) ; une ligne simple seulement pour une alerte ;
  code de sortie non nul si une écriture a échoué (la passe suivante réessaie).
- Tests : `tests/test_reprise_transient.py` (données synthétiques, CLI simulée, 15 cas) ; banc réel jetable
  `tests/e2e/reprise_transient_reel.py` (vrai `kanban_db`, vraie CLI, base jetable :
  `HERMES_DISABLE_LAZY_INSTALLS=1 HERMES_HOME=~/.hermes/profiles/gpt5 PYTHONPATH=~/.openclaw/workspace/hermes-agent
  ~/.openclaw/workspace/hermes-agent/venv/bin/python tests/e2e/reprise_transient_reel.py`).
