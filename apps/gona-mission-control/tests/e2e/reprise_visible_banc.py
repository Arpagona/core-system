"""Banc isolé « Reprise visible dans À toi » (01/01/2027, incident Sunset t_fadbd0f9).

Vérifie de bout en bout, sur une base Kanban jetable et un Mission Control de test (sandbox.py) :
 1. après la réponse, la reprise a lieu une fois et la carte passe en file ;
 2. « À toi » garde un accusé durable : réponse, état réel de la carte (en cours), suite annoncée par l'agent ;
 3. une réponse pendant la clôture (worker encore en cours) dit l'état réel, puis le balayage reprend une fois ;
 4. relancer la reprise sur une carte déjà repartie ne dégrade pas l'accusé et ne débloque pas deux fois.

Aucune donnée réelle : ni réponse de Thibaud, ni carte réelle, ni envoi.
Usage : python3 reprise_visible_banc.py [port] [dossier racine]
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8773
ROOT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp(prefix='reprise-visible-banc-', dir=os.environ.get('TMPDIR')))
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT / 'qcm' / 'sets').mkdir(parents=True, exist_ok=True)
PROFIL = ROOT / 'profile'; PROFIL.mkdir(exist_ok=True)
KDB = ROOT / 'kanban' / 'boards' / 'gona' / 'kanban.db'; KDB.parent.mkdir(parents=True, exist_ok=True)
DB = ROOT / 'kanban.db'; DB.write_bytes(b'')

SCHEMA = """create table if not exists tasks(id text primary key, title text, status text, assignee text, block_kind text,
  worker_pid integer, completed_at integer, result text, body text, created_at integer, priority integer, tenant text,
  current_run_id integer, last_heartbeat_at integer);
create table if not exists task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table if not exists task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);"""

now = int(time.time())
C1, C2 = 't_bbbbbbb1', 't_bbbbbbb2'
L1, L2 = 'atoi-bbbbbbbb-0001', 'atoi-bbbbbbbb-0002'
ATTENTE = 'En attente de la réponse de Thibaud dans À toi (lot %s) : validation du rendu' % L1

c = sqlite3.connect(KDB); c.executescript(SCHEMA)
c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid,body,created_at,priority,tenant) values(?,?,?,?,?,?,?,?,?,?)',
          (C1, 'Atelier — Sunset Headquarters', 'blocked', 'gpt5', 'needs_input', None, '## En attente\n', now - 3600, 5, 'arpagona'))
for k, p in [('created', {}), ('claimed', {}), ('blocked', {'kind': 'needs_input', 'reason': 'Valides-tu le rendu ?'}),
             ('heartbeat', {'note': 'MC_PLAN_V1 ' + json.dumps({'steps': [{'label': 'Livrer la recette', 'done': True},
                                                                          {'label': 'Faire valider', 'done': False}], 'next': ATTENTE})})]:
    c.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)', (C1, 1, k, json.dumps(p), now - 600))
c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid,body,created_at,priority,tenant,current_run_id,last_heartbeat_at) values(?,?,?,?,?,?,?,?,?,?,?,?)',
          (C2, 'Chantier en cours', 'running', 'gpt5', 'needs_input', 4242, '## Travail\n', now - 3600, 5, 'arpagona', 2, now - 20))
for k, p in [('created', {}), ('claimed', {}), ('blocked', {'kind': 'needs_input', 'recurrences': 1}), ('unblocked', {}),
             ('claimed', {'run': 2})]:
    c.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)', (C2, 2, k, json.dumps(p), now - 60))
c.commit(); c.close()
import shutil  # noqa: E402
shutil.copyfile(KDB, DB)   # même base pour le lecteur PDCA du banc

FAKE = ROOT / 'fake_hermes.py'
FAKE.write_text('''#!/usr/bin/env python3
import json, sqlite3, sys, time
a = sys.argv[1:]
if a[:2] == ['-p', a[1] if len(a) > 1 else '']:
    a = a[2:]
if a[:1] == ['kanban']:
    a = a[1:]
board = 'gona'
if a[:1] == ['--board']:
    board = a[1]; a = a[2:]
if not a:
    sys.exit(0)
cmd, rest = a[0], a[1:]
db = __import__('os').environ['KANBAN_TEST_DB']
c = sqlite3.connect(db, timeout=10)
card = rest[0]
if cmd == 'comment':
    author, body = 'mission-control', rest[-1]
    if '--author' in rest:
        author = rest[rest.index('--author') + 1]
    c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)', (card, author, body, int(time.time())))
elif cmd == 'unblock':
    c.execute("update tasks set status='ready', block_kind=null where id=?", (card,))
    c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (card, 'unblocked', json.dumps({'by': 'thibaud'}), int(time.time())))
c.commit(); c.close()
''', encoding='utf-8')
FAKE.chmod(0o755)


def lot(sid, card, question, titre):
    rec = {'id': sid, 'titre': titre, 'card': card, 'board': 'gona', 'origine': 'carte', 'source_key': 'carte:%s' % card,
           'cree_ts': now - 600, 'items': [{'id': 'q1', 'ordre': 1, 'question': question, 'duree': '15 s',
                                            'choices': [{'id': 'oui', 'label': 'Oui, je valide le rendu', 'reco': True},
                                                        {'id': 'non', 'label': 'Non, je garde en recette', 'reco': False}]}]}
    (ROOT / 'qcm' / 'sets' / (sid + '.json')).write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
    return {'lot': sid, 'carte': card, 'board': 'gona', 'etat': 'ouvert', 'genre': '', 'origine': 'carte', 'ts': now - 600}


liens = {'carte:%s' % C1: lot(L1, C1, 'Valides-tu le rendu et la mise en production ?', 'Décision — Atelier Sunset'),
         'carte:%s' % C2: lot(L2, C2, 'Faut-il poursuivre la passe 2 ?', 'Décision — Passe 2')}
(ROOT / 'qcm' / 'liens.json').write_text(json.dumps(liens, ensure_ascii=False), encoding='utf-8')
(ROOT / 'token').write_text('sandbox-token')
(ROOT / 'access_secret').write_text('banc-access-secret-0000000000')
(ROOT / 'pdca.json').write_text(json.dumps({'domaines': {}}), encoding='utf-8')
(ROOT / 'bridge.key').write_text('b' * 48)

env = dict(os.environ, GONA_MC_PROFILE=str(PROFIL), GONA_QCM_DIR=str(ROOT / 'qcm'),
           GONA_QCM_DECISIONS=str(ROOT / 'qcm' / 'decisions.jsonl'), GONA_MC_REPONSES_DIR=str(ROOT / 'reponses'),
           HERMES_KANBAN_DB=str(DB), KANBAN_TEST_DB=str(KDB), GONA_MC_HERMES_CLI=str(FAKE),
           GONA_MC_ACCESS_SECRET_FILE=str(ROOT / 'access_secret'), GONA_MC_BRIDGE_KEY_FILE=str(ROOT / 'bridge.key'),
           GONA_MC_ATOI_GESTES='0', GONA_MC_PDCA_FILE=str(ROOT / 'pdca.json'), GONA_MC_GOAL='0')
journal = open(ROOT / 'sandbox.log', 'ab')
srv = subprocess.Popen([sys.executable, str(ICI / 'sandbox.py'), str(PORT)], env=env, stdout=journal, stderr=subprocess.STDOUT,
                       cwd=str(ICI), start_new_session=True)
for _ in range(80):
    time.sleep(0.25)
    if 'sandbox prêt' in (ROOT / 'sandbox.log').read_text(errors='ignore'):
        break
else:
    print('sandbox non prêt', (ROOT / 'sandbox.log').read_text(errors='ignore')[-800:]); srv.kill(); sys.exit(1)

BASE = 'http://127.0.0.1:%d' % PORT
# Le cookie local est posé « Secure » (le navigateur accepte sur 127.0.0.1, urllib non) : on l'envoie tel quel,
# comme une session humaine de Thibaud (aucun en-tête d'agent).
COOKIE = hashlib.sha256(('gona-mc-v1:' + 'sandbox-token').encode()).hexdigest()
fails = 0


def check(k, ok, x=''):
    global fails
    print(('PASS ' if ok else 'FAIL ') + k + (' · ' + str(x) if x else ''))
    if not ok:
        fails += 1


def get(path):
    req = urllib.request.Request(BASE + path, headers={'Cookie': 'gona_mc=' + COOKIE, 'X-Gona': '1'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8') or '{}')


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'X-Gona': '1', 'Origin': BASE,
                                          'Cookie': 'gona_mc=' + COOKIE})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode('utf-8') or '{}')


def kdb(q, *a):
    c = sqlite3.connect(KDB); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


try:
    snap = get('/api/qcm')
    check('banc : 2 questions ouvertes, aucun accusé au départ', len(snap['items']) == 2 and snap.get('reprises') == [], snap.get('reprises'))
    # 1. réponse de Thibaud sur la carte bloquée
    r = post('/api/qcm/answer', {'set': L1, 'item': 'q1', 'choice': 'oui'})
    check('réponse : la carte repart (une fois)', r.get('reprise', {}).get('etat') == 'faite' and kdb('select status from tasks where id=?', C1)[0][0] == 'ready',
          r.get('reprise'))
    check('réponse : commentaire de trace unique sur la carte', len(kdb("select 1 from task_comments where task_id=? and author='mission-control'", C1)) == 1,
          len(kdb("select 1 from task_comments where task_id=? and author='mission-control'", C1)))
    # 2. le worker relancé réécrit son plan : l'accusé montre l'état réel et la suite
    c = sqlite3.connect(KDB); c.execute("update tasks set status='running', current_run_id=2, last_heartbeat_at=? where id=?", (now, C1))
    c.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)',
              (C1, 2, 'heartbeat', json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(
                  {'steps': [{'label': 'Livrer la recette', 'done': True}, {'label': 'Faire valider', 'done': True},
                             {'label': 'Pousser la branche', 'done': False}], 'next': 'Pousser la branche et ouvrir la mise en ligne'})}), now))
    c.commit(); c.close()
    rep = get('/api/qcm')['reprises']
    x = rep[0] if rep else {}
    check('accusé durable : un lot récent, état de reprise et réponse', len(rep) == 1 and x.get('set') == L1 and x.get('etat') == 'faite'
          and x.get('reponse') == 'Oui, je valide le rendu', x)
    check('accusé durable : titre de la carte, état réel et suite', x.get('titre') == 'Atelier — Sunset Headquarters'
          and x.get('carte', {}).get('libelle') == 'en cours'
          and x.get('carte', {}).get('suite') == 'Pousser la branche et ouvrir la mise en ligne', x.get('carte'))
    # le balayage range le lot ~40 s après la réponse (cas normal d'une reprise réussie) : l'accusé reste
    f = ROOT / 'qcm' / 'sets' / (L1 + '.json')
    dd = json.loads(f.read_text(encoding='utf-8'))
    dd['ferme'] = {'motif': 'réponse dans À toi traitée ; carte plus en attente (running/needs_input)', 'le': '2027-01-01T12:43:53'}
    f.write_text(json.dumps(dd, ensure_ascii=False), encoding='utf-8')
    rep2 = get('/api/qcm')['reprises']
    check('accusé durable : reste visible après le rangement du lot', len(rep2) == 1 and rep2[0].get('set') == L1
          and rep2[0].get('carte', {}).get('libelle') == 'en cours', rep2)
    # 3. Thibaud répond pendant la clôture : la carte tourne encore
    r2 = post('/api/qcm/answer', {'set': L2, 'item': 'q1', 'choice': 'oui'})
    check('réponse pendant la clôture : état dit clairement, pas d’alerte rouge',
          r2.get('reprise', {}).get('etat') == 'ignoree' and 'encore en cours' in (r2.get('reprise', {}).get('msg') or '')
          and 'vérifiée' in (r2.get('reprise', {}).get('msg') or ''), r2.get('reprise'))
    check('réponse pendant la clôture : aucun déblocage prématuré', kdb('select status from tasks where id=?', C2)[0][0] == 'running')
    x2 = get('/api/qcm')['reprises'][0]
    check('réponse pendant la clôture : réponse gardée et carte « en cours »', x2.get('set') == L2 and x2.get('etat') == 'ignoree'
          and x2.get('reponse') == 'Oui, je valide le rendu' and x2.get('carte', {}).get('libelle') == 'en cours', x2)
    # le worker bloque enfin sur cette attente : le balayage reprend la carte, une seule fois
    c = sqlite3.connect(KDB); c.execute("update tasks set status='blocked', block_kind='needs_input', worker_pid=NULL where id=?", (C2,))
    c.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)',
              (C2, 2, 'blocked', json.dumps({'kind': 'needs_input', 'recurrences': 1}), now + 1)); c.commit(); c.close()
    rr = post('/api/qcm/reprendre', {'set': L2})
    check('reprise après clôture : la carte repart', rr.get('reprise', {}).get('etat') == 'faite'
          and kdb('select status from tasks where id=?', C2)[0][0] == 'ready', rr.get('reprise'))
    rr2 = post('/api/qcm/reprendre', {'set': L2})
    n = len(kdb("select 1 from task_events where task_id=? and kind='unblocked' and payload like '%thibaud%'", C2))
    check('reprise unique : second appel sans effet, un seul déblocage', rr2.get('reprise', {}).get('etat') == 'faite' and n == 1, (rr2.get('reprise'), n))
    x3 = get('/api/qcm')['reprises'][0]
    check('accusé mis à jour : reprise faite, carte en file', x3.get('set') == L2 and x3.get('etat') == 'faite'
          and x3.get('carte', {}).get('libelle') == 'en file', x3)
    # 4. l'interface servie contient l'accusé durable
    js = urllib.request.urlopen(BASE + '/pdca-ui.js', timeout=15).read().decode('utf-8')
    check('interface servie : lignes de réponse durable et relance', 'ligneReponse' in js and 'Ta réponse' in js and 'Relancer la reprise' in js)
finally:
    srv.kill()
print(json.dumps({'fails': fails, 'root': str(ROOT), 'port': PORT}, ensure_ascii=False))
sys.exit(1 if fails else 0)
