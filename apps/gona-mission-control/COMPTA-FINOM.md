# Compta : banque Finom (lecture seule)

Sous-onglet « Banque » de Compta : soldes, transactions des 30 derniers jours, factures. Route `GET /api/compta/finom`.

- Source : MCP Finom (`https://app.finom.co/mcp`), jeton OAuth du profil Hermes (`mcp-tokens/finom.json`, jamais exposé).
- Lecture seule : `finom_client.READ_ONLY` ne contient que des outils de lecture ; tout autre outil est refusé avant l'appel réseau (tests).
- Cache 2 min (30 s après un échec). Le jeton d'accès dure 1 h ; il est renouvelé seul avec le `refresh_token` (le serveur Finom change le `refresh_token` à chaque renouvellement : le fichier est réécrit de façon atomique, droits 0600, même format que Hermes).
- Échec propre : jeton expiré ou révoqué → message + commande `hermes mcp login finom --flow browser` (sur le Ryzen, `DISPLAY=:0`) ; réseau → « hors ligne » ; dernières données connues gardées et marquées périmées.
- Aucun IBAN, aucun jeton dans la réponse.
- Limite : la correspondance des champs de transaction suit le schéma documenté du MCP ; le compte était vide à la mise en service (vérifié sur jeu de test, pas sur de vraies transactions).
