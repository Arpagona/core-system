# Notifications Android (APK v0.20)

Contrat serveur : `GET /api/alerts` (session du propriétaire seul, en lecture, canal HTTPS existant ; aucun service tiers, aucun FCM).

| Catégorie | Source réelle | Clé stable | Ouverture au toucher |
|---|---|---|---|
| `report` | comptes rendus non lus (`notifs.unread_keys`) | `report:<clé>` | onglet Comptes rendus + tuile |
| `atoi` | lots QCM, gestes, décisions de carte, questions de GONA à compléter | `atoi:qcm:<lot>`, `atoi:geste:<id>`, `atoi:dec:<id>`, `atoi:ask:…` | onglet À toi + élément |
| `gona` | réponses finales de GONA (`/api/alerts?since=`) | `gona:<n°>` | conversation |

Exclus : messages de Thibaud, voix directe (Live), messages déjà sur Telegram, tours échoués, `[SILENT]`, flux partiels (`running`), échos Live, signaux internes. Secrets masqués, texte tronqué. Pas d'historique : le premier passage pose un repère sans rien afficher.
Navigation : `window.MCOpen(cible)` ; depuis Atlas, la notification ramène dans GONA (bon profil).

Client : `Alertes` (vérification), `AlertesJob` (JobScheduler 15 min, survit au redémarrage), `AlertesService` (veille temps réel ≈ 60 s, désactivable dans Paramètres → Notifications Android), canaux par catégorie, version publique sur écran verrouillé (aucun contenu), report pendant un appel Live.

Latence : ≈ 40 s appli fermée avec la veille temps réel (mesuré sur émulateur) ; ≤ 15 min (+ économie d'énergie constructeur) en mode économie. Limites : pas de push FCM (non retenu : transmission à un tiers) ; certains constructeurs tuent la veille (exclure l'appli de l'optimisation de batterie).
Banc : `tests/e2e/sandbox_feed.py` (données synthétiques) + `alertes_e2e.mjs` côté `arpagona-android/bench`.
