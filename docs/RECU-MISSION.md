# Reçu de fin de mission

À la clôture d'une mission (terminée, échouée ou interrompue), la conversation affiche un reçu sous la réponse.

Un reçu n'existe que si la mission a agi : au moins un outil appelé, un brouillon (validation demandée) ou un lien livré. Une simple réponse n'en produit pas (`receipt: null`). Le coût est visible de tous les comptes, membres compris.

## Contenu
Demande d'origine · durée · coût réel (USD) · outils appelés (noms et nombre d'appels) · livrables (brouillons avec leur décision, liens https publics) · approbations demandées, accordées, refusées, en attente · ce qui reste à faire · statut final.

## Source des données (aucune table nouvelle)
- `missions` : statut, début, fin, coût, demande.
- `drafts` : brouillons du compte créés pendant la mission.
- `audit` : une ligne `mission_outil` par outil lancé (« <id mission> <nom> »). Aucun argument n'est gardé.

## API
- `GET /api/missions/receipt?id=N` → `{"receipt": {...}}`. 409 si la mission est en cours, 404 si elle n'appartient pas au compte (même pour un admin), 401 sans session.
- `GET /api/conversation` : chaque réponse d'une mission clôturée porte un champ `receipt`.

## Confidentialité
Le texte du résultat n'est jamais recopié. Chemins privés (`/home`, `/opt`, `~`…), jetons, clés, en-têtes `Bearer` et longues chaînes opaques sont masqués. Les liens perdent leur requête et leur fragment.

## Retour arrière
Release précédente sous `/opt/arpagona/releases/<commit>` : `sudo deploy/atlas/rollback-arpagona.sh`. Le changement n'ajoute ni colonne ni table : la base reste compatible dans les deux sens. Les lignes `mission_outil` déjà écrites restent dans le journal sans effet.
