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
- Postes : réception, poste production (mission bloquée, cause explicite, échange de deux messages), deux postes en cours (avancement déclaré), poste terminé (résultat fictif), local technique (dernière mise à jour inconnue, aucun échange associé).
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
- Rendu logiciel sous Chrome headless avec SwiftShader.
- Pas de test sur appareil pliable physique ; émulation de fenêtre.

## Tests

- `python3 -m unittest tests.test_atelier_sunset3d` : contrat de la démo fictive, routes, repli de routage, vue par défaut inchangée.
- `BASE=http://127.0.0.1:18745 TOKEN=sandbox-token node tests/e2e/sunset3d_parcours.mjs captures --temps-reel` (banc synthétique démarré comme dans `tests/e2e/atelier_sunset_defaut.mjs`, port 18745) : parcours complet bureau 1440×900 et pliable 390×844 et 717×512, sélection, retour, fil GONA sans envoi, API indisponible et repli sans WebGL. Sans l’option `--temps-reel`, la recette avance uniquement par positions déterministes.
- `node --check` sur les nouveaux scripts, `git diff --check`.


## Contrôle de la prise

Dans la page 3D prête (`data-pret="1"`), `window.__sunset3d.allerA(secondes)` fige la prise entre 0 et 20 s. `etat()` renvoie le temps, l’étape, la caméra, sa cible, les identifiants des postes, la sélection, la mission suivie, le panneau et le booléen de collision. La marche se superpose à l’orbite et à l’entrée. L’étape principale devient `agent` de 7 à 8 s. En cas de collision, `window.__sunset3d.detail` indique le premier échantillon fautif et l’obstacle. Les commandes `selectionner(id)`, `fermer()` et `rejouer()` reprennent les interactions de la page.

Les captures `porte` (5,6 s) et `porte-6.2` (6,2 s) encadrent le franchissement à 5,8 s. Depuis le patio, la caméra montre en biais les meneaux de 12 cm, l’imposte et les deux vantaux ouverts à 83°. Le verre de la baie a une opacité de 42 %. La bande claire de 25 cm marque le seuil. Le contrôle de collision vérifie tous les dixièmes de seconde une marge de 25 cm entre le corps de rayon 45 cm et les boîtes englobantes des vantaux, poignées comprises. À 7 s, la caméra est dans la salle (capture `entree`).

De 10,8 à 12 s, le gros plan `mission` garde l’agent au bord gauche et dégage l’écran à côté du volet ou au-dessus sur le pliable.

Le plan du poste 1 reste fixe de 8 à 10 s. La caméra avance ensuite vers l’écran, puis revient de 12 à 13 s au cadrage exact du poste, maintenu jusqu’à 14 s. De 15,5 à 17 s, GONA fait face à la caméra près de l’escalier.

Retour, × et Échap ferment le volet en conservant la sélection et le bandeau « Mission suivie ». La fiche et le fil rendent le cadrage précédent. La liste laisse le cadrage inchangé. Rejouer ou revenir avant 8 s efface la sélection.
