"""Banc isolé « essai d'interface » : sandbox_feed.py + fichier À toi (PDCA) synthétique. Aucune donnée réelle.
Usage : python3 sandbox_proto.py 8741 8742   (port MC, port de contrôle). Le jeton du banc est « sandbox-token »."""
import json, os, runpy, sys, tempfile
from pathlib import Path
d = Path(tempfile.mkdtemp(prefix='mc-proto-pdca-', dir=os.environ.get('TMPDIR')))
(d / 'pdca.json').write_text(json.dumps({'version': 2, 'maj': '2026-12-17', 'note': 'banc', 'domaines': {
    'demo': {'nom': 'Démo', 'tenant': 'arpagona', 'projets': [
        {'id': 'p1', 'nom': 'Projet synthétique A', 'plan': {'objectif': 'Objectif de démonstration', 'chiffres': [], 'echeance': '2026-12-30', 'note': ''},
         'suite': [{'action': 'Première action de démonstration', 'duree': '10 min', 'echeance': '2027-01-05', 'note': ''}], 'check': [], 'act': []}]}}}))
os.environ['GONA_MC_PDCA_FILE'] = str(d / 'pdca.json')
here = Path(__file__).resolve().parent
sys.argv = [str(here / 'sandbox_feed.py')] + sys.argv[1:]
runpy.run_path(str(here / 'sandbox_feed.py'), run_name='__main__')
