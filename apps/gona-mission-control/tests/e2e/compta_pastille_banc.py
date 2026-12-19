"""Banc isolé : sandbox MC + compta synthétique (3 devis réels de test, non [DEMO]) ; bureau puis mobile. Aucun envoi.
Usage : python3 compta_pastille_banc.py <dossier captures> [desktop|mobile]"""
import json, os, re, subprocess, sys, tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve(); OUT.mkdir(parents=True, exist_ok=True)
VPS = sys.argv[2:] or ['desktop', 'mobile']
tmp = Path(tempfile.mkdtemp(prefix='pastille-banc-', dir=os.environ.get('TMPDIR')))
from compta import Compta
from test_compta_vocal import PROFIL_OK
c = Compta(tmp / 'compta', today=lambda: date(2026, 12, 3), git=False)
c.set_profil('lab3d', PROFIL_OK); c.confirmer_profil('lab3d')
c.save_client('lab3d', {'name': 'Client Test', 'kind': 'pro', 'address': '1 rue X', 'cp': '16000', 'ville': 'Angoulême'})
for i in (1, 2, 3):
    c.devis_vocal('lab3d', {'client': 'Client Test', 'montant': 10 * i, 'prestation': 'Prestation de test %d' % i})
port = 8762
env = dict(os.environ, GONA_MC_COMPTA_DIR=str(tmp / 'compta'), GONA_MC_COMPTA='1', GONA_PROFILE=str(tmp), GONA_MC_PROFILE=str(tmp), GONA_MC_COMPTA_GIT='0')
srv = subprocess.Popen([sys.executable, str(ROOT / 'tests/e2e/sandbox.py'), str(port)], env=env, stdout=subprocess.PIPE, text=True)
rc = 1
try:
    m = re.search(r'sandbox prêt (\d+) (\S+)', srv.stdout.readline()); assert m
    token = (Path(m.group(2)) / 'token').read_text().strip()
    rc = 0
    for vp in VPS:
        # base neuve par fenêtre : on re-crée 3 devis en attente
        if vp != VPS[0]:
            import sqlite3                                            # base neuve : sinon les 3 devis validés de la fenêtre précédente restent listés
            db = sqlite3.connect(str(tmp / 'compta' / 'lab3d' / 'compta.db')); db.execute("DELETE FROM docs WHERE type='devis'"); db.commit(); db.close()
            for i in (1, 2, 3):
                c.devis_vocal('lab3d', {'client': 'Client Test', 'montant': 10 * i, 'prestation': 'Prestation de test %d' % i})
        r = subprocess.run(['node', str(ROOT / 'tests/e2e/compta_pastille_e2e.mjs'), str(OUT)], capture_output=True, text=True, timeout=240,
                           env=dict(os.environ, TOKEN=token, GONA='http://127.0.0.1:%d' % port, VP=vp))
        print(r.stdout + r.stderr[:800], flush=True); rc |= r.returncode
finally:
    srv.terminate()
sys.exit(rc)
