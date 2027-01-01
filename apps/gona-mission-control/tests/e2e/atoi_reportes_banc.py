"""Banc isolé « À toi — reports datés » (01/01/2027, carte t_9fbfee51).

Un lot synthétique de 4 questions, un serveur Mission Control de test (sandbox_feed.py) avec pastilles actives.
Aucune donnée réelle : ni question de Thibaud, ni réponse, ni report réel.
Usage : python3 atoi_reportes_banc.py <dossier captures>
"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve(); OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix='atoi-reportes-banc-', dir=os.environ.get('TMPDIR')))
qcm = tmp / 'qcm'
(qcm / 'sets').mkdir(parents=True)
ITEMS = [('a-fluid', 10), ('b-lbke', 20), ('c-autre', 30), ('d-plus', 40)]
(qcm / 'sets' / 'veille-2027-01-01.json').write_text(json.dumps({
    'id': 'veille-2027-01-01', 'titre': 'Veille 18 h du 01/01/2027 : candidatures à valider', 'card': 't_aaaaaaaa',
    'board': 'gona', 'items': [
        {'id': i, 'ordre': o, 'question': 'Question synthétique %s ?' % i, 'duree': '20 s',
         'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]} for i, o in ITEMS]}))
(tmp / 'pdca.json').write_text(json.dumps({'maj': '2026-12-17', 'domaines': {}}))
env = dict(os.environ, GONA_QCM_DIR=str(qcm), GONA_QCM_DECISIONS=str(tmp / 'decisions.jsonl'),
           GONA_MC_PDCA_FILE=str(tmp / 'pdca.json'), GONA_MC_NOTIFS='1')
srv = subprocess.Popen([sys.executable, str(ROOT / 'tests/e2e/sandbox_feed.py'), '8851', '8852'], env=env,
                       stdout=subprocess.PIPE, text=True)
line = srv.stdout.readline()
assert re.search(r'sandbox prêt 8851', line), line
try:
    r = subprocess.run(['node', str(ROOT / 'tests/e2e/atoi_reportes_e2e.mjs'), str(OUT)],
                       env=dict(env, GONA='http://127.0.0.1:8851', BANC_QCM=str(qcm)), timeout=300)
    code = r.returncode
finally:
    srv.kill(); srv.wait()
sys.exit(code)
