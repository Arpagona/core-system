# Quotas OpenAI Codex (5 h, semaine) et OpenCode Go (5 h, semaine, mois) dans le menu

Jauges compactes dans le menu (bureau : colonne de gauche ; téléphone et appli Android : tiroir ☰ Menu - l'appli est une WebView de la même page, aucun APK à refaire). Le bloc « Quotas OpenAI » est suivi du bloc « Quotas OpenCode », séparés par un filet.

## Sources

### OpenAI Codex (fait vérifié le 20/12/2026, offre Pro vérifiée le 30/12/2026)
Le suivi **fournisseur** du compte ChatGPT/Codex utilisé par GONA : l'« usage API » de Codex, celle que lit `/usage` dans Hermes (`agent.account_usage`). Ce n'est **ni** le décompte local de jetons, **ni** la facturation de l'API OpenAI. Lecture d'abord en lecture seule (`_fetch_codex_account_usage_read_only`) ; si elle échoue (jeton expiré, 401), repli sur la lecture Hermes normale (`_fetch_codex_account_usage`), qui rafraîchit le jeton du compte avant de relire (rotation de jeton Hermes standard, verrou du magasin d'authentification ; aucun changement de compte).
Fenêtres reconnues par leur **durée** (`limit_window_seconds` : 18 000 s = 5 h, 604 800 s = 7 j), pas par leur position (une réponse à une seule fenêtre ne mélange pas les libellés).
Offre **Codex Pro** (relevé le 30/12/2026 : `plan_type` = `prolite`) : OpenAI ne publie **que la fenêtre hebdomadaire** (604 800 s). Une fenêtre non publiée n'est pas affichée en jauge fantôme : elle est retirée quand une autre est publiée, avec une note (« Offre Pro : OpenAI publie seulement la limite hebdomadaire. »). Si aucune fenêtre n'est publiée, les deux restent affichées « indisponible », sans estimation. Nom d'offre lisible : `prolite`/`pro` → **Pro**, `plus` → **Plus** (`PLAN_LABELS`).

### OpenCode Go / DeepSeek (fait vérifié le 22/12/2026)
`GET https://opencode.ai/inference/go/v1/usage` avec `Authorization: Bearer $OPENCODE_GO_API_KEY`. La clé est lue **côté serveur** dans le fichier `.env` du profil (`GONA_MC_OPENCODE_ENV_FILE`, défaut `/home/thibaud/.hermes/profiles/gpt5/.env`, ligne `OPENCODE_GO_API_KEY=`) : le service ne l'a pas dans son environnement. Elle ne sort jamais du serveur : ni dans la réponse JSON, ni dans le cache, ni dans un journal, ni dans un message d'erreur.
- Réponse : `{"usage":{"rolling":{"status":"ok","percent":0,"resetsAt":"…Z"},"weekly":{…},"monthly":{…}}}`.
- `percent` = pourcentage **utilisé** (0 à 100) : le menu affiche le **restant** = 100 - utilisé.
- Fenêtres : `rolling` (≈ 5 h), `weekly` (semaine), `monthly` (mois / cycle de facturation). `status` autre que `ok`, valeur hors 0-100 ou fenêtre absente = indisponible pour cette fenêtre, sans estimation.
- Codes : 401 = clé refusée, 403 = clé valide sans abonnement Go, réseau ou délai (10 s) = motif court. Aucun code ni message ne recopie la clé.

## Comportement
- `GET /api/quotas` (`?refresh=1` = relire les deux sources ; anti-rafale 20 s par source) : **propriétaire seulement** (403 sinon, 401 sans session). Réponse sans secret : champs OpenAI au premier niveau (`ok`, `plan`, `fetched_at`, `age_s`, `stale`, `windows`) et bloc `opencode` (`ok`, `fetched_at`, `age_s`, `stale`, `stale_reason`, `source`, `windows`). Chaque fenêtre : `key`, `label`, `remaining_pct`, `used_pct`, `reset_at` UTC, `reset_paris`, `available`, `note`.
- Cache 5 min par source (`GONA_MC_QUOTAS_TTL`, `GONA_MC_OPENCODE_TTL`), fichiers `0600`. Échec d'une source : sa dernière mesure est conservée 30 min et marquée « Dernière mesure … non actualisée » ; au-delà : **« Indisponible »** + motif. **Aucune estimation.** L'autre source continue d'être servie si elle répond.
- Fenêtre échue (heure de réinitialisation passée) : plus de pourcentage, « fenêtre renouvelée, nouvelle mesure attendue » jusqu'à la prochaine lecture réussie.
- Heures affichées en Europe/Paris : `15:58` si c'est aujourd'hui, sinon `sam. 26 déc. 23:31`.
- Fraîcheur recalculée dans le navigateur (« Mesuré il y a 4 min »), un bouton ↻ par source (cible ≥ 32 px) qui relit les deux sources.
- Source OpenCode absente ou non activée : `opencode.ok = false` avec un motif court, statut HTTP 200 (jamais 500) ; la section OpenAI reste affichée.

## Activation (désactivé par défaut)
Variables du service (drop-in `quotas.conf`) :
- OpenAI : `GONA_MC_QUOTAS=1`, `GONA_MC_QUOTAS_PYTHON` (Python de Hermes), `GONA_MC_QUOTAS_AGENT_DIR` (dépôt Hermes, pour `PYTHONPATH`), `GONA_MC_QUOTAS_HOME` (profil Hermes dont le compte Codex est lu), option `GONA_MC_QUOTAS_CACHE`.
- OpenCode : `GONA_MC_OPENCODE=1`, `GONA_MC_OPENCODE_ENV_FILE` (fichier `.env` contenant la clé), `GONA_MC_OPENCODE_CACHE` (fichier de cache `0600`), options `GONA_MC_OPENCODE_TTL` et `GONA_MC_OPENCODE_STALE_MAX`. **La clé n'est pas mise dans le drop-in.**
**Atlas : jamais activé** (pas d'identifiants Codex ; `/api/quotas` = 403, `/api/me.quotas` = false, zone cachée).

## Tests
`tests/test_quotas.py` (normalisation OpenAI et OpenCode rolling/weekly/monthly, percent 0 et 100, resetsAt passé, 401/403/timeout/réseau, clé absente des sorties et du cache, cache TTL et anti-rafale, stale puis indisponible, échéance, désactivation), `tests/test_server.py::test_quotas_proprietaire_seul_sans_secret`, `test_quotas_opencode_expose_trois_fenetres_sans_secret`, `test_quotas_identites_access_et_visiteur`, banc navigateur `tests/e2e/quotas_e2e.mjs` + `sandbox_quotas.py` (`QUOTAS_MODE=reel|panne`) comparant l'affichage à une lecture indépendante de la source.
