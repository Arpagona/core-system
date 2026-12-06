# Mode démo Laura « Écrin de Nuances »

Une couche par-dessus Agent Core (Atlas), pas une autre application. Elle montre à Laura Godet (salon de coiffure) un assistant de gestion sur **données entièrement fictives**.

## Ce que c'est
- Bouton « Mode démo Laura » dans le bandeau, **visible pour les comptes de `ARPAGONA_DEMO_LOGINS`** (défaut : `thibaud`). Un clic ouvre la démo, « Quitter la démo » revient à l'espace réel (rechargé).
- Thème `data-theme="ecrin"` (blanc chaud, sable, cuivre rosé ; logotype typographique) : `demo-laura.css`. Écrans : `demo-laura.js`.
- Données et agent : `arpagona_api/demo_laura.py` (générateur déterministe, 3 mois, balisé `[DEMO]`). Les tarifs et l'identité du salon sont publics ; clientes, montants, banque, fournisseurs sont inventés.

## Garde-fous
| Garde-fou | Où | Preuve |
|---|---|---|
| Routes `/api/demo/laura/*` réservées aux comptes autorisés ; 404 pour les autres, avant lecture du corps | `server.py` `_demo` | `tests/test_demo_atlas.py` |
| Fichier SQLite dédié (`<dossier de la base>/demo/demo-laura.db`), jamais la base d'Atlas | `main()` | idem |
| Données de salon non persistées ; purge à la sortie et au bout de 2 h | `demo_laura.py` | `tests/test_demo_laura.py` |
| Aucun import de messagerie ni de réseau dans le moteur ; « Approuver » ne fait que simuler | `demo_laura.py` | test de source |
| Journal réel : entrée et sortie seulement, sans donnée de salon | `server.py` | test dédié |
| Navigateur : tout appel hors `/api/demo/laura/*`, `/api/me`, `/api/logout`, `/api/login`, `/api/health` est refusé (403) avant le réseau ; interrogations périodiques coupées | `demo-laura.js`, `app.js` | `tests/ui/demo-laura.test.cjs` |
| Identité réelle masquée (« Laura Godet · démo »), contenu réel effacé de l'écran à l'entrée | `demo-laura.js` | recette navigateur |

## Configuration
- `ARPAGONA_DEMO_LOGINS` : comptes autorisés, séparés par des virgules (défaut `thibaud`).
- `ARPAGONA_DEMO_LAURA=0` : supprime la démo. `ARPAGONA_DEMO_DIR` : dossier du fichier de démo.
- Si le fichier ne peut pas être créé, la démo est absente (404) et Atlas démarre normalement.

## Limites assumées
- Le logo n'est pas celui du salon (le profil public n'a qu'une photo de personne) : logotype typographique, à faire valider par Laura.
- Colonnes des exports Planity fictives ; format réel à relever sur un vrai export.
- Taux URSSAF 22 %, régime et TVA : hypothèses à faire confirmer par le comptable.
