# Sunset Headquarters — V1 jouable Three.js (volumes gris)

Brouillon de travail de la PR liée à l'issue publique #328. Aucune production modifiée.

## Accès

- `GET /atelier?vue=sunset3d` : page expérimentale `web/sunset3d.html` (Three.js, volumes gris, démo fictive).
- `GET /atelier` (ancienne vue) et `GET /atelier?vue=sunset` (vue légère Sunset) : **inchangés**, toujours servis comme avant.
- Repli : si WebGL est absent (ou si le module Three.js ne se charge pas), la page redirige vers la vue légère `/atelier?vue=sunset&monde=demo`.

## Périmètre V1

1. Villa en L autour d'un patio (volumes gris, aucune texture) : réception à gauche au premier plan, axe piéton dégagé, quatre postes en deux îlots au centre, local technique vitré en retrait à droite, escalier au fond vers la mezzanine et le bureau de GONA.
2. Parcours déterministe en une prise (~20 s), étiquettes masquées :
   vue d'ensemble → orbite partielle → entrée dans la salle → un agent rétro traverse la porte vitrée sans traverser le mobilier → la caméra le suit jusqu'à son poste → sélection du poste → la fiche montre la mission, le responsable, l'état, la dernière mise à jour, le blocage et sa cause, l'échange associé → GONA sur la mezzanine se tourne et ouvre sa conversation (lecture seule, aucun envoi) → retour au cadrage précédent sans perdre la mission.
3. Boutons : `Rejouer`, `Liste` (vue liste des postes et missions), `Vue légère` (repli), `Retour` / `Échap` (remonter d'un niveau).
4. Sulfure Sunset conservé (palette, en-tête, compteurs À toi / Blocages / Résultats / Production), calculés depuis la **démo fictive** uniquement.

## Critère métier non négociable

- Hermès/Kanban reste la référence. La V1 **ne lit aucune donnée réelle** : l'API de démo `/api/atelier/sunset3d/demo` renvoie un jeu **fictif, déterministe**, marqué `fictif: true`.
- Chaque poste expose : mission (référence fictive + titre), responsable, état, dernière mise à jour, blocage (cause) et échange associé.
- Une donnée absente ou périmée est **affichée comme telle** (« non renseignée », « aucun échange associé », « horodatage fictif ») : aucune activité n'est inventée.
- Aucun envoi : le fil de GONA est en lecture seule et le dit.

## Données fictives (`atelier_sunset3d.py`)

- `GET /api/atelier/sunset3d/demo` : réponse stable, horloge fictive fixe, sans accès à la base Kanban ni aux processus (route servie avant le contrôle du banc).
- Postes : réception, poste production (mission bloquée, cause explicite, échange de deux messages), second poste production (en cours, avancement déclaré), local technique (dernière mise à jour inconnue, aucun échange associé).
- GONA : fil de conversation fictif, `envoi: false`.
- Aucun chemin, aucune URL, aucun courriel, aucun secret dans la réponse.

## Repli et compatibilité

- WebGL absent ou module Three.js en échec → redirection vers `/atelier?vue=sunset&monde=demo` (vue légère actuelle).
- `server.py` : `send_atelier_page` accepte `vue=sunset3d` ; liste blanche statique : `/sunset3d.js`, `/sunset3d.css`, `/vendor/three.module.min.js` ; `/api/version` inclut `sunset3d.html`, `sunset3d.js`, `sunset3d.css`.
- Fichiers de la vue actuelle (`sunset.*`, `atelier.*`, `app.js`) non modifiés.

## Three.js

- Vendorisé : `web/vendor/three.module.min.js` (three 0.170.0, licence MIT, `web/vendor/three.LICENSE.txt`), servi en local par le serveur, aucune ressource externe (CSP `'self'`).

## Limites connues de la V1

- Volumes gris uniquement : aucun habillage, texture ni GLB.
- Données fictives uniquement : aucune connexion Hermès/Kanban réelle.
- GONA = mannequin provisoire explicitement signalé, pas le personnage final.
- Cadences mesurées seulement en rendu logiciel (Chrome headless, SwiftShader) : pas une mesure d'appareil.
- Pas de test sur appareil pliable physique ; émulation de fenêtre.

## Tests

- `python3 -m unittest tests.test_atelier_sunset3d` : contrat de la démo fictive, routes, repli de routage, vue par défaut inchangée.
- `node tests/e2e/sunset3d_parcours.mjs` (banc sandbox) : parcours complet bureau 1440×900 et pliable 390×844, sélection, retour, fil GONA sans envoi, repli sans WebGL.
- `node --check` sur les nouveaux scripts, `git diff --check`.
