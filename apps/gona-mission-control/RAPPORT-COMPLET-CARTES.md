# Rapport complet dans chaque carte terminée

Règle permanente (Thibaud, 12/12/2026) : le rapport complet vit **dans la carte** Kanban, lisible sur mobile. Un fichier sous `reports/` n'est qu'une annexe.

| Couche | Où | Effet |
|---|---|---|
| Écriture | `tasks.py` (brief « Condition de fin / Contexte ») | le worker met le rapport complet dans `kanban_complete(result=…)` |
| Filet | `report_net.ensure`, appelé par `Feed._kanban` à chaque événement `completed` | carte `done` dont `result` < 300 caractères et artifact `.md`/`.txt` lisible → commentaire `RAPPORT COMPLET (copie de <chemin>)`, `redact()`, 50 000 caractères max, jamais de doublon |
| Lecture | `feed.card_report` | `result` (≥ 300 car.) > commentaire `RAPPORT COMPLET` > fichier de rapport des artifacts > résumé ; un `result` court devient la conclusion |
| Rattrapage | `python3 report_net.py catchup [--apply] [--boards default,gona] [--json f]` | même règle sur les cartes déjà terminées ; sans `--apply` = simulation |

Choix du fichier : `.md` sous `reports/`, puis `.txt` sous `reports/`, puis premier `.md`. Sources : artifacts des événements `completed`, puis chemins cités dans le résumé/`result`. Refusés : hors dossier personnel, `.ssh`, noms contenant token/secret/password.

Écriture : uniquement `hermes kanban comment` (jamais d'UPDATE SQL, aucun `result` écrasé). Coupure : `GONA_MC_REPORT_NET=0`.
