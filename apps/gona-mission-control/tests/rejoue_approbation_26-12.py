#!/usr/bin/env python3
"""Cas rejoué du 26/12/2026 : autorisation de fichier protégé pendant un tour de chat.

Compare le backend DÉPLOYÉ AVANT correctif (copie actuelle de /home/thibaud/projects/gona-mission-control)
et le backend CORRIGÉ (worktree de la carte t_8541a419), contre le même faux moteur Hermes qui émet
`approval.request` puis attend la réponse (comme le vrai : 1000 s de blocage avant timeout).

  python3 tests/rejoue_approbation_26-12.py   -> avant : le fil reste bloqué, aucune demande visible ; après : visible, réponse transmise
"""
import importlib.util, os, sys, tempfile, threading, time, http.server
from pathlib import Path

NEW = Path(__file__).resolve().parents[1]
OLD = Path(os.environ.get('MC_AVANT', '/home/thibaud/projects/gona-mission-control'))   # copie déployée AVANT correctif
sys.path.insert(0, str(NEW / 'tests')); sys.path.insert(0, str(NEW))
from test_backend_api import FakeHermes   # faux moteur avec approval.request (attend POST /approval)


def load_old():
    spec = importlib.util.spec_from_file_location('backend_api_avant', OLD / 'backend_api.py')
    mod = importlib.util.module_from_spec(spec); sys.path.insert(0, str(OLD)); spec.loader.exec_module(mod)
    return mod


def scenario(mod, label, answer):
    FakeHermes.runs = {}; FakeHermes.keys = {}; FakeHermes.started = 0; FakeHermes.fail = False; FakeHermes.slow = threading.Event()
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeHermes)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    tmp = tempfile.TemporaryDirectory(); db = Path(tmp.name) / 'chat.db'
    be = mod.ApiBackend(db, mod.HermesClient('http://127.0.0.1:%d' % srv.server_port), 'gpt5')
    sid = be.active_id()
    be.send(sid, 'approbation : écris SOUL.md', 'imac-mc-rejeu0001')
    t0 = time.time(); answered = None; seen = []
    while time.time() - t0 < 4:
        if hasattr(be, 'prompts') and be.prompts(sid):
            seen = [p['prompt_id'] for p in be.prompts(sid)]
            if label == 'corrigé' and answer:
                be.respond_control(sid, be.prompts(sid)[0]['prompt_id'], answer); answer = None
        if be.reply(sid, 'imac-mc-rejeu0001')['state'] == 'ready':
            answered = round(time.time() - t0, 2); break
        time.sleep(0.05)
    prompts = seen if hasattr(be, 'prompts') else None
    print('%-8s | demande visible: %-40s | réponse du tour: %s | choix reçus par le moteur: %s' % (
        label, ('oui ' + str(prompts) if prompts else ('non (aucune surface)' if prompts is not None else 'non (pas de canal)')),
        ('oui en %ss' % answered if answered else 'AUCUNE (bloqué, état=%s)' % be.reply(sid, 'imac-mc-rejeu0001')['state']),
        [a['choice'] for a in FakeHermes.runs.get('run_1', {}).get('approvals', [])]))
    srv.shutdown(); srv.server_close(); tmp.cleanup()


if __name__ == '__main__':
    scenario(load_old(), 'avant', 'once')
    scenario(sys.modules['backend_api'], 'corrigé', 'once')
