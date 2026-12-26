# Compta — devis par commande vocale

Parcours : **phrase → brouillon → aperçu → correction vocale → validation (Thibaud) → envoi (Thibaud)**.

1. Thibaud dit ou écrit : « prépare-moi un devis de 300 euros pour un scan 3D chez Atelier Martin » (chat ou mode Live).
2. L'agent structure la phrase et appelle `mc_compta.py devis-vocal`. L'outil retrouve le client (accents, casse, mots partiels).
   - Client absent, homonyme, nom approchant, montant ou prestation manquant : réponse `statut: question` ; l'agent pose la question. Rien n'est créé.
   - Sinon : brouillon de devis sans numéro, validité de l'émetteur, délai « à convenir » (hypothèse signalée), `prep = a_valider`.
3. L'onglet Compta affiche le brouillon tout seul (relecture toutes les 4 s) dans « Devis préparés par GONA » : lignes, total, hypothèses, manques, PDF d'aperçu.
4. Corrections : `mc_compta.py devis-corriger` (montant, prestation, quantité, remise, ligne ajoutée/supprimée, client, délai, validité). L'agent relit les modifications. Une correction annule une validation.
5. **Validation** : bouton « Valider ce devis ». L'agent reçoit un 403 s'il essaie. Refus si le devis est incomplet ou si l'émetteur n'est pas confirmé.
6. Envoi : Thibaud envoie lui-même, puis « Marquer comme envoyé » (le devis reçoit alors son numéro). Marquer envoyé est refusé tant que le devis préparé n'est pas validé.

Garde-fous : aucun envoi externe dans le module ; entités LAB3D / ARPAGONA cloisonnées ; données [DEMO] séparées (`--demo`) ; journal en ajout seul (`devis_vocal`, `devis_correction`, `devis_valide`).
Coupure de la consigne donnée à l'agent : `GONA_MC_COMPTA_VOCAL=0`. Tests : `tests/test_compta_vocal.py`, `tests/e2e/compta_vocal_e2e.mjs`.

## Devis chiffré : prix choisi dans « À toi » (`mc_compta.py devis-prix`)

1. `devis-prix ENTITE --client … --prestation … --spec spec.json [--mail mail.json]` calcule une **fourchette** sur les tarifs vérifiés (`devis_tarifs.json`, sources citées ; surcharge privée `GONA_DEVIS_TARIFS`) et pose un lot « À toi » : prix recommandé, bas, haut, plancher, montant libre ; HT/TTC explicites selon le régime. Estimation toujours signalée conditionnelle ; licence/modèle non chiffrés tant qu'ils sont inconnus ; port à part. Rien n'est créé dans Compta avant le choix. Idempotent (un lot par client et par jour). Client homonyme, approchant ou absent : question, jamais de doublon.
2. Au choix : devis brouillon (`devis_vocal` / `devis_corriger`), PDF d'aperçu BROUILLON, brouillon de mail dans la boîte de l'entité (`mail_hub.py append-eml`), relu et contrôlé (destinataire, objet, 1 texte + 1 PDF d'empreinte identique, montant). Lot « suite » : j'envoie moi-même / changer le prix (même devis, ancien brouillon à la corbeille) / pas maintenant.
3. `devis-prix-actualiser LOT` après **ta** validation dans Compta : PDF et brouillon à jour, même prix. Le module n'appelle jamais valider, émettre, envoyé, paiement ; il n'envoie aucun mail.
4. Recette : `python3 tests/e2e/devis_prix_banc.py <dossier>` (démo isolée, bureau + mobile) et `tests/test_devis_prix.py`.
