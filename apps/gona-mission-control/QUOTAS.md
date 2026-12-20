# Quotas OpenAI Codex dans le menu (5 h et semaine)

Deux jauges compactes dans le menu (bureau : colonne de gauche ; téléphone et appli Android : tiroir ☰ Menu — l'appli est une WebView de la même page, aucun APK à refaire).

## Source (fait vérifié le 20/12/2026)
Le suivi **fournisseur** du compte ChatGPT/Codex utilisé par GONA : l'« usage API » de Codex, celle que lit `/usage` dans Hermes (`agent.account_usage._fetch_codex_account_usage_read_only`). Ce n'est **ni** le décompte local de jetons, **ni** la facturation de l'API OpenAI. Lecture seule : aucun rafraîchissement ni rotation de jeton.
Fenêtres reconnues par leur **durée** (`limit_window_seconds` : 18 000 s = 5 h, 604 800 s = 7 j), pas par leur position (une réponse à une seule fenêtre ne mélange pas les libellés).

## Comportement
- `GET /api/quotas` (`?refresh=1` = relire ; anti-rafale 20 s) : **propriétaire seulement** (403 sinon, 401 sans session). Réponse sans secret : `%` restant/utilisé, `reset_at` UTC, `reset_paris`, `plan`, `fetched_at`, `age_s`, `stale`.
- Cache 5 min (`GONA_MC_QUOTAS_TTL`), fichier `0600`. Échec du suivi : dernière mesure conservée 30 min et marquée « Dernière mesure … non actualisée » ; au-delà : **« Indisponible »** + motif. **Aucune estimation.**
- Fenêtre échue (heure de réinitialisation passée) : plus de pourcentage, « fenêtre renouvelée, nouvelle mesure attendue » jusqu'à la prochaine lecture réussie.
- Heures affichées en Europe/Paris : `15:58` si c'est aujourd'hui, sinon `sam. 26 déc. 23:31`.
- Fraîcheur recalculée dans le navigateur (« Mesuré il y a 4 min »), bouton ↻ (cible ≥ 32 px).

## Activation (désactivé par défaut)
Variables du service (drop-in `quotas.conf`) : `GONA_MC_QUOTAS=1`, `GONA_MC_QUOTAS_PYTHON` (Python de Hermes), `GONA_MC_QUOTAS_AGENT_DIR` (dépôt Hermes, pour `PYTHONPATH`), `GONA_MC_QUOTAS_HOME` (profil Hermes dont le compte Codex est lu), option `GONA_MC_QUOTAS_CACHE`.
**Atlas : jamais activé** (pas d'identifiants Codex ; `/api/quotas` = 403, `/api/me.quotas` = false, zone cachée).

## Tests
`tests/test_quotas.py` (normalisation, durées, cache, stale, échéance, secrets, désactivation), `tests/test_server.py::test_quotas_proprietaire_seul_sans_secret`, banc navigateur `tests/e2e/quotas_e2e.mjs` + `sandbox_quotas.py` (`QUOTAS_MODE=reel|panne`) comparant l'affichage à une lecture indépendante de la source.
