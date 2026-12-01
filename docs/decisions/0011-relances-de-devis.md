# ADR 0011 — Relances de devis au bon destinataire

**Date :** 1er décembre 2026
**Statut :** ACCEPTÉ — lots 1 et 3 approuvés par Thibaud après l'audit produit (issue #122)

## Problème
Le brouillon visait un nom (« Dupont »), pas une adresse : il se laissait approuver, puis l'envoi échouait. Rien ne détectait un devis sans suite, et rien ne vérifiait si le client avait déjà répondu.

## Décisions
1. **Dossier de devis par compte** (`quotes`, `quote_contacts`) : référence, client, objet, date d'envoi, échéance de relance, contacts avec adresse exacte. Chaque compte ne voit et n'agit que sur ses propres lignes (404 sinon).
2. **Détection périodique** : la boucle d'échéances existante (`start_trigger`, 30 s par défaut) appelle `trigger_pass`. Une relance (`followups`, clé unique par devis) est créée au plus une fois ; les passages suivants ne font que transiter son état.
3. **Réponse du client** (`quote_replies`) : elle compte si elle arrive après l'envoi du devis. Trois états : `recue`, `aucune`, `inconnu`.
   - `aucune` exige une preuve récente d'absence : un flux de réponses synchronisé, ou la confirmation humaine, de moins de `ARPAGONA_REPLY_MAX_AGE_S` (défaut 24 h).
   - Source absente, périmée ou état inconnu = `inconnu` = **aucune relance**. La relance s'affiche « à vérifier ».
   - Moments de vérification : détection, préparation, approbation, envoi. Une réponse tardive annule le brouillon non envoyé. Un envoi déjà commencé n'est jamais touché.
4. **Destinataire** : l'adresse vient du dossier, telle quelle (`mailbox()`), affichée avant approbation. Plusieurs contacts (ou homonymes) : choix humain obligatoire côté serveur (422). Adresse manquante ou invalide : blocage. Un brouillon libre dont la cible n'est pas une adresse est refusé à la création et à l'approbation.
5. **Proposer, pas décider** : « Préparer le brouillon » ou « Reporter » (1 à 60 jours, même ligne : pas de doublon). Le texte est un modèle fixe sans appel au modèle de langage. Aucun envoi automatique ; approbation et envoi restent deux gestes humains liés à l'empreinte (destinataire, objet, corps, expéditeur).
6. **Alimentation du dossier** : `POST /api/devis` (utilisateur) et `POST /internal/devis` (service). Réponses : `POST /internal/devis/reponses` (flux d'une source autorisée du compte, `synchronise_le` non futur) et `POST /api/devis/reponse` (déclaration humaine).

## Hors lot
Connecteur de messagerie ou de CRM, carnet de contacts global, modification du texte avant approbation, seconde relance après envoi, mémoire éditable, versionnage de consignes.

## API
`GET /api/devis` · `POST /api/devis` · `POST /api/devis/confirmer` · `POST /api/devis/reponse` · `POST /api/relances/preparer` · `POST /api/relances/reporter` · `POST /internal/devis` · `POST /internal/devis/reponses`.

## Persistance et retour arrière
Tables ajoutées : `quotes`, `quote_contacts`, `quote_replies`, `reply_feeds`, `followups` (`CREATE IF NOT EXISTS`). Aucune colonne existante modifiée. Redéployer la release précédente : l'ancien code ignore ces tables. Sauvegarde SQLite avant bascule.
