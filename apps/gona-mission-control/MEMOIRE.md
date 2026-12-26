# GONA personnelle — « Ce que l'agent retient »

Vue « Mémoire de l'agent » de Mission Control GONA (Ryzen + iMac). Même fonction qu'Atlas (ADR 0012 de `Arpagona/core-system`), adaptée à une installation personnelle.

## Ce que la vue fait
- Liste les souvenirs de la banque Hindsight configurée pour la session (`memoire.json`), avec date, portée (**privé** seulement : pas de zone équipe ici) et source (extrait de l'échange d'origine, visible du propriétaire).
- **Corriger** : le moteur remplace le texte du souvenir et recalcule ses synthèses. **Oublier** : le texte est écrasé (`[oublié]`), le souvenir est invalidé (retiré du rappel, des liens et des synthèses), l'échange d'origine est supprimé s'il ne porte plus d'autre souvenir (ou sur demande).
- Chaque écriture exige : confirmation explicite, empreinte du texte affiché (409 si le souvenir a changé), identité de session côté serveur. Le navigateur n'envoie jamais de nom de banque.
- La preuve est **relue dans le moteur** (rappel avec extraits bruts + synthèses citant le souvenir, jusqu'à 60 s). « Vérifié » = l'ancienne valeur n'en sort plus. Sinon « Non prouvé ».
- Journal `memoire-audit.jsonl` (dans le dossier de données, 0600) : qui, action, identifiant court, issue. **Jamais le texte.**

## Identités et droits
`memoire.json` : `{"url", "key_file", "banks": {"<identité>": "<banque>"}, "verify_seconds"}`.
Identité de session : jeton local = `owner` ; Cloudflare Access = compte transmis ; cookie pont Atlas = login signé. Une identité absente de `banks` n'a pas de mémoire ici (403). Aucune donnée n'est copiée entre GONA et Atlas.
La clé du moteur reste dans un fichier 0600 hors dépôt. Le client est borné dans le code : lire, lister, corriger le texte, invalider, rappeler, lire/supprimer un document. Pas de suppression de banque, de dépôt, de configuration ni de remise en vigueur.
Coupure : retirer `memoire.json` (ou `GONA_MC_MEMOIRE=0`) ; l'onglet disparaît, rien d'autre ne change.

## Limites (à connaître)
1. **Correction** : l'échange brut garde l'ancienne formulation (Hindsight ne réécrit pas le texte brut). L'agent ne la rappelle plus (le greffon ne demande pas les extraits bruts) ; elle disparaît quand la source est oubliée.
2. **Oubli d'un souvenir dont l'échange en porte d'autres** : l'échange brut reste, sauf option « effacer aussi l'échange d'origine » (qui emporte les autres souvenirs du même échange).
3. **Sauvegardes** : une sauvegarde Hindsight faite avant l'oubli contient encore la valeur. Restaurer = rejouer les oublis.
4. **Réingestion** : si l'agent réapprend la même chose, le souvenir revient. Corriger aussi la source (conversation, fichier, courriel).
5. **Copies hors Hindsight** : journaux de session, transcriptions Hermes/Telegram, fournisseur de modèle : hors périmètre.
6. **Historique moteur** : l'invalidation garde une ligne technique `[oublié]` ; le contenu est écrasé avant.
