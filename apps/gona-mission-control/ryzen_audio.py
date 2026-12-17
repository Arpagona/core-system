"""Lecture d'un extrait audio d'un résultat sur les haut-parleurs du Ryzen (boutons « Lire sur Ryzen » / « Arrêter »).

Garde-fous : un seul son à la fois ; refus si un appel, un micro ou une autre lecture est actif sur le Ryzen
(on n'interrompt jamais rien d'autre) ; fichier audio cité dans un résultat de carte, sous reports/ ou cache/,
jamais un chemin libre ; volume du flux plafonné ; durée plafonnée."""
import json
import os
import shutil
import sqlite3
import subprocess
import threading
from contextlib import closing
from pathlib import Path

AUDIO_EXT = ('.wav', '.mp3', '.ogg', '.m4a')
TARGET = os.environ.get('GONA_MC_RYZEN_TARGET', '')   # sortie audio PipeWire précise ; vide = sortie par défaut du Ryzen
VOLUME = 0.5          # volume du flux (le volume système n'est jamais modifié)
MAX_SECONDS = 900     # une lecture de plus de 15 min est coupée
LOCK = threading.Lock()
_current = {'proc': None, 'name': None, 'path': None}


class RyzenAudioError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def _target():
    return ['--target', TARGET] if TARGET else []


def enabled():
    return os.environ.get('GONA_MC_RYZEN_AUDIO', '1') != '0' and shutil.which('pw-play') is not None


def _roots(profile, extra=()):
    return tuple(Path(r) for r in (Path(profile) / 'reports', Path(profile) / 'cache', *extra))


def cited_in_result(path, dbs):
    """Vrai si le chemin figure dans le résultat, le résumé ou les pièces jointes d'une carte."""
    needle = str(path)
    for db in dbs:
        try:
            with closing(sqlite3.connect(Path(db).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as c:
                if c.execute("select 1 from tasks where instr(result, ?) > 0 limit 1", (needle,)).fetchone():
                    return True
                if c.execute("select 1 from task_events where kind in ('completed','worker_result') and instr(payload, ?) > 0 limit 1",
                             (needle,)).fetchone():
                    return True
        except sqlite3.Error:
            continue
    return False


def busy_reason(dump=None):
    """Raison pour laquelle le Ryzen est occupé (autre lecture, appel ou micro), sinon None."""
    try:
        if dump is None:
            dump = json.loads(subprocess.run(['pw-dump'], capture_output=True, text=True, timeout=5).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 'État audio du Ryzen illisible'
    own = _current['proc'].pid if _current['proc'] and _current['proc'].poll() is None else None
    for o in dump:
        if o.get('type') != 'PipeWire:Interface:Node':
            continue
        info = o.get('info') or {}
        p = info.get('props') or {}
        cls = p.get('media.class', '')
        if not cls.startswith('Stream/') or cls.endswith('/Internal') or info.get('state') != 'running':
            continue
        if own and p.get('application.process.id') == own:
            continue
        if cls.startswith('Stream/Input'):
            return 'Un appel ou un micro est actif sur le Ryzen'
        if cls.startswith('Stream/Output'):
            return 'Le Ryzen joue déjà un son'
    return None


def state():
    with LOCK:
        p = _current['proc']
        playing = p is not None and p.poll() is None
        return {'enabled': enabled(), 'playing': _current['name'] if playing else None}


def _watch(proc, killer):
    try:
        proc.wait(timeout=MAX_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
    for q in killer:
        try:
            q.wait(timeout=2)
        except subprocess.SubprocessError:
            q.kill()
    with LOCK:
        if _current['proc'] is proc:
            _current.update(proc=None, name=None, path=None)


def play(raw, resolve, profile, dbs, busy=None):
    """resolve(raw) -> Path validé (download_file). Retourne l'état."""
    if not enabled():
        raise RyzenAudioError('Lecture sur le Ryzen indisponible', 503)
    path, _ = resolve(raw)
    if path.suffix.lower() not in AUDIO_EXT:
        raise RyzenAudioError('Fichier audio requis', 415)
    if not any(r.resolve() in path.parents for r in _roots(profile) if r.exists()):
        raise RyzenAudioError('Fichier hors résultats autorisés', 403)
    if not cited_in_result(path, dbs):
        raise RyzenAudioError('Fichier absent des résultats de cartes', 403)
    with LOCK:
        p = _current['proc']
        if p is not None and p.poll() is None:
            raise RyzenAudioError('Une lecture est déjà en cours : arrête-la d’abord', 409)
        why = (busy or busy_reason)()
        if why:
            raise RyzenAudioError(why + ' : lecture non lancée', 409)
        killer = []
        if path.suffix.lower() == '.m4a':
            if not shutil.which('ffmpeg'):
                raise RyzenAudioError('Format m4a non lisible ici', 415)
            dec = subprocess.Popen(['ffmpeg', '-v', 'quiet', '-i', str(path), '-f', 'wav', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            proc = subprocess.Popen(['pw-play', '--volume', str(VOLUME), *_target(), '-'], stdin=dec.stdout, stderr=subprocess.DEVNULL)
            dec.stdout.close()
            killer.append(dec)
        else:
            proc = subprocess.Popen(['pw-play', '--volume', str(VOLUME), *_target(), str(path)], stderr=subprocess.DEVNULL)
        _current.update(proc=proc, name=path.name, path=str(path))
    threading.Thread(target=_watch, args=(proc, killer), daemon=True).start()
    return {'ok': True, 'playing': path.name}


def stop():
    """Arrête seulement le son lancé par ce module."""
    with LOCK:
        p = _current['proc']
        if p is None or p.poll() is not None:
            return {'ok': True, 'playing': None}
        p.terminate()
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()
    with LOCK:
        if _current['proc'] is p:
            _current.update(proc=None, name=None, path=None)
    return {'ok': True, 'playing': None}
