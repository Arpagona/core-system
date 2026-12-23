#!/usr/bin/env bash
# Instance de démonstration dédiée « PME industrielle » sur Atlas (VM agentcore), à lancer en root.
# Usage :
#   demo-pme.sh install <archive.tar.gz> <commit>   installe / met à jour l'instance démo (sauvegarde avant)
#   demo-pme.sh backup                              sauvegarde base, config, unités, pare-feu
#   demo-pme.sh rollback [sauvegarde]               remet la démo dans l'état d'une sauvegarde
#   demo-pme.sh status                              état des services et de l'interface
# Ne touche JAMAIS : /opt/arpagona/current, arpagona-api, hermes-arpagona-gateway, /etc/arpagona-api,
# /var/lib/arpagona-api, /srv/agents, la démo Laura, ni aucune donnée réelle d'Atlas.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }

DEMO_USER=arpagona-demo
DEMO_HOME=/srv/arpagona-demo
HH=$DEMO_HOME/.hermes
STATE=/var/lib/arpagona-demo
CONF=/etc/arpagona-demo
RELEASES=/opt/arpagona/demo-releases
CURRENT=/opt/arpagona/demo-current
BACKUPS=/var/backups/arpagona-demo
LEGACY_HH=/srv/hermes-arpagona/.hermes
CLI=$LEGACY_HH/hermes-agent/.hermes/bin/hermes
PROXY_URL=${PROXY_URL:-http://192.168.68.20:8899/v1}
API_PORT=8750
HERMES_PORT=8645
TLS_CONF=/etc/arpagona-tls/nginx.conf
NFT_LAN=/etc/nftables.d/arpagona-lan.nft
NFT_WG=/etc/nftables.d/arpagona-wg.nft
NGINX_BLOCK='    # demo-pme : instance de démonstration dédiée (iMac de Thibaud et son pair WireGuard seulement)
    server {
        listen 192.168.68.240:8751 ssl;
        listen 10.68.100.1:8751 ssl;
        server_name _;
        allow 192.168.68.67;
        allow 192.168.68.240;
        allow 10.68.100.3;
        deny all;
        error_page 497 =308 https://$http_host$request_uri;
        add_header Strict-Transport-Security "max-age=3600" always;
        location / { proxy_pass http://127.0.0.1:8750; }
    }'

as_demo() { sudo -u "$DEMO_USER" env HOME="$DEMO_HOME" HERMES_HOME="$HH" PYTHONDONTWRITEBYTECODE=1 "$@"; }

copie_sqlite() {  # copie_sqlite <source> <destination> (sauvegarde cohérente même en WAL)
  python3 - "$1" "$2" <<'PY'
import sqlite3, sys
src = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
dst.close(); src.close()
PY
}

backup_cmd() {
  local ts dir
  ts="$(date +%Y%m%d-%H%M%S)"
  dir="$BACKUPS/$ts"
  install -d -m 700 "$BACKUPS" "$dir"
  [ -s "$STATE/arpagona.db" ] && copie_sqlite "$STATE/arpagona.db" "$dir/arpagona.db"
  [ -s "$STATE/demo/demo-pme.db" ] && copie_sqlite "$STATE/demo/demo-pme.db" "$dir/demo-pme.db"
  [ -d "$CONF" ] && cp -a "$CONF" "$dir/etc-arpagona-demo"
  for f in "$HH/config.yaml" "$HH/.env" "$HH/SOUL.md"; do [ -f "$f" ] && cp -a "$f" "$dir/"; done
  for f in /etc/systemd/system/arpagona-demo-api.service /etc/systemd/system/arpagona-demo-agent.service; do
    [ -f "$f" ] && cp -a "$f" "$dir/"
  done
  [ -f "$TLS_CONF" ] && cp -a "$TLS_CONF" "$dir/nginx.conf"
  [ -f "$NFT_LAN" ] && cp -a "$NFT_LAN" "$dir/arpagona-lan.nft"
  [ -f "$NFT_WG" ] && cp -a "$NFT_WG" "$dir/arpagona-wg.nft"
  readlink "$CURRENT" > "$dir/demo-current-target" 2>/dev/null || true
  (cd "$dir" && find . -maxdepth 1 -type f ! -name SHA256SUMS -printf '%f\n' | sort | xargs -r sha256sum > SHA256SUMS && sha256sum -c SHA256SUMS >/dev/null)
  echo "$dir" > "$BACKUPS/last"
  echo "sauvegarde démo : $dir"
}

install_cmd() {
  local archive="$1" version="$2"
  [[ "$version" =~ ^[0-9a-f]{7,40}$ ]] || { echo "version attendue : empreinte de commit" >&2; exit 1; }
  [ -f "$archive" ] || { echo "archive introuvable : $archive" >&2; exit 1; }
  if [ -d "$STATE" ] || [ -f /etc/systemd/system/arpagona-demo-api.service ]; then backup_cmd; else install -d -m 700 "$BACKUPS"; fi

  id "$DEMO_USER" >/dev/null 2>&1 || useradd --system --create-home --home-dir "$DEMO_HOME" \
    --shell /usr/sbin/nologin --user-group "$DEMO_USER"
  getent group hermes-core >/dev/null && usermod -aG hermes-core "$DEMO_USER" || true
  install -d -m 755 "$RELEASES"
  install -d -m 700 -o "$DEMO_USER" -g "$DEMO_USER" "$STATE" "$STATE/demo"
  install -d -m 750 -o root -g "$DEMO_USER" "$CONF"

  local rel="$RELEASES/$version"
  rm -rf "$rel.tmp"; mkdir -p "$rel.tmp"
  tar -xzf "$archive" -C "$rel.tmp"
  rm -rf "$rel"; mv "$rel.tmp" "$rel"
  ln -sfn "$rel" "$CURRENT"

  # Secrets propres à l'instance démo (jamais ceux de l'instance réelle).
  [ -s "$CONF/hermes_key" ] || (umask 077; openssl rand -hex 32 > "$CONF/hermes_key")
  chown root:"$DEMO_USER" "$CONF/hermes_key"; chmod 640 "$CONF/hermes_key"
  if [ ! -s "$CONF/identifiants.txt" ]; then
    local mdp; mdp="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-20)"
    (umask 077; printf 'login: thibaud\nmot de passe: %s\n' "$mdp" > "$CONF/identifiants.txt")
  fi
  chown root:root "$CONF/identifiants.txt"; chmod 600 "$CONF/identifiants.txt"
  [ -s "$CONF/bench_token" ] || { echo "jeton du relais LLM absent : $CONF/bench_token" >&2; exit 1; }
  chown root:"$DEMO_USER" "$CONF/bench_token"; chmod 640 "$CONF/bench_token"

  # Foyer Hermès de la démo : état, sessions et configuration propres (code partagé en lecture seule).
  install -d -m 700 -o "$DEMO_USER" -g "$DEMO_USER" "$DEMO_HOME" "$HH" "$HH/plugins" "$HH/sessions"
  if [ ! -f "$HH/config.yaml" ]; then
    install -m 600 -o "$DEMO_USER" -g "$DEMO_USER" "$LEGACY_HH/config.yaml" "$HH/config.yaml"
    python3 - "$HH/config.yaml" <<'PY'
import sys, yaml
p = sys.argv[1]
c = yaml.safe_load(open(p, encoding="utf-8"))
c.setdefault("plugins", {})
c["plugins"]["enabled"] = []
c["plugins"]["disabled"] = []
c["_default_plugins_installed"] = []
pts = c.get("platform_toolsets") or {}
pts["api_server"] = []
pts["cli"] = []
c["platform_toolsets"] = pts
mem = c.get("memory") or {}
mem.pop("provider", None)
mem["memory_enabled"] = False
mem["user_profile_enabled"] = False
c["memory"] = mem
m = c.setdefault("model", {})
m["default"] = "deepseek-v4.1-flash"
m["provider"] = "opencode-go"
c["gateway"] = {**(c.get("gateway") or {}), "multiplex_profiles": True}
yaml.safe_dump(c, open(p, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
PY
    chown "$DEMO_USER":"$DEMO_USER" "$HH/config.yaml"
  fi
  if [ ! -f "$HH/.env" ]; then
    (umask 077
     {
       echo "API_SERVER_ENABLED=true"
       echo "API_SERVER_HOST=127.0.0.1"
       echo "API_SERVER_PORT=$HERMES_PORT"
       echo "API_SERVER_KEY=$(cat "$CONF/hermes_key")"
       echo "OPENCODE_GO_API_KEY=$(cat "$CONF/bench_token")"
       echo "OPENCODE_GO_BASE_URL=$PROXY_URL"
     } > "$HH/.env")
    chown "$DEMO_USER":"$DEMO_USER" "$HH/.env"
  fi
  if [ ! -f "$HH/SOUL.md" ]; then
    cat > "$HH/SOUL.md" <<'SOUL'
Tu es le copilote d'une PME industrielle FICTIVE de démonstration (« Métallerie des Deux Ponts »).
Tu écris des notes de pilotage courtes en français, à partir des événements du jour que l'on te donne.
Tu ne disposes d'aucun outil externe : ni courriel, ni paiement, ni publication, ni terminal.
Termine toujours ta note par « Simulation uniquement. ».
SOUL
    chown "$DEMO_USER":"$DEMO_USER" "$HH/SOUL.md"; chmod 600 "$HH/SOUL.md"
  fi
  as_demo env HERMES_RUNTIME_DIR="$HH/tools" "$CLI" pm repair >/dev/null 2>&1 || true   # environnement propre à la démo

  # Unités, pare-feu, proxy TLS.
  install -m 644 "$CURRENT/deploy/atlas/demo-pme-api.service" /etc/systemd/system/arpagona-demo-api.service
  install -m 644 "$CURRENT/deploy/atlas/demo-pme-agent.service" /etc/systemd/system/arpagona-demo-agent.service
  install -m 644 "$CURRENT/deploy/atlas/arpagona-lan.nft" "$NFT_LAN"
  install -m 644 "$CURRENT/deploy/atlas/arpagona-wg.nft" "$NFT_WG"
  nft -f "$NFT_LAN"
  nft -f "$NFT_WG"
  python3 - "$TLS_CONF" <<PY
import sys
p = sys.argv[1]
lines = open(p, encoding="utf-8").read().splitlines()
# retire un éventuel ancien bloc demo-pme (idempotence)
if any("# demo-pme" in l for l in lines):
    a = next(k for k, l in enumerate(lines) if "# demo-pme" in l)
    b = next(k for k in range(a + 1, len(lines)) if lines[k] == "    }")
    del lines[a:b + 1]
idx = max(k for k, l in enumerate(lines) if l.strip() == "}")
lines[idx:idx] = '''$NGINX_BLOCK'''.splitlines()
open(p, "w", encoding="utf-8").write("\\n".join(lines) + "\\n")
PY
  nginx -t -c "$TLS_CONF"
  systemctl daemon-reload
  systemctl enable arpagona-demo-agent.service arpagona-demo-api.service >/dev/null
  systemctl restart arpagona-demo-agent.service
  systemctl restart arpagona-demo-api.service
  systemctl reload arpagona-tls

  # Compte unique de la démo (mot de passe propre au fichier identifiants.txt, jamais affiché).
  local a_cree
  a_cree="$(python3 - "$STATE/arpagona.db" <<'PY'
import sqlite3, sys
try:
    db = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
    print(db.execute("SELECT COUNT(*) FROM users WHERE login='thibaud'").fetchone()[0])
except Exception:
    print(0)
PY
)"
  if [ "$a_cree" = "0" ]; then
    awk -F': ' '/mot de passe/{print $2}' "$CONF/identifiants.txt" | \
      sudo -u "$DEMO_USER" env ARPAGONA_DB="$STATE/arpagona.db" PYTHONPATH="$CURRENT/services/arpagona-api" \
        python3 -m arpagona_api.manage add-user thibaud --name "Thibaud (démo)" --password-stdin
  fi
  sleep 2
  status_cmd
}

rollback_cmd() {
  local dir="${1:-}"
  [ -n "$dir" ] || dir="$(cat "$BACKUPS/last" 2>/dev/null || true)"
  [ -d "$dir" ] || { echo "sauvegarde introuvable" >&2; exit 1; }
  echo "retour arrière démo depuis $dir"
  systemctl stop arpagona-demo-api.service arpagona-demo-agent.service 2>/dev/null || true
  if [ -f "$dir/demo-current-target" ] && [ -s "$dir/demo-current-target" ]; then
    local cible; cible="$(cat "$dir/demo-current-target")"
    [ -d "$cible" ] && ln -sfn "$cible" "$CURRENT"
  fi
  [ -f "$dir/arpagona.db" ] && install -m 600 -o "$DEMO_USER" -g "$DEMO_USER" "$dir/arpagona.db" "$STATE/arpagona.db"
  [ -f "$dir/demo-pme.db" ] && install -m 600 -o "$DEMO_USER" -g "$DEMO_USER" "$dir/demo-pme.db" "$STATE/demo/demo-pme.db"
  [ -d "$dir/etc-arpagona-demo" ] && cp -a "$dir/etc-arpagona-demo/." "$CONF/"
  [ -f "$dir/config.yaml" ] && install -m 600 -o "$DEMO_USER" -g "$DEMO_USER" "$dir/config.yaml" "$HH/config.yaml"
  [ -f "$dir/.env" ] && install -m 600 -o "$DEMO_USER" -g "$DEMO_USER" "$dir/.env" "$HH/.env"
  [ -f "$dir/nginx.conf" ] && cp -a "$dir/nginx.conf" "$TLS_CONF"
  [ -f "$dir/arpagona-lan.nft" ] && cp -a "$dir/arpagona-lan.nft" "$NFT_LAN"
  [ -f "$dir/arpagona-wg.nft" ] && cp -a "$dir/arpagona-wg.nft" "$NFT_WG"
  nft -f "$NFT_LAN" 2>/dev/null || true
  nft -f "$NFT_WG" 2>/dev/null || true
  nginx -t -c "$TLS_CONF" && systemctl reload arpagona-tls 2>/dev/null || true
  systemctl daemon-reload
  systemctl start arpagona-demo-agent.service arpagona-demo-api.service
  sleep 2
  status_cmd
}

status_cmd() {
  echo "== services démo"
  systemctl is-active arpagona-demo-api.service arpagona-demo-agent.service || true
  echo "== santé API démo"
  curl -fsS "http://127.0.0.1:$API_PORT/api/health" || true; echo
  echo "== base PME (journées, scènes, validations, agents)"
  python3 - "$STATE/demo/demo-pme.db" <<'PY' 2>/dev/null || echo "base PME absente"
import sqlite3, sys
db = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
for t in ("jours", "scenes", "evenements", "validations", "agents"):
    print(f"{t}: {db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
print("jour courant:", db.execute("SELECT value FROM meta WHERE key='jour_courant'").fetchone()[0])
PY
}

case "${1:-status}" in
  install) install_cmd "${2:?archive}" "${3:?commit}" ;;
  backup) backup_cmd ;;
  rollback) rollback_cmd "${2:-}" ;;
  status) status_cmd ;;
  *) echo "usage : $0 install <archive> <commit> | backup | rollback [sauvegarde] | status" >&2; exit 2 ;;
esac
