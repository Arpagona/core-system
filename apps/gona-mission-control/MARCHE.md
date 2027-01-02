# Observatoire « Intelligence marché » (onglet Marché)

Espace **privé** de Thibaud dans Mission Control, à côté de Candidatures et Freelance. Il collecte les offres IA publiques,
les historise, les dédoublonne et calcule cinq sections : Marché, Valeur du profil, Radar, Laboratoire, Recommandations.
Il ne candidate pas, n'envoie rien, ne relance personne et ne modifie aucun positionnement.

## Séparation des données
| Où | Quoi |
|---|---|
| Git (ce dépôt) | code, tests, documentation. Aucune donnée personnelle, aucun CV, aucune annonce réelle. |
| `MARCHE_ROOT` (hors dépôt, `0700`) | `marche.db` (SQLite), `vue.json`, `profil.json`, `positionnements.json`, `attributions.json`, `negocies.json`, `syntheses/`, `instantanes/`, `_backup/`. |

Activation explicite : `GONA_MC_MARCHE=1` et `MARCHE_ROOT=<dossier>`. Sans cela, `/api/marche*` répond 404 et l'onglet reste masqué
(c'est le cas d'Atlas : le code est livré, aucune donnée ne l'est). Propriétaires : `GONA_MC_MARCHE_OWNERS` (défaut `thibaud`).
Un agent (jeton) ou un autre compte reçoit 403.

## Contrat des données (`marche-vue-v1`)
`GET /api/marche` → `{marche, valeur, radar, labo, recommandations, genere_le}`. Écritures (propriétaire seulement) :
`POST /api/marche/recalculer`, `/api/marche/lab/positionnement|attribuer|negocie`. `GET /api/marche/synthese?kind=hebdo|mensuelle|alerte`.

## Règles de calcul
- Mission **IA pertinente** : IA dans le titre (score 5) ; sans titre IA le score maximal est 4, donc non retenu.
- Une offre republiée ou diffusée par plusieurs intermédiaires compte **une** fois (regroupement par entreprise + titre, ou même texte).
- **TJM annoncés**, **TJM négociés** et **salaires** sont trois séries séparées. Fourchettes incohérentes (max/min > 2,5, < 150 €, > 2 500 €) écartées et comptées.
- Effectif et confiance : n ≥ 30 bonne, 10–29 moyenne, 5–9 faible, < 5 « non établie » (aucune valeur affichée).
- Tendances 7/30/90 jours et classements : calculés seulement avec assez d'historique de collecte (30 jours et 3 passages).
- Une source en panne (HTTP, structure) n'est jamais comptée comme « zéro offre ». Chute brutale après une source riche : « suspect ».
- TJM défendable : P25 → médiane (couverture du profil ≥ 60 %), milieu (40–60 %) ou P25 (< 40 %) ; confiance abaissée si l'expérience demandée dépasse l'expérience IA documentée.
- Laboratoire : un résultat est compté seulement s'il vient du suivi réel ; l'attribution à un positionnement exige une preuve écrite ; taux de réponse sur les envois de ≥ 14 jours, au moins 5 envois mûrs.

## Exploitation
`marche_engine.py collecter | cron-18h | ctx-18h | hebdo | mensuelle | alerte | brief | statut | ajouter | lab-*` ; tout est rejouable
(`collecter --rejouer instantanes/<fichier>.json`, sans réseau). Sauvegarde automatique de la base avant chaque collecte (14 conservées).
Les crons (Hermes, hors dépôt) appellent `scripts/marche_cron.sh`.

Tests : `python3 -m unittest tests.test_marche` (données fictives, aucun réseau).
