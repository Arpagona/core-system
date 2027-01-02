# Déclenchement « À toi » — chaque validation démarre sa tâche (20/12/2026)

Règle permanente de Thibaud : valider dans « À toi » ne fait pas qu'enregistrer une réponse. La tâche précise validée démarre
tout de suite, une seule fois. Code : `declencheur.py`. Tests : `tests/test_declencheur.py` (unitaires), `tests/e2e/declenchement_e2e.mjs`
+ `sandbox_declenchement.py` (navigateur, cartes simulées).

## Familles et effet d'une validation

| Famille | Où | Effet immédiat |
|---|---|---|
| Lot QCM avec `hook` | `qcm.answer` | Action directe du lot (inchangée). Aucune seconde carte, sauf mission déclarée dans l'item. |
| Lot QCM avec mission déclarée | item `declenchement` | Mission bornée gpt5 créée APRÈS la fin du hook (feu vert inscrit). Ex. Shorts : « oui » = publier cette version sur ce canal. |
| Lot QCM lié à une carte qui attend | `qcm.answer` | La carte repart à la dernière réponse du lot (reprise existante, inchangée). Trace « La carte repart ». |
| Lot QCM sans hook ni carte qui attend | `qcm.answer` | « oui » : mission générique bornée. « À corriger » : mission de correction seulement. Valeur (autre choix) : donnée, rien. |
| Carte en attente (gate) | `gate.decide` | La carte repart (unblock) ou se clôt, comme avant. Trace seulement. |
| Proposition (ask.py) | `ask.decide` (MC, Telegram, CLI) | Acceptée : action créée + mission bornée gpt5 ; l'action est mise « bloquée » pour que la boucle ne la lance pas aussi. Refus, plus tard, vu : rien. |
| Décision de compte rendu | `/api/report/answer` | « Oui » ou réponse libre : mission de suite. « Non » : rien. Réponse routée vers un lot : le lot décide (pas de double). |
| Gestes (carte Pilotage) | `tasks.reply` | Répondre à une carte bloquée la relance déjà : inchangé. |

Refus, report (« plus tard », « retirer », « attendre »…) : rien ne démarre. Modification : correction seulement, aucune exécution.

## Déclarer l'effet d'un choix (lot)

```json
"declenchement": {
  "oui":   {"mode": "mission", "titre": "…", "objectif": "ce que la mission fait, rien de plus", "livrable": "…",
            "limites": "…", "garde": [["/usr/bin/python3", "script", "gate", "ID", "canal"]]},
  "modif": {"mode": "mission", "correction": true, "titre": "…"},
  "non":   {"mode": "aucun"}
}
```
Modes : `mission`, `direct` (le hook fait tout), `aucun`, `donnee`. Sans déclaration : règles du tableau. Facultatif au niveau du lot
(clé `*` = tous les choix). Un lot dont un choix démarre une mission n'accepte la réponse que d'une session humaine.

## Garanties

- **Une seule fois** : base = famille + lot + question + choix + précision + version ; clé Kanban `atoi-<base>-<n°>` (`--idempotency-key`)
  + registre `refonte/declenchements/ledger.jsonl` sous verrou. Double clic : un « lancé », le reste « deja ».
- **Dernière décision avant effet** : la carte contient la garde `python3 declencheur.py verifier <base>` (code 3 = ne rien faire) et les
  gardes du lot (ex. `factory.py gate`). Refus, report, nouvelle réponse, version modifiée, révocation : la garde échoue.
- **Révocation** : un nouveau choix sur la même question archive la carte non démarrée, prévient la carte en cours, commente la carte
  terminée (rien n'est défait). Re-valider après révocation relance une nouvelle carte (n° suivant).
- **Validation réservée** : `qcm.answer(humain=…)`, `/api/gate/decide` et `accept` de `/api/decisions/decide` exigent une session humaine
  (cookie navigateur ; le jeton d'agent seul prépare, ne valide pas).
- **Reprise sûre** : `balayer()` (au démarrage du serveur puis toutes les 180 s, ou `python3 declencheur.py balayer`) relance les
  lancements interrompus (hook en attente) et en échec (3 essais), et traite les réponses sans suite. Jamais les réponses antérieures
  à `actif-depuis.json` (on ne rejoue pas le passé). Bouton « Relancer » dans « À toi ».
- **Suivi visible** : « ▶ Lancé · en file / en cours / terminée » avec le numéro de carte, 24 h, dans « À compléter » ; message de
  confirmation après chaque clic ; échec = ligne rouge + « Relancer ».
- **Tests sans effet externe** : QCM isolé (`GONA_QCM_DIR`), `GONA_MISSIONS_DIR` ou `GONA_DECLENCHEMENT_FACTICE=1` simulent les cartes
  (`cartes-factices.jsonl`). `GONA_DECLENCHEMENT_REEL=1` force le réel (essai de bout en bout).

## Hors dépôt (Ryzen)

- `~/.hermes/profiles/gpt5/scripts/ask.py` : `decide` appelle `declencheur.proposition_acceptee` (sauvegarde `backups/a-toi-declenchement-20261220-t_eea4cd22/`).
- `~/ARPAGONA/shorts-factory/factory.py` : `validation-set` écrit `declenchement` par item (oui = publier cette version sur ce canal avec garde `gate`,
  modif = corriger seulement, non = rien).
