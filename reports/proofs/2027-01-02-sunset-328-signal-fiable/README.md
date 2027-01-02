# Preuves synthétiques — signal des agents fiable (Sunset 3D, #328)

Banc jetable (`tests/e2e/sunset3d_actifs.mjs`, `avant_apres.mjs`), base et Chrome propres, **aucune donnée réelle**.

| Fichier | Ce que montre la capture |
| --- | --- |
| `avant-hors-8.png` / `avant-fiche.txt` | Avant (`dbecf02`) : agent A toujours actif mais hors des 8 affichés (liste tronquée, total 10) → la fiche dit « Agent inactif ». |
| `apres-hors-8.png` / `apres-fiche.txt` | Après (`8783b22`) : même scénario → « Hors des 8 affichés · état à confirmer », identifiant `Exécution · run:40` et titre conservés, aucune conclusion de fin. |
| `agents-hors-8-1440.png`, `agents-hors-8-390.png` | Banc complet, va-et-vient d'un agent hors des 8 puis de retour (bureau 1440×900, mobile 390×844). |
| `agents-blocage-67-1440.png`, `agents-blocage-67-390.png` | Blocage visible à côté du pourcentage : fiche « Progression réelle · 67 % des étapes validées (10/15) · ⚠ Blocage · … », bulle « 67 % · Bloqué ». |
| `avant_apres.mjs` | Script des deux premières captures (même scénario rejoué sur l'ancienne et la nouvelle version). |

Contrôles du banc : première lecture 503 → en-tête « Activité non vérifiée · état inconnu » → succès ; panne 31 s → péremption → reprise avec en-tête, Liste et Production vérifiés sans rechargement ; focus et défilement conservés ; « Agent inactif · fin confirmée » sur lecture exhaustive.
