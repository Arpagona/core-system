"""/goal côté Mission Control : appelle goal_rpc.py (interpréteur du gateway) en sous-processus.

Aucune écriture directe dans la base Hermes : chaque appel passe par la passerelle
(session.automation), qui possède l'état de l'objectif et le juge. Erreurs rendues en codes bornés.
"""
import json
import os
import subprocess
import sys
from pathlib import Path


class GoalClient:
    def __init__(self, home, hermes_src, python, script=None, timeout=60):
        self.home = str(home)
        self.hermes_src = str(hermes_src)
        self.python = str(python)
        self.script = str(script or (Path(__file__).resolve().parent / 'goal_rpc.py'))
        self.timeout = timeout

    def _call(self, payload, timeout):
        env = dict(os.environ, HERMES_HOME=self.home, PYTHONPATH=self.hermes_src)
        try:
            r = subprocess.run([self.python, self.script], input=json.dumps(payload, ensure_ascii=False),
                               capture_output=True, text=True, encoding='utf-8', env=env, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {'ok': False, 'error': 'timeout'}
        except OSError:
            return {'ok': False, 'error': 'gateway_unavailable'}
        line = next((x for x in reversed((r.stdout or '').splitlines()) if x.strip().startswith('{')), '')
        try:
            out = json.loads(line)
            return out if isinstance(out, dict) else {'ok': False, 'error': 'invalid_reply'}
        except ValueError:
            return {'ok': False, 'error': 'gateway_unavailable'}

    def command(self, session, arg, last_user=''):
        return self._call({'id': session, 'op': 'command', 'arg': arg or '', 'last_user': last_user or ''}, self.timeout)

    def state(self, session):
        return self._call({'id': session, 'op': 'state'}, min(self.timeout, 50))

    def evaluate(self, session, text):
        return self._call({'id': session, 'op': 'evaluate', 'text': text or ''}, 160)
