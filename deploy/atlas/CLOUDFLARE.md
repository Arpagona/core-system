# Accès Internet via Cloudflare Access (sans WireGuard)

Décision du 30/11/2026 : Mission Control accessible depuis Internet, protégé par Cloudflare Access avec double
authentification. WireGuard reste le secours. **En service depuis le 30/11/2026** (NS Cloudflare, tunnel et vérification actifs sur agentcore).

```
navigateur/APK ──HTTPS──> Cloudflare (Access : e-mail + MFA) ──tunnel sortant──> cloudflared (agentcore)
   └─> nginx 127.0.0.1:8720/8721 ──auth_request──> cf-access-verify 127.0.0.1:8722 (jeton, aud, compte)
         ├─ atlas.arpagona.com → API Atlas 127.0.0.1:8700 (login applicatif conservé)
         └─ gona.arpagona.com  → tunnel inversé Ryzen 127.0.0.1:18710 (GONA)
```

Aucun port entrant nouveau : `cloudflared` se connecte vers l'extérieur ; les trois ports ajoutés sont en `127.0.0.1`.
Les blocs WireGuard existants (`10.68.100.1:8700/8710`) ne sont pas modifiés.

## Défense en profondeur
1. Cloudflare Access : identité + MFA indépendant (TOTP ou clé de sécurité), un jeu de règles par application.
2. Origine : `services/cf-access` vérifie `Cf-Access-Jwt-Assertion` (RS256, certificats de l'équipe, `iss`, `exp`, `nbf`, `aud` propre à
   l'application, liste de comptes). Sans jeton valide : 401, et le backend n'est jamais atteint. Échec = fermé (certificats injoignables et inconnus → refus).
3. Application : login Mission Control inchangé ; cookies `Secure; HttpOnly; SameSite=Strict` (forcés par nginx).

## Fichiers
| Fichier | Rôle |
|---|---|
| `services/cf-access/cf_access.py`, `verify_server.py` | vérification du jeton + point `auth_request` (stdlib seule) |
| `deploy/atlas/cloudflare/access-nginx.conf.example` | 2 blocs nginx loopback (à inclure dans `http {}`) |
| `deploy/atlas/cloudflare/arpagona-cf-verify.service` | unité de la vérification (durcie, utilisateur `arpagona-api`) |
| `deploy/atlas/cloudflare/cf-access.env.example` | domaine d'équipe, `aud`, comptes (valeurs publiques) |
| `deploy/atlas/cloudflare/cloudflared-config.yml.example`, `cloudflared.service` | tunnel, ingress vers loopback |
| `deploy/atlas/cloudflare/access-header.conf.example` | secret partagé nginx → application (identité Access, PR #93) |
| `deploy/atlas/cloudflare/retour-arriere.sh` | retour arrière en une commande |

## Jeton API Cloudflare à demander (minimum)
Créer un jeton **personnalisé** (Mon profil → Jetons API), valable 30 jours, restreint au compte et à la zone `arpagona.com`, à déposer dans `~/.config/arpagona-secrets/cloudflare_token` (700/600) :

| Portée | Permission | Usage |
|---|---|---|
| Compte | **Cloudflare Tunnel : Edit** | créer le tunnel `arpagona-mc`, lire son identifiant |
| Compte | **Access: Apps and Policies : Edit** | 2 applications, 2 politiques |
| Compte | **Access: Organizations, Identity Providers, and Groups : Edit** | MFA indépendant au niveau organisation (`PUT /access/organizations`) |
| Zone `arpagona.com` | **DNS : Edit** | CNAME `atlas` et `gona` vers le tunnel (et import de la zone si le jeton le permet) |
| Zone `arpagona.com` | **Zone : Read** | retrouver l'identifiant de zone |

Exclus volontairement : Zone Edit/Settings, WAF, SSL, Workers, Billing, Account Settings Write, accès « toutes les zones ».
Intitulés relevés dans la documentation Cloudflare du 30/11/2026 ; vérifier les libellés exacts dans l'écran de création (ils changent parfois).
Faits à la main dans le tableau de bord (hors jeton) : ajout de la zone `arpagona.com` (plan Free), activation de Zero Trust (plan Free, peut demander une carte bancaire : **décision d'argent/identité pour Thibaud**, rien n'est facturé sur Free).
Jeton Hostinger : facultatif ; sans lui, Thibaud change lui-même les 2 serveurs de noms dans hPanel.

## Étapes (avec jeton)
1. **Avant tout** : sauvegarder la zone actuelle (`reports/2026-11-30-mc-https/zone-arpagona.com.txt`) et la comparer à l'onglet DNS de hPanel (les noms inconnus de `dig` n'y figurent pas).
2. Dashboard : ajouter `arpagona.com` (Free). Importer le fichier de zone (les entrées site/mail en **DNS only**, nuage gris). **Ne pas changer les NS.**
3. Vérifier la zone importée : `dig @<ns Cloudflare attribué> arpagona.com MX/TXT/A` ≡ `dig @ns1.dns-parking.com …` (A, AAAA, MX, SPF, DMARC, DKIM `hostingermail-a/b/c`, autodiscover, autoconfig, vérification Google).
4. Zero Trust : créer l'équipe (`<equipe>.cloudflareaccess.com`). Méthode de connexion : code à usage unique par e-mail. Activer **MFA indépendant** (TOTP et clé de sécurité) avec « Appliquer par défaut » ; durée d'authentification courte (ex. 8 h) ; prévoir l'enrôlement des deux comptes avant de verrouiller.
5. Applications Access (auto-hébergées, durée de session 8 h) :
   - `atlas.arpagona.com` : politique **Allow** e-mails exacts Thibaud + Maël, MFA requis ; noter l'`aud`.
   - `gona.arpagona.com` : politique **Allow** e-mail exact Thibaud seul, MFA requis ; noter l'`aud`. Maël refusé.
   - Aucune règle Bypass, aucun « tout le domaine e-mail ».
6. Tunnel (agentcore, tunnel géré localement) :
   ```bash
   # créer le tunnel via API (config_src=local) puis écrire /etc/cloudflared/<UUID>.json (root 600) ; jamais dans Git
   sudo install -d -m 755 /etc/cloudflared && sudo useradd --system --no-create-home --shell /usr/sbin/nologin cloudflared
   sudo cp deploy/atlas/cloudflare/cloudflared-config.yml.example /etc/cloudflared/config.yml   # remplacer <UUID_DU_TUNNEL>
   sudo chown root:cloudflared /etc/cloudflared/*.json && sudo chmod 640 /etc/cloudflared/*.json
   sudo cloudflared --config /etc/cloudflared/config.yml tunnel ingress validate
   ```
   CNAME proxifiés `atlas` et `gona` → `<UUID>.cfargotunnel.com`.
7. Origine (agentcore), **dans cet ordre** : déployer la release (`install` habituel, `current`/`previous`), copier `cf-access.env.example` → `/etc/arpagona-api/cf-access.env` (440, valeurs réelles), installer `arpagona-cf-verify.service` et l'activer ; sauvegarder `/etc/arpagona-tls/nginx.conf`, y inclure `access-nginx.conf.example`, `nginx -t`, `systemctl reload arpagona-tls`. Test local : sans jeton → `curl -i http://127.0.0.1:8720/api/health` = 401.
8. Changer les NS chez Hostinger vers ceux de Cloudflare (hPanel → Domaine → Serveurs de noms), **après** étape 3. Attendre « Active » côté Cloudflare, puis activer `cloudflared.service`.
9. Recette réelle (obligatoire avant fusion) : navigateur sans session → page Access ; Thibaud → MFA → login MC ; Maël sur Atlas oui, sur GONA refusé ; APK réel ; site vitrine et mail Hostinger inchangés (envoi/réception d'un message d'essai) ; `ss -ltnp` sans port non loopback nouveau ; scan externe de l'IP publique sans nouveau port.

## Retour arrière
Une commande côté serveur : `sudo deploy/atlas/cloudflare/retour-arriere.sh` (arrête et désactive le tunnel et la vérification ; WireGuard intact).
Côté DNS : hPanel → serveurs de noms `ns1.dns-parking.com` / `ns2.dns-parking.com` (la zone d'origine chez Hostinger n'est jamais supprimée). Propagation jusqu'à 24 h ; conserver le TTL court avant la bascule.

## Tests
`python3 -m unittest discover -s services/cf-access/tests` : jeton valide, absent, mauvais `aud`, expiré, signature forgée, algorithme `none`/HS256, `kid` inconnu, certificats injoignables, rotation de clés, compte non autorisé, et chaîne nginx réelle (ignorée si nginx est absent).
## Limites
Recette 30/11 : page Access + MFA sur atlas et gona, 401 à l'origine sans jeton ou avec jeton forgé, site et MX inchangés. Restent : APK réel, refus de Maël sur GONA, mail d'essai. Les certificats Access sont lus depuis `https://<équipe>.cloudflareaccess.com/cdn-cgi/access/certs` ; la lecture est sortante, mise en cache 1 h. Cloudflare termine le TLS : le trafic est visible de Cloudflare entre le navigateur et le tunnel.
