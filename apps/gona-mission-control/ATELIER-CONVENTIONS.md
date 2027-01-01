# Conventions graphiques de l’Atelier

GONA est un personnage féminin humain original, en noir et blanc et en vue isométrique. La scène peint sa source éditable `web/gona-source.svg`. Elle reste en Production. Sa plaque ambre porte le nom **GONA**. Elle reste visible au repos et sans flux, en réel comme en démo. Elle ne prend jamais la forme d’un ordinateur. Elle fait partie du décor et ne compte pas parmi les agents.

Un clic ou un toucher sur GONA ouvre la vue « Conversation » de Mission Control au-dessus de la scène. Son unique nœud `#view-chat` passe dans le calque `#atelier-chat`, au-dessus de l’iframe. La croix, Échap ou le retour Android le remettent dans son emplacement initial. La session, le brouillon, le fil et la réponse en cours sont conservés, ainsi que le cadrage de la scène. Échap ferme d’abord le menu des commandes. Ouvert seul, l’Atelier affiche un message.

Mission Control accepte `{source: "gona-atelier", type: "conversation:ouvrir"}` uniquement dans l’onglet Atelier, à la même origine et depuis la fenêtre de `#atelier-frame`. Il indique à cette fenêtre l’ouverture et la fermeture par `{source: "gona-mc", type: "conversation:etat", ouvert: true | false}`, à destination de sa propre origine.

Chaque pièce possède une étagère. Son compteur indique le nombre exact de dossiers de la pièce, y compris ceux en transit. Un dossier non porté reste dans son étagère. Un dossier porté suit son worker. Un clic sur l’étagère ouvre la liste complète et donne accès aux fiches.

Les workers sont des ordinateurs rétro affinés à écran CRT (48 × 44). Ils gardent une large zone cliquable et le nom court du modèle. Le worker **astra cli** signale une exécution réelle de Codex CLI Astra, même hors Hermès. Le détecteur lit les processus du même utilisateur dans `/proc` et reconnaît `exec` ou `resume` avec le modèle explicite `gpt-6.3-astra`. Le texte d’une carte ne déclenche rien. Le lanceur et son enfant sont regroupés et une seule machine apparaît, même pour plusieurs exécutions.

La clé `HERMES_KANBAN_TASK` du processus ou de ses cinq premiers ancêtres permet de rattacher une mission au board consulté. Le panneau ne propose aucune commande. Dès la fin, l’erreur ou l’interruption du dernier processus, le prochain instantané retire le worker. L’onglet réel visible relit cet instantané toutes les 2,5 secondes. Aucun état de présence n’est enregistré.

La démo locale de relais s’active uniquement avec `?monde=demo&relais=1`. Elle affiche une simulation locale sans créer d’activité réelle.

## Sélecteur de vue (01/01/2027)

L'onglet L'Atelier de Mission Control porte, au-dessus de l'iframe, deux boutons : **Vue classique** et **Sunset Headquarters**. La vue classique reste le défaut : sans choix explicite et sans paramètre d'URL, `/atelier?monde=reel` est chargée dans l'iframe. Un clic sur Sunset Headquarters charge `/atelier?monde=reel&vue=sunset` dans la même session, sans changer de page.

Le choix explicite est gardé (`localStorage` `mc.atelier.vue`) et l'adresse de l'onglet porte `?atelier=sunset` ; `?atelier=classique` revient à la vue classique. Un lien direct `/?atelier=sunset` ouvre Sunset à l'ouverture de l'onglet, comme avant. Le sélecteur suit la page réellement affichée : le lien « Ancienne vue » de Sunset et l'historique de l'iframe réactivent « Vue classique ». Le serveur sert toujours `sunset.html` sur `/atelier?vue=sunset` et `atelier.html` sinon.
