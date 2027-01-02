# QCM « À toi » — reprise automatique de la carte

Quand la réponse enregistrée complète un lot lié à une carte (`card`, `board` du lot), Mission Control relance la carte
qui l'attend, une seule fois par attente. Code : `qcm.py` (`_reprendre_verrouille`), règle d'éligibilité : `kanban_attente.py`.

| Carte | Reprise ? | Geste |
|---|---|---|
| `blocked` + `needs_input`, dernier événement = `blocked` needs_input, sans worker, avec responsable | oui | `hermes kanban unblock` |
| `triage` causé par `block_loop_detected` needs_input (aucun événement d'état ensuite), avec responsable | oui | `qcm_reprise_triage.py` (venv Hermes) : `specify_triage_task` sans réécriture, puis `ready` ou `todo` si des parents restent ouverts |
| pause/arrêt (`capability`), `transient`, `gave_up`, planifiée, en cours, terminée, archivée, autre triage, sans responsable | jamais | — |

- **Pas de reprise anticipée** : lot incomplet = rien. **Pas de doublon** : l'identifiant de l'événement d'attente est gardé dans
  `qcm/resume-<lot>.json` (`faits`), sous le verrou du lot ; rejouer la dernière réponse ou cliquer deux fois ne relance rien.
- Lot avec `hook` : la reprise attend la fin du hook (pièces à jour) ; hook en échec ou trop long = `echec`, carte non relancée.
- Interface : `lots[].reprise` = `{etat: planifiee|faite|ignoree|echec, msg}` ; en cas d'échec, bouton « Relancer la reprise »
  (`POST /api/qcm/reprendre {set}`), mêmes règles. `GET /api/qcm` expose l'état.
- Le disjoncteur Hermes n'est pas modifié : une nouvelle attente après la reprise peut retomber en triage ; le lot suivant
  la reprendra de la même façon.
- Tests : `tests/test_qcm_reprise.py` (données synthétiques, CLI simulée) ; banc réel jetable
  `tests/e2e/qcm_reprise_reel.py` (venv Hermes, `PYTHONPATH=<hermes-agent>`, option `--ancien` = régression).
