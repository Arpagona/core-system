# Conventions graphiques de l’Atelier

GONA est un personnage féminin humain original, en noir et blanc et en vue isométrique. La scène peint sa source éditable `web/gona-source.svg`. Elle reste en Production. Sa plaque ambre porte le nom **GONA**. Elle reste visible au repos et sans flux, en réel comme en démo. Elle ne prend jamais la forme d’un ordinateur. Elle fait partie du décor et ne compte pas parmi les agents.

Un clic ou un toucher sur GONA ouvre la vue « Conversation » de Mission Control au-dessus de la scène. Son unique nœud `#view-chat` passe dans le calque `#atelier-chat`, au-dessus de l’iframe. La croix, Échap ou le retour Android le remettent dans son emplacement initial. La session, le brouillon, le fil et la réponse en cours sont conservés, ainsi que le cadrage de la scène. Échap ferme d’abord le menu des commandes. Ouvert seul, l’Atelier affiche un message.

Mission Control accepte `{source: "gona-atelier", type: "conversation:ouvrir"}` uniquement dans l’onglet Atelier, à la même origine et depuis la fenêtre de `#atelier-frame`. Il indique à cette fenêtre l’ouverture et la fermeture par `{source: "gona-mc", type: "conversation:etat", ouvert: true | false}`, à destination de sa propre origine.

Chaque pièce possède une étagère. Son compteur indique le nombre exact de dossiers de la pièce, y compris ceux en transit. Un dossier non porté reste dans son étagère. Un dossier porté suit son worker. Un clic sur l’étagère ouvre la liste complète et donne accès aux fiches.

Les workers sont des ordinateurs rétro affinés à écran CRT (48 × 44). Ils gardent une large zone cliquable et le nom court du modèle. Le worker **astra cli** signale une exécution réelle de Codex CLI Astra, même hors Hermès. Le détecteur lit les processus du même utilisateur dans `/proc` et reconnaît `exec` ou `resume` avec le modèle explicite `gpt-6.3-astra`. Le texte d’une carte ne déclenche rien. Le lanceur et son enfant sont regroupés et une seule machine apparaît, même pour plusieurs exécutions.

La clé `HERMES_KANBAN_TASK` du processus ou de ses cinq premiers ancêtres permet de rattacher une mission au board consulté. Le panneau ne propose aucune commande. Dès la fin, l’erreur ou l’interruption du dernier processus, le prochain instantané retire le worker. L’onglet réel visible relit cet instantané toutes les 2,5 secondes. Aucun état de présence n’est enregistré.

La démo locale de relais s’active uniquement avec `?monde=demo&relais=1`. Elle affiche une simulation locale sans créer d’activité réelle.

## Flux court du terminal

L’Atelier et Sunset interrogent `GET /api/atelier/terminal?board=gona&curseur=0` avec la session humaine du propriétaire. La première lecture du fichier retient les 6 derniers événements au maximum. Chaque réponse livre au plus les 60 derniers événements dont l’`id` dépasse le curseur demandé.

Chaque événement contient exactement `id`, `cle`, `ts`, `genre` et `texte`. Sa `cle` doit correspondre à `run.cle`, la clé opaque de l’exécution. Le client ignore toute autre clé. Le champ `ts` vaut `null` pour les événements déjà présents à la première lecture, puis indique l’heure d’observation.

Le client réutilise le `curseur` reçu. Si `run.cle` change ou si le curseur recule, il vide le journal et reprend à zéro. En attente ou sans flux lisible, il efface les lignes affichées.

## Entrée Sunset et vue par défaut (01/01/2027)

L'entrée de la navigation principale qui ouvre L'Atelier est un bouton **Sunset** : dégradé orange vers rose, petit palmier et soleil couchant en SVG (même origine, pas d'image externe), texte sombre `#1f0a14` contrasté (≥ 6,4 sur les trois arrêts du dégradé), focus visible. Il remplace l'ancienne entrée « L'Atelier ». Un clic ouvre directement **Sunset Headquarters** en mode réel : l'iframe charge `/atelier?monde=reel&vue=sunset`, sans sélecteur intermédiaire.

L'ancienne vue n'est pas supprimée : le lien discret « Ancienne vue » de Sunset charge `/atelier?monde=reel` dans l'iframe, et un lien direct `/?atelier=classique` l'ouvre aussi. Un clic sur l'entrée Sunset depuis l'ancienne vue ramène Sunset ; sans paramètre, aucun autre chemin ne mène à l'ancienne vue. Le sélecteur à deux boutons n'existe plus.

Le serveur est inchangé : `/atelier?vue=sunset` sert toujours `sunset.html` et `/atelier` sert `atelier.html` quand on ouvre la page seule. Le lien direct `/?atelier=sunset` reste valable.

## Sunset 3D · appel et scène (02/01/2027)

L’entrée **Sunset** ouvre désormais `/atelier?monde=reel&vue=sunset3d`. La vue légère conserve `vue=sunset` et la vue classique reste accessible par `/?atelier=classique`.

### Contrat `sunset:voix`

L’iframe demande l’appel par `{type: "sunset:appeler"}`. Mission Control garde la maîtrise du micro, du son et du raccrochage. Il envoie à l’iframe, par `postMessage` vers `location.origin`, uniquement l’état nécessaire à la scène. Exemple pendant une lecture silencieuse du tour 3.

```json
{"type":"sunset:voix","appel":true,"etat":"reflexion","ouverture":0,"consultation":true,"tour":3,"seq":42}
```

La scène accepte uniquement les messages de `window.parent` de même origine. Aucun son, texte, nom d’outil ou identifiant de session ne traverse ce canal.

- `appel` est booléen. Les valeurs de `etat` sont `écoute`, `reflexion` et `parole`. La scène borne le nombre fini `ouverture` entre 0 et 1. La bouche reste fermée hors parole animée pendant un appel. Le micro seul ne l’anime jamais.
- `seq` est un entier sûr strictement croissant, y compris entre appels. La scène ignore doublons et retards.
- `tour` est un entier sûr local à la page, positif ou nul, qui ne peut pas reculer. Après raccrochage, seul un tour supérieur peut rouvrir l’appel. Le booléen `consultation` et `tour` vont ensemble. La scène accepte les anciens messages sans ces deux champs uniquement avant le premier message enrichi et sans déclencher de lecture.

Au début de l’appel, la caméra cadre GONA. Au raccrochage, la scène restaure le cadrage, le dossier suivi, le défilement et le focus. Une navigation volontaire pendant l’appel annule ce retour automatique.

### Consultation

Pour la demande vocale locale en cours, Live attend `writing`, puis un événement `tool` de mêmes `admission` et `generation`, sans contrôle en attente. Seuls `read_file`, `search`, `search_files`, `web_search`, `web_extract`, `session_search`, `memory_search` et `browser_snapshot` déclenchent la consultation. Le silence, l’attente et la réflexion seuls ne suffisent pas.

Le badge « Consultation » et la pose de lecture exigent un appel actif hors parole. La parole est prioritaire. Un autre outil du tour hors liste, `tool_done`, `delta`, `control`, `complete`, `error` ou `gap` coupe le signal, tout comme une interruption, un nouveau tour ou le raccrochage. Après une erreur ou une lacune du flux, il faut un nouveau `writing`.

### DOCK

Chaque îlot de travail offre deux voies. Un terminal rejoint une voie libre si la référence de sa mission correspond à celle du poste indiqué. Les autres restent en zone commune. Les places sont réservées par identifiant d’agent et restent stables quand la liste change d’ordre.

À l’arrivée, le petit PC avance puis branche sa prise. La liaison s’allume une fois le branchement terminé, pour un agent confirmé sans blocage. Un blocage coupe la liaison et affiche l’état bloqué. Si la liste est tronquée, périmée ou indisponible, les liaisons s’éteignent et les dalles indiquent un état inconnu. Les places restent réservées jusqu’à une observation complète confirmant la présence ou le départ. Au départ, la prise se rétracte et la voie se libère. En mouvement réduit, les transitions sont immédiates.

### Tests locaux

Depuis la racine de `cs`, avec Node.js 22.7 ou ultérieur pour la détection des modules ES, lancer les scénarios synthétiques de voix puis de scène et les tests Python de projection.

```sh
cd apps/gona-mission-control
node --test tests/sunset_voix.test.cjs
node --test tests/sunset_scene.test.mjs
python3 -B -m unittest discover -s tests -p 'test_atelier_sunset3d.py' -v
```
