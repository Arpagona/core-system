# Sunset 3D — Retour : titre de la mission suivie conservé par référence

Captures **synthétiques** (banc jetable `tests/e2e/sunset3d_revue3.mjs`, base et profil Chrome
temporaires, aucune donnée réelle, aucune capture de production).
Code testé : `9619ea765ab09c2fc85c309bfc8339fb81b49f44`.

Régénérer : `cd apps/gona-mission-control && node tests/e2e/sunset3d_revue3.mjs <dossier>`.

## Le cas du banc

Sans blocage : ouvrir **A** au poste 2, puis **B** au poste 4 via la Liste. Au rafraîchissement,
A quitte l'instantané, **X** arrive au poste 2 et B reste au poste 4. **Retour** doit ramener A,
avec son titre à elle, dans la fiche, le bandeau et le résumé.

- Avant correctif (`30a9cc0`) : le même banc échoue — `suiviTitre` affiche
  « Dossier B toujours au poste 4 » alors que la référence suivie est A.
- Après correctif : `retour titre par référence OK`.

## Captures

| Capture | Ce qu'elle montre |
| --- | --- |
| `bureau-retour-titre-A.png` | 1440 × 900, après **Retour** : bandeau « Mission suivie · Dossier A ouvert au poste 2 · absente de l'instantané », fiche « Dossier A ouvert au poste 2 » + « Mission absente de l'instantané · gona/t_premier », résumé « Mission suivie · absente » et titre de A. Aucun titre de B ni de X. |
| `bureau-retour-titre-A-hors-scene.png` | Variante : au rafraîchissement A passe seulement **hors scène** (toujours listée) ; après Retour, la fiche est celle de A (« Hors scène · gona/t_premier »), bandeau « Mission suivie · Dossier A ouvert au poste 2 · hors scène », résumé « Mission suivie · hors scène ». Aucun titre de B ni de X. |

## Correctif

`web/sunset3d.js` : table `titresParRef` (dernier titre connu par référence, remplie par
`preparer()` et `titreDeRef()`), `suiviTitre` mémorisé dans chaque entrée d'historique et restauré
par `fermer()`, et `titreDeRef(ref)` qui rend le titre de `ref` ou, à défaut, la référence
elle-même — jamais celui d'une autre référence.
