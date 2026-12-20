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
"""
import json
import os
import subprocess
import tempfile
import threading
import time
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
    "s=a._fetch_codex_account_usage_read_only()\n"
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


def normalize(out, fetched_at):
    """Réduit la réponse brute aux deux fenêtres publiées (durée 5 h et 7 j). Fenêtre absente ou échue = indisponible."""
    raw = out.get('raw') or {}
    rate = raw.get('rate_limit') or {}
    found = {}
    for key in ('primary_window', 'secondary_window'):
        w = rate.get(key)
        if isinstance(w, dict) and isinstance(w.get('limit_window_seconds'), (int, float)):
            found[int(w['limit_window_seconds'])] = w
    wins = []
    for seconds, key, label in WINDOWS:
        w = found.get(seconds)
        used, reset = (w or {}).get('used_percent'), (w or {}).get('reset_at')
        ok_num = isinstance(used, (int, float)) and not isinstance(used, bool) and 0 <= used <= 100
        reset_dt = datetime.fromtimestamp(reset, timezone.utc) if isinstance(reset, (int, float)) and reset > 0 else None
        item = {'key': key, 'label': label, 'remaining_pct': None, 'used_pct': None, 'reset_at': None, 'reset_paris': None,
                'available': False, 'note': None}
        if not w or not ok_num:
            item['note'] = 'fenêtre non publiée par OpenAI'
        elif reset_dt and reset_dt <= datetime.now(timezone.utc):
            item['note'] = 'fenêtre renouvelée, nouvelle mesure attendue'
        else:
            item.update(available=True, used_pct=round(float(used)), remaining_pct=max(0, min(100, round(100 - float(used)))),
                        reset_at=reset_dt.isoformat() if reset_dt else None, reset_paris=_label_paris(reset_dt) if reset_dt else None)
        wins.append(item)
    plan = out.get('plan')
    return {'ok': True, 'plan': plan if isinstance(plan, str) else None, 'fetched_at': fetched_at.isoformat(), 'windows': wins}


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
