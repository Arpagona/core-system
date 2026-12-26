# Rappel Hindsight à la demande sur GONA Live

GONA personnelle (profil `gpt5`) uniquement. Le texte et la voix partagent `api_server` et le même fil ; `chats.api_server.auto_recall=false` modifierait aussi le texte. Ne pas appliquer ce réglage ni modifier la banque. Le chemin WebRTC direct, qui ne consulte pas Hermes par tour, est hors périmètre.

## Porte d'activation

Le fichier vide `live-targeted-memory.enabled` dans le répertoire de `chat.db` active la règle. Sans lui, comportement historique. Mission Control marque uniquement les tours Live traités par Hermes ; le marqueur est une ligne exacte dans les instructions API du tour, pas dans le texte utilisateur. La surcouche Hermes ignore pour ces seuls tours le rappel automatique Hindsight au début et en arrière-plan après le tour. Elle ne modifie ni capture, ni recherche explicite, ni mémoire native. Le texte et la voix ne se greffent pas l'un à l'autre pendant une réponse lorsque le réglage est actif : le nouveau message est mis en file.

## Déploiement

1. Depuis la PR fusionnée et la CI verte, préparer les fichiers Mission Control de `apps/gona-mission-control` pour l'instance centrale personnelle. Vérifier la révision déjà servie et préserver toute modification propre à la machine. L'iMac utilise l'instance centrale via un tunnel ; vérifier le chemin iMac en plus de la boucle locale. Ne pas toucher Atlas ou aux autres profils.
2. La surcouche `hermes-live-targeted-memory.patch` cible Hermes `a6d60eda2aa6d0bf59189a79647ca8e35600a141`. Vérifier le checkout réellement chargé, sauvegarder les trois fichiers modifiés et la configuration Hindsight, conserver les correctifs locaux sans rapport. Exécuter `git -C "$HERMES_CHECKOUT" apply --check "$PATCH"` avant `git -C "$HERMES_CHECKOUT" apply "$PATCH"`. Si le contexte diverge, ne pas forcer : revalider la surcouche contre la version installée.
3. Planifier le rechargement du serveur Mission Control et du processus qui dessert son API Hermes. Ne pas redémarrer pendant un appel ou un tour en cours ; l'écoute du navigateur n'est pas prouvée inactive par l'absence de requêtes. Exécuter le rechargement depuis un opérateur externe au processus redémarré. Laisser le drapeau absent tant que les deux composants ne sont pas chargés et relus. La configuration Hindsight et sa banque ne changent pas.
4. Activer le drapeau, relire son emplacement à partir de la configuration du processus Mission Control, vérifier les services et l'accès iMac. Tester les échanges uniquement sur un profil/session `live-bench` et une banque isolée. Aucun message de test dans un fil réel. Le comportement mesuré sur un modèle de test ne prouve pas une réponse audible ni l'obéissance du modèle de production.

## Retour arrière

Renommer `live-targeted-memory.enabled` hors de son nom actif : le prochain tour retrouve le rappel automatique sans redémarrage. Vérifier l'absence du drapeau actif. Si nécessaire, à la prochaine fenêtre sans appel, restaurer les fichiers sauvegardés ou appliquer la surcouche à l'envers après `git apply --reverse --check`, remettre la révision précédente de Mission Control et redémarrer les mêmes unités. Ne pas restaurer une vieille base ou une vieille banque : les conversations et souvenirs courants doivent rester en place.
