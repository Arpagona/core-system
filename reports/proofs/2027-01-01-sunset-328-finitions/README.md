# Preuves — Sunset V1 3D : finitions (GONA final, chemin Réel, suite [REVUE-02])

Preuves du commentaire **[GONA-FINITIONS-01]** de l'issue #328, sur la branche `feat/atelier-sunset3d-v1`
(PR **brouillon** #329 ; code `f5b6156`, preuves `2bbb76b` et suivants). Point de départ : `ba9f8a9`
(revues [REVUE-01] + [REVUE-02]).

## Données

- **Démo** : 100 % fictive et déterministe (`GET /api/atelier/sunset3d/demo`, `fictif: true`), badge
  « Démo fictive », aucun réseau externe, aucun envoi.
- **Chemin Réel** : `GET /api/atelier/sunset3d/reel?board=gona` est une **lecture seule** de l'instantané
  Atelier (`atelier_sunset.instantane`) ; il n'écrit rien. Les preuves publiques du chemin Réel
  (`chemin-reel-synthetique-*`) sont prises sur un **banc synthétique jetable** (base Kanban de test semée
  par la recette) : **aucune donnée réelle n'est publiée**. Un essai privé sur la base `gona` réelle a été
  fait séparément (banc isolé, lecture seule) ; son bilan reste privé.
- Aucune capture ne contient de chemin privé, d'adresse, de secret ni de contenu de la base réelle.

## Originaux joints

| Fichier | Contenu | Dimensions | Octets | SHA-256 |
|---|---|---|---|---|
| `apres-angle-fixe.png` | Angle fixe, **après** (`f5b6156`, 1440 × 900) : même cadrage ; GONA de trois quarts sur la mezzanine, agent en terminal CRT sur roulettes, écrans et claviers des îlots, traverses de baie sur vitrages fixes (porte libre) | 1440 × 900 | 356845 | `367235e3…029974bd` |
| `autre-angle-orbite.png` | Autre angle (orbite par glisser réel) : GONA lisible de trois quarts, accueil, îlots, mezzanine | 1440 × 900 | 363922 | `047beb6c…9faf98a1` |
| `avant-angle-fixe.png` | Angle fixe, **avant** (head `ba9f8a9`) : vue d'ensemble, mannequin provisoire pour GONA, agent humanoïde, pas de traverses sur vitrages fixes | 1440 × 900 | 349806 | `6b99cca7…85ddc566` |
| `bureau-agent-crt.png` | Agent en marche vers la baie (plan guidé 7 s) : terminal CRT sur chariot, roulettes visibles, dos du caisson | 1440 × 900 | 159081 | `310f11bc…1e3b288f` |
| `bureau-gona-fil.png` | GONA final après clic (fil ouvert, lecture seule) : carré asymétrique, barrette prisme, yeux corail/or/cyan, revers blancs, main sur la hanche, salut de la main gauche | 1440 × 900 | 289871 | `659f2e71…b08232ff` |
| `bureau-gona-plan.png` | Plan guidé à 15,5 s : GONA fait face à la caméra et ouvre sa conversation en lecture seule | 1440 × 900 | 291465 | `a5210241…919b8cbe` |
| `chemin-reel-synthetique-1440-blocage.png` | Idem — fiche de blocage réel : catégorie, cause, « Cause détaillée indisponible » (la source ne fournit pas de détail), pied « Source réelle · Kanban gona · lecture seule » | 1440 × 900 | 162532 | `ea9e8102…eb7015a5` |
| `chemin-reel-synthetique-1440-ensemble.png` | Chemin **Réel** sur banc synthétique (base jetable, aucune donnée réelle) — 1440 × 900 : bandeau « Source réelle · lecture seule », compteurs de la source, bascule Démo | 1440 × 900 | 357112 | `498c8bc1…c1615514` |
| `chemin-reel-synthetique-1440-repli.png` | Idem — lecture réelle en échec : repli explicite sur la démo, jamais présentée comme réelle | 1440 × 900 | 192149 | `d4c04f20…cfa2ba2b` |
| `chemin-reel-synthetique-390-blocage.png` | Chemin Réel synthétique — fiche de blocage, mobile | 780 × 1688 | 231933 | `bd4a50b9…93efc660` |
| `chemin-reel-synthetique-390-ensemble.png` | Chemin Réel synthétique — 390 × 844 | 780 × 1688 | 255321 | `b8f44412…68a07297` |
| `chemin-reel-synthetique-390-repli.png` | Chemin Réel synthétique — repli sur la démo, mobile | 780 × 1688 | 242027 | `94121b73…74bf4b33` |
| `mobile-agent-crt.png` | Mobile — agent CRT en marche | 780 × 1688 | 225360 | `b725b1fb…1a17d071` |
| `mobile-ensemble.png` | 390 × 844 (×2) — chargement mobile : cadrage rapproché entrée + Production, bouton Ensemble | 780 × 1688 | 259565 | `d562f2e5…d65df36b` |
| `mobile-gona-fil.png` | Mobile — GONA touchée dans la scène : panneau de son fil, lecture seule | 780 × 1688 | 302305 | `87b6bb29…4ea961e4` |
| `prise-manuelle-bureau.mp4` | Prise **manuelle** ordinateur (≈ 15 s) : orbite, clic sur l'agent CRT, suivi jusqu'au poste 1, Échap, GONA dans la scène (nouveau personnage), Échap, filtre Blocages | 1152 × 720 | 1043548 | `17687ce0…db64df2f` |
| `prise-manuelle-mobile.mp4` | Prise **manuelle** mobile (≈ 15 s, tactile émulé) : mêmes gestes au doigt, retour par les boutons | 390 × 844 | 654933 | `fef75f54…526c677a` |
| `traverse-masquee-poste-3.png` | Poste 3 sélectionné : la traverse de baie qui coupait l'écran est masquée, écran entièrement visible, fiche ouverte | 1440 × 900 | 173907 | `fb5db3e6…7592f9b6` |
| `traverse-masquee-poste-4.png` | Poste 4 sélectionné : même masquage de la traverse | 1440 × 900 | 173519 | `6268f232…46a277c9` |

Les deux vidéos sont prises sans « Rejouer » et sans appel de test à `allerA()`, `selectionner()`,
`rejouer()` ou `fermer()` : seuls des événements d'entrée réels (glisser souris/toucher, clic, Échap) sont émis.

## Ce qui change par rapport à `ba9f8a9`

- **GONA final** (passe artistique validée par Thibaud le 01/01/2027) : personnage 3D original articulé,
  dérivé du SVG interne `web/sunset-gona.svg` (carré asymétrique, mèche, barrette prisme, yeux prisme
  corail/or/cyan, veste à revers blancs, pantalon, bottines, main sur la hanche, salut de la main gauche).
  Au repos sur la mezzanine elle est tournée **de trois quarts** vers la salle ; sélection et plan guidé
  la tournent face caméra. Licence : création originale ARPAGONA, aucun asset externe.
- **Agent** : petit **terminal CRT sur roulettes** (même identifiant `agent`), roulettes qui tournent selon
  la distance parcourue, même parcours et même suivi jusqu'au poste.
- **Chemin Réel** : bandeau « Source réelle · lecture seule », `fictif: false`, 6 postes projetés depuis
  l'instantané réel (`depuis_reel`), bascule Démo/Réel, repli explicite si la source échoue ; fiche de
  blocage avec catégorie, cause et action quand la source les fournit, sinon « Cause détaillée indisponible ».
- **Suite [REVUE-02]** : `Ensemble` recadre seul (fiche, mission suivie et historique conservés ; seul
  `Rejouer` remet le scénario à zéro) ; résumé nommé `Blocage prioritaire` / `Mission suivie` /
  `Mission en cours` ; filtres 0 / 1 / N (Liste filtrée avec choix du dossier, y compris quand le compteur
  de la source dépasse les postes affichés) ; geste direct clic + toucher sur GONA dans la scène.
- **Baie** : chaque vitrage fixe porte une traverse à 2,25 m (porte centrale libre). Quand une fiche de
  poste est ouverte et que la traverse ou le linteau est le premier volume opaque sur la ligne de vue de
  l'écran, il est masqué (`etat().masque`) et rétabli à la fermeture.

## Recette

- `python3 -m unittest tests.test_atelier_sunset3d tests.test_atelier_sunset` → 26 tests OK.
- `node --check web/sunset3d.js` et `git diff --check` → OK.
- `tests/e2e/sunset3d_manuel.mjs` (banc isolé) → bureau / mobile / repli OK ; couvre : clic et toucher
  directs sur GONA dans la scène, séquence `Production → poste 4 → Ensemble → GONA → Retour`, variantes
  sans blocage / deux blocages / sans cause, masquage de la traverse.
- `tests/e2e/sunset3d_parcours.mjs` → bureau 1440 × 900, pliable 390 × 844, paysage 717 × 512, repli sans WebGL : OK.
- `tests/e2e/sunset3d_reel.mjs` → bureau et mobile sur banc synthétique : OK.
- Recette GONA indépendante du chemin Réel (banc synthétique, port 8774) → 28 contrôles OK.
- Prises manuelles vidéo : 0 erreur console ; réseau limité à des GET locaux et à l'endpoint de la vue.

## Limites

- Rendu Chrome headless SwiftShader (pas de mesure appareil) ; mobile émulé (390 × 844).
- La villa reste en volumes gris sans texture (les finitions de décor ne sont pas demandées ici).
- À l'échelle de la vue d'ensemble, GONA est une silhouette d'une trentaine de pixels : elle se lit
  mieux après orbite ou dans la fiche ; la vue rapprochée reste le fil ouvert.
