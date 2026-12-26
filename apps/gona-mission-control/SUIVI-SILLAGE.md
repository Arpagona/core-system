# Suivi Sillage

Paramètres → Tâches et comptes rendus → Rétablir les listes classiques (préférence locale). Les vues nommées gardent le texte et les filtres locaux sur cet appareil, pas le contenu des tâches. Recherche dans les tâches transmises et sur la page courante des comptes rendus. Les filtres d’état se cumulent par union ; texte, provenance et présence de fichiers restreignent les résultats. Ctrl ou ⌘ K, /, flèches, Entrée, Échap.

La vue utilise les états de `tasks.py`, sans calculer de pourcentage ni déduire une décision. Les consignes passent par le brouillon de conversation. La relance avec consigne est réservée aux tâches planifiées hors décision. L’arrêt nécessite confirmation et reste définitif. Un média utilise le lecteur existant. Les textes se lisent sans interprétation HTML ; les autres documents sont téléchargés. `/api/file` admet aussi `reports/…` à l’intérieur des rapports du profil, sans traversée et avec les contrôles habituels.

Tests : `python3 -m unittest discover -s tests`, `GONA=… TOKEN=… node tests/e2e/suivi_sillage.mjs` sur instance peuplée. Aucun paquet supplémentaire en production.
