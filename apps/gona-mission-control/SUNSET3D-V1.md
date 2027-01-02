# Sunset Headquarters — V1 jouable Three.js (volumes gris)

Issue publique #328. Cette fiche décrit le comportement de la version, sans attester d’un déploiement.

## Accès

- Le bouton **Sunset** ouvre directement la villa 3D de production dans Mission Control à l’adresse `/atelier?monde=reel&vue=sunset3d`. Même sans `monde`, `/atelier?vue=sunset3d` utilise la source réelle authentifiée.
- **Vue légère** ouvre `/atelier?vue=sunset&monde=reel` avec le tableau courant. On peut aussi utiliser `/?atelier=legere`. Rouvrir Sunset conserve cette vue. Depuis **Ancienne vue** (`/?atelier=classique`), Sunset ramène à la 3D.
- Sélectionner GONA sur la mezzanine ou dans **Liste** ouvre son panneau. La directrice se tourne vers la caméra et salue de la main gauche. En mouvement réduit, elle prend directement la pose.
- Repli : si WebGL est absent (ou si le module Three.js ne se charge pas), la page redirige vers la vue légère en conservant le mode demandé et le tableau en réel.

## Périmètre V1

1. Villa en L autour d'un patio (volumes gris, aucune texture) : réception à gauche au premier plan, axe piéton dégagé, quatre postes en deux îlots au centre, local technique vitré en retrait à droite, escalier au fond vers la mezzanine et le bureau de GONA.
2. Démarrage manuel stable, en vue d’ensemble sur bureau et près de l’entrée jusqu’à 660 px. Le bouton `Ensemble` recadre uniquement la caméra. Le panneau, la sélection, la mission suivie et l’historique sont conservés. Une ouverture depuis ce cadrage permet d’y revenir avec Retour, × ou Échap. Rejouer lance le parcours déterministe en une prise (~20 s), étiquettes masquées :
   vue d'ensemble → orbite partielle → entrée dans la salle → un agent rétro traverse la porte vitrée sans traverser le mobilier → la caméra le suit jusqu'au Poste 1 → visite du poste → GONA sur la mezzanine se tourne et ouvre son panneau de conversation → retour au cadrage de la villa. **Le parcours est une visite guidée, pas une activité** : il ne déclare aucun agent au travail. Le bandeau dit « Visite guidée · Poste 1 · libre » quand aucun poste n’est occupé, ou « Visite guidée · Poste 1 · <titre> » quand une mission réelle s’y trouve. L’étape mission montre la fiche réelle du Poste 1 : « Poste libre · aucun agent ne travaille à ce poste dans cet instantané » s’il est vide, sinon la mission du poste. Pendant toute la visite, la mission suivie n’est jamais modifiée : le bandeau et le volet affichent la cible de visite (`refVue`), distincte de la mission de travail (`suivi`).
3. Boutons : `Rejouer`, `Liste` (six postes, Agent et GONA, accessibles aussi par Entrée ou Espace), `Vue légère` (repli), `Retour` / `Échap` (remonter d'un niveau).
4. En démo, À toi, Blocages et Résultats cadrent la réception, le poste 1 et le poste 3. Production liste les deux missions en cours. Le résumé ouvre la fiche indiquée. **Blocage prioritaire** désigne le premier poste bloqué dans l’ordre réception, postes 1 à 4, local technique. Sans blocage, **Mission suivie** désigne la mission suivie, sinon **Mission en cours** présente la première mission en cours ou, à défaut, la première mission renseignée. Sans référence de mission, le résumé est masqué.
5. Glisser pour tourner et changer de hauteur, pincer ou utiliser la molette pour zoomer. Le premier volume opaque rencontré intercepte le survol et la sélection. Les vitrages laissent passer le rayon. Un clic ou un toucher sur l’agent ouvre le panneau « Agent rétro · Production » : il dit la visite guidée, l’état réel du Poste 1 (libre ou mission) et l’activité réellement en cours (poste et mission), ou « Tableau vide : aucune mission dans l’instantané ». Le bouton « Suivre la visite jusqu’au Poste 1 » mène au Poste 1 par le même trajet. GONA ouvre son fil à la demande.

## Critère métier non négociable

- Hermès/Kanban reste la référence. Seule l’URL explicite `/atelier?vue=sunset3d&monde=demo` active la démo pour les tests et la prévisualisation. Elle ne lit aucune donnée réelle.
- Chaque poste expose : mission (référence et titre), responsable, état, dernière mise à jour, blocage (cause) et échange associé.
- Une donnée absente ou périmée est **affichée comme telle** (« non renseignée », « aucun échange associé », « horodatage fictif ») : aucune activité n'est inventée.
- La page 3D ne comporte aucun champ de saisie et n’envoie aucun message de conversation. En démo, le fil fictif est en lecture seule.

## Chemin Réel

Le tableau par défaut est `gona`. Le paramètre `board=default` sélectionne l’autre tableau. Sans session Mission Control, l’API refuse la lecture. Le lien **Réel** de la démo conserve le tableau. La vue réelle ne propose aucun lien vers la démo.

`GET /api/atelier/sunset3d/reel?board=gona` traduit à l’ouverture le même instantané expurgé que la vue légère. La réponse indique `monde: "reel"` et `fictif: false`. Elle exclut l’identité du lecteur, les pièces jointes et le journal brut. Seuls les quatre derniers libellés du journal apparaissent dans l’échange associé. Aucune commande, écriture Kanban ou publication de données réelles. La source conserve `gona.fil: []` et `gona.envoi: false`. La source ne fournit ni détail ni action de blocage.

Les compteurs, les postes et les filtres lisent le même état, `_mission()` : `bloque` prioritaire pour une tâche bloquée en production ou reportée, sinon la zone. Les quatre compteurs (À toi, Blocages, Résultats, Production) comptent donc exactement les tâches de l’instantané — postes et hors scène compris — que leurs filtres listent : une tâche bloquée en production compte en Blocages et n’apparaît jamais en Production. Chaque carte apparaît au plus une fois. La réception (Reçu), le blocage (poste 1), le résultat (poste 3), la production (poste 2) et le local technique (exception ou report) prennent chacun la première carte disponible correspondante, dans cet ordre. Le poste 4 accueille la première autre carte ouverte non terminée. Les postes vides indiquent « Libre ».

Les tâches de l’instantané qui n’occupent aucun poste sont exposées dans `hors_scene` (référence, titre, état, code d’état, responsable) et consultables : la **Liste** affiche « Hors scène · N » suivi de chaque dossier, et chaque liste filtrée ajoute « Hors scène correspondants · n ». Les compteurs restent la somme des postes et des dossiers hors scène. Production liste les dossiers en cours (postes puis hors scène). À toi, Blocages et Résultats ouvrent directement la fiche si un seul dossier correspond et qu’il est sur un poste. Si plusieurs correspondent, la liste filtrée indique leur nombre (« N blocages · 1 sur un poste + 1 hors scène · choisissez un dossier ») et permet de choisir un poste. Si aucun ne correspond, la liste complète explique cette absence.

**Identité d’une mission.** Le suivi et l’historique portent la **référence de la mission**, jamais le numéro du poste qui l’héberge. Un dossier hors scène s’ouvre par sa référence depuis la liste (« Hors scène · N »). Si la mission suivie change de poste, la fiche la retrouve sur son nouveau poste. Si elle passe hors scène, la fiche, le bandeau « Mission suivie » et le résumé l’indiquent explicitement (« Hors scène · référence », « Mission suivie · <titre> · hors scène ») ; si elle disparaît de l’instantané, la fiche dit « Mission absente de l’instantané » et rappelle son dernier titre. **Retour** revient à la mission A par sa référence : jamais à la mission qui occupe désormais le même poste. Quand la mission n’occupe plus de poste, la cadence reprend la vue d’ensemble, sans surbrillance.

L’en-tête affiche la fraîcheur de l’instantané : « Source réelle · lecture seule · instantané HH:MM:SS ». L’instantané est relu toutes les 20 secondes (onglet visible) et au retour sur l’onglet ; `window.__sunset3d.actualiser()` force une relecture. Quand le contenu change, les compteurs, le résumé et le panneau ouvert sont actualisés sans changer la sélection ; si la mission suivie a changé de poste (par exemple passée à Terminé), elle est retrouvée par sa référence et reste suivie. Le rendu ne bouge pas quand rien n’a changé.

**Après un premier chargement réussi, une relecture en échec ne remplace pas l’instantané.** Le dernier instantané valide reste consultable et il est signalé comme périmé : l’en-tête devient rose « Source réelle · lecture seule · données périmées · dernier succès HH:MM:SS » (heure du dernier instantané chargé), le message de bas de scène dit « Données périmées : dernier succès à HH:MM:SS. Relance toutes les 20 s, ou bouton Réessayer. », et le bouton **Réessayer** de l’en-tête redevient visible. La reprise automatique continue (minuteur 20 s et retour sur l’onglet), la relance manuelle passe par le même bouton ; dès qu’une réponse valide arrive, l’alerte disparaît et l’en-tête reprend « instantané HH:MM:SS ». Aucun passage en démo : `monde` reste `reel`, `fictif` reste `false`, `etat().perime` vaut `true` pendant la perte de fraîcheur et `etat().dernierSucces` donne l’heure du dernier succès. Une requête bloquée est abandonnée au bout de 12 s pour laisser la relance suivante s’exécuter.

Si la **première** lecture échoue ou si la réponse est invalide, la villa grise reste accessible. Le statut « Source réelle indisponible » invite à réessayer ou à ouvrir la vue légère ; un bouton **Réessayer** dans l’en-tête relance le chargement réel (`window.__sunset3d.reessayer()`), et la reprise automatique (20 s, retour sur l’onglet) réessaie de la même façon. Les compteurs affichent « – », le résumé disparaît et les six postes indiquent « Donnée indisponible » dans la liste et les fiches. Aucun appel à la démo. `etat()` conserve `monde: 'reel'` et `fictif: false`, avec `indisponible: true` pendant la panne et `false` en fonctionnement normal. Une source réelle vide (réponse valide, aucune tâche) n’est pas une panne : l’en-tête affiche « Source réelle · aucune tâche · instantané HH:MM:SS », les compteurs 0, les postes « Libre » et la liste explique « Source réelle vide ».

En réel, **Parler à GONA** demande au parent de même origine d’ouvrir la conversation Mission Control par `postMessage` (`source: 'gona-atelier'`, `type: 'conversation:ouvrir'`). La fermeture du calque conserve le cadrage et la sélection. Hors iframe, une indication renvoie vers l’onglet Atelier.

## Données fictives (`atelier_sunset3d.py`)

- `GET /api/atelier/sunset3d/demo` : réponse stable, horloge fictive fixe, sans accès à la base Kanban ni aux processus (route servie avant le contrôle du banc).
- Postes : réception, poste production (mission bloquée, cause explicite, échange de deux messages), deux postes en cours (avancement déclaré), poste terminé (résultat fictif), local technique (dernière mise à jour inconnue, aucun échange associé).
- Au poste 1, `mission.blocage` distingue désormais `categorie` (technique), `cause` (Pièce jointe absente), `detail` (explication métier) et `action` (suite proposée). Sans détail, la fiche indique « Cause détaillée indisponible ». Sans action, elle omet cette ligne. Les clés de mission et les compteurs restent identiques.
- GONA : fil de conversation fictif, `envoi: false`.
- Aucun chemin, aucune URL, aucun courriel, aucun secret dans la réponse.

## Repli et compatibilité

- WebGL absent ou module Three.js en échec → redirection vers `/atelier?vue=sunset&monde=demo` ou `/atelier?vue=sunset&monde=reel&board=…`.
- `server.py` : `send_atelier_page` accepte `vue=sunset3d` ; liste blanche statique : `/sunset3d.js`, `/sunset3d.css`, `/sunset3d-panorama.js`, `/vendor/three.module.min.js` ; `/api/version` inclut `sunset3d.html`, `sunset3d.js`, `sunset3d.css`, `sunset3d-panorama.js`.
- Les vues légère et classique conservent leurs fichiers et leurs routes.

## Atelier et personnages 3D

Le comptoir en L marque l’accueil. Les deux îlots décalés se reconnaissent à leurs écrans sombres légèrement lumineux, aux rangées de touches et aux caissons à tiroirs. Sur mobile, Ensemble montre la villa entière depuis le cadrage initial rapproché.

L’agent est un terminal CRT de 1,11 m de haut sur 58 cm de large (424 triangles). Un caisson bas et une colonne portent le moniteur à cadre clair et le clavier incliné. De 2 à 8 s, les quatre roulettes tournent selon la distance parcourue divisée par leur rayon de 8,5 cm. Elles restent immobiles aux deux extrémités du parcours. Toutes les pièces sélectionnent l’agent sans créer d’obstacle.

Au repos sur la mezzanine, GONA est tournée de trois quarts, à 45° de la direction de la caméra d’ensemble. Elle fait face à la caméra du fil et du plan guidé, puis reprend sa pose de repos.

GONA porte une veste grise à revers blancs et des bottines sombres. Son carré asymétrique, sa barrette et ses yeux prisme corail, or et cyan la distinguent des agents CRT sur roulettes. Le bassin, le torse, le cou, la tête et les membres sont articulés. La main droite reste sur la hanche et les pieds restent fixes pendant le salut. En démo et en réel, `gona.role` vaut `Direction · directrice 3D originale`.

**Licence** — GONA 3D (dérivée du SVG interne `web/sunset-gona.svg`) et le terminal CRT sont des créations originales ARPAGONA. La géométrie et les matériaux sont écrits dans `web/sunset3d.js`, sans asset externe. Three.js reste vendorisé 0.170.0 (MIT, `web/vendor/three.LICENSE.txt`).

## Panorama côtier et cycle horaire local

Le fond de la villa est un panorama côtier rétro Miami en Three.js (`web/sunset3d-panorama.js`), repris du panorama peint de la vue légère : mêmes palettes de ciel et de mer pour l’original matin, soir et nuit (`sunset-scene.js`), plus une ambiance « jour » ajoutée pour couvrir les quatre moments (matin 5 h 30–10 h, jour 10 h–17 h, coucher 17 h–21 h, nuit 21 h–5 h 30). Il suit **l’heure locale du navigateur** (`Date`) sans recharger, par interpolation lissée entre repères horaires (fondu sur 1,2 h à 2,4 h). L’heure de l’instantané (`temps`) reste affichée séparément dans l’en-tête ; le panorama ne la lit pas.

Composition visible en orbite, avec parallaxe naturelle : dôme de ciel dégradé (noyau et halo autour de l’astre, étoiles la nuit), disque solaire ou croissant de lune à 88 m devant la caméra, douze nuages dérivants, trois anneaux de skyline à 56, 74 et 90 m percés d’un creux dans l’axe de l’astre pour le laisser paraître, mer à rides horizontales animées et colonne de reflet alignée sur l’astre, dix palmiers en silhouette autour de la villa. L’éclairage de la villa (soleil directionnel et lumière d’appui) suit la palette : les écrans et les volumes restent lisibles de nuit. Aucun objet du panorama n’intercepte le survol ni la sélection. Tout est peint par code (canvas et shaders), sans image ni asset tiers : création originale ARPAGONA, même licence que le reste.

Performance : boucle de rendu à 30 i/s au plus, coupée quand l’onglet est caché ; les ombres ne sont recalculées que lorsqu’un personnage se déplace ; en mouvement réduit, pas de boucle (rafraîchissement toutes les 20 s et au retour sur l’onglet). Contrôle : `window.__sunset3d.panorama.etat()` (heure, période, palettes, plans), `figer(heure)` pour imposer une heure de 0 à 24 (`figer(null)` rend la main à l’heure locale), `projeter(azimut)` pour la parallaxe. Repli sans WebGL inchangé : vue légère.

## Identité de l’espace (revue REVUE-02 §3)

Le gel esthétique est levé pour l’identité proposée par la revue (`web/sunset3d.js`, section « Identité de l’espace »). Tout est peint par code, sans image ni asset tiers ; la géométrie et les couleurs sont originales ARPAGONA.

- **Accueil ambre** : comptoir courbe (secteur arrondi tourné vers l’entrée), rampe émissive ambre sous le plateau et au socle, lampe chaude au-dessus du comptoir. Le retour droit d’origine est conservé.
- **Production cyan** : chaque plateau porte un liseré cyan ; deux lampes cyan éclairent les deux îlots ; les quatre écrans de poste sont cyan ; les armoires du local technique portent deux rangées de LED cyan. L’état réel reste porté par la fiche et le contour (survol, sélection), jamais par la couleur seule.
- **Mezzanine** : bureau panoramique courbe tourné vers la salle, rampe ambre sous le bureau et au pied du garde-corps, lampe dorée. GONA reste la silhouette féminine originale en volume, devant la mer.
- **Soleil rasant, ombres de palmes et reflets** : une lumière chaude rasante vient du patio (sans ombre portée, carte d’ombres stable) ; deux nappes d’ombres de palmes au sol (patio et salle), deux voiles sur les vitres fixes ; six reflets additifs sur les vitres fixes de la baie et un sur le bassin du patio. La palette du panorama (`SunsetPanorama.atmosphere(heure)`) pilote la rasance : lumière et ombres fortes au coucher, faibles le jour, éteintes la nuit ; les reflets restent sobres la nuit.
- **Couleurs d’alerte** : les couleurs d’alerte de l’interface (bandeau périmé, bordure et compteur de blocage) sont inchangées ; contraste du bandeau périmé ≥ 4,5 vérifié par la recette.
- **Résultat confirmé** : l’état antérieur est tenu **par référence**, sur les postes et hors scène (une même mission garde son état quand elle change d’emplacement). L’écran du poste concerné s’allume 2,1 s puis s’éteint uniquement sur une **transition documentée vers « terminé »** d’une même référence. Sans état antérieur fiable (premier chargement, reprise sans référence antérieure), aucun éclat. Une permutation entre postes et hors scène, un rafraîchissement identique ou une autre actualisation n’allument rien. En mouvement réduit, l’éclat est fixe sans animation (2,5 s).
- **Aucun mouvement décoratif** : les repères d’identité sont fixes ; seuls le panorama (vagues, nuages) et l’éclat d’un résultat confirmé bougent.
- **Mouvement réduit** : pas de boucle d’animation (rafraîchissement 20 s et retour sur l’onglet) ; l’éclat d’un résultat confirmé est fixe.
- Contrôle : `window.__sunset3d.identite.etat()` (courbe, rampes, lampes, plans d’ombres et de reflets, opacités, soleil rasant, palette) ; `window.__sunset3d.identite.allumer('poste-3')` rejoue l’éclat d’un poste qui a un écran ; `etat().allumage` vaut `{poste, fixe}` pendant l’éclat, sinon `null`.

## Three.js

- Vendorisé : `web/vendor/three.module.min.js` (three 0.170.0, licence MIT, `web/vendor/three.LICENSE.txt`), servi en local par le serveur, aucune ressource externe (CSP `'self'`).

## Limites connues de la V1

- Villa en volumes gris, sans texture ni GLB.
- Actualisation automatique toutes les 20 s au plus (onglet visible) et au retour sur l’onglet ; au-delà, la fraîcheur affichée dit l’âge de l’instantané.
- Rendu logiciel sous Chrome headless avec SwiftShader.

## Agents réellement actifs

- Source : exécutions `running` dont le worker vit encore et dont le dernier battement a moins de 180 s, plus les Codex CLI vivants. Un tableau par exécution active distincte, jamais par tâche : aucune activité n’est inventée.
- Le modèle affiché est le modèle court **observé** (`session_model_usage` avec `task` vide et `api_call_count > 0`, hors vision et compression). Le modèle demandé est exposé à part et n’est jamais présenté comme observé ; sans preuve, le terminal affiche « Modèle non observé ».
- Liaison à un poste uniquement par référence de mission vérifiée dans l’instantané ; sinon le tableau reste au centre, sans attribution, et nomme l’agent (« Astra », « Hermes », ou le modèle observé).
- Bulle au-dessus de chaque agent : pourcentage des étapes validées du plan publié (`MC_PLAN_V1`) et titre court lisible. Clic sur la bulle ou sur l’agent : fiche complète avec le titre entier, la mission, la dernière activité vérifiée et le blocage éventuel. Progression inconnue : l’état ou « — », jamais 0 %.
- Placement des bulles : de bas en haut, montée par pas de 12 px pour ne jamais recouvrir un poste, GONA, ni une autre bulle ; si le plafond est atteint, décalage latéral. Une bulle masquée par un meuble n’est pas affichée.
- Actualisation : flux d’événements du board (`/api/atelier/sunset3d/events`), anti-rebond 250 ms, repli toutes les 3 s, repli serein 15 s, relance du flux 30 s, péremption 30 s. Délais mesurés : apparition 1,2 s, disparition 1,3 s.
- Trois états distincts, jamais confondus (rien n’est dit avant la première lecture) : **activité confirmée** (dernière lecture valide de moins de 30 s), **état inconnu** (« Activité non vérifiée · dernière observation HH:MM:SS · état inconnu » ; une panne ou une péremption n’est jamais une fin) et **fin confirmée** (lecture valide et exhaustive sans l’agent). Un agent absent des 8 affichés alors que la liste est tronquée (`tronque > 0`) est dit « Hors des 8 affichés · état à confirmer », jamais « Agent inactif ».
- Les quatre surfaces — en-tête `#actifs`, Liste, Production et fiche agent — suivent ensemble chaque changement de validité, sans rechargement. Un redessin de la même vue garde le focus clavier et la position de défilement du volet.
- Blocage : il reste lisible à côté du pourcentage (bulle « 67 % · Bloqué », fiche « Progression réelle · 67 % des étapes validées (10/15) · ⚠ Blocage · … » — le contrat de plan borne les étapes à 16).
- Débordement : 8 agents affichés au plus, ceux liés à un poste d’abord, puis activité décroissante ; l’interface annonce « + N non affichés ».
- Route dédiée : `GET /api/atelier/sunset3d/agents?monde=demo|reel`. En démo, trois agents fictifs (`démo/`), dont un sans attribution. `ATELIER_PROC_ROOT` ne sert qu’aux bancs (faux `/proc`).
- Pas de test sur appareil pliable physique ; émulation de fenêtre.

## Tests

- `node tests/e2e/sunset3d_reel.mjs` lance un banc synthétique jetable sur le port 18746 et Chrome sur 19456 et 19457. Il couvre le réel par défaut, la démo explicite, le bouton hors iframe, l’erreur 503 (avec bouton Réessayer), la réponse 200 hors contrat et le repli réel sans WebGL.
- `node tests/e2e/sunset3d_revue2.mjs captures` : banc jetable sur le port 18749 avec 8 tâches (1 bloquée, 2 hors scène). Vérifie compteurs = postes + hors scène, liste hors scène, filtre Blocages, transition vers Terminé qui actualise fiche, résumé et compteurs sans perdre la mission suivie, panne + Réessayer, source vide distincte de la panne, bureau et mobile.
- `node tests/e2e/sunset3d_revue3.mjs captures` : banc jetable sur le port 18751. Vérifie la reprise après panne (valide → 503 → 503 → valide sans recharger : « données périmées », heure du dernier succès, bouton Réessayer, reprise par le bouton, par le retour d’onglet et par le minuteur de 20 s, aucun appel démo, bureau et mobile), l’identité de la mission suivie par sa référence (A ouverte → GONA → actualisation avec A hors scène et B au même poste → Retour : A hors scène, jamais B ; puis A retirée du tableau : « absente de l’instantané » ; un hors scène de la liste s’ouvre par sa référence), et le parcours réel (une seule mission au poste 2 : « Visite guidée · Poste 1 · libre », fiche « Poste libre », panneau agent avec l’activité réelle, puis tableau vide).
- `python3 -m unittest tests.test_atelier_sunset3d tests.test_atelier_sunset tests.test_atelier` vérifie les contrats, les routes et l’entrée 3D.
- Sur le banc synthétique décrit ci-dessous, `atelier_sunset_defaut.mjs` vérifie les trois vues et le rechargement. `atelier_chat_superposition.mjs` vérifie le clic sur GONA, les contrôles d’origine et la conservation de la scène sur bureau et mobile.
- `BASE=http://127.0.0.1:18745 TOKEN=sandbox-token node tests/e2e/sunset3d_parcours.mjs captures --temps-reel` (banc synthétique démarré comme dans `tests/e2e/atelier_sunset_defaut.mjs`, port 18745) : parcours complet bureau 1440×900 et pliable 390×844 et 717×512, sélection, retour, fil GONA sans envoi, API indisponible et repli sans WebGL. Sans l’option `--temps-reel`, la recette avance uniquement par positions déterministes.
- `BASE=http://127.0.0.1:18745 TOKEN=sandbox-token node tests/e2e/sunset3d_manuel.mjs captures` utilise le même banc et pilote la souris, le clavier et le tactile émulé par CDP. La recette vérifie le geste direct sur GONA et le retour au poste 4 après Ensemble. Le navigateur intercepte les variantes sans détail ni action, sans blocage, avec deux blocages, avec un blocage au poste 2 et sans mission.
- `BASE=http://127.0.0.1:<port> TOKEN=sandbox-token node tests/e2e/sunset3d_panorama.mjs captures` (banc synthétique, démo explicite) : heure locale réelle, quatre heures simulées, transition continue jour→coucher, animation à heure figée, parallaxe des trois plans, orbite à hauteur d’homme, interactions préservées, bureau 1440×900 et mobile 390×844.
- `node tests/e2e/sunset3d_identite.mjs captures` : banc autonome (base et Chrome jetables) — structure de l’identité, rasance pilotée par la palette (coucher, jour, nuit), agent et GONA toujours cliquables, couleurs d’alerte lisibles (contraste ≥ 4,5), aucun éclat au repos, mouvement réduit (éclat fixe puis extinction), résultat confirmé sur données réelles simulées (le poste 3 s’allume, puis plus aucun éclat sans nouveau résultat), éclat sur transition documentée (zéro éclat sur permutation T/D entre poste et hors scène, premier chargement, reprise sans référence antérieure ; un seul éclat sur A en cours → A terminée, aucun au rafraîchissement identique), bureau 1440×900 et mobile 390×844, captures.
- `node tests/e2e/sunset3d_actifs.mjs captures` : banc jetable sur le port 18747 et Chrome 19461 (faux `/proc` pour les Codex CLI). Couvre la démo (3 agents, bulles sans chevauchement, postes toujours cliquables, fiche et retour), le réel (première lecture en échec → succès, apparition mesurée 1,2 s, changement de titre, occlusion derrière un meuble, fin d’exécution mesurée 1,3 s, deux exécutions simultanées, Codex CLI sans attribution, panne du flux + péremption 30 s + reprise avec les quatre surfaces vérifiées sans rechargement et focus/défilement conservés, fin confirmée exhaustive, débordement 10 → 8 + « + 2 », va-et-vient d’un agent hors des 8 affichés puis de retour, blocage + 10/15 montré à côté de 67 %), bureau 1440×900 et mobile 390×844, captures.
- `node --check` sur les nouveaux scripts, `git diff --check`.


## Contrôle de la prise

Dans la page 3D prête (`data-pret="1"`), `window.__sunset3d.allerA(secondes)` fige la prise entre 0 et 20 s. `etat()` renvoie le temps, l’étape, la caméra, sa cible, les identifiants des postes, la sélection, la mission suivie, le panneau et le booléen de collision. La marche se superpose à l’orbite et à l’entrée. L’étape principale devient `agent` de 7 à 8 s. En cas de collision, `window.__sunset3d.detail` indique le premier échantillon fautif et l’obstacle. Les commandes `selectionner(id)`, `fermer()` et `rejouer()` reprennent les interactions de la page.

Chaque vitrage fixe de la baie porte une traverse à 2,25 m ; la porte centrale reste libre. Quand une fiche de poste est ouverte, un rayon vise le centre de sa dalle à chaque rendu. Si la traverse ou le linteau est le premier volume opaque rencontré, il disparaît du rendu et des tests de pointage. Le verre laisse passer le rayon. Le masquage est recalculé après tout changement de cadrage ou de sélection et cesse à la fermeture de la fiche. `etat().masque` liste les éléments cachés (`traverse` ou `linteau`) et `etat().traverseVisible` indique la visibilité de la traverse. La recette manuelle vérifie les postes 3 et 4 depuis Liste et le rétablissement après fermeture.

Les captures `porte` (5,6 s) et `porte-6.2` (6,2 s) encadrent le franchissement à 5,8 s. Depuis le patio, la caméra montre en biais les meneaux de 12 cm, l’imposte et les deux vantaux ouverts à 83°. Le verre de la baie a une opacité de 42 %. La bande claire de 25 cm marque le seuil. Le contrôle de collision vérifie tous les dixièmes de seconde une marge de 25 cm entre le corps de rayon 45 cm et les boîtes englobantes des vantaux, poignées comprises. À 7 s, la caméra est dans la salle (capture `entree`).

De 10,8 à 12 s, le gros plan `mission` garde l’agent au bord gauche et dégage l’écran à côté du volet ou au-dessus sur le pliable.

Le plan du poste 1 reste fixe de 8 à 10 s. La caméra avance ensuite vers l’écran, puis revient de 12 à 13 s au cadrage exact du poste, maintenu jusqu’à 14 s. De 15,5 à 17 s, GONA fait face à la caméra près de l’escalier.

Retour, × et Échap restaurent le cadrage, le panneau et la sélection précédents. La liste sert de raccourci. Choisir GONA depuis la liste ouverte sur une mission permet de revenir directement à cette mission. Pendant une visite, la mission de travail reste celle du travail : le fil, la fiche et le bandeau ne la remplacent jamais.

Trois notions séparées : la **mission de travail** (`suivi`, par référence), la **cible de visite** (`refVue`, Rejouer) et le **point de retour** (`historique`). Rejouer met le contexte de travail de côté sans le modifier ; à la fin des 20 s, sur Retour ou sur Échap (interruption à 3 s comme à 9 s), le contexte revient par référence : même mission suivie, même fiche, même cadrage, même position de lecture (`scrollTop`). Le point de retour d’avant la visite est intact.

Quand l’instantané déplace la mission ouverte (autre poste), la fiche suit sans clic : la caméra se recadre sur le nouveau poste, la surbrillance change, le volet est redessiné une fois. Si la mission quitte la scène, la fiche passe en « Hors scène » et la caméra revient au plan large ; elle revient : recadrage. Si seul un autre dossier change, aucun recadrage : défilement et focus sont conservés. En paysage, volet ouvert, la projection réserve la place du volet (y compris sur Ensemble) : le local technique reste cliquable en 844 × 390.

`Ensemble` recadre seul : la fiche, la mission suivie et l’historique restent en place ; `Rejouer` est une visite qui rend le contexte de travail à sa sortie. Le résumé du pied de page est nommé : `Blocage prioritaire` s’il existe un poste bloqué (le résumé montre le premier et le clic ouvre sa fiche), sinon `Mission suivie` pour la mission en cours de consultation, sinon `Mission en cours` pour le premier poste en production, et il est masqué si la source ne renvoie aucun poste. Les quatre compteurs ouvrent la Liste filtrée dès que plusieurs postes correspondent (explication « N blocages · choisissez un dossier ») ou quand le compteur de la source dépasse le nombre de postes affichés ; un seul poste correspondant l’ouvre directement, aucun affiche l’explication vide.

Pour les tests, `etat()` distingue le mode (`manuel`, `guide`, `suivi`), la sélection, la mission suivie (référence), `suiviTitre`, la visite guidée en cours (`visite`), la référence affichée par le volet (`refVue`), la visite active (`visiteActive`), la taille du point de retour (`historique`), `perime` et `dernierSucces`. `ecran(id)` projette un point de la cible en coordonnées client, `visible(id)` vérifie si le rayon atteint cette cible à cet endroit et `surbrillance(id)` renvoie la couleur d’émission de chaque pièce du poste.
