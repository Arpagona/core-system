# À toi — file de décisions

Le nom de vue `pdca`, les liens et les droits restent inchangés. Le client lit toujours les gestes et les décisions de Pilotage, pas les anciens plans de projet. Une carte liée signalée `attend_thibaud` est conservée. Le bouton de retour à la liste classique est dans `?` ; la préférence et les reports datés sont locaux au navigateur. Les reports ne valent ni réponse ni rappel serveur ; le badge global reste le nombre ouvert. Les dates sont relues à l’ouverture de la vue.

La vue normale monte une seule demande complète. Les autres sont des lignes de navigation, pas des réponses. Changer de ligne ou filtrer annule une réponse encore en attente. Le classement du groupe Ryzen et le lien entre deux publications ne valent jamais autorisation commune. La confirmation d’un geste conserve sa conséquence ; « Refuser » transmet le choix négatif, contrairement au report local.

## Écriture

`atoi.py demander` : une question en français (180 caractères maximum en ligne de commande), sans identifiant. `--titre` = résultat concret attendu, `--contexte` = enjeu en première phrase, étapes numérotées puis détails et documents (1 200 caractères maximum). `--choix-oui` et `--choix-non` : verbe puis ` : ` et effet concret, maximum 240 caractères par réponse, jamais de coupe. `--reco` n’est pas un accord. Les anciens textes restent accessibles dans Contexte. Une chaîne déjà tronquée à l’origine ne peut pas être reconstituée. Les titres, priorités et gestes déduits à l’écran ne changent ni les choix ni leur routage.

`GET /api/qcm` ajoute aux items `genre`, `origine`, `echeance` (date ISO si fournie) et à la racine `historique` (30 réponses récentes des lots lisibles, question, libellé et date, sans saisie libre). Aucune nouvelle route d’écriture. Le geste Pilotage sans choix lié ouvre sa fiche : il ne faut pas fabriquer une validation. Les anciennes questions numérotées conservent leur confirmation serveur habituelle. Le minuteur de quatre secondes précède uniquement la transmission d’un choix du nouveau lecteur. Échap, changement de vue ou masquage avant transmission annulent la préparation. Après transmission, aucune annulation proposée. La dictée utilise la route vocale existante et remplit le brouillon uniquement.

## Contrôles

`python3 -m unittest discover -s tests`, `node --check web/pdca-ui.js`, `node tests/e2e/atoi_focus.mjs` (Chrome et playwright-core disponibles sur le poste de test, aucune dépendance en production). Ce dernier sert une page isolée sur la boucle locale avec micro synthétique. Le test de reprise réelle sur base temporaire est dans `tests/test_qcm_reprise.py`.