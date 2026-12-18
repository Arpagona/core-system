# Le Sillage dans Mission Control

Signature de mouvement du Motion Lab ARPAGONA (18/12/2026), réglages choisis par Thibaud : flou ×1,2, sillage 1, vitesse 1, boucle.
Source : `~/ARPAGONA/motion-lab/dist/motion-signature.json` (clé `choix`).

- Portée : une carte de décision validée (compte rendu, « À toi ») part vers la droite (240 ms, courbe .62/0/.08/1, flou 3,6 px, traînée lime→cyan), puis la réponse s'écrit (280 ms).
- Code : `window.Sillage` dans `web/report-decisions.js` ; styles `Le Sillage` dans `web/alpha.css`. Seuls transform, opacity, filter et clip-path animent.
- Mouvement réduit : fondu de 150 ms, ni translation ni flou. Jamais bloquant : si l'animation échoue, la réponse s'affiche au bout de 190 ms.
- Isolation : aucune dépendance, aucun appel réseau, aucun changement serveur. Hors Atlas (Atlas ne charge pas ces fichiers).
- Test : `tests/e2e/sillage_e2e.mjs` (bureau + mobile, banc `sandbox_decisions.py`), `tests/e2e/sillage_frames.mjs` (aperçu vidéo).
- Retour arrière : revert du commit ; aucun état à migrer.

## Suite (18/12, carte t_41a1a666) — continuité, cartes dépliables, progression, présence
Tout est côté navigateur : aucune route, aucune donnée, aucun fichier serveur nouveau (donc rien à ajouter aux listes blanches). Atlas ne charge pas ces fichiers.
- **Continuité entre rubriques** (`glisseVue` dans `web/app.js`, styles `.vue-entre` dans `web/task-tracking.css`) : la rubrique entre de 18 px du côté où se trouve son onglet dans le menu (sens +1/−1), 220 ms, courbe d'arrivée du Sillage. Remplace le fondu `px-page` du réglage « mouvement ». Mouvement réduit : fondu 150 ms. Jamais bloquant (aucun `pointer-events`, classe retirée au bout de 500 ms).
- **Cartes dépliables** (Tâches) : bouton « Voir / Masquer les étapes » (`aria-expanded`, `aria-controls`, clavier, ≥ 44 px) sous chaque carte qui a un vrai plan `MC_PLAN_V1`. Sans plan : aucun bouton, « Progression non renseignée ». L'état déplié survit à l'actualisation.
- **Progression réelle** : barre `scaleX(étapes faites / étapes du plan)`. Elle part de la valeur précédemment affichée (pas de départ inventé) et glisse en 520 ms quand une étape est validée. `<progress>` natif conservé (masqué visuellement) pour les lecteurs d'écran et les tests.
- **Transitions À confirmer / Tâches ouvertes / Historique** : une carte qui change de groupe glisse depuis sa place précédente (technique FLIP, transform seul, 320 ms) ; idem dans les colonnes du Kanban. Première apparition de la liste : aucun mouvement.
- **Arrivée des réponses** : une réponse neuve du fil rechargé (Telegram/sondage) apparaît en fondu + 6 px en 180 ms ; le texte est lisible tout de suite. Rien pour l'historique, ni pour une réponse déjà écrite en flux.
- **Présence GONA** : nouvel état `thinking` (« GONA réfléchit à ta demande ») seulement si un tour de chat est réellement en cours (`busy`) ET qu'aucune tâche ne travaille. Une tâche en cours (`working`) ou une décision attendue (`waiting`) l'emportent. Mouvement réduit : halo fixe.
- Tests : `tests/e2e/sillage_suite_e2e.mjs` (banc `sandbox_tasks.py`), `tests/e2e/sillage_qcm_e2e.mjs` (QCM « À toi » sur lot synthétique jetable ; vérifie par SHA-256 que les vraies réponses ne bougent pas).
- Retour arrière : `git revert` du commit de fusion ; aucun état à migrer.
