# À toi + PDCA — une seule vue (Cap)

Depuis le 08/12/2026 l'onglet s'appelle **« À toi »**. En haut, trois blocs seulement (test des 10 secondes, mobile compris) :
1. **À toi** : les gestes de Thibaud groupés par contexte (@maison, @ordi, @téléphone, @atelier), durée, lien vers la carte.
2. **À décider** : cartes en attente de Thibaud (`needs_input`, `blocked`, `review`) qui ne sont pas des gestes ; lien vers la carte.
3. **Projets cette semaine** : un état par projet. `Bloqué` = une carte du projet attend Thibaud ou l'échéance de la prochaine action est dépassée ; `Bougé` = fait ou trace datée (`suivi.dernier_fait`, `suivi.journal`) dans les 7 derniers jours ; `Calme` sinon (« aucune trace » si rien n'est relevé, jamais inventé).
Dessous : le PDCA ci-après, inchangé. Le filtre de domaine ne joue que sur les lignes du PDCA ; les trois blocs forment la vue personnelle de Thibaud, tous domaines.

## Geste = une carte Pilotage + deux lignes dans son corps (`gestes.py`)
```
Contexte : @maison       (@maison, @ordi, @téléphone, @atelier ; @telephone accepté)
Durée : 2 min            (« 2 min », « 1 h », « 1h30 »)
Geste : lancer … (facultatif ; sinon le titre)
```
Est un geste : carte non terminée, en attente de Thibaud (`blocked` ou `needs_input`) avec une ligne `Contexte :`. Une carte projet en attente sans cette ligne reste un projet (bloc « À décider »). Contexte inconnu (faute de frappe) : groupe « Contexte à corriger », jamais perdu. Tri : priorité décroissante, puis durée croissante. Surcharge sans toucher la carte : clé `gestes` de `pdca.json` (`{"t_xxx": {"contexte", "duree", "geste"}}`), le corps l'emporte champ par champ. L'API `/api/pdca` porte la clé `gestes` (groupes, décisions) ; `python3 gestes.py brief|liste|maison` sert le brief 07:30 et la notification Home Assistant.

# PDCA — une ligne par projet, tous domaines

Onglet « PDCA » (GONA personnelle, rubrique « Cap »). **Une ligne compacte par projet.** En grand : la **tâche suivante**, son **urgence** rouge / orange / vert (couleur + mot), la durée et le bouton « Ouvrir la carte ». Plan / Do / Check / Act est replié dans chaque ligne. Des puces filtrent par domaine (« Tous » par défaut). Les lignes sont triées : le plus urgent d'abord. Bureau iMac et mobile (Pixel Fold plié et ouvert).

Règle (décision Thibaud, 05/12/2026) : chaque projet démarré ou repris a une ligne ici ; le PDCA se décline ensuite en cartes Kanban.

## Principes
- Source de vérité : les cartes Kanban (titre, statut, tenant). Rien n'est recopié.
- Lecture seule : aucun envoi, aucune écriture dans les cartes ni dans Pilotage.
- Cloisonnement : une carte n'apparaît que dans le domaine de son tenant. Une carte d'un autre tenant (action ou carte projet) est écartée et signalée dans `erreurs`, jamais affichée.
- Urgence : rouge si l'échéance est passée, aujourd'hui ou demain ; orange dans les 7 jours ; vert au-delà ou sans échéance.
- Fichier : `GONA_MC_PDCA_FILE` (défaut `<profil>/refonte/pdca/pdca.json`, dépôt git local : commit après chaque modification). Absent = onglet caché (autre installation, dont Atlas).

## Format v2 (domaines → projets)
```json
{
 "version": 2, "maj": "2026-12-05", "note": "…",
 "domaines": {
  "prof": {                         // clé libre : lue dans le fichier, aucune liste en dur
   "nom": "Prof", "tenant": "prof", // tenant des cartes autorisées dans ce domaine
   "projets": [
    {
     "id": "matchers",              // unique dans le domaine
     "nom": "Matchers — émargements et facturation",
     "carte": "t_f62959bb",         // carte Pilotage ou ombrelle du projet (facultatif, même tenant)
     "plan":  {"objectif": "…", "chiffres": ["…"], "echeance": "2026-12-12", "note": "…"},
     "suite": [                     // Do : actions dans l'ordre ; la 1re non terminée = tâche suivante
       {"carte": "t_c6b91216", "pilotage": "a-1210-1", "action": "Relancer les signatures", "duree": "20 min", "echeance": "2026-12-05", "note": ""}
     ],
     "check": [{"nom": "Feuilles signées", "valeur": "inconnu", "cible": "toutes", "maj": "2026-12-05", "source": "…"}],
     "act":   ["Ajustement décidé."],
     "do_exclure": [], "do_focus": false
    }
   ]
  }
 }
}
```
- `suite[].carte` : carte Kanban liée (une action sans carte s'affiche « Pas de carte liée » : à décliner en carte). `suite[].pilotage` : action de Pilotage ; titre et date viennent de Pilotage, et l'action disparaît quand elle est cochée. Sans lien Pilotage, elle disparaît quand sa carte est terminée. Titre, échéance : repris de la carte si absents.
- Valeur de Check inconnue : écrire `inconnu` avec la source, jamais un chiffre supposé.
- `do_focus: true` ajoute au Do les cartes du tenant en priorité 9 (focus). À réserver au projet unique d'un domaine ; sinon chaque projet liste ses propres cartes.

## Ajouter une ligne projet
1. Choisir le domaine (le créer si besoin : nouvelle clé sous `domaines` avec `nom` et `tenant`).
2. Ajouter un objet dans `projets` : `id`, `nom`, `carte` (Pilotage/ombrelle), Plan (objectif chiffré + échéance), `suite` (actions avec carte, durée, échéance), Check (valeur, date, source), Act.
3. Créer les cartes Kanban des actions (même tenant que le domaine), reporter leur id dans `suite`.
4. `python3 -m unittest tests.test_pdca`, recharger l'onglet, puis commit dans le dépôt de `pdca.json`.
Aucun redémarrage : le fichier est relu à chaque ouverture de l'onglet.

## Ancien format v1
Un bloc `plan` / `suite` / `check` / `act` directement sous le domaine (un domaine = un projet). Il est lu et converti à la volée en un projet unique (`id` = clé du domaine, `do_focus: true`). Pour réécrire le fichier en v2 : `python3 pdca.py migrer <fichier>` (copie `.json.v1` conservée). Idempotent.

## Tests
`tests/test_pdca.py` (calcul, cloisonnement, migration), `tests/test_gestes.py` (gestes, décisions, mouvement des projets), `tests/test_server.py` (`/api/pdca`), `tests/e2e/pdca_e2e.mjs` (navigateur : `VP=desktop|mobile|fold`).
