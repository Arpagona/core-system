#!/usr/bin/python3
"""Outil de l'agent : tâches de fond du chat Mission Control GONA.

  mc_task.py start --title T --done-when C (--brief B | --brief-file F|-)   lance une carte Kanban liée au message en cours
  mc_task.py reply T_ID --text "..."                                         transmet une réponse à la carte qui attend
  mc_task.py list                                                            état des tâches du fil
  mc_task.py stop T_ID                                                       arrête une tâche

Parle au service local (jeton du profil). Sortie : une ligne JSON, code 0 si accepté.
"""
import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

PROFILE = Path(os.environ.get('GONA_MC_PROFILE', str(Path.home() / '.hermes/profiles' / os.environ.get('GONA_MC_PROFILE_NAME', 'gpt5'))))
TOKEN_FILE = Path(os.environ.get('GONA_MC_TOKEN_FILE', str(PROFILE / 'gona-mission-control/token')))
PORT = os.environ.get('GONA_MC_PORT', '8710')


def call(path, body=None):
    token = TOKEN_FILE.read_text().strip()
    # Boucle locale uniquement : on épingle le certificat du service (fichier du profil), sans désactiver la vérification.
    crt = PROFILE / 'gona-mission-control/tls/server.crt'
    ctx = ssl.create_default_context(cafile=str(crt) if crt.is_file() else None); ctx.check_hostname = False
    last = None
    for scheme in ('https', 'http'):
        req = urllib.request.Request('%s://127.0.0.1:%s%s' % (scheme, PORT, path),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={'X-MC-Token': token, 'X-Gona': '1', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60, context=ctx if scheme == 'https' else None) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return {'ok': False, 'error': json.loads(e.read()).get('error', 'refusé')}
            except ValueError:
                return {'ok': False, 'error': 'refusé (%s)' % e.code}
        except (urllib.error.URLError, OSError) as e:
            last = e
    return {'ok': False, 'error': 'service injoignable (%s)' % last}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('start'); s.add_argument('--title', required=True); s.add_argument('--done-when', required=True)
    from worker_policy import WORKERS
    s.add_argument('--model', choices=tuple(WORKERS))
    g = s.add_mutually_exclusive_group(required=True); g.add_argument('--brief'); g.add_argument('--brief-file')
    r = sub.add_parser('reply'); r.add_argument('task'); r.add_argument('--text', required=True)
    sub.add_parser('list')
    t = sub.add_parser('stop'); t.add_argument('task')
    a = p.parse_args(argv)
    if a.cmd == 'start':
        brief = a.brief if a.brief is not None else (sys.stdin.read() if a.brief_file == '-' else Path(a.brief_file).read_text())
        out = call('/api/task/start', {'title': a.title, 'done_when': a.done_when, 'brief': brief, 'model': a.model})
    elif a.cmd == 'reply':
        out = call('/api/task/reply', {'task': a.task, 'text': a.text})
    elif a.cmd == 'stop':
        out = call('/api/task/stop', {'task': a.task})
    else:
        data = call('/api/tasks')
        out = {'ok': 'tasks' in data, 'tasks': [{k: t.get(k) for k in ('task', 'title', 'label', 'question', 'reason')} for t in data.get('tasks', [])],
               'error': data.get('error')}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
