"""Banc isolé : émetteur NON confirmé + 3 devis préparés (réels de test, non [DEMO]) dont un sans délai. Aucun envoi.
Reproduit le cas vivant : la pastille compte des devis que « Valider » refuse. Usage : python3 compta_bloque_banc.py <captures> [desktop|mobile]"""
import os, re, sqlite3, subprocess, sys, tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve(); OUT.mkdir(parents=True, exist_ok=True)
VPS = sys.argv[2:] or ['desktop', 'mobile']
tmp = Path(tempfile.mkdtemp(prefix='bloque-banc-', dir=os.environ.get('TMPDIR')))
from compta import Compta
from test_compta_vocal import PROFIL_OK
c = Compta(tmp / 'compta', today=lambda: date(2026, 12, 3), git=False)
c.set_profil('lab3d', PROFIL_OK)                                   # volontairement NON confirmé
c.save_client('lab3d', {'name': 'Client Test', 'kind': 'pro', 'address': '1 rue X', 'cp': '16000', 'ville': 'Angoulême'})

def devis():
    ids = []
    for i in (1, 2, 3):
        r = c.devis_vocal('lab3d', {'client': 'Client Test', 'montant': 10 * i, 'prestation': 'Prestation de test %d' % i})
        ids.append(r['id'])
    db = sqlite3.connect(str(tmp / 'compta' / 'lab3d' / 'compta.db'))    # le 3e n'a pas de délai (cas du #10 vivant)
    db.execute("UPDATE docs SET delay_text='' WHERE id=?", (ids[2],)); db.commit(); db.close()

port = 8763
env = dict(os.environ, GONA_MC_COMPTA_DIR=str(tmp / 'compta'), GONA_MC_COMPTA='1', GONA_PROFILE=str(tmp), GONA_MC_PROFILE=str(tmp), GONA_MC_COMPTA_GIT='0')
srv = subprocess.Popen([sys.executable, str(ROOT / 'tests/e2e/sandbox.py'), str(port)], env=env, stdout=subprocess.PIPE, text=True)
rc = 1
try:
    m = re.search(r'sandbox prêt (\d+) (\S+)', srv.stdout.readline()); assert m
    token = (Path(m.group(2)) / 'token').read_text().strip()
    rc = 0
    for k, vp in enumerate(VPS):
        if k:                                                        # base neuve par fenêtre
            c.set_profil('lab3d', PROFIL_OK)
            db = sqlite3.connect(str(tmp / 'compta' / 'lab3d' / 'compta.db')); db.execute("DELETE FROM docs WHERE type='devis'"); db.commit(); db.close()
        if k == 0 or True: devis()
        r = subprocess.run(['node', str(ROOT / 'tests/e2e/compta_bloque_e2e.mjs'), str(OUT)], capture_output=True, text=True, timeout=240,
                           env=dict(os.environ, TOKEN=token, GONA='http://127.0.0.1:%d' % port, VP=vp))
        print(r.stdout + r.stderr[:800], flush=True); rc |= r.returncode
finally:
    srv.terminate()
sys.exit(rc)
