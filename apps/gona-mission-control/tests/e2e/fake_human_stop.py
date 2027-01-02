#!/usr/bin/python3
"""Faux arrêt humain atomique du banc « tâches de fond » (FAKE_KDB), sans hermes_cli.

Comportement par défaut : bloque la carte et répond un JSON d'arrêt vérifié.
FAKE_STOP_FAIL=1 : simule un refus (code 1, message sur stderr).
"""
import json, os, sqlite3, sys, time

a = sys.argv[1:]
task = a[a.index('--task') + 1] if '--task' in a else ''
if os.environ.get('FAKE_STOP_FAIL') == '1':
    print('arrêt impossible (simulation)', file=sys.stderr)
    sys.exit(1)
db = sqlite3.connect(os.environ['FAKE_KDB'])
now = int(time.time())
row = db.execute('select status from tasks where id=?', (task,)).fetchone()
if row and row[0] == 'done':
    print(json.dumps({'ok': False, 'code': 'already_done', 'task': task, 'status': 'done'}))
    sys.exit(10)
db.execute("update tasks set status='blocked', block_kind='capability' where id=?", (task,))
db.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
           (task, 'blocked', json.dumps({'reason': a[a.index('--reason') + 1] if '--reason' in a else '', 'kind': 'capability'}), now))
db.commit()
db.close()
print(json.dumps({'ok': True, 'task': task, 'status': 'blocked',
                  'killed': {'targets': [4242], 'survivors': []}, 'verified_dead': True}))
