# Conventions graphiques de l’Atelier

GONA est un personnage féminin humain original, en noir et blanc et en vue isométrique. La scène peint sa source éditable `web/gona-source.svg`. Elle reste en Production. Sa plaque ambre porte le nom **GONA**. Elle reste visible au repos et sans flux, en réel comme en démo. Elle ne prend jamais la forme d’un ordinateur. Elle fait partie du décor et ne compte pas parmi les agents.

Un clic ou un toucher sur GONA ouvre la vue « Conversation » de Mission Control au-dessus de la scène. Son unique nœud `#view-chat` passe dans le calque `#atelier-chat`, au-dessus de l’iframe. La croix, Échap ou le retour Android le remettent dans son emplacement initial. La session, le brouillon, le fil et la réponse en cours sont conservés, ainsi que le cadrage de la scène. Échap ferme d’abord le menu des commandes. Ouvert seul, l’Atelier affiche un message.

Mission Control accepte `{source: "gona-atelier", type: "conversation:ouvrir"}` uniquement dans l’onglet Atelier, à la même origine et depuis la fenêtre de `#atelier-frame`. Il indique à cette fenêtre l’ouverture et la fermeture par `{source: "gona-mc", type: "conversation:etat", ouvert: true | false}`, à destination de sa propre origine.

Chaque pièce possède une étagère. Son compteur indique le nombre exact de dossiers de la pièce, y compris ceux en transit. Un dossier non porté reste dans son étagère. Un dossier porté suit son worker. Un clic sur l’étagère ouvre la liste complète et donne accès aux fiches.

Les workers sont des ordinateurs rétro affinés à écran CRT (48 × 44). Ils gardent une large zone cliquable et le nom court du modèle. Le worker **astra cli** signale une exécution réelle de Codex CLI Astra, même hors Hermès. Le détecteur lit les processus du même utilisateur dans `/proc` et reconnaît `exec` ou `resume` avec le modèle explicite `gpt-6.3-astra`. Le texte d’une carte ne déclenche rien. Le lanceur et son enfant sont regroupés et une seule machine apparaît, même pour plusieurs exécutions.

La clé `HERMES_KANBAN_TASK` du processus ou de ses cinq premiers ancêtres permet de rattacher une mission au board consulté. Le panneau ne propose aucune commande. Dès la fin, l’erreur ou l’interruption du dernier processus, le prochain instantané retire le worker. L’onglet réel visible relit cet instantané toutes les 2,5 secondes. Aucun état de présence n’est enregistré.

La démo locale de relais s’active uniquement avec `?monde=demo&relais=1`. Elle affiche une simulation locale sans créer d’activité réelle.

## Entrée Sunset et vue par défaut (01/01/2027)

L'entrée de la navigation principale qui ouvre L'Atelier est un bouton **Sunset** : dégradé orange vers rose, petit palmier et soleil couchant en SVG (même origine, pas d'image externe), texte sombre `#1f0a14` contrasté (≥ 6,4 sur les trois arrêts du dégradé), focus visible. Il remplace l'ancienne entrée « L'Atelier ». Un clic ouvre directement **Sunset Headquarters** en mode réel : l'iframe charge `/atelier?monde=reel&vue=sunset`, sans sélecteur intermédiaire.

L'ancienne vue n'est pas supprimée : le lien discret « Ancienne vue » de Sunset charge `/atelier?monde=reel` dans l'iframe, et un lien direct `/?atelier=classique` l'ouvre aussi. Un clic sur l'entrée Sunset depuis l'ancienne vue ramène Sunset ; sans paramètre, aucun autre chemin ne mène à l'ancienne vue. Le sélecteur à deux boutons n'existe plus.

Le serveur est inchangé : `/atelier?vue=sunset` sert toujours `sunset.html` et `/atelier` sert `atelier.html` quand on ouvre la page seule. Le lien direct `/?atelier=sunset` reste valable.
