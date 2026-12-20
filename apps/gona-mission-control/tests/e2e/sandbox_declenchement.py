"""Banc « déclenchement À toi » : lot QCM jetable + cartes simulées (aucun Kanban, aucun effet externe).
Usage : python3 sandbox_declenchement.py 8760 -> imprime QCMDIR ; à lancer avec GONA_QCM_DIR déjà posé par le script appelant."""
import json, os, sys, tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix='mc-decl-', dir=os.environ.get('TMPDIR')))
qdir = tmp / 'qcm'; (qdir / 'sets').mkdir(parents=True)
def ch(*ids):
    lab = {'oui': 'Oui', 'non': 'Non', 'modif': 'À corriger'}
    return [dict({'id': i, 'label': lab[i]}, **({'other': True} if i == 'modif' else {})) for i in ids]
items = [{'id': 'b-oui', 'ordre': 1, 'question': 'Lancer la tâche de test ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-dbl', 'ordre': 2, 'question': 'Double clic ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-refus', 'ordre': 3, 'question': 'Refus ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-modif', 'ordre': 4, 'question': 'Correction ?', 'duree': '5 s', 'choices': ch('oui', 'modif', 'non')},
         {'id': 'b-revoc', 'ordre': 5, 'question': 'Révocation ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-agent', 'ordre': 6, 'question': 'Agent seul ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-reprise', 'ordre': 7, 'question': 'Reprise ?', 'duree': '5 s', 'choices': ch('oui', 'non')},
         {'id': 'b-passe', 'ordre': 8, 'question': 'Passé ?', 'duree': '5 s', 'choices': ch('oui', 'non')}]
(qdir / 'sets' / 'banc.json').write_text(json.dumps({'id': 'banc', 'titre': 'Banc déclenchement', 'card': None, 'board': 'gona', 'items': items}))
os.environ.update(GONA_QCM_DIR=str(qdir), GONA_QCM_DECISIONS=str(tmp / 'decisions.jsonl'))
print('QCMDIR=' + str(qdir), flush=True)
sys.argv = [sys.argv[0]] + sys.argv[1:]
exec(compile(open(Path(__file__).with_name('sandbox.py')).read(), 'sandbox.py', 'exec'))
