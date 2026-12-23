#!/usr/bin/env bash
# « Ce que l'agent retient » : branche la console de mémoire du portier Hindsight sur l'API Mission Control.
#
#   apply     sauvegarde la configuration, crée le jeton de la console, l'ajoute à gate.json, écrit memory.json
#             et le fichier de service de l'API, redémarre le portier puis l'API, relit l'état.
#   configure même chose SANS redémarrage (appelé par agents-perso.sh install, qui réécrit gate.json).
#   rollback  [horodatage]  restaure la configuration sauvegardée (par défaut la plus récente) et redémarre.
#   status    état des fichiers, du portier (console) et de l'API. Aucune écriture.
#
# Ne lit, ne copie, ne modifie AUCUN souvenir. Seuls des fichiers de configuration changent :
#   /etc/hindsight-gate/gate.json  (+ section "console")      /etc/arpagona-api/memory.json
#   /etc/arpagona-api/memory_console_token                     /etc/systemd/system/arpagona-api.service.d/memoire.conf
# La sauvegarde (copie des fichiers ci-dessus, SHA-256) est dans /var/backups/arpagona-memoire-console/<horodatage>/ (root, 0700).
set -euo pipefail

# MEMOIRE_SANDBOX=<dossier> : les chemins sont posés sous ce dossier et ni propriétaires, ni services, ni réseau ne sont touchés
# (tests unitaires de la CI). Sans cette variable : chemins réels de la VM, root exigé.
ROOT="${MEMOIRE_SANDBOX:-}"
GATE_CONF="$ROOT/etc/hindsight-gate"
API_CONF="$ROOT/etc/arpagona-api"
DROPIN="$ROOT/etc/systemd/system/arpagona-api.service.d/memoire.conf"
TOKEN="$API_CONF/memory_console_token"
MEMORY_JSON="$API_CONF/memory.json"
BACKUPS="$ROOT/var/backups/arpagona-memoire-console"
CONSOLE_PORT="${ARPAGONA_CONSOLE_PORT:-18890}"

need_root() { [ -n "$ROOT" ] || [ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }; }
own() { [ -n "$ROOT" ] || chown "$1" "$2"; }
svc() { [ -n "$ROOT" ] || systemctl "$@"; }

backup() {
  local dir="$BACKUPS/$(date +%Y%m%d-%H%M%S)"
  install -d -m 700 "$BACKUPS" "$dir"
  for f in "$GATE_CONF/gate.json" "$MEMORY_JSON" "$TOKEN" "$DROPIN"; do
    if [ -e "$f" ]; then cp -p "$f" "$dir/$(basename "$f")"; else : > "$dir/$(basename "$f").absent"; fi
  done
  (cd "$dir" && sha256sum -- * > SHA256SUMS && sha256sum -c --quiet SHA256SUMS)
  echo "$dir"
}

configure() {
  [ -s "$GATE_CONF/gate.json" ] || { echo "gate.json absent : le portier n'est pas installé" >&2; exit 1; }
  if [ ! -s "$TOKEN" ]; then
    (umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$TOKEN")
  fi
  own root:arpagona-api "$TOKEN"; chmod 640 "$TOKEN"
  python3 - "$GATE_CONF/gate.json" "$TOKEN" "$MEMORY_JSON" "$CONSOLE_PORT" "$API_CONF" <<'PY'
import hashlib, json, sys
gate_path, token_path, memory_path, port, api_conf = sys.argv[1:]
gate = json.load(open(gate_path, encoding="utf-8"))
token = open(token_path, encoding="ascii").read().strip()
gate["console"] = {"port": int(port), "token_sha256": hashlib.sha256(token.encode()).hexdigest()}
banks = {t["name"]: t["bank"] for t in gate["tenants"]}
if int(port) in {int(t["port"]) for t in gate["tenants"]}:
    sys.exit("port de console déjà pris par un agent")
json.dump(gate, open(gate_path, "w", encoding="utf-8"), ensure_ascii=False)
open(gate_path, "a").write("\n")
json.dump({"console_url": f"http://127.0.0.1:{port}", "console_token_file": token_path,
           "team_bank": gate["team_bank"], "banks": banks}, open(memory_path, "w", encoding="utf-8"), ensure_ascii=False)
open(memory_path, "a").write("\n")
PY
  own root:hindsight-gate "$GATE_CONF/gate.json"; chmod 640 "$GATE_CONF/gate.json"
  own root:arpagona-api "$MEMORY_JSON"; chmod 640 "$MEMORY_JSON"
  install -d "$(dirname "$DROPIN")"
  printf '[Service]\nEnvironment=ARPAGONA_MEMORY_FILE=%s\n' "$MEMORY_JSON" > "$DROPIN"
  chmod 644 "$DROPIN"
}

restart_and_check() {
  svc daemon-reload
  svc restart hindsight-gate.service
  [ -n "$ROOT" ] || sleep 2
  svc restart arpagona-api.service
  [ -n "$ROOT" ] || sleep 2
  status
}

status() {
  echo "== fichiers"
  for f in "$GATE_CONF/gate.json" "$MEMORY_JSON" "$TOKEN" "$DROPIN"; do
    [ -e "$f" ] && printf '  présent  %s\n' "$f" || printf '  absent   %s\n' "$f"
  done
  echo "== portier / API"
  [ -n "$ROOT" ] || systemctl is-active hindsight-gate.service arpagona-api.service | paste -sd' ' | sed 's/^/  /'
  if [ -s "$TOKEN" ] && [ -z "$ROOT" ]; then
    local good bad
    good=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $(cat "$TOKEN")" "http://127.0.0.1:$CONSOLE_PORT/health" || true)
    bad=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer faux" "http://127.0.0.1:$CONSOLE_PORT/health" || true)
    echo "  console : jeton valide -> HTTP $good ; faux jeton -> HTTP $bad (attendu 200 puis 401)"
  fi
  [ -n "$ROOT" ] || echo "  API : $(curl -s http://127.0.0.1:8700/api/health || true)"
}

case "${1:-status}" in
  apply)     need_root; echo "sauvegarde : $(backup)"; configure; restart_and_check ;;
  configure) need_root; configure ;;
  rollback)
    need_root
    dir="$BACKUPS/${2:-$(ls -1 "$BACKUPS" | tail -1)}"
    [ -d "$dir" ] || { echo "sauvegarde introuvable : $dir" >&2; exit 1; }
    (cd "$dir" && sha256sum -c --quiet SHA256SUMS)
    for f in "$GATE_CONF/gate.json" "$MEMORY_JSON" "$TOKEN" "$DROPIN"; do
      b="$(basename "$f")"
      if [ -e "$dir/$b" ]; then cp -p "$dir/$b" "$f"; else rm -f "$f"; fi
    done
    own root:hindsight-gate "$GATE_CONF/gate.json"; chmod 640 "$GATE_CONF/gate.json"
    echo "restauré depuis $dir"; restart_and_check ;;
  status)    status ;;
  *) echo "usage : $0 apply|configure|rollback [horodatage]|status" >&2; exit 2 ;;
esac
