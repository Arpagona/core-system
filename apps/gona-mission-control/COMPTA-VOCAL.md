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
