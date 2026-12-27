"""Banc de l'onglet Navigateur : page d'essai locale + service + Mission Control (bac à sable), sans toucher la production.
Usage : python3 tests/e2e/navigateur_banc_e2e.py 8745   (jeton : sandbox-token)"""
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

APP = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(APP), str(APP / 'tests')]
import navigateur_banc
import navigateur_service as S

d = tempfile.mkdtemp(prefix='nav-banc-')
page, resolveur = navigateur_banc.demarrer()
nav = S.Navigateur(d + '/profil', resolveur, 3600)
srv = S.servir(nav, d + '/s')
threading.Thread(target=srv.serve_forever, daemon=True).start()
env = dict(os.environ, GONA_MC_NAVIGATEUR='1', GONA_NAV_SOCKET=d + '/s')
p = subprocess.Popen([sys.executable, str(APP / 'tests/e2e/sandbox.py')] + sys.argv[1:], env=env, cwd=str(APP))
try:
    p.wait()
finally:
    p.terminate(); nav.arreter()
