# Répondre aux décisions d'un compte rendu, dans la fiche

Cause du défaut (17/12/2026) : la fiche d'une carte terminée était en lecture seule (`card-actions` vide). Les questions d'un rapport
(« ❓ Décisions ») n'étaient que du texte : ni bouton, ni zone de réponse, ni mémoire de la réponse.

## Fonctionnement
- `report_decisions.parse` : détecte les questions **seulement** sous un titre de décision (`❓`, `##`, gras seul ou capitales commençant par
  « Décision(s) » / « Question(s) ») et sur une ligne qui contient « ? » (ou « oui/non »). « Décision : aucune » ne crée rien ; blocs de code, tableaux et
  rapports texte sans titre restent du texte. Question fermée → boutons Oui / Non ; choix (« A ou B ? ») ou question ouverte (« Quel… ») → réponse libre seule.
- `GET /api/kanban/show?id=` et la liste des comptes rendus portent `report.decisions` (questions + réponses mémorisées).
- `POST /api/report/answer` (propriétaire seul, carte `done` seulement) : `{task,key,choice:oui|non|libre,text}` ou `{task,note}`.
  1. commentaire de Thibaud sur la carte d'origine (jamais `unblock`, `reclaim` ni nouvelle exécution) ;
  2. ligne `report-decision` dans `refonte/loop/decisions.jsonl` (lue par la boucle GONA) ;
  3. mémorisation `<profil>/refonte/reponses/<carte>.json` (identique sur tous les appareils, relue toutes les 8 s par une fiche ouverte) ;
  4. accusé dans le fil (une notice par réponse, `kind=reply`, miroir Telegram habituel).
  L'effet passe avant la mémorisation : un échec n'enregistre rien. Rejouer la même réponse = doublon sans effet ; une réponse différente la remplace.
- Dédoublonnage avec « À toi » : une question déjà tranchée dans un lot QCM de la carte (decisions.jsonl) s'affiche « répondu dans À toi » ;
  une question encore ouverte dans un lot de la carte est routée vers ce lot (`qcm.answer`, un seul commentaire, une seule ligne de journal) ;
  `/api/gate` masque une question `ask.py` déjà tranchée dans une fiche.
- Reprise d'une réponse donnée ailleurs (message de Thibaud) : `report_decisions.seed` (aucun commentaire, aucune écriture externe).

## Bancs
`tests/test_report_decisions.py` (parseur, réponses, doublons, À toi) ; `tests/e2e/sandbox_decisions.py` + `comptes_rendus_decisions_e2e.mjs`
(VP=desktop|mobile, un banc neuf par viewport, faux `hermes`, lot À toi jetable).
