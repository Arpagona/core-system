# Bonnes pratiques — extension personnelle facultative

Dans le profil propriétaire, `refonte/formation/lecons.json` contient `debut` (AAAA-MM-JJ, Paris), `droits` (`gona`, `toi`) et `lecons` (liste de `id`, `titre`, `geste`, `raison`, `exemple`). Aucun contenu privé dans Git. Sans fichier, pas d’onglet. `GET /api/formation` relit le profil sans cache ; `POST` avec `id` et `lue` booléen ajoute ou retire un marqueur local sous `lectures/`. Les clients du même serveur partagent cet état ; les installations distinctes restent isolées. Les identifiants sont stables et uniques. La lecture ne vaut pas autorisation.

La leçon du jour avance tous les deux jours, puis tous les sept jours. Le brief existant appelle `rappel(lire(root))` : chaîne vide hors échéance. Test : `python3 -m unittest discover -s tests -p test_formation.py`. Vérifier sur profil jetable : menu, lecture réversible, ajout à chaud, contenu invalide, retrait. Aucun changement de la vue des décisions.
