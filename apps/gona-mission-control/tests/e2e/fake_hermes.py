#!/usr/bin/python3
"""Faux `hermes` du banc « tâches de fond » : applique create/comment/unblock/reclaim/block sur le faux Kanban (FAKE_KDB)."""
import json, os, sqlite3, sys, time

a = sys.argv[1:]
while a and a[0] != 'kanban':
    a = a[1:] if a[0] not in ('-p',) else a[2:]
a = a[1:]
if a[:1] == ['--board']:
    a = a[2:]
cmd, rest = a[0], a[1:]
db = sqlite3.connect(os.environ['FAKE_KDB']); now = int(time.time())
log = os.environ.get('FAKE_LOG')
if log:
    open(log, 'a').write(json.dumps(a) + '\n')
def ev(task, kind, payload=None):
    db.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (task, kind, json.dumps(payload or {}), now))
if cmd == 'create':
    title = rest[-1]; opts = rest[:-2]
    def opt(name):
        return opts[opts.index(name) + 1] if name in opts else None
    body = sys.stdin.read() if opt('--body-file') == '-' else ''
    key = opt('--idempotency-key')
    row = db.execute('select id from tasks where idempotency_key=?', (key,)).fetchone()
    if row:
        print(json.dumps({'id': row[0]})); sys.exit(0)
    tid = 't_' + os.urandom(4).hex()
    db.execute('insert into tasks(id,title,body,assignee,status,priority,created_by,created_at,tenant,idempotency_key) values(?,?,?,?,?,?,?,?,?,?)',
               (tid, title, body, opt('--assignee'), 'ready', 0, opt('--created-by'), now, opt('--tenant'), key))
    ev(tid, 'created'); db.commit(); print(json.dumps({'id': tid, 'tenant': opt('--tenant'), 'assignee': opt('--assignee')}))
elif cmd == 'comment':
    author = rest[rest.index('--author') + 1]; tid = next(x for x in rest if x.startswith('t_')); text = rest[-1]
    db.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)', (tid, author, text, now)); db.commit()
elif cmd in ('schedule', 'archive'):
    tid = rest[0]
    state = 'scheduled' if cmd == 'schedule' else 'archived'
    db.execute('update tasks set status=? where id=?', (state, tid))
    ev(tid, state, {'args': rest}); db.commit()
elif cmd == 'unblock':
    tid = rest[0]
    db.execute("update tasks set status='ready', block_kind=null where id=? and status in ('blocked','scheduled')", (tid,)); ev(tid, 'unblocked'); db.commit()
elif cmd == 'reclaim':
    tid = rest[0]; db.execute("update tasks set status='ready' where id=?", (tid,)); ev(tid, 'reclaimed'); db.commit()
elif cmd == 'block':
    tid = rest[0]; kind = rest[rest.index('--kind') + 1] if '--kind' in rest else None
    db.execute("update tasks set status='blocked', block_kind=? where id=?", (kind, tid)); ev(tid, 'blocked', {'reason': rest[1], 'kind': kind}); db.commit()
else:
    sys.exit(2)
