# Demande perdue — aucune demande de Thibaud ne disparaît

Défaut constaté le 30/12/2026 : le lien Reel Instagram envoyé dans le chat à 05:40 (message 3930) a reçu
« Operation interrupted: waiting for model response (4.1s elapsed). » (message 3931) après 134,8 s et 28 appels API
(gateway : « Your request was not processed. Send it again… »). Mission Control l'a affiché comme un tour interrompu :
aucune alerte, aucune carte, aucun compte rendu.

## Ce que fait le filet (`backend_api.py`)

Deux cas, même traitement :

1. **Tour terminé en échec** — texte du moteur = avis d'échec (`is_lost_demand_notice` : « Operation interrupted… »,
   « waiting for model response », « Your request was not processed »), réponse vide, tour `failed`/`cancelled`
   sans texte, ou moteur muet plus que le délai du filet.
2. **Tour mort** — message de Thibaud sans réponse et sans tour vivant dans ce processus après `LOST_TURN_S`
   (300 s, réglable par `MC_LOST_TURN_S`) : `check_dead_turns()`, appelé toutes les 30 s par `start_watchdog()`.

Pour chaque message perdu (`_lost_demand`) :

- **fil** : phrase française claire (« Ta demande n'a pas été traitée : le tour s'est arrêté avant que je puisse
  répondre. Rien n'est perdu : une carte de suivi la reprend. ») à la place de l'avis anglais ;
- **alerte** : notice `demande_perdue` (reste dans le fil, jamais rangée dans Comptes rendus), texte d'origine cité,
  bouton « Ouvrir la carte » (`ref.type = kanban`, `state = lost`) ;
- **carte** : board `gona`, assignée à gpt5, corps = message d'origine + repères + consigne de vérifier qu'aucune
  autre carte ne couvre déjà la demande. Clé d'idempotence `mc-demande-perdue-<submission>`.

Garde-fous :

- **jamais deux fois** : source unique `perdue:<submission>` (index unique de `messages.source`) + clé d'idempotence
  Kanban ; un rejeu, le filet ou un appel direct ne créent ni seconde alerte, ni seconde carte ;
- **jamais de relance automatique** du tour ;
- **aucun faux positif** : un tour suivi dans le processus, un message en file derrière un tour vivant, un tour
  réussi, un arrêt demandé par Thibaud (« Tour interrompu. »), une carte, un cron, un compte rendu ou une décision
  « À toi » ne produisent rien ;
- si Kanban est indisponible : l'alerte et la phrase française restent dans le fil (`ref.type = lost`).

## Réglages

| Variable | Défaut | Effet |
|---|---|---|
| `MC_LOST_TURN_S` | `300` | délai du filet « tour mort » (secondes) |
| `GONA_MC_WATCHDOG` / `GONA_MC_WATCHDOG_S` | `1` / `30` | filet en service, période de contrôle |
| `GONA_MC_LOST_CARD` | `1` | création de la carte de suivi (mise à 0 : alerte seule) |

Les bancs e2e (`GONA_MC_DATA_DIR` jetable) ne créent jamais de carte réelle.

## Rattrapage d'un message perdu avant le filet

`python3 reparer_demande_perdue.py <submission> [--conv-alerte <id>]` : remplace la notice anglaise par la phrase
française, poste l'alerte dans la conversation active et crée la carte. Idempotent. Essai (base jetable) :
`tests/test_demande_perdue.py`.
