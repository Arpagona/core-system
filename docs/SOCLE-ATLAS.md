# Socle d’interface Atlas

| Avant | Après | Pourquoi |
|---|---|---|
| Bandeau horizontal | Colonne à droite sur bureau ; barre fixe de 50 px sur mobile | Garder les commandes visibles sans prendre la hauteur de la conversation |
| Rail uniforme | Groupes nommés, titres colorés et variante Sobre | Repérer les rubriques sans dépendre de la couleur |
| Texte brut | Markdown échappé pour les réponses et vignette `MEDIA:` | Lire et ouvrir les résultats dans le fil |
| Palette codée dans l’interface | `theme.css` et attribut `data-theme` | Accueillir un thème sans reprendre la mise en page |

`Navigation.VIEWS` définit les vues du noyau ; les groupes organisent les mêmes boutons. Pour un thème, ajouter un bloc `:root[data-theme="nom"]` dans `theme.css` et une entrée dans `theme.js`. Atlas est le repli (aucun attribut), avec ses couleurs historiques. Sobre est volontaire et mémorisé sur l’appareil. Aucun Live GONA n’est ajouté ; le troisième bouton est la dictée lorsque le navigateur la propose. Le geste Retour Android ferme les nouveaux panneaux avant de revenir au chat.

## Images du fil

`GET /api/media?path=<chemin absolu encodé>` requiert une session. `media_root` est un champ optionnel de chaque agent dans le registre serveur ; aucun repli sur le moteur partagé. Configurer un **sous-dossier d’export propre à cet agent**, jamais son profil Hermes complet ni un dossier d’équipe. Le chemin absolu dans `MEDIA:` doit correspondre au chemin vu par le service. Racines identiques ou imbriquées refusées au démarrage ; liens, chemins hors racine et types non pris en charge refusés, 10 Mio maximum. Pas de cache ni de téléchargement générique.

Sur Atlas les dossiers des agents sont inaccessibles au service API. **Ne pas retirer cette protection** ni ouvrir les homes. Avant activation, valider un montage en lecture seule de chaque export dans un chemin propre à l’agent, sous la seule identité de l’API ; garder les profils des agents masqués. Sans configuration valide, pas de vignette distante : le fil indique « indisponible ».

## Recette

Sur un banc jetable : démarrer `python3 dev/lancer.py --port 18800 --media-root <agent>` avec une image PNG synthétique de 480 px de large sous `<agent>`. Lancer `node tests/ui/socle-browser.cjs <preuves> <chemin-absolu-de-l-image>` (Chrome CDP 9223, Node avec WebSocket). Le compte demo et le moteur simulé ne touchent aucun fil réel. Le parcours de navigation est vérifié séparément par `tests/ui/navigation-browser.cjs`.
