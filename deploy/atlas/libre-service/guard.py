#!/usr/bin/env python3
"""Garde de config d'un agent personnel ARPAGONA (tourne avec l'identité de l'agent).

  guard.py <login> --check   vérifie sans rien changer (code 1 si problème) — utilisé par `arpagona-outil verifier`
  guard.py <login> --fix     (ExecStartPre à chaque démarrage) répare :
      - config.yaml illisible  -> remet la dernière config saine ;
      - réglages imposés par l'API manquants (toolset `arpagona` du canal api_server, plugins ARPAGONA)
        -> les remet, le reste de la config de l'agent est conservé ;
      - variables imposées de .env (API_SERVER_*, ARPAGONA_*, HINDSIGHT_*) -> remises à la valeur du déploiement.
Toute correction est écrite dans ~/.hermes/restart-log.
"""
import os, re, sys, time, shutil
import yaml

login = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "--check"
HH = f"/srv/agents/{login}/.hermes"
ST = f"/var/lib/arpagona-restart/{login}"
CFG, ENV = f"{HH}/config.yaml", f"{HH}/.env"
REQ_TOOLSET = ("platform_toolsets", "api_server", "arpagona")
REQ_PLUGINS = ["arpagona-core", "arpagona-equipe", "arpagona-mail", "session-lifecycle"]
IMPOSED_PREFIXES = ("API_SERVER_", "ARPAGONA_", "HINDSIGHT_")
problems, fixes = [], []

def log(msg):
    try:
        with open(f"{HH}/restart-log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} garde : {msg}\n")
    except OSError:
        pass

def write_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)

def load_cfg(path):
    with open(path) as f:
        d = yaml.safe_load(f)
    if not isinstance(d, dict):
        raise ValueError("la racine de config.yaml n'est pas un dictionnaire")
    return d

data = None
try:
    data = load_cfg(CFG)
except Exception as e:  # YAML invalide
    problems.append(f"config.yaml illisible : {str(e).splitlines()[0][:160]}")
    if mode == "--fix":
        good = f"{ST}/good/config.yaml"
        if os.path.exists(good):
            shutil.copyfile(good, CFG + ".tmp"); os.chmod(CFG + ".tmp", 0o600); os.replace(CFG + ".tmp", CFG)
            data = load_cfg(CFG)
            fixes.append("config.yaml illisible -> dernière config saine remise")
        else:
            fixes.append("config.yaml illisible et aucune config saine enregistrée")

if data is not None:
    ts = data.setdefault("platform_toolsets", {}) if isinstance(data.get("platform_toolsets", {}), dict) else None
    changed = False
    if ts is None:
        problems.append("platform_toolsets n'est pas un dictionnaire"); data["platform_toolsets"] = ts = {}; changed = True
    api = ts.get("api_server")
    if not isinstance(api, list) or REQ_TOOLSET[2] not in api:
        problems.append("toolset imposé `arpagona` absent de platform_toolsets.api_server")
        ts["api_server"] = (api if isinstance(api, list) else []) + ["arpagona"]; changed = True
    plugins = data.get("plugins")
    if not isinstance(plugins, dict):
        plugins = {}; data["plugins"] = plugins
    enabled = plugins.get("enabled")
    enabled = enabled if isinstance(enabled, list) else []
    missing = [p for p in REQ_PLUGINS if p not in enabled]
    if missing:
        problems.append("plugins imposés absents : " + ", ".join(missing))
        plugins["enabled"] = enabled + missing; changed = True
    disabled = plugins.get("disabled")
    if isinstance(disabled, list) and any(p in disabled for p in REQ_PLUGINS):
        problems.append("plugins imposés présents dans plugins.disabled")
        plugins["disabled"] = [p for p in disabled if p not in REQ_PLUGINS]; changed = True
    mcp = data.get("mcp_servers")
    if mcp is not None and not isinstance(mcp, dict):
        problems.append("mcp_servers doit être un dictionnaire {nom: {command, args, env}}")
    if changed and mode == "--fix":
        write_atomic(CFG, yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
        fixes.append("réglages imposés remis dans config.yaml (les commentaires du fichier sont perdus, le reste est conservé)")

# .env : variables imposées par le déploiement
imposed = {}
try:
    for line in open(f"{ST}/imposed.env"):
        line = line.rstrip("\n")
        if "=" in line and line.startswith(IMPOSED_PREFIXES):
            k, v = line.split("=", 1); imposed[k] = v
except OSError:
    pass
try:
    env_text = open(ENV).read()
except OSError:
    env_text = ""
    problems.append(".env illisible ou absent")
cur = dict(l.split("=", 1) for l in env_text.splitlines() if "=" in l and not l.lstrip().startswith("#"))
bad = [k for k, v in imposed.items() if cur.get(k, "").strip().strip('"\'') != v.strip().strip('"\'')]
if bad:
    problems.append("variables imposées modifiées ou absentes dans .env : " + ", ".join(bad))
    if mode == "--fix":
        lines = env_text.splitlines()
        for k in bad:
            lines = [l for l in lines if not re.match(rf"\s*{re.escape(k)}=", l)] + [f"{k}={imposed[k]}"]
        write_atomic(ENV, "\n".join(lines) + "\n")
        fixes.append("variables imposées remises dans .env : " + ", ".join(bad))

if mode == "--fix":
    for f in fixes:
        log(f)
    sys.exit(0)
for p in problems:
    print("PROBLÈME :", p)
print("config OK" if not problems else "")
sys.exit(1 if problems else 0)
