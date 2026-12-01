#!/usr/bin/env bash
# Libre-service « brancher ses outils » pour les agents personnels du BANC DE TEST (à lancer avec sudo). Rejouable.
#   apply     installe Node LTS + venv/uv, l'unité path de redémarrage par compte, le filet de sécurité
#             (sauvegarde, santé, restauration auto), le garde des réglages imposés et la skill « brancher-un-outil ».
#   rollback  désinstalle les unités et scripts (les config.yaml/.env des agents ne sont pas touchés ; Node/uv restent).
#   seed      ré-enregistre la config actuelle comme « dernière config saine » + variables imposées (à relancer
#             après agents-perso.sh ou toute mise à jour du déploiement).
#   status    état des unités, de Node/uv, des historiques.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
CONF=/etc/arpagona/libre-service.conf
LIB=/usr/local/lib/arpagona-libre-service
STATE=/var/lib/arpagona-restart
BACKUP=/var/backups/arpagona-libre-service
DROPIN=/etc/systemd/system/arpagona-agent@.service.d/libre-service.conf
FILES_SYS="/etc/systemd/system/arpagona-agent-restart@.path /etc/systemd/system/arpagona-agent-restart@.service $DROPIN /usr/local/sbin/arpagona-agent-restart /usr/local/bin/arpagona-outil $LIB"
logins() { [ -f "$CONF" ] && . "$CONF" || . "$HERE/libre-service.conf"; echo "$LOGINS"; }

install_node() {
  command -v node >/dev/null && { echo "node déjà présent : $(node -v)"; return; }
  local base=https://nodejs.org/dist ver
  ver="$(curl -fsS "$base/index.json" | python3 -c 'import json,sys; print(next(x["version"] for x in json.load(sys.stdin) if x["lts"]))')"
  local tgz="node-$ver-linux-x64.tar.xz" tmp; tmp="$(mktemp -d)"
  curl -fsS -o "$tmp/$tgz" "$base/$ver/$tgz"; curl -fsS -o "$tmp/SHASUMS256.txt" "$base/$ver/SHASUMS256.txt"
  (cd "$tmp" && grep " $tgz\$" SHASUMS256.txt | sha256sum -c -)
  tar -xJf "$tmp/$tgz" -C /opt; rm -rf "$tmp"
  chmod -R go-w "/opt/node-$ver-linux-x64"
  for b in node npm npx; do ln -sfn "/opt/node-$ver-linux-x64/bin/$b" "/usr/local/bin/$b"; done
  echo "node installé : $(node -v), npm $(npm -v)"
}
install_python_tools() {
  dpkg -s python3-venv >/dev/null 2>&1 && dpkg -s python3-pip >/dev/null 2>&1 || { apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends python3-venv python3-pip; }
  if ! command -v uv >/dev/null; then python3 -m venv /opt/uv && /opt/uv/bin/pip install -q uv && ln -sfn /opt/uv/bin/uv /usr/local/bin/uv && ln -sfn /opt/uv/bin/uvx /usr/local/bin/uvx; fi
  echo "uv : $(uv --version)"
}
seed() {
  for l in $(logins); do
    local hh="/srv/agents/$l/.hermes" st="$STATE/$l"
    install -d -m 750 -o root -g "agent-$l" "$st" "$st/good" "$st/backups" "$st/failed"
    runuser -u "agent-$l" -- cat "$hh/.env" | grep -E '^(API_SERVER_|ARPAGONA_|HINDSIGHT_)' > "$st/imposed.env" || true
    chown "root:agent-$l" "$st/imposed.env"; chmod 640 "$st/imposed.env"
    for f in config.yaml .env; do runuser -u "agent-$l" -- cat "$hh/$f" > "$st/good/$f"; chown "root:agent-$l" "$st/good/$f"; chmod 640 "$st/good/$f"; done
    echo "seed $l : config + .env enregistrés comme dernière config saine"
  done
}
install_skill() {
  for l in $(logins); do
    local d="/srv/agents/$l/.hermes/skills/arpagona/brancher-un-outil"
    # le dossier skills et SOUL.md doivent appartenir à l'agent (défaut constaté sur thibaud : propriétaire root)
    for f in "/srv/agents/$l/.hermes/skills" "/srv/agents/$l/.hermes/SOUL.md"; do
      [ "$(stat -c %U "$f" 2>/dev/null)" = root ] && chown "agent-$l:agent-$l" "$f" || true
    done
    runuser -u "agent-$l" -- mkdir -p "$d"
    runuser -u "agent-$l" -- tee "$d/SKILL.md" < "$HERE/skill/SKILL.md" >/dev/null
    # note courte dans SOUL.md (toujours chargé) : bloc géré entre marqueurs
    local soul="/srv/agents/$l/.hermes/SOUL.md" blk
    blk="$(printf '%s\n' '<!-- libre-service:debut -->' \
      '## Brancher un outil (libre-service)' \
      'Pour ajouter une clé, un serveur MCP, une skill ou un plugin, lis `~/.hermes/skills/arpagona/brancher-un-outil/SKILL.md` (outil fichier) puis utilise `arpagona-outil verifier|redemarrer|journal` (terminal). Réponds à l'"'"'utilisateur avant de redemander un redémarrage. Ne retire pas les réglages ARPAGONA imposés.' \
      '<!-- libre-service:fin -->')"
    runuser -u "agent-$l" -- python3 - "$soul" "$blk" <<'PY'
import re, sys
p, blk = sys.argv[1], sys.argv[2]
try: t = open(p).read()
except OSError: t = ""
t = re.sub(r"\n?<!-- libre-service:debut -->.*?<!-- libre-service:fin -->\n?", "\n", t, flags=re.S).rstrip("\n")
open(p, "w").write(t + "\n\n" + blk + "\n")
PY
    echo "skill + note SOUL.md : $l"
  done
}

case "${1:-status}" in
  apply)
    ts="$(date +%Y%m%d-%H%M%S)"; dest="$BACKUP/$ts"; install -d -m 700 "$dest"
    for l in $(logins); do cp -a "/srv/agents/$l/.hermes/config.yaml" "$dest/$l.config.yaml"; cp -a "/srv/agents/$l/.hermes/.env" "$dest/$l.env"; done
    echo "sauvegarde : $dest"
    install_node; install_python_tools
    install -d -m 755 /etc/arpagona "$LIB" "$(dirname "$DROPIN")"
    [ -f "$CONF" ] || install -m 644 "$HERE/libre-service.conf" "$CONF"
    install -m 755 "$HERE/arpagona-agent-restart" /usr/local/sbin/arpagona-agent-restart
    install -m 755 "$HERE/arpagona-outil" /usr/local/bin/arpagona-outil
    install -m 755 "$HERE/guard.py" "$LIB/guard.py"
    install -m 644 "$HERE/arpagona-agent-restart@.path" "$HERE/arpagona-agent-restart@.service" /etc/systemd/system/
    printf '[Service]\n# Garde des réglages imposés à CHAQUE démarrage (root, mais travaille avec l'"'"'identité de l'"'"'agent).\nExecStartPre=+/usr/sbin/runuser -u agent-%%i -- /usr/bin/python3 %s/guard.py %%i --fix\n' "$LIB" > "$DROPIN"
    systemctl daemon-reload
    seed
    for l in $(logins); do systemctl enable --now "arpagona-agent-restart@$l.path" >/dev/null 2>&1; done
    install_skill
    echo "installé. Les agents prendront le garde au prochain démarrage (ou : sudo arpagona-agent-restart rollback <login>)."
    echo "retour arrière : sudo bash $0 rollback"
    ;;
  seed) seed ;;
  rollback)
    for l in $(logins); do systemctl disable --now "arpagona-agent-restart@$l.path" 2>/dev/null || true; done
    rm -rf $FILES_SYS /etc/systemd/system/arpagona-agent@.service.d/libre-service.conf
    rmdir /etc/systemd/system/arpagona-agent@.service.d 2>/dev/null || true
    systemctl daemon-reload
    echo "désinstallé (config des agents, $STATE, Node et uv conservés)."
    ;;
  status)
    for l in $(logins); do echo "== $l"; systemctl is-enabled "arpagona-agent-restart@$l.path" 2>&1 || true; systemctl is-active "arpagona-agent-restart@$l.path" 2>&1 || true; tail -3 "/srv/agents/$l/.hermes/restart-log" 2>/dev/null || true; done
    command -v node >/dev/null && echo "node $(node -v)" || echo "node absent"; command -v uv >/dev/null && uv --version || echo "uv absent"
    ;;
  *) echo "usage : $0 apply|seed|rollback|status" >&2; exit 2 ;;
esac
