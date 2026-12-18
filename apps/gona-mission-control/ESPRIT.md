# Esprit de GONA — présence dans l'en-tête du chat

Puce `#spirit` dans l'en-tête du chat (même rangée que « Votre copilote », aucune ligne ajoutée). Dessin : un profil féminin fin
(sourcil, œil et cil, lèvres, nuque) dont les mèches se prolongent en pistes de circuit ; un cœur lumineux au centre de la tête.

| État (`data-state`) | Source (`/api/tasks` → `presence`) | Rendu |
|---|---|---|
| `rest` | rien d'ouvert | cœur qui respire (5,6 s), pas de nombre |
| `working` | carte `running` avec run + PID + battement < 180 s (cartes du chat **et** cartes GONA hors chat, comptées une fois) | une étincelle par activité sur 1 à 3 pistes (aller au nœud, retour au cœur), nombre exact |
| `waiting` | carte bloquée en attente de ta réponse | halo ambre lent, aucune étincelle, nombre exact |
| `queued` | `ready`/`todo`/`triage`/`review`/`scheduled` | rien ne tourne : pistes tamisées, nœuds allumés = tâches (3 max) |
| `stale` | `running` sans signal frais | gris, pistes en pointillé, immobile — jamais « travail » |
| `unknown` | l'actualisation échoue | gris, immobile, « état inconnu » — jamais « repos » |

Priorité d'affichage : working > waiting > stale > queued > rest. Une attente pendant un travail s'ajoute en point ambre.
Archivée / terminée / arrêtée : aucune présence, rien sous le chat (la ligne `#tasks-line` n'existe que révélée par la puce).

Révéler : toucher, clic, Entrée/Espace → vue existante (`#tasks-line` + `#tasks-panel`, fiches par pastille) ; Échap referme.
Accessibilité : nom accessible complet (« GONA travaille — 2 tâches en cours · 1 attend ta réponse »), région `role=status`
annoncée seulement quand l'état change, zone tactile ≥ 44 px, `prefers-reduced-motion` : tout statique (étincelle figée mi-piste, halo ambre fixe).
Performance : un seul SVG de 29×35 px, animations CSS (opacité, transform, tracé d'une piste), mises en pause onglet masqué.

Tests : `tests/test_tasks.py::test_presence_*`, `tests/test_esprit.py`, `tests/e2e/esprit_e2e.mjs` (banc `sandbox_tasks.py`, états simulés,
aucun message réel), `tests/e2e/esprit_frames.mjs` (images déterministes pour l'aperçu animé).
Atlas : l'agrégat `presence` est ajouté à `/api/tasks` de ce serveur ; Atlas n'a pas ce chat et n'est pas modifié.
