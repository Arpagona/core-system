#!/usr/bin/env bash
# Outils terminal + fichiers pour les agents personnels du BANC DE TEST (à lancer avec sudo). Rejouable.
#   apply     sauvegarde les config.yaml, active `terminal` et `file` sur le canal api_server (chat Mission
#             Control) de chaque agent, fixe terminal.cwd = <home>/workspace, redémarre les agents.
#   rollback  restaure la sauvegarde la plus récente (ou celle donnée en argument) et redémarre les agents.
#   status    affiche les outils actifs, le répertoire de travail et la sauvegarde disponible.
#
# Cadre de sécurité (le terminal tourne DANS le bac à sable du service arpagona-agent@<login>) :
#   - compte Unix propre (agent-<login>), pas de root, NoNewPrivileges : sudo est inopérant ;
#   - umask 0077, home 0700 : un agent ne lit pas le home d'un autre ;
#   - /etc/agentcore, /etc/arpagona-api, /var/lib/arpagona-api, /srv/hindsight-arpagona… : InaccessiblePaths ;
#   - ProtectSystem=strict : écriture limitée à /srv/agents/<login> et /srv/arpagona/clients (zone d'équipe) ;
#   - approbation des commandes dangereuses : défaut Hermès, non modifié ; plafonds de coût (API) inchangés.
# Risque résiduel connu : le terminal d'un agent lit les secrets de SON propre HERMES_HOME (.env, jetons).
# Réservé au banc de test : le cahier des charges produit (N-10) garde « pas de terminal » pour la beta client.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }
LOGINS="${ARPAGONA_BANC_LOGINS:-mael thibaud}"
TOOLS="${ARPAGONA_BANC_OUTILS:-terminal file}"
PLATFORM=api_server
CLI=/srv/hermes-arpagona/.hermes/hermes-agent/.hermes/bin/hermes
BACKUPS=/var/backups/arpagona-outils

# Le CLI n'est lisible que dans le bac à sable du service : on y entre (nsenter) avec l'identité de l'agent.
as_agent() {  # as_agent <login> <args hermes…>
  local login="$1"; shift
  local pid; pid="$(systemctl show -p MainPID --value "arpagona-agent@$login.service")"
  [ "${pid:-0}" -gt 0 ] || { echo "arpagona-agent@$login n'est pas actif" >&2; return 1; }
  (cd /tmp && nsenter -t "$pid" -m -- setpriv --reuid="agent-$login" --regid="agent-$login" \
     --groups=hermes-core,arpagona-equipe env HOME="/srv/agents/$login" HERMES_HOME="/srv/agents/$login/.hermes" \
     PYTHONDONTWRITEBYTECODE=1 "$CLI" "$@")
}

restart_all() {
  for l in $LOGINS; do systemctl restart "arpagona-agent@$l.service"; done
  for l in $LOGINS; do
    for _ in $(seq 1 30); do systemctl is-active --quiet "arpagona-agent@$l.service" && break; sleep 1; done
  done
  sleep 8
}

status_cmd() {
  for l in $LOGINS; do
    echo "== $l"
    as_agent "$l" tools list --platform "$PLATFORM" | grep -E "enabled" | grep -v disabled || true
    grep -E '^  cwd:|^  backend:' "/srv/agents/$l/.hermes/config.yaml" | head -2
  done
  ls -1d "$BACKUPS"/* 2>/dev/null | tail -3 || true
}

case "${1:-status}" in
  apply)
    ts="$(date +%Y%m%d-%H%M%S)"; dest="$BACKUPS/$ts"
    install -d -m 700 "$dest"
    for l in $LOGINS; do
      install -m 600 "/srv/agents/$l/.hermes/config.yaml" "$dest/$l.config.yaml"
    done
    (cd "$dest" && sha256sum ./*.yaml > SHA256SUMS)
    echo "sauvegarde : $dest"
    for l in $LOGINS; do
      install -d -m 700 -o "agent-$l" -g "agent-$l" "/srv/agents/$l/workspace"
      as_agent "$l" tools enable --platform "$PLATFORM" $TOOLS >/dev/null
      as_agent "$l" config set terminal.backend local >/dev/null
      as_agent "$l" config set terminal.cwd "/srv/agents/$l/workspace" >/dev/null
    done
    restart_all
    status_cmd
    echo "retour arrière : sudo bash $0 rollback"
    ;;
  rollback)
    src="${2:-$(ls -1d "$BACKUPS"/* | tail -1)}"
    [ -f "$src/SHA256SUMS" ] || { echo "sauvegarde introuvable : $src" >&2; exit 1; }
    (cd "$src" && sha256sum -c SHA256SUMS >/dev/null)
    for l in $LOGINS; do
      install -m 600 -o "agent-$l" -g "agent-$l" "$src/$l.config.yaml" "/srv/agents/$l/.hermes/config.yaml"
    done
    restart_all
    status_cmd
    echo "restauré depuis $src"
    ;;
  status) status_cmd ;;
  *) echo "usage : $0 apply|rollback [sauvegarde]|status" >&2; exit 2 ;;
esac
