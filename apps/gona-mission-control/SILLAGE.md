# Le Sillage dans Mission Control

Signature de mouvement du Motion Lab ARPAGONA (18/12/2026), réglages choisis par Thibaud : flou ×1,2, sillage 1, vitesse 1, boucle.
Source : `~/ARPAGONA/motion-lab/dist/motion-signature.json` (clé `choix`).

- Portée : une carte de décision validée (compte rendu, « À toi ») part vers la droite (240 ms, courbe .62/0/.08/1, flou 3,6 px, traînée lime→cyan), puis la réponse s'écrit (280 ms).
- Code : `window.Sillage` dans `web/report-decisions.js` ; styles `Le Sillage` dans `web/alpha.css`. Seuls transform, opacity, filter et clip-path animent.
- Mouvement réduit : fondu de 150 ms, ni translation ni flou. Jamais bloquant : si l'animation échoue, la réponse s'affiche au bout de 190 ms.
- Isolation : aucune dépendance, aucun appel réseau, aucun changement serveur. Hors Atlas (Atlas ne charge pas ces fichiers).
- Test : `tests/e2e/sillage_e2e.mjs` (bureau + mobile, banc `sandbox_decisions.py`), `tests/e2e/sillage_frames.mjs` (aperçu vidéo).
- Retour arrière : revert du commit ; aucun état à migrer.
