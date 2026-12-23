# Démo PME — « Métallerie des Deux Ponts », PME industrielle fictive et vivante

**Portée (décision Thibaud 23/12/2026).** Atlas est désormais un **démonstrateur uniquement**.
La démo est **strictement interne** : un seul compte (`thibaud`), aucun accès client, aucun accès
public, aucune copie client créée maintenant. L'historique existant d'Atlas est préservé et isolé,
sans suppression. GONA (Ryzen/iMac) reste l'espace personnel, séparé : aucun pont vers cette démo.

## Ce que c'est

Une PME industrielle **fictive** (usinage / tôlerie) qui vit une journée par jour : demandes de
devis, commandes, ordres de fabrication, retards fournisseurs, pannes machine, factures et
anomalies, avec un historique persistant et un **agent Hermès réel** qui rédige la note de
pilotage de chaque journée. Les effets externes (envoi d'un devis ou d'une facture) sont **toujours
simulés** : un brouillon passe « à valider », puis « ENVOYE_SIMULE » après validation humaine —
aucun courriel, paiement ou publication n'existe dans ce mode.

Le logiciel est le **vrai ARPAGONA** (`services/arpagona-api`, `apps/mission-control-web`,
périphérie Hermès) déployé sur une **instance dédiée** de la VM `agentcore` (Atlas).

## Cloisonnement

| Élément | Instance réelle (préservée) | Démo PME (dédiée) |
| --- | --- | --- |
| Utilisateur Unix | `arpagona-api`, `hermes-arpagona`, `agent-*` | `arpagona-demo` |
| Service API | `arpagona-api` (127.0.0.1:8700) | `arpagona-demo-api` (127.0.0.1:8751) |
| Base applicative | `/var/lib/arpagona-api/arpagona.db` | `/var/lib/arpagona-demo/arpagona.db` |
| Base PME | — | `/var/lib/arpagona-demo/demo/demo-pme.db` |
| Agent Hermès | `hermes-arpagona-gateway` / `arpagona-agent@*` | `arpagona-demo-agent` (127.0.0.1:8645, `HOME=/srv/arpagona-demo`) |
| Clé API Hermès | `/etc/arpagona-api/hermes_key` | `/etc/arpagona-demo/hermes_key` (tirée pour la démo) |
| Modèle | `OPENCODE_GO_API_KEY` de l'instance | **jeton propre** `demo-pme` du relais LLM du banc (plafonné par jour) |
| Pont GONA / pont `bridge_token` | actif (Thibaud) | absent (variable non posée = pont désactivé) |
| Courrier, Kanban, Hindsight, modules perso, Compta, démo Laura | présents | **absents** (`demo_laura=0`, aucun fichier de config) |
| Portée réseau | LAN + WireGuard + Cloudflare Access | LAN + WireGuard **pair de Thibaud seulement** (`10.68.100.3`) |

Le code Hermès est partagé en lecture seule (groupe `hermes-core`) ; l'unité monte
`/srv/hermes-arpagona` en lecture seule temporaire et n'expose que `hermes-agent`, `tools`,
`installs`. L'API démo n'a aucun chemin vers `/srv/hermes-arpagona`, `/srv/agents`,
`/etc/arpagona-api`, `/var/lib/arpagona-api`, `/var/backups/agentcore`.

Le module `demo_pme.py` n'importe ni `urllib`, ni `socket`, ni `smtplib` : un test statique le
vérifie. Aucune écriture dans la base réelle : la démo ne connaît que son fichier SQLite.
La page cliente refuse, pendant la démo, tout appel réseau hors `/api/demo/pme/*`, `/api/me`,
`/api/login`, `/api/logout`, `/api/health`.

## Cycle quotidien

- **Déclencheur réel** : le fil `demo-pme-quotidien` (dans le service démo) appelle chaque 20 s
  `cycle_quotidien()` ; il n'ajoute la journée qu'une fois par date réelle, après l'heure
  configurée (`ARPAGONA_DEMO_PME_HEURE`, défaut `06:30`, fuseau Europe/Paris). Journal :
  `declencheur_reel`, `premiere_declenchement_reel`, `derniere_quotidienne_reelle`.
- **Mode accéléré** (bouton « Avancer 1 jour » ou `POST /api/demo/pme/avancer`) : jours marqués
  `accelere`, jamais comptés comme déclenchement réel. Sert aux preuves et aux démos.
- **Idempotence / reprise** : `jours.date` est clé primaire ; `_appliquer_jour` refuse une date
  déjà écrite ; chaque journée est une transaction (journée + événements + documents + scène +
  tâche d'agent + journal). Une coupure avant commit ne laisse rien ; une coupure après commit
  est reprise sans doublon.
- **Agent réel** : chaque journée crée une tâche « note de pilotage ». Le fil démo appelle
  l'agent Hermès dédié (session `demo-pme-<date>`, clé d'idempotence `demo-pme-agent-<date>-<id>`),
  stocke la réponse dans le journal. Aucun outil externe accordé à l'agent (`api_server: []`).

## Commandes de démonstration (boutons de l'interface ou API)

- `POST /api/demo/pme/avancer {"jours":1}` — journée accélérée.
- `POST /api/demo/pme/evenement {"type":"demande_devis|panne_machine|retard_fournisseur|anomalie|paiement"}` —
  événement à la demande pendant un rendez-vous.
- `POST /api/demo/pme/validation {"id":N,"decision":"valide|refuse"}` — validation humaine,
  **effet simulé**.
- `POST /api/demo/pme/instantane {"nom":"rdv-2026-12-23"}` — photographie complète de la chronologie.
- `POST /api/demo/pme/rejouer {"nom":"…","jours":3}` — rejeu **sur une copie jetable** reconstruite
  depuis l'instantané ; renvoie `chronologie_inchangee: true` (empreinte avant/après).
- `POST /api/demo/pme/agent/executer {}` — exécute la note en attente avec l'agent réel.
- `GET /api/demo/pme/etat`, `GET /api/demo/pme/section/{entreprise,devis,commandes,production,fournisseurs,factures,anomalies,journal,scenes,instantanes}`.

## Accès privé (strictement interne)

- URL depuis l'iMac de Thibaud (192.168.68.67) : `https://192.168.68.240:8751/` ; via WireGuard (pair de Thibaud, 10.68.100.3) : `https://10.68.100.1:8751/`.
- Le poste GONA (192.168.68.58) n'est **pas** autorisé : la démo n'est pas joignable depuis la machine personnelle.
- Compte unique : `thibaud`. Le mot de passe est tiré à l'installation et conservé **uniquement** dans
  `/etc/arpagona-demo/identifiants.txt` (root, `0600`). Pour l'afficher :
  `ssh agentcore 'sudo cat /etc/arpagona-demo/identifiants.txt'`.
- Aucun vhost Cloudflare, aucun tunnel, aucune redirection : le pare-feu nftables et nginx n'acceptent 8751 que
  depuis l'iMac `192.168.68.67`, la VM elle-même `192.168.68.240` et le pair WireGuard `10.68.100.3` ; tout le reste est refusé.

## Installation, sauvegarde, retour arrière

- Release démo : `/opt/arpagona/demo-releases/<commit>`, lien `/opt/arpagona/demo-current`.
  **`/opt/arpagona/current` (instance réelle) n'est pas modifié.**
- Script : `deploy/atlas/demo-pme.sh install <archive.tar.gz> <commit> | backup | rollback [sauvegarde] | status`.
  L'archive est `git archive --format=tar.gz <commit> services apps deploy scripts tests`.
- Sauvegarde avant toute mise à jour : `/var/backups/arpagona-demo/<horodatage>/` (bases SQLite
  copiées par l'API SQLite, configuration, unités, nginx, pare-feu, `SHA256SUMS` vérifié).
- Retour arrière : `rollback` remet release, bases, configuration, unités, nginx et pare-feu de la
  dernière sauvegarde, sans toucher à l'instance réelle.

## Repérage des scènes et captures (côté Atlas)

Chaque journée produit des **scènes** (`section/scenes`) : titre, narration courte, écran cible,
angle conseillé (`vertical` / `horizontal`). Ce sont les plans à filmer/capturer.
`scripts/demo_pme_capture.mjs` (Chromium headless + CDP, côté Atlas) se connecte à la vraie
interface, capture chaque section en **390×844** (vertical) et **1440×900** (horizontal), et écrit
`manifeste.json`. Sortie par défaut : `/var/lib/arpagona-demo/captures/<date>/`. Aucun transfert
automatique vers GONA.

Exemple vidéo (montage simple des captures verticales, ffmpeg) :
`ffmpeg -framerate 1/3 -pattern_type glob -i 'captures/*/vertical-*.png' -vf "scale=1080:2340:force_original_aspect_ratio=decrease,pad=1080:2340:(ow-iw)/2:(oh-ih)/2,format=yuv420p" -r 30 exemple.mp4`.

## Installation duplicable plus tard chez un client (non faite maintenant)

Même procédure, avec les valeurs propres au client :
1. `demo-pme.sh install` sur une VM dédiée du client, avec son propre utilisateur, sa propre base,
   sa propre clé Hermès et un jeton de modèle propre (jamais un secret copié d'une autre instance).
2. Graine et date de départ fixées par configuration (`ARPAGONA_DEMO_PME_SEED`, data synthétique
   reproductible) — jamais de données client importées.
3. Accès restreint à l'identité du client (VPN ou SSO), compte(s) nominatif(s), pas d'ouverture publique.
4. Recette de cloisonnement rejouée (voir ci-dessous) avant tout rendez-vous.

## Limites connues

- L'exemple vidéo est un montage simple de captures réelles (sans voix) ; la voix Estelle et le
  brief Astra ne sont pas intégrés ici.
- Les captures sont prises sur `http://127.0.0.1:8751` (interne VM) ; le TLS LAN est vérifié
  séparément par `curl -k` avec session.
- Le modèle de la démo dépend du relais LLM du banc (192.168.68.20:8899) ; s'il est arrêté,
  l'agent échoue proprement (`echec`, erreur conservée) sans bloquer le cycle des journées.
- La première quotidienne réelle exige que le service tourne à l'heure configurée ; c'est ce qui
  la distingue d'une journée accélérée.
