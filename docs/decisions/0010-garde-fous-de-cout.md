# ADR 0010 — Garde-fous de coût fins (seuil, plafond mensuel, estimation)

**Date :** 30 novembre 2026
**Statut :** ACCEPTÉ — décisions de Thibaud du 30/11/2026 (issue #84)

## Décisions
1. Le coût est visible par **tous** les comptes, membres compris. Un membre ne voit que son propre compte ; l'admin voit tous les comptes.
2. **Seuil d'alerte par mission** (défaut 0,25 $, réglable par compte par l'admin) : avertissement **non bloquant**. La mission continue ; le serveur l'inscrit une fois au journal et ajoute un avertissement à la réponse. Pas de pause « continuer / arrêter » (écartée en V1).
3. **Plafond dur par mission** (0,50 $, inchangé) : appliqué **par le serveur** pendant l'exécution. Il lit les compteurs de jetons de la session du moteur et appelle `/v1/runs/{id}/stop`. Le modèle ne participe pas à la décision.
4. **Plafond mensuel par compte** (défaut 10 $, réglable par l'admin) : refus serveur à l'admission (HTTP 429, aucun appel facturé) et arrêt en cours d'exécution si le reste du mois est consommé.
5. **Coût mensuel estimé** des tâches planifiées : moyenne des derniers passages mesurés × fréquence (`repetition_jours`, sinon un passage s'il est dû sous 30 jours). Sans passage mesuré : « estimation indisponible ».

## Mesure du coût
Le moteur Hermes ne fournissait pas de coût en dollars en v0.23.1 (mesuré sur Atlas le 30/11, non remesuré en v1.0.0). Le serveur estime donc : jetons × tarif réglable (défaut 0,30 $ / 1,20 $ par million de jetons d'entrée / sortie, **hypothèse**). La source (`fournisseur` ou `estimé`) accompagne toujours le coût. Si le moteur fournit un jour `cost_usd`, il prime.

Limite : en cours d'exécution, la mesure vient des compteurs de session du moteur. Elle peut sous-estimer le total ; le coût final vient de l'usage du run.

## API
- `GET /api/couts` : réglages et dépense du compte (admin : tous les comptes).
- `POST /api/couts` (admin) : `{compte, seuil_alerte, plafond_mois, tarif_in_usd_mtok, tarif_out_usd_mtok}`. Valeurs finies et strictement positives ; le seuil ne dépasse pas le plafond dur par mission.
- `GET /api/missions` : ajoute `source_cout`, `seuil_franchi`, `seuil_alerte`, `plafond_mois`, `depense_mois`.
- `GET /api/engagements` : ajoute `repetition_jours` et `estimation`.
- Variables d'environnement du service : `ARPAGONA_MAX_MONTH_USD` (défaut 10).

## Persistance
Tables `cost_limits` et `settings`, colonnes `missions.checkin|tok_in0|tok_out0|cost_source|engagement_id` et `engagements.repeat_days|series_id`. Ajouts seuls (`CREATE IF NOT EXISTS`, `ADD COLUMN`).

## Retour arrière
1. Redéployer la release précédente (`current` → `previous`, voir `deploy/atlas/deploy-arpagona.sh`). Les colonnes et tables ajoutées restent en base ; l'ancien code les ignore.
2. Retour partiel sans redéploiement : `POST /api/couts` avec `plafond_mois` élevé (ex. 10000) et `seuil_alerte` au plafond de mission.
3. Aucune suppression de données n'est nécessaire.

## Hors périmètre
Crédits prépayés, facturation client, changement de fournisseur, pause « continuer / arrêter » (V2).
