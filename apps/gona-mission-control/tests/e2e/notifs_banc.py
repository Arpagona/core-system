"""Banc de bout en bout des pastilles et de la lecture synchronisée (données synthétiques, aucun envoi, aucune donnée réelle).
Deux navigateurs distincts (profils jetables) = deux appareils : « Android » (mobile, menu replié) et « Ryzen » (bureau).
Usage : python3 notifs_banc.py <dossier captures>   (un banc NEUF par exécution ; ports 8841/8842/9371/9372/9373)"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve(); OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix='notifs-banc-', dir=os.environ.get('TMPDIR')))
(tmp / 'qcm' / 'sets').mkdir(parents=True)
(tmp / 'qcm' / 'sets' / 'demo.json').write_text(json.dumps({'id': 'demo', 'titre': 'Démo pastilles', 'card': 't_aaaaaaaa', 'board': 'gona', 'items': [
    {'id': 'q-un', 'ordre': 10, 'question': 'Question synthétique 1 ?', 'duree': '5 s', 'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]},
    {'id': 'q-deux', 'ordre': 20, 'question': 'Question synthétique 2 ?', 'duree': '5 s', 'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]}]}))
(tmp / 'pdca.json').write_text(json.dumps({'maj': '2026-12-17', 'domaines': {}}))
env = dict(os.environ, GONA_QCM_DIR=str(tmp / 'qcm'), GONA_QCM_DECISIONS=str(tmp / 'decisions.jsonl'), GONA_MC_PDCA_FILE=str(tmp / 'pdca.json'),
           GONA_MC_NOTIFS='1')
srv = subprocess.Popen([sys.executable, str(ROOT / 'tests/e2e/sandbox_feed.py'), '8841', '8842'], env=env, stdout=subprocess.PIPE, text=True)
line = srv.stdout.readline()
assert re.search(r'sandbox prêt 8841', line), line
try:
    r = subprocess.run(['node', str(ROOT / 'tests/e2e/notifs_e2e.mjs'), str(OUT)], env=dict(env, GONA='http://127.0.0.1:8841', CTL='http://127.0.0.1:8842'), timeout=240)
    code = r.returncode
finally:
    srv.kill(); srv.wait()
sys.exit(code)
