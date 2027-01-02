# À toi — file de décisions

Le nom de vue `pdca`, les liens et les droits restent inchangés. Le client lit toujours les gestes et les décisions de Pilotage, pas les anciens plans de projet. Une carte liée signalée `attend_thibaud` est conservée. Le bouton de retour à la liste classique est dans `?` ; la préférence de vue reste locale au navigateur.

## Reports datés (règle Thibaud, 01/01/2027)

Un report daté est enregistré côté serveur (`POST /api/qcm/report`, `{set, item, date}` : jour `AAAA-MM-JJ`, strictement après aujourd’hui, fuseau Europe/Paris ; fichier `<QCM_DIR>/reports.json`). Jusqu’à ce jour, la question est absente de `GET /api/qcm` (`items`, `position`/`total` recalculés sur la liste visible), du compteur de la pastille (`/api/notifs`, `rub.pdca.action`) et des alertes Android ; elle n’apparaît dans aucune liste « Reportées ». Le matin de la date, elle redevient visible si elle attend encore, sans rechargement (minuteur de minuit, retour sur l’onglet, flux des pastilles). Un report venu d’un ancien stockage local (`localStorage['atoi.<lot>/<item>']`, `sync: true`) est créé s’il n’existe pas et ne remplace jamais un report enregistré ; la clé locale n’est ni modifiée ni supprimée. Aucun autre stockage local de report n’est écrit.

## Écriture

`atoi.py demander` : une question en français (180 caractères maximum en ligne de commande), sans identifiant. `--titre` = nom du projet, `--contexte` = enjeu en première phrase, étapes numérotées puis détails et documents (1 200 caractères maximum). `--choix-oui` et `--choix-non` : verbe puis ` : ` et effet concret, maximum 240 caractères par réponse, jamais de coupe. `--reco` n’est pas un accord. Les anciens textes restent accessibles dans Contexte. Une chaîne déjà tronquée à l’origine ne peut pas être reconstituée. Les titres, priorités et gestes déduits à l’écran ne changent ni les choix ni leur routage.

`GET /api/qcm` ajoute aux items `genre`, `origine`, `echeance` (date ISO si fournie) et à la racine `historique` (30 réponses récentes des lots lisibles, question, libellé et date, sans saisie libre). Seule nouvelle route d’écriture : `POST /api/qcm/report` (report daté ci-dessus). Le geste Pilotage sans choix lié ouvre sa fiche : il ne faut pas fabriquer une validation. Les anciennes questions numérotées conservent leur confirmation serveur habituelle. Le minuteur de quatre secondes précède uniquement la transmission d’un choix du nouveau lecteur. Échap, changement de vue ou masquage avant transmission annulent la préparation. Après transmission, aucune annulation proposée. La dictée utilise la route vocale existante et remplit le brouillon uniquement.

## Contrôles

`python3 -m unittest discover -s tests`, `node --check web/pdca-ui.js`, `node tests/e2e/atoi_focus.mjs` (Chrome et playwright-core disponibles sur le poste de test, aucune dépendance en production). Ce dernier sert une page isolée sur la boucle locale avec micro synthétique. Le test de reprise réelle sur base temporaire est dans `tests/test_qcm_reprise.py`.
