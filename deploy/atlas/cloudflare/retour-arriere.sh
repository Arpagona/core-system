#!/bin/bash
# Retour arrière en une commande : coupe le tunnel et la vérification. Aucun secret, aucun appel API.
# Étape DNS (manuelle, hPanel Hostinger > Domaine > DNS / Serveurs de noms) : remettre ns1.dns-parking.com et
# ns2.dns-parking.com, ou, avant tout changement de NS, ne rien faire (le tunnel seul n'ouvre rien).
set -euo pipefail
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
systemctl disable --now cloudflared.service 2>/dev/null || true
systemctl disable --now arpagona-cf-verify.service 2>/dev/null || true
echo "Tunnel et vérification arrêtés. Accès WireGuard inchangé."
echo "Reste à faire dans hPanel : NS = ns1.dns-parking.com / ns2.dns-parking.com (la zone d'origine est conservée)."
systemctl is-active cloudflared.service arpagona-cf-verify.service || true
