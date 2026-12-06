# 0013 — Compta : émetteurs configurés par installation, vide par défaut

Date : 2026-12-06. Statut : accepté (décision de Thibaud, signalement confidentialité).

## Contexte
`compta.py` écrivait les deux émetteurs de GONA (LAB3D, ARPAGONA) dans le code commun, et `perso.py` accordait Compta à `thibaud` par défaut.
Sur Atlas (serveur partagé, démo), l'onglet Compta de thibaud affichait donc ces deux émetteurs. Bases créées vides : aucune donnée copiée.
Mais Thibaud exige que ses données comptables privées de GONA n'aillent JAMAIS sur Atlas, même dans son compte Atlas.

## Décision
1. Le code est partagé ; les émetteurs, les comptes et les données ne le sont pas.
2. Les émetteurs sont une configuration d'installation (`ARPAGONA_COMPTA_ENTITIES_FILE`). Défaut : aucun, Compta vide, aucune base créée.
3. Compta n'est jamais accordée par défaut (`ARPAGONA_PERSONAL_MODULES` explicite requis).
4. Aucune copie de base, export ou configuration d'émetteur entre installations. Pas de sync, pas de pont de données.
5. La démo Laura est un module séparé, fictif, inchangé.

## Conséquences
GONA personnelle fournit ses émetteurs par sa propre configuration. Atlas n'en fournit aucun tant que l'équipe n'en crée pas sur Atlas.
