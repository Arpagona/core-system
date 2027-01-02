"""Banc « décisions de compte rendu » : sandbox_feed + faux `hermes` (commentaires journalisés, jamais le vrai Kanban),
lot À toi et journal de décisions jetables, réponses mémorisées dans un dossier jetable.
Usage : python3 sandbox_decisions.py 8731   (contrôle sur le port suivant). La carte t_cccc0003 a déjà ses 3 « oui » (acquis)."""
import os, runpy, sys, tempfile, json
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1]))
wd = Path(tempfile.mkdtemp(prefix='mc-rd-', dir=os.environ.get('TMPDIR')))
wrap = wd / 'hermes'
wrap.write_text('#!/bin/sh\nFAKE_KDB="$HERMES_KANBAN_DB" FAKE_LOG="%s" exec /usr/bin/python3 %s "$@"\n' % (wd / 'fake.log', here / 'fake_hermes.py'))
wrap.chmod(0o755)
(wd / 'qcm/sets').mkdir(parents=True)
os.environ.update(GONA_MC_HERMES_CLI=str(wrap), GONA_QCM_DIR=str(wd / 'qcm'), GONA_QCM_DECISIONS=str(wd / 'decisions.jsonl'),
                  GONA_MC_REPONSES_DIR=str(wd / 'reponses'), GONA_MC_TASKS='1')
(wd / 'qcm/sets/pub.json').write_text(json.dumps({'id': 'pub', 'titre': 'Pub (banc)', 'card': 't_aaaa0001', 'board': 'default', 'items': [
    {'id': 'tva', 'ordre': 1, 'question': 'LAB3D est-il bien en franchise de TVA, donc TVA non récupérable ?', 'duree': '5 s',
     'choices': [{'id': 'oui', 'label': 'Oui'}, {'id': 'non', 'label': 'Non'}]}]}))
import report_decisions
FIX = json.loads((here / 'fixtures_decisions.json').read_text(encoding='utf-8'))
(wd / 'reponses').mkdir()
report_decisions.seed('t_cccc0003', 'default', FIX['C'], report_decisions.Store(wd / 'reponses'), 'oui',
                      'acquis:ton message du 17/12 18:48', '2026-12-17T18:48:00')
print('banc décisions', wd, flush=True)
runpy.run_path(str(here / 'sandbox_feed.py'), run_name='__main__')
