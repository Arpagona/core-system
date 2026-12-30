"""Tests de la projection L'Atelier (banc porte 3), sur une base synthétique.

Vérifient le contrat de lecture : clés (board, task id), zones, filtres expliqués,
pagination des closes, génération, lecture seule et expurgation.
"""
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import tempfile

try:
    import pytest
except ImportError:  # le python système n'a pas pytest : shim minimal, même contrat
    class _Raises:
        def __init__(self, exc):
            self.exc = exc

        def __enter__(self):
            return self

        def __exit__(self, t, v, tb):
            if t is None:
                raise AssertionError('exception attendue : %s' % self.exc.__name__)
            return issubclass(t, self.exc)

    class _Pytest:
        @staticmethod
        def raises(exc):
            return _Raises(exc)

    pytest = _Pytest()

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import atelier_projection as ap  # noqa: E402

SCH = """
create table tasks (id text primary key, title text, status text, block_kind text, assignee text,
 tenant text, created_by text, created_at real, started_at real, completed_at real,
 current_run_id integer, worker_pid integer, worker_started_at real, last_heartbeat_at real,
 scheduled_until real, claim_lock text, claim_expires real, model_override text,
 provider_override text, result text, consecutive_failures integer, last_failure_error text,
 goal_mode integer, project_id text);
create table task_links (parent_id text, child_id text);
create table task_runs (id integer primary key, task_id text, profile text, status text,
 worker_pid integer, started_at real, ended_at real, last_heartbeat_at real, outcome text);
create table task_events (id integer primary key autoincrement, task_id text, run_id integer,
 kind text, payload text, created_at real);
create table task_comments (id integer primary key autoincrement, task_id text, author text,
 body text, created_at real);
"""


def base(tmp_path, taches, events=(), comments=(), runs=(), links=()):
    d = tmp_path / 'boards' / 'gona'
    d.mkdir(parents=True, exist_ok=True)
    chemin = d / 'kanban.db'
    c = sqlite3.connect(chemin)
    c.executescript(SCH)
    for t in taches:
        cols = ','.join(t)
        c.execute('insert into tasks (%s) values (%s)' % (cols, ','.join('?' * len(t))), list(t.values()))
    for e in events:
        c.execute('insert into task_events (task_id,run_id,kind,payload,created_at) values (?,?,?,?,?)', e)
    for x in comments:
        c.execute('insert into task_comments (task_id,author,body,created_at) values (?,?,?,?)', x)
    for r in runs:
        c.execute('insert into task_runs (id,task_id,profile,status,worker_pid,started_at,last_heartbeat_at,outcome) values (?,?,?,?,?,?,?,?)', r)
    for p, ch in links:
        c.execute('insert into task_links (parent_id,child_id) values (?,?)', (p, ch))
    c.commit()
    c.close()
    qcm = tmp_path / 'qcm'
    (qcm / 'sets').mkdir(parents=True, exist_ok=True)
    return ap.Config(boards={'gona': chemin, 'default': chemin.with_name('autre.db')}, qcm_dir=qcm)


def maintenant():
    return 1798629000.0


def test_zones_et_cles(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    cfg = base(tmp_path, [
        dict(id='t_run', title='En cours', status='running', assignee='gpt5', tenant='arpagona', created_at=1, current_run_id=7),
        dict(id='t_ready', title='Prête', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_triage', title='À qualifier', status='triage', assignee='gpt5', tenant='gonasys', created_at=1),
        dict(id='t_blk', title='Bloquée technique', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_need', title='Attente sans lot', status='blocked', block_kind='needs_input', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_sched', title='Programmée', status='scheduled', assignee='thibaud', tenant='lab3d', created_at=1, scheduled_until=1798876800),
        dict(id='t_done', title='Livrée', status='done', assignee='gpt5', tenant='arpagona', created_at=1, completed_at=5, result='Rapport /home/thibaud/x.md livré'),
        dict(id='t_inco', title='Close sans completed', status='done', assignee='gpt5', tenant='arpagona', created_at=1, completed_at=6),
        dict(id='t_arch', title='Archive', status='archived', assignee='gpt5', tenant='arpagona', created_at=1, completed_at=2),
        dict(id='t_odd', title='Statut inconnu', status='zelda', assignee='gpt5', tenant='arpagona', created_at=1),
    ], events=[('t_done', None, 'completed', None, 5)], runs=[(7, 't_run', 'gpt5', 'running', os.getpid(), maintenant() - 60, maintenant() - 5, None)])
    reg = ap.Registre(cfg, 'gona')
    s = ap.snapshot(reg, now=maintenant())
    zones = {c['id']: c['zone'] for c in s['cartes_ouvertes']}
    assert zones['t_run'] == 'production'
    assert zones['t_ready'] == 'reception' and zones['t_triage'] == 'reception'
    assert zones['t_blk'] == 'reporte' and zones['t_need'] == 'reporte'
    assert zones['t_sched'] == 'reporte' and zones['t_sched' and 't_run'] == 'production'
    assert zones['t_odd'] == 'exception'
    # compteurs : toutes les cartes du board, sans filtre par défaut
    assert s['compteurs']['zones']['archive'] == 1
    assert s['compteurs']['zones']['exception'] == 2       # statut inconnu + done sans completed
    assert s['compteurs']['total'] == 10
    assert s['completude']['hors_filtre'] == 0
    # done sans événement completed n'est pas une réussite
    clos = ap.closes(reg, generation=s['generation'], statut='done', now=maintenant())
    assert {c['id'] for c in clos['cartes']} == {'t_done', 't_inco'}
    inco = [c for c in clos['cartes'] if c['id'] == 't_inco'][0]
    assert inco['zone'] == 'exception' and not inco['resultat']['verifie']
    # expurgation : chemin retiré, aucun corps de carte
    done = [c for c in clos['cartes'] if c['id'] == 't_done'][0]
    assert '/home/thibaud' not in json.dumps(done, ensure_ascii=False)
    assert 'body' not in done


def test_filtres_et_hors_filtre(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    cfg = base(tmp_path, [
        dict(id='t_a', title='A', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_b', title='B', status='ready', assignee='thibaud', tenant='lab3d', created_at=1),
        dict(id='t_c', title='C', status='done', assignee='gpt5', tenant='lab3d', created_at=1, completed_at=3, result='ok'),
    ], events=[('t_c', None, 'completed', None, 3)])
    reg = ap.Registre(cfg, 'gona')
    s = ap.snapshot(reg, tenant='lab3d', now=maintenant())
    assert {c['id'] for c in s['cartes_ouvertes']} == {'t_b'}
    assert s['completude']['dans_portee'] == 2 and s['completude']['hors_filtre'] == 1
    assert s['compteurs']['zones']['reception'] == 2           # compteur board entier
    assert s['compteurs_portee']['zones']['reception'] == 1    # compteur filtré
    s2 = ap.snapshot(reg, responsable='thibaud', now=maintenant())
    assert {c['id'] for c in s2['cartes_ouvertes']} == {'t_b'}


def test_pagination_et_generation(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    taches = [dict(id='t_d%02d' % i, title='D%d' % i, status='done', assignee='gpt5', tenant='arpagona',
                   created_at=1, completed_at=100 + i, result='ok') for i in range(25)]
    taches += [dict(id='t_open', title='Ouverte', status='ready', assignee='gpt5', tenant='arpagona', created_at=1)]
    cfg = base(tmp_path, taches, events=[('t_d%02d' % i, None, 'completed', None, 100 + i) for i in range(25)])
    reg = ap.Registre(cfg, 'gona')
    s = ap.snapshot(reg, now=maintenant())
    vus, apres, pages = [], None, 0
    while True:
        page = ap.closes(reg, generation=s['generation'], statut='done', apres=apres, limite=10, now=maintenant())
        vus += [c['id'] for c in page['cartes']]
        pages += 1
        apres = page['suivant']
        if not apres:
            break
    assert pages == 3 and len(vus) == 25 and len(set(vus)) == 25
    assert vus[0] == 't_d24' and vus[-1] == 't_d00'          # completed_at décroissant
    with pytest.raises(ap.AtelierError):
        ap.closes(reg, generation='ginexistante', now=maintenant())
    with pytest.raises(ap.AtelierError):
        ap.closes(reg, generation=s['generation'], apres='pasuncurseur', now=maintenant())


def test_aucune_ecriture(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    cfg = base(tmp_path, [dict(id='t_a', title='A', status='ready', assignee='gpt5', tenant='arpagona', created_at=1)])
    avant = (cfg.boards['gona'].read_bytes(), cfg.boards['gona'].stat().st_mtime_ns)
    reg = ap.Registre(cfg, 'gona')
    ap.snapshot(reg, now=maintenant())
    ap.closes(reg, statut='tous', now=maintenant())
    ap.compteurs_source(cfg, 'gona')
    apres = (cfg.boards['gona'].read_bytes(), cfg.boards['gona'].stat().st_mtime_ns)
    assert avant == apres


def test_lot_atoi_et_arret_humain(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    cfg = base(tmp_path, [
        dict(id='t_lot', title='Attend', status='blocked', block_kind='needs_input', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_stop', title='Arrêtée', status='blocked', block_kind='capability', assignee='gpt5', tenant='arpagona', created_at=1),
    ], events=[('t_stop', None, 'human_stop_killed', '{}', 10)])
    qcm = cfg.qcm_dir
    (qcm / 'sets' / 'atoi-lot1.json').write_text(json.dumps({'id': 'atoi-lot1', 'genre': 'publication', 'items': [{'id': 'q1'}]}), encoding='utf-8')
    (qcm / 'liens.json').write_text(json.dumps({'carte:t_lot:q1': {'carte': 't_lot', 'lot': 'atoi-lot1', 'etat': 'ouvert', 'origine': 'carte'}}), encoding='utf-8')
    reg = ap.Registre(cfg, 'gona')
    s = ap.snapshot(reg, now=maintenant())
    par_id = {c['id']: c for c in s['cartes_ouvertes']}
    assert par_id['t_lot']['zone'] == 'atoi' and par_id['t_lot']['lot']['categorie'] == 'publication'
    assert 'question' not in json.dumps(s, ensure_ascii=False).lower().replace('la question vit', '')
    assert par_id['t_stop']['zone'] == 'reporte' and par_id['t_stop']['qualifier'] == 'arrêt humain'
    assert 'protégé' in par_id['t_stop']['badges']
    (qcm / 'answers.jsonl').write_text(json.dumps({'set': 'atoi-lot1', 'item': 'q1', 'choice': 'oui'}) + '\n', encoding='utf-8')
    reg2 = ap.Registre(cfg, 'gona')
    s2 = ap.snapshot(reg2, now=maintenant())
    par_id2 = {c['id']: c for c in s2['cartes_ouvertes']}
    assert par_id2['t_lot']['zone'] == 'reporte' and par_id2['t_lot']['qualifier'].startswith('attente de décision')


def test_banc_http_lecture_seule(tmp_path=None):
    tmp_path = Path(tmp_path or tempfile.mkdtemp())
    import threading
    import urllib.request

    cfg = base(tmp_path, [
        dict(id='t_a', title='A', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
        dict(id='t_b', title='B', status='done', assignee='gpt5', tenant='arpagona', created_at=1, completed_at=9, result='ok'),
    ], events=[('t_b', None, 'completed', None, 9)])
    import atelier_bench as ab
    ab.Handler.banc = ab.Banc(cfg, token='jeton-test', mode_reel=True)
    srv = ab.ThreadingHTTPServer(('127.0.0.1', 0), ab.Handler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        base_url = 'http://127.0.0.1:%d' % port
        # Monde DÉMO par défaut : état initial lisible sans jeton.
        with urllib.request.urlopen(base_url + '/api/atelier/snapshot?monde=demo') as r:
            d = json.loads(r.read())
        assert d['ok'] and d['demo'] and d['info']['compteurs']['total'] >= 1
        # Lecture réelle : la projection de la base synthétique (2 cartes).
        with urllib.request.urlopen(base_url + '/api/atelier/snapshot?monde=reel&board=gona') as r:
            dr = json.loads(r.read())
        assert dr['ok'] and not dr['demo'] and dr['info']['compteurs']['total'] >= 1
        with urllib.request.urlopen(base_url + '/') as r:
            assert r.status == 200 and b'L\xe2\x80\x99Atelier' in r.read()
        # Une commande sans jeton est refusée ; les autres méthodes restent 405.
        req = urllib.request.Request(base_url + '/api/atelier/cmd', data=b'{"monde":"demo","commande":"ordre","titre":"Test"}',
                                     headers={'Content-Type': 'application/json'}, method='POST')
        try:
            urllib.request.urlopen(req)
            raise AssertionError('commande acceptée sans jeton')
        except urllib.error.HTTPError as e:
            assert e.code == 403
        for meth in ('POST', 'PUT', 'DELETE', 'PATCH'):
            req = urllib.request.Request(base_url + '/api/atelier/snapshot', data=b'{}', method=meth)
            try:
                urllib.request.urlopen(req)
                raise AssertionError('écriture acceptée : ' + meth)
            except urllib.error.HTTPError as e:
                assert e.code == 405
        try:
            urllib.request.urlopen(base_url + '/api/atelier/ecrire?board=gona')
            raise AssertionError('route inconnue acceptée')
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == '__main__':
    import inspect
    import traceback
    ok = echecs = 0
    for nom, fn in sorted(globals().items()):
        if nom.startswith('test_') and callable(fn) and len(inspect.signature(fn).parameters) <= 1:
            try:
                fn()
                print('OK  ', nom)
                ok += 1
            except Exception:
                print('FAIL', nom)
                traceback.print_exc()
                echecs += 1
    print('%d test(s) réussi(s), %d échec(s)' % (ok, echecs))
    sys.exit(1 if echecs else 0)
