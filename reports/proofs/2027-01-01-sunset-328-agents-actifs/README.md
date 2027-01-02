# Sunset 3D — agents réellement actifs (preuves synthétiques, 01/01/2027)

Toutes les preuves de ce dossier viennent du banc jetable `tests/e2e/sunset3d_actifs.mjs`
(base SQLite et faux `/proc` temporaires, port 18747, Chrome 19461). Aucune capture de
production, aucun titre réel du board.

## Ce que montre la fonctionnalité

- Un terminal CRT 3D par **exécution active distincte** (jamais par tâche).
- Source de vérité : exécution `running` dont le worker vit et dont le dernier battement a
  moins de 180 s ; plus un Codex CLI vivant détecté par `/proc`.
- Modèle affiché seulement s'il est **observé** (`session_model_usage` avec `task` vide et
  `api_call_count > 0`, hors vision et compression). Sinon « Modèle non observé ».
- Liaison au poste par **référence de mission vérifiée** ; sinon l'agent reste au centre,
  sans attribution, et nomme sa source (« Astra » pour un Codex CLI).
- Bulle ancrée au-dessus de l'agent : `% des étapes validées` du plan publié et titre court
  lisible. Clic sur la bulle ou sur l'agent : fiche complète avec le titre entier.
  Progression inconnue → l'état ou « — », jamais de faux 0 %.

## Captures

| Fichier | Situation |
| --- | --- |
| `agents-1440.png` | Deux exécutions simultanées de la même mission : deux terminaux, deux bulles 67 %, bureau 1440×900 |
| `agents-390.png` | Même état, mobile 390×844 |
| `agents-debordement-1440.png` | Dix exécutions actives : huit affichées, « + 2 » annoncé, bureau |
| `agents-debordement-390.png` | Même état, mobile |

## Mesures du banc

- Apparition d'un terminal : 1,09 à 1,33 s. Disparition en fin d'exécution : 1,06 à 1,32 s.
- Changement de titre de la mission liée : suivi par le flux d'événements, anti-rebond 250 ms.
- Occultation : une bulle masquée par un meuble n'est pas dessinée (glisser horizontal CDP).
- Panne du flux : dernier état conservé marqué non vérifié, péremption à 30 s, reprise
  automatique ensuite.
- Bulles : montée par pas de 12 px pour ne jamais recouvrir un poste, GONA ni une autre
  bulle ; décalage latéral si le plafond est atteint.
- Postes et GONA restent cliquables sous les bulles voisines (vérifié en démo et en réel).

## Commandes

```bash
cd apps/gona-mission-control
python3 -m unittest tests.test_atelier_actifs tests.test_atelier_sunset3d
PYTHONDONTWRITEBYTECODE=1 node tests/e2e/sunset3d_actifs.mjs
PYTHONDONTWRITEBYTECODE=1 python3 tests/e2e/sandbox.py 8745   # puis manuel / parcours / defaut
BASE=http://127.0.0.1:8745 TOKEN=sandbox-token node tests/e2e/sunset3d_manuel.mjs
```
