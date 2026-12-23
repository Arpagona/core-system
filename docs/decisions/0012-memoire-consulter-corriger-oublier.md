# 0012 — Consulter, corriger et oublier un souvenir (« Ce que l'agent retient »)

Statut : acceptée (issue #124). Complète l'ADR 0008 (une mémoire par utilisateur, une mémoire d'équipe).

## Décision

Une vue « Mémoire de l'agent » dans Mission Control permet à un utilisateur de lire ce que son agent retient,
de corriger un souvenir et de le faire oublier.

- **Deux zones.** *Privé* : la banque du compte connecté, lisible et modifiable par lui seul — l'administrateur
  n'y a pas accès. *Équipe* : lisible par tous les membres ; corriger ou oublier revient à l'**auteur** (balise
  `auteur:` imposée par le portier au dépôt) ou à un **administrateur**. Un fait d'équipe sans auteur : administrateur seul.
- **Droits côté serveur.** Le navigateur n'envoie jamais de nom de banque : « perso » = la banque du compte de la session.
  Chaque écriture exige la confirmation explicite, l'empreinte du texte affiché (refus 409 si le souvenir a changé)
  et relit le souvenir avant d'agir.
- **Console du portier.** L'API parle à Hindsight par une console du portier (jeton propre, port propre) limitée à :
  lire/lister, corriger le texte, invalider, rappeler, lire et supprimer un document. Pas de purge de banque,
  pas de configuration, pas de dépôt, pas de remise en vigueur. La clé amont ne quitte pas le portier.
- **Source.** Privé : « Voir la source » montre un extrait de l'échange d'origine au propriétaire. Équipe : jamais le
  message d'origine (ni son extrait, ni une étiquette de source hors liste blanche) ; seulement « déposé par X le jour ».
- **Oublier agit sur le moteur.** Le texte du fait est écrasé (`[oublié]`), puis le fait est invalidé (retiré du rappel,
  des liens et des synthèses qui en dérivent). L'échange d'origine est supprimé s'il ne porte plus aucun autre souvenir,
  ou sur demande (la confirmation dit combien d'autres souvenirs partent avec lui).
- **Preuve relue dans le moteur.** Après chaque écriture, l'API interroge le moteur (rappel avec extraits bruts demandés,
  liste des synthèses citant le souvenir) et ne dit « vérifié » que si l'ancienne valeur n'en sort plus. Elle relit
  jusqu'à 40 s (la consolidation est asynchrone) ; sinon elle répond « non prouvé ».
- **Traçabilité sans contenu.** Le journal garde : qui, quelle zone, identifiant court, issue. Jamais le texte.

## Limites (à dire aux utilisateurs)

1. **Correction : l'échange brut garde l'ancienne formulation.** Hindsight ne permet pas de réécrire le texte brut d'un
   échange. Le moteur ne rappelle plus l'ancienne valeur dans ses faits et ses synthèses — c'est ce que lit l'agent
   (le greffon Hindsight ne demande pas les extraits bruts) — mais l'extrait brut la contient jusqu'à l'oubli de la source.
   L'API et l'écran le disent (« source brute conservée »).
2. **Oubli d'un souvenir dont l'échange porte d'autres souvenirs** : par défaut seul ce souvenir part ; l'échange brut
   reste, et l'écran le signale. L'option « effacer aussi l'échange d'origine » emporte les autres souvenirs du même échange.
3. **Sauvegardes.** Une sauvegarde de la base Hindsight faite avant l'oubli contient encore la valeur. Aucune sauvegarde
   Hindsight d'Atlas n'est démontrée à ce jour (audit t_aa0c3b05) : à traiter avec la sauvegarde, et à documenter dans sa
   politique de rétention (restaurer = rejouer les oublis).
4. **Réingestion.** Si l'agent réapprend la même chose dans une conversation ultérieure, le souvenir revient. Oublier ne
   vaut pas « interdire » ; il faut aussi corriger la source (échange, fichier, courriel).
5. **Copies hors Hindsight.** Journaux de session de l'agent, transcriptions, modèle de consolidation fourni par un
   tiers : hors périmètre. Le texte envoyé au fournisseur de modèle avant l'oubli reste soumis à sa politique.
6. **Historique du moteur.** L'invalidation garde une ligne technique (`[oublié]`) et les journaux d'audit du moteur
   (opération, identifiant) ; le contenu est écrasé avant l'invalidation.

## Exploitation

`deploy/atlas/memoire-console.sh apply|rollback|status` — sauvegarde la configuration (SHA-256), crée le jeton, déclare la
console dans `gate.json`, écrit `/etc/arpagona-api/memory.json`, redémarre portier puis API ; `rollback` restaure.
`agents-perso.sh install` remet la console si elle est installée. Sans `ARPAGONA_MEMORY_FILE`, la vue répond 503 et
l'onglet reste masqué : aucun autre comportement ne change.
