"""Quotas OpenAI Codex (5 h et semaine) du compte réellement utilisé par GONA, pour le menu de Mission Control.

Source : le suivi fournisseur du compte ChatGPT/Codex (« usage API » de Codex, celle de /usage dans Hermes), lu par
`agent.account_usage` de Hermes en LECTURE SEULE (aucun rafraîchissement ni rotation de jeton). Ce n'est ni le décompte
local de jetons, ni la facturation de l'API OpenAI.

Contrat de `snapshot()` : un dict sans secret (ni jeton, ni identifiant de compte, ni courriel) :
  {'ok': True, 'plan': 'Plus', 'fetched_at': ISO UTC, 'age_s': int, 'stale': bool,
   'windows': [{'key': '5h'|'7j', 'label', 'remaining_pct': int|None, 'used_pct', 'reset_at': ISO UTC|None,
                'reset_paris': 'HH:MM' ou 'sam. 26 déc. 23:31', 'available': bool, 'note': str|None}]}
  ou {'ok': False, 'reason': '…'}  (indisponible : AUCUNE estimation).
Désactivé par défaut (GONA_MC_QUOTAS=1 requis) : Atlas, sans identifiants Codex, ne l'active jamais.

Le module produit aussi le bloc `opencode` (OpenCode Go, modèle DeepSeek) : trois fenêtres (rolling ≈ 5 h, weekly, monthly),
même contrat sans secret, source GET https://opencode.ai/inference/go/v1/usage. La clé OPENCODE_GO_API_KEY est lue côté
serveur dans le fichier .env du profil et ne sort jamais. Voir `normalize_opencode()` et `opencode_snapshot()`.
"""
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')
TTL = int(os.environ.get('GONA_MC_QUOTAS_TTL', '300'))            # frais : 5 min (le suivi change au rythme des tours)
STALE_MAX = int(os.environ.get('GONA_MC_QUOTAS_STALE_MAX', '1800'))  # au-delà de 30 min sans mesure : indisponible
TIMEOUT = 25
WINDOWS = ((18000, '5h', '5 heures'), (604800, '7j', 'Semaine'))
JOURS = ('lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.')
MOIS = ('janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.')

# Exécuté dans le Python de Hermes : imprime le corps brut du suivi (aucun jeton) sur une ligne JSON.
_FETCH = (
    "import json,sys\n"
    "from agent import account_usage as a\n"
    "s=None\n"
    "try:\n"
    "    s=a._fetch_codex_account_usage_read_only()\n"
    "except Exception:\n"
    "    s=None\n"
    "if s is None:\n"
    "    s=a._fetch_codex_account_usage()\n"
    "if s is None: print(json.dumps({'error':'non connecté'}))\n"
    "else: print(json.dumps({'raw':s.raw,'plan':s.plan}))\n"
)


def enabled():
    return os.environ.get('GONA_MC_QUOTAS') == '1' and bool(_python()) and Path(_agent_dir()).is_dir()


def _python():
    return os.environ.get('GONA_MC_QUOTAS_PYTHON', '')


def _agent_dir():
    return os.environ.get('GONA_MC_QUOTAS_AGENT_DIR', '')


def _cache_path():
    return Path(os.environ.get('GONA_MC_QUOTAS_CACHE') or (Path(tempfile.gettempdir()) / 'gona-mc-quotas.json'))


def _fetch_raw():
    """Interroge le suivi fournisseur. Lève RuntimeError(message court sans secret) en cas d'échec."""
    env = dict(os.environ, PYTHONPATH=_agent_dir(), PYTHONDONTWRITEBYTECODE='1')
    if os.environ.get('GONA_MC_QUOTAS_HOME'):
        env['HERMES_HOME'] = os.environ['GONA_MC_QUOTAS_HOME']
    try:
        p = subprocess.run([_python(), '-c', _FETCH], cwd=_agent_dir(), env=env, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError('le suivi OpenAI ne répond pas (délai dépassé)')
    except OSError:
        raise RuntimeError('lecteur de quotas introuvable')
    if p.returncode != 0:
        raise RuntimeError('le suivi OpenAI a refusé la lecture (jeton expiré ou réseau)')
    try:
        out = json.loads((p.stdout.strip().splitlines() or [''])[-1])
    except ValueError:
        raise RuntimeError('réponse du suivi OpenAI illisible')
    if out.get('error') or not isinstance(out.get('raw'), dict):
        raise RuntimeError('compte OpenAI Codex non connecté')
    return out


def _label_paris(dt):
    loc = dt.astimezone(PARIS)
    now = datetime.now(PARIS)
    hm = '%02d:%02d' % (loc.hour, loc.minute)
    if loc.date() == now.date():
        return hm
    return '%s %d %s %s' % (JOURS[loc.weekday()], loc.day, MOIS[loc.month - 1], hm)


PLAN_LABELS = {'prolite': 'Pro', 'pro': 'Pro', 'plus': 'Plus', 'free': 'Free', 'team': 'Team',
               'business': 'Business', 'enterprise': 'Enterprise', 'edu': 'Edu'}


def _plan_label(plan):
    """Nom lisible de l'offre (OpenAI publie « prolite » pour Codex Pro)."""
    if not isinstance(plan, str) or not plan.strip():
        return None
    p = plan.strip()
    return PLAN_LABELS.get(p.lower(), p)


def normalize(out, fetched_at):
    """Réduit la réponse brute aux fenêtres publiées (durée 5 h et 7 j). Fenêtre absente ou échue = indisponible.
    Une fenêtre non publiée n'est affichée que si aucune autre ne l'est (ex. Codex Pro : limite hebdomadaire seule)."""
    raw = out.get('raw') or {}
    rate = raw.get('rate_limit') or {}
    found = {}
    for key in ('primary_window', 'secondary_window'):
        w = rate.get(key)
        if isinstance(w, dict) and isinstance(w.get('limit_window_seconds'), (int, float)):
            found[int(w['limit_window_seconds'])] = w
    wins, unpublished = [], []
    for seconds, key, label in WINDOWS:
        w = found.get(seconds)
        used, reset = (w or {}).get('used_percent'), (w or {}).get('reset_at')
        ok_num = isinstance(used, (int, float)) and not isinstance(used, bool) and 0 <= used <= 100
        reset_dt = datetime.fromtimestamp(reset, timezone.utc) if isinstance(reset, (int, float)) and reset > 0 else None
        item = {'key': key, 'label': label, 'remaining_pct': None, 'used_pct': None, 'reset_at': None, 'reset_paris': None,
                'available': False, 'note': None}
        if not w or not ok_num:
            item['note'] = 'fenêtre non publiée par OpenAI'
            unpublished.append(item)
            continue
        elif reset_dt and reset_dt <= datetime.now(timezone.utc):
            item['note'] = 'fenêtre renouvelée, nouvelle mesure attendue'
        else:
            item.update(available=True, used_pct=round(float(used)), remaining_pct=max(0, min(100, round(100 - float(used)))),
                        reset_at=reset_dt.isoformat() if reset_dt else None, reset_paris=_label_paris(reset_dt) if reset_dt else None)
        wins.append(item)
    plan = _plan_label(out.get('plan'))
    note = None
    if wins and unpublished:
        # Offre dont OpenAI ne publie qu'une partie des fenêtres (ex. Codex Pro : semaine seule) : pas de jauge fantôme.
        labels = ', '.join('hebdomadaire' if i['key'] == '7j' else '5 heures' for i in wins)
        note = 'Offre %s : OpenAI publie seulement la limite %s.' % (plan or 'actuelle', labels)
    elif not wins:
        wins = unpublished
    return {'ok': True, 'plan': plan, 'fetched_at': fetched_at.isoformat(), 'note': note, 'windows': wins}


def _read_cache():
    try:
        d = json.loads(_cache_path().read_text())
        datetime.fromisoformat(d['fetched_at'])
        return d if d.get('ok') and isinstance(d.get('windows'), list) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_cache(d):
    p = _cache_path()
    try:
        tmp = p.with_name(p.name + '.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(d, f)
        os.replace(tmp, p)
    except OSError:
        pass


_lock = threading.Lock()


def snapshot(force=False, fetch=None):
    """Mesure fraîche (< TTL) depuis le cache, sinon relue chez OpenAI ; en cas d'échec, dernière mesure marquée `stale`
    pendant STALE_MAX, puis « indisponible » : jamais d'estimation."""
    if not enabled() and fetch is None:
        return {'ok': False, 'reason': 'Suivi des quotas non activé sur ce serveur.'}
    with _lock:
        now = datetime.now(timezone.utc)
        cached = _read_cache()
        age = (now - datetime.fromisoformat(cached['fetched_at'])).total_seconds() if cached else 0.0
        if cached and not force and age < TTL:
            return _out(cached, age, False)
        if cached and force and age < 20:    # anti-rafale du bouton Actualiser
            return _out(cached, age, False)
        try:
            data = normalize((fetch or _fetch_raw)(), now)
        except RuntimeError as e:
            if cached and age <= STALE_MAX:
                return _out(cached, age, True, str(e))
            return {'ok': False, 'reason': 'Quotas indisponibles : %s.' % e}
        _write_cache(data)
        return _out(data, 0, False)


def _out(d, age, stale, why=None):
    wins = []
    for w in d['windows']:
        w = dict(w)
        if w.get('available') and w.get('reset_at') and datetime.fromisoformat(w['reset_at']) <= datetime.now(timezone.utc):
            w.update(available=False, remaining_pct=None, used_pct=None, reset_at=None, reset_paris=None,
                     note='fenêtre renouvelée, nouvelle mesure attendue')
        elif w.get('reset_at'):
            w['reset_paris'] = _label_paris(datetime.fromisoformat(w['reset_at']))
        wins.append(w)
    return dict(d, windows=wins, age_s=int(age), stale=bool(stale), stale_reason=why if stale else None,
                source='Suivi du compte OpenAI Codex (fournisseur)')


# ---------------------------------------------------------------------------------------------------------------
# Quotas OpenCode Go (DeepSeek) : GET https://opencode.ai/inference/go/v1/usage, en-tête Authorization: Bearer <clé>.
# La réponse donne `percent` = pourcentage UTILISÉ (0-100), converti en restant. La clé reste sur le serveur : elle est
# lue dans le fichier .env du profil (jamais dans la réponse, ni dans le cache, ni dans un message d'erreur).
# ---------------------------------------------------------------------------------------------------------------
OC_URL = 'https://opencode.ai/inference/go/v1/usage'
OC_TIMEOUT = 10
OC_KEY_NAME = 'OPENCODE_GO_API_KEY'
OC_WINDOWS = (('rolling', '5 h'), ('weekly', 'Semaine'), ('monthly', 'Mois'))
OC_TTL = int(os.environ.get('GONA_MC_OPENCODE_TTL', '300'))            # frais : 5 min
OC_STALE_MAX = int(os.environ.get('GONA_MC_OPENCODE_STALE_MAX', '1800'))  # au-delà de 30 min sans mesure : indisponible


def _oc_env_file():
    return Path(os.environ.get('GONA_MC_OPENCODE_ENV_FILE', '/home/thibaud/.hermes/profiles/gpt5/.env'))


def _oc_cache_path():
    return Path(os.environ.get('GONA_MC_OPENCODE_CACHE') or (Path(tempfile.gettempdir()) / 'gona-mc-opencode-quotas.json'))


def opencode_key():
    """Lit OPENCODE_GO_API_KEY dans le fichier .env (ligne KEY=, export et guillemets tolérés). None si absent."""
    try:
        lines = _oc_env_file().read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        s = line.strip()
        if s.startswith('export '):
            s = s[7:].strip()
        if not s or s.startswith('#') or '=' not in s:
            continue
        k, v = s.split('=', 1)
        if k.strip() == OC_KEY_NAME:
            v = v.strip().strip('"').strip("'").strip()
            return v or None
    return None


def opencode_enabled():
    return os.environ.get('GONA_MC_OPENCODE') == '1' and bool(opencode_key())


def _parse_iso(s):
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        dt = datetime.fromisoformat(s.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def normalize_opencode(out, fetched_at):
    """Trois fenêtres (rolling, weekly, monthly) : `percent` = utilisé, donc restant = 100 - utilisé. Jamais d'estimation."""
    usage = out.get('usage') if isinstance(out, dict) else None
    now = datetime.now(timezone.utc)
    wins = []
    for key, label in OC_WINDOWS:
        w = usage.get(key) if isinstance(usage, dict) else None
        pct = w.get('percent') if isinstance(w, dict) else None
        ok_num = isinstance(pct, (int, float)) and not isinstance(pct, bool) and 0 <= pct <= 100
        reset = _parse_iso(w.get('resetsAt')) if isinstance(w, dict) else None
        item = {'key': key, 'label': label, 'remaining_pct': None, 'used_pct': None, 'reset_at': None,
                'reset_paris': None, 'available': False, 'note': None}
        if not isinstance(w, dict) or not ok_num:
            item['note'] = 'fenêtre non publiée par OpenCode'
        elif w.get('status') != 'ok':
            item['note'] = 'fenêtre non valide chez OpenCode'
        elif reset and reset <= now:
            item['note'] = 'fenêtre renouvelée, nouvelle mesure attendue'
        else:
            used = max(0, min(100, round(float(pct))))
            item.update(available=True, used_pct=used, remaining_pct=100 - used,
                        reset_at=reset.isoformat() if reset else None,
                        reset_paris=_label_paris(reset) if reset else None)
        wins.append(item)
    return {'ok': True, 'fetched_at': fetched_at.isoformat(), 'windows': wins}


def _fetch_opencode_raw(key):
    """Appelle le suivi OpenCode Go. Lève RuntimeError(message court, SANS la clé)."""
    req = urllib.request.Request(OC_URL, headers={
        'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'User-Agent': 'gona-mission-control/1'})
    try:
        with urllib.request.urlopen(req, timeout=OC_TIMEOUT) as r:
            body = r.read(200000)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise RuntimeError('le suivi OpenCode a refusé la clé (401)')
        if e.code == 403:
            raise RuntimeError('clé OpenCode valide sans abonnement Go (403)')
        raise RuntimeError('le suivi OpenCode a répondu HTTP %s' % e.code)
    except (TimeoutError, socket.timeout):
        raise RuntimeError('le suivi OpenCode ne répond pas (délai dépassé)')
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise RuntimeError('le suivi OpenCode ne répond pas (délai dépassé)')
        raise RuntimeError('le suivi OpenCode est injoignable (réseau)')
    except OSError:
        raise RuntimeError('le suivi OpenCode est injoignable (réseau)')
    try:
        out = json.loads(body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise RuntimeError('réponse du suivi OpenCode illisible')
    if not isinstance(out, dict) or not isinstance(out.get('usage'), dict):
        raise RuntimeError('réponse du suivi OpenCode inattendue')
    return out


def _oc_read_cache():
    try:
        d = json.loads(_oc_cache_path().read_text())
        datetime.fromisoformat(d['fetched_at'])
        return d if d.get('ok') and isinstance(d.get('windows'), list) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _oc_write_cache(d):
    p = _oc_cache_path()
    try:
        tmp = p.with_name(p.name + '.tmp')
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(d, f)
        os.replace(tmp, p)
    except OSError:
        pass


_oc_lock = threading.Lock()


def _oc_out(d, age, stale, why=None):
    wins = []
    for w in d['windows']:
        w = dict(w)
        reset = _parse_iso(w.get('reset_at'))
        if w.get('available') and reset and reset <= datetime.now(timezone.utc):
            w.update(available=False, remaining_pct=None, used_pct=None, reset_at=None, reset_paris=None,
                     note='fenêtre renouvelée, nouvelle mesure attendue')
        elif reset:
            w['reset_paris'] = _label_paris(reset)
        wins.append(w)
    return dict(d, windows=wins, age_s=int(age), stale=bool(stale), stale_reason=why if stale else None,
                source='Suivi du compte OpenCode Go (fournisseur)')


def opencode_snapshot(force=False, fetch=None, key=None):
    """Même contrat que `snapshot()` : cache 5 min, anti-rafale 20 s, dernière mesure conservée 30 min (stale),
    puis « indisponible » avec motif court. `fetch` (tests) remplace l'appel réseau et reçoit la clé implicitement."""
    if fetch is None and os.environ.get('GONA_MC_OPENCODE') != '1':
        return {'ok': False, 'reason': 'Suivi des quotas OpenCode non activé sur ce serveur.'}
    k = key if key is not None else opencode_key()
    if fetch is None and not k:
        return {'ok': False, 'reason': 'Clé OpenCode non configurée sur ce serveur.'}
    with _oc_lock:
        now = datetime.now(timezone.utc)
        cached = _oc_read_cache()
        age = (now - datetime.fromisoformat(cached['fetched_at'])).total_seconds() if cached else 0.0
        if cached and not force and age < OC_TTL:
            return _oc_out(cached, age, False)
        if cached and force and age < 20:    # anti-rafale du bouton Actualiser
            return _oc_out(cached, age, False)
        try:
            data = normalize_opencode((fetch or (lambda: _fetch_opencode_raw(k)))(), now)
        except RuntimeError as e:
            if cached and age <= OC_STALE_MAX:
                return _oc_out(cached, age, True, str(e))
            return {'ok': False, 'reason': 'Quotas OpenCode indisponibles : %s.' % e}
        _oc_write_cache(data)
        return _oc_out(data, 0, False)
