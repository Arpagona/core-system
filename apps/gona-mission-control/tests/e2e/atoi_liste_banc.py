"""Banc isolé « À toi — toutes les questions visibles » (26/12/2026).

Crée une base Kanban jetable et 5 lots QCM (3 geste + 2 questions ordinaires), un faux CLI Hermes (comment/unblock/archive
sur la base jetable), puis lance Mission Control de test (sandbox.py) sur un port dédié.
Aucune donnée réelle : ni réponse de Thibaud, ni carte réelle, ni envoi.

Usage : python3 atoi_liste_banc.py <port> [dossier racine]  -> écrit <racine>/banc.json
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
ROOT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp(prefix='atoi-liste-banc-', dir=os.environ.get('TMPDIR')))
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT / 'qcm' / 'sets').mkdir(parents=True, exist_ok=True)
PROFIL = ROOT / 'profile'
PROFIL.mkdir(exist_ok=True)
KDB = ROOT / 'kanban' / 'boards' / 'gona' / 'kanban.db'
KDB.parent.mkdir(parents=True, exist_ok=True)
DB = ROOT / 'kanban.db'
if DB.exists():
    DB.unlink()
DB.write_bytes(b'')

SCHEMA = """create table if not exists tasks(id text primary key, title text, status text, assignee text, block_kind text,
  worker_pid integer, completed_at integer, result text, body text, created_at integer, priority integer, tenant text);
create table if not exists task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table if not exists task_comments(id integer primary key autoincrement, task_id text, author text, body text, created_at integer);"""

now = int(time.time())
c = sqlite3.connect(KDB); c.executescript(SCHEMA)

MOTIFS = {
    't_aaaaaaa1': "Rien déposé. Hellowork (https://www.hellowork.com/fr-fr/emplois/85896238.html) renvoie un contrôle anti-bot Cloudflare. "
                  "Option recommandée : tu passes le contrôle une fois sur le bureau physique, je reprends alors le formulaire.",
    't_aaaaaaa2': "Blocage : créer le compte sur lindustrie-recrute.fr (offre 841035), contrôle anti-robot Turnstile.",
    't_aaaaaaa3': "Aucune session TikTok active : tiktok.com/tiktokstudio/upload redirige vers la page de connexion. Rien n'a été publié.",
}
VALID = '# Mission bornée — décision validée dans « À toi »\n\n**Validée par Thibaud** : Oui.\n'
for i, (card, motif) in enumerate(MOTIFS.items()):
    c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid,body,created_at,priority,tenant) values(?,?,?,?,?,?,?,?,?,?)',
              (card, 'À toi — lancer : dossier ' + str(i + 1), 'blocked', 'gpt5', 'capability', None, VALID, now - 3 * 86400, 5, 'arpagona'))
    c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
              (card, 'blocked', json.dumps({'kind': 'capability', 'reason': motif}), now - 3600))
c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid,body,created_at,priority,tenant,completed_at,result) values(?,?,?,?,?,?,?,?,?,?,?,?)',
          ('t_aaaaaaa4', 'Dossier compta — question ordinaire', 'done', 'gpt5', None, None, '## Compte rendu\nRAS', now - 3 * 86400, 4, 'arpagona', now - 60, 'terminée'))
c.execute('insert into tasks(id,title,status,assignee,block_kind,worker_pid,body,created_at,priority,tenant) values(?,?,?,?,?,?,?,?,?,?)',
          ('t_aaaaaaa5', 'Dossier veille — question ordinaire', 'blocked', 'gpt5', 'needs_input', None, '## Compte rendu\nRAS', now - 3 * 86400, 4, 'arpagona'))
c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
          ('t_aaaaaaa5', 'blocked', json.dumps({'kind': 'needs_input', 'reason': 'attend'}), now - 3600))
c.commit(); c.close()
import shutil  # noqa: E402
shutil.copyfile(KDB, DB)   # même base pour le lecteur PDCA (board unique du banc)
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
open(sys.argv[0] + '.log', 'a').write(json.dumps({'args': sys.argv[1:]}) + '\\n')
if not a:
    sys.exit(0)
cmd, rest = a[0], a[1:]
db = board and __import__('os').environ['KANBAN_TEST_DB']
if board and board != 'gona':
    db = str(__import__('pathlib').Path(db).parent / 'kanban' / 'boards' / board / 'kanban.db')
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
elif cmd == 'archive':
    c.execute("update tasks set status='archived' where id=?", (card,))
    c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (card, 'archived', json.dumps({}), int(time.time())))
c.commit(); c.close()
''', encoding='utf-8')
FAKE.chmod(0o755)

# 5 lots : 3 geste (Oui/Non/Autre, genre geste) + 2 questions ordinaires.
def lot(sid, card, question, aide, choix, genre='', decl=None, other_re=None, titre=None):
    it = {'id': 'q1', 'question': question, 'aide': aide, 'duree': '1 min', 'choices': choix}
    if decl:
        it['declenchement'] = {'*': {'mode': 'aucun'}}
    if other_re:
        it['other_re'] = other_re; it['other_err'] = 'Donne une année sur 4 chiffres.'
    rec = {'id': sid, 'titre': titre or question[:60], 'card': card, 'board': 'gona', 'origine': 'geste',
           'source_key': 'carte:%s' % card, 'cree_ts': now - 3600, 'items': [it]}
    if genre:
        rec['genre'] = genre
    (ROOT / 'qcm' / 'sets' / (sid + '.json')).write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
    return {'carte:%s' % card: {'lot': sid, 'carte': card, 'board': 'gona', 'etat': 'ouvert', 'genre': genre, 'ts': now - 3600}}

CHOIX_GESTE = [{'id': 'oui', 'label': 'Oui, c’est fait', 'reco': True}, {'id': 'non', 'label': 'Non, arrêter cette action', 'reco': False},
               {'id': 'autre', 'label': 'Autre réponse', 'other': True, 'hint': 'Explique en une phrase (600 caractères max)'}]
liens = {}
liens.update(lot('atoi-aaaaaaaa-0001', 't_aaaaaaa1',
                 'Sur ton iMac, dans Firefox : peux-tu passer le contrôle anti-robot sur hellowork.com pour que je termine le dossier « Externatic » ?',
                 'Action validée par toi il y a 3 jours et pas encore exécutée. Où faire le geste : Sur ton iMac, dans Firefox — page à ouvrir : https://www.hellowork.com/fr-fr/emplois/85896238.html. '
                 'Réponds « Oui, c’est fait » quand le geste est terminé : la carte reprend et je relance l’action.', CHOIX_GESTE, 'geste', decl=True, titre='Action validée — Externatic'))
liens.update(lot('atoi-aaaaaaaa-0002', 't_aaaaaaa2',
                 'Sur ton iMac, dans Firefox : peux-tu créer le compte sur lindustrie-recrute.fr pour que je termine le dossier « Leroy-Somer » ?',
                 'Action validée par toi il y a 3 jours. Où faire le geste : Sur ton iMac, dans Firefox.', CHOIX_GESTE, 'geste', decl=True, titre='Action validée — Leroy-Somer'))
liens.update(lot('atoi-aaaaaaaa-0003', 't_aaaaaaa3',
                 'Sur ton iMac, dans Firefox : peux-tu connecter ton compte sur tiktok.com dans le navigateur pour que je puisse publier IND-05 sur TikTok ?',
                 'Action validée par toi il y a 3 jours. Où faire le geste : Sur ton iMac, dans Firefox — page à ouvrir : https://www.tiktok.com/tiktokstudio/upload.', CHOIX_GESTE, 'geste', decl=True, titre='Action validée — Publier IND-05 sur TikTok'))
liens.update(lot('atoi-aaaaaaaa-0004', 't_aaaaaaa4', 'Quelle année prendre pour le bilan 2025 ?',
                 'Question ordinaire du banc, avec format imposé sur « Autre ».',
                 [{'id': 'oui', 'label': 'Oui, 2025', 'reco': True}, {'id': 'non', 'label': 'Non, 2024', 'reco': False},
                  {'id': 'autre', 'label': 'Autre réponse', 'other': True, 'hint': 'Année sur 4 chiffres'}], decl=True, other_re=r'\d{4}', titre='Bilan 2025 — année'))
liens.update(lot('atoi-aaaaaaaa-0005', 't_aaaaaaa5', 'Faut-il garder ce dossier de veille ?',
                 'Question ordinaire du banc (page périmée : lot fermé après chargement).',
                 [{'id': 'oui', 'label': 'Oui, garder', 'reco': True}, {'id': 'non', 'label': 'Non, ranger', 'reco': False}], decl=True, titre='Dossier de veille'))
(ROOT / 'qcm' / 'liens.json').write_text(json.dumps(liens, ensure_ascii=False), encoding='utf-8')

(ROOT / 'token').write_text('sandbox-token')
(ROOT / 'access_secret').write_text('banc-access-secret-0000000000')
(ROOT / 'pdca.json').write_text(json.dumps({'domaines': {}}, ensure_ascii=False), encoding='utf-8')
(ROOT / 'bridge.key').write_text('b' * 48)
sys.path.insert(0, str(ICI.parents[1]))
import bridge_token  # noqa: E402
pont = bridge_token.issue((ROOT / 'bridge.key').read_bytes().strip(), 'thibaud', 3600)

env = dict(os.environ,
           GONA_MC_PROFILE=str(PROFIL), GONA_QCM_DIR=str(ROOT / 'qcm'), GONA_QCM_DECISIONS=str(ROOT / 'qcm' / 'decisions.jsonl'),
           GONA_MC_REPONSES_DIR=str(ROOT / 'reponses'), HERMES_KANBAN_DB=str(DB), KANBAN_TEST_DB=str(KDB),
           GONA_MC_HERMES_CLI=str(FAKE), GONA_MC_ACCESS_SECRET_FILE=str(ROOT / 'access_secret'),
           GONA_MC_BRIDGE_KEY_FILE=str(ROOT / 'bridge.key'),
           GONA_MC_ATOI_GESTES='0', GONA_MC_PDCA_FILE=str(ROOT / 'pdca.json'), GONA_MC_GOAL='0')
journal = open(ROOT / 'sandbox.log', 'ab')
p = subprocess.Popen([sys.executable, str(ICI / 'sandbox.py'), str(PORT)], env=env, stdout=journal, stderr=subprocess.STDOUT,
                     cwd=str(ICI), start_new_session=True)
for _ in range(60):
    time.sleep(0.25)
    if 'sandbox prêt' in (ROOT / 'sandbox.log').read_text(errors='ignore'):
        break
else:
    print('sandbox non prêt', (ROOT / 'sandbox.log').read_text(errors='ignore')[-800:]); sys.exit(1)
(ROOT / 'banc.json').write_text(json.dumps({
    'port': PORT, 'root': str(ROOT), 'pid': p.pid, 'db': str(KDB), 'qcm': str(ROOT / 'qcm'), 'token': 'sandbox-token',
    'access_secret': 'banc-access-secret-0000000000', 'reponses': str(ROOT / 'reponses'), 'pont': pont}, ensure_ascii=False), encoding='utf-8')
print('banc prêt', PORT, ROOT, flush=True)
