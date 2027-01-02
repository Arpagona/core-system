# Preuves synthétiques — parcours de reprise (Sunset 3D, #328, revue 8291801946 §2)

Banc jetable (`avant_apres.mjs` + `tests/e2e/sunset3d_reprise.mjs`), base SQLite et Chrome propres, **aucune donnée réelle**.
Scénario commun (fictif, board `gona`) : décision `gona/t_dec` au poste 2, blocage `gona/t_blo` au poste 1, résultat `gona/t_res` au poste 3, dossier en cours `gona/t_enc` au poste 4 ; horloge 09:50.

| Fichier | Ce que montre la preuve |
| --- | --- |
| `avant-bandeau.png` / `avant-etat.txt` | Avant (`a1e9729`) : le bandeau `#suivi` est **masqué** (`cache: true`), aucune ligne « Depuis ma dernière visite », aucune action. |
| `apres-bandeau.png` / `apres-etat.txt` | Après : bandeau « Depuis ma dernière visite » avec `1 décision t’attend · Valider le devis du hall`, `Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : …`, `Dernier résultat · Classer les plans du patio · 02/01 09:01` et **une seule** action `Examiner · Valider le devis du hall` (référence `gona/t_dec`). |
| `avant-clic.png` / `avant-etat.txt` | Avant, 140 ms après le clic sur le terminal du dossier bloqué : caméra **déjà** au cadrage du poste 1 (`-0.55, 2.1, 1.72`), fiche ouverte, `mode: manuel` — saut direct. |
| `apres-clic.png` / `apres-etat.txt` | Après, 140 ms après le clic : `approche: {id: poste-1}`, `mode: approche`, fiche **pas encore** ouverte, caméra en route (`5.457, 13.969, 16.402`, entre le plan large et le poste). |
| `avant-fiche.png` / `apres-fiche.png` | Fiche du poste 1 : cause (`⚠ Blocage · Pièce jointe absente`, `Cause métier · …`, `Action utile · …`), `Dernière preuve · 02/01 09:04:00 · étape 2`, `Prochaine étape · Rattacher la pièce puis relancer` (absentes avant : la projection ne portait ni `preuve` ni `prochaine_etape`). |
| `avant-action.png` / `apres-action.png` | Action principale du bandeau : avant, aucune ; après, un clic ouvre la fiche du **poste 2** (`gona/t_dec`), même référence que celle annoncée. |
| `avant_apres.mjs` | Script des deux séries (même scénario rejoué sur l’ancienne et la nouvelle version). |
| `reprise-bureau-depuis-visite.png` | Visite précédente au 02/01 08:00 (localStorage `atelier:visite:sunset3d:gona`) : `Depuis ma dernière visite · 02/01 08:00` et `Dernier résultat · Classer les plans du patio · 02/01 09:01 · nouveau depuis ta dernière visite` (transition réelle `en_cours` → `termine`). Après rechargement : `Depuis ma dernière visite · 02/01 09:50`, même résultat **sans** « nouveau ». |
| `reprise-bureau-sans-decision.png` | Aucune décision : `Aucune décision en attente`, le blocage actionnable reste proposé (`Blocage · Rattacher la pièce du dossier · Pièce jointe absente · à faire : Rattacher la pièce puis relancer`), `Aucun résultat` — aucune urgence inventée. |
| `reprise-bureau-homonyme-hors-scene.png` | Deux décisions de même titre `Valider le devis du hall`, dont une hors scène (`gona/t_hdevis`) : après inversion de l’ordre des dossiers, l’action garde sa référence (`Examiner · Valider le devis du hall`) et un geste ouvre la fiche hors scène (`Dernière preuve · 02/01 10:20:00 · étape 4`, `Prochaine étape · Signer le devis du hall`) sans trajet de caméra. |
| `reprise-bureau-reference-absente.png` | Référence annoncée absente de l’instantané : `Référence absente de l’instantané · gona/t_dec`. |
| `reprise-mobile-etat-actuel.png` / `reprise-mobile-fiche-decision.png` | 390 × 844 : même bandeau, même action, fiche avec preuve datée et prochaine étape. |

Banc `tests/e2e/sunset3d_reprise.mjs` (sandbox 18752, Chrome 19469, 1440 × 900, 844 × 390, 390 × 844) :
sans mémoire « État actuel » et aucune prétention de progrès ; visite précédente lue dans `atelier:visite:sunset3d:gona` → résultat « nouveau depuis ta dernière visite » seulement sur une transition réelle ; rien de neuf quand rien ne change ;
une seule action (décision, sinon blocage actionnable, sinon résultat) ; deux décisions au **même titre** dont une hors scène, ordre des dossiers inversé → la même référence ouvre sa fiche hors scène **sans trajet de caméra** en un geste ;
aucune décision → « Aucune décision en attente » ; instantané vide → aucun fait ni action ; référence annoncée disparue → « Référence absente de l’instantané · <réf> » ;
approche interrompue par un glissement et par `Échap` (cadrage d’avant rendu exactement) ; fiche avec cause, preuve datée et prochaine étape ; mouvement réduit → saut direct ;
aller-retour GONA → même référence, même cadrage, même défilement de lecture ; menus, compteurs, vue légère et liste conservés ; bulles d’agents jamais posées sur le bandeau.
