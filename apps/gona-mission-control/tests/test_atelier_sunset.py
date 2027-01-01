from contextlib import closing
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import atelier_projection as ap
import atelier_sunset as sunset
from tests.test_atelier_projection import base


class Production(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        payload = json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(
            {'steps': [{'label': 'Dossier constitué', 'done': True}], 'next': 'Vérifier'})})
        cfg = base(Path(tmp.name), [
            dict(id='a', title='Dossier /home/exemple/x', status='running', current_run_id=7),
            dict(id='b', title='Mission B', status='running', current_run_id=8),
            dict(id='c', title='Mission C', status='done', completed_at=980, result='privé'),
        ], runs=[(7, 'a', 'Leo', 'running', os.getpid(), 800, 990, None),
                 (8, 'b', 'Ada', 'running', os.getpid(), 950, 995, None),
                 (9, 'c', 'Ada', 'done', None, 920, 970, None)],
            events=[('a', 7, 'heartbeat', payload, 980), ('b', 6, 'heartbeat', payload, 960),
                    ('b', 7, 'commented', '{}', 981), ('c', 9, 'completed', None, 980)],
            comments=[('a', 'Leo', 'MC_PROOF_V1 {"step":1,"refs":["text:privé"]}', 982)])
        self.reg = ap.Registre(cfg, 'gona')
        self.db = cfg.boards['gona']

    def items(self, now=1000):
        return {t['key']: t for t in sunset.reel(self.reg, now)['taches']}

    def test_isolation_et_preuve(self):
        before = self.db.read_bytes()
        items = self.items()
        a, b = items['gona/a'], items['gona/b']
        self.assertEqual(a['modele'], b['modele'])
        self.assertEqual(a['agent'], b['agent'])
        self.assertEqual(a['agent'], a['modele'])
        self.assertNotEqual(a['run'], b['run'])
        self.assertNotIn('Leo', str(items))
        self.assertEqual(a['preuve']['etape'], 1)
        self.assertEqual(a['faites'], 1)
        self.assertNotIn('total', b)
        self.assertFalse(b['journal'])
        self.assertFalse(b['confirme'])
        self.assertNotIn('/home', str(items))
        self.assertNotIn('privé', str(items))
        self.assertEqual(self.db.read_bytes(), before)

    def test_cloture(self):
        c = self.items()['gona/c']
        self.assertEqual(c['run'], 9)
        self.assertEqual(c['cloture'], c['journal'][-1]['id'])
        self.assertTrue(c['resultat'])
        self.assertFalse(c['confirme'])

    @patch.dict(os.environ, ATELIER_SIGNAL_S='10')
    def test_limite_et_silence(self):
        self.assertTrue(self.items()['gona/a']['confirme'])
        self.assertFalse(self.items(1001)['gona/a']['confirme'])
        self.assertFalse(self.items(989)['gona/a']['confirme'])
        self.assertEqual(self.items(1200)['gona/a']['zone'], 'production')

    def test_signal_sans_changement_de_colonne(self):
        s = ap.snapshot(self.reg, now=1000)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('update task_runs set last_heartbeat_at=1001 where id=7')
        t = ap.snapshot(self.reg, now=1002, frais=True)
        self.assertEqual(t['generation'], s['generation'])
        self.assertEqual(t['cartes_ouvertes'][0]['tentative']['dernier_signal'], ap._iso(1001))

    def test_demo_autonome(self):
        d = sunset.instantane(None, 'demo', 'gona', 'test')
        self.assertEqual(d['board'], 'demo')
        self.assertEqual(d['taches'][0]['total'], 21)
        self.assertNotIn('lecteur', d)

    def test_plan_invalide(self):
        self.assertIsNone(sunset.plan('{"note":"MC_PLAN_V1 {}"}'))
        self.assertIsNone(sunset.plan('[]'))
        self.assertIsNone(ap._plan_du_run('[]'))

    def test_outil_du_run(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            for run in (7, 8):
                con.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)",
                            ('a', run, 'tool_call', json.dumps({'tool': 'terminal' if run==7 else 'search',
                                                                'args': 'privé'}), 987))
        a = self.items()['gona/a']
        self.assertEqual(a['outil'], 'terminal')
        self.assertNotIn('privé', str(a))

    def test_categories(self):
        for q, expected in [('arrêt humain','arret'),('échec','echec'),('raison technique','technique'),
                            ('attente de décision sans lot ouvert','autre')]:
            c = dict(raw=dict(status='blocked'), qualifier=q, zone='reporte')
            self.assertEqual(sunset.categorie(c), expected)
            self.assertEqual(sunset.categorie(dict(c, zone='atoi')), 'decision')
            self.assertIsNone(sunset.categorie(dict(c, raw=dict(status='scheduled'))))

    def test_pieces(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('create table task_attachments(id integer,task_id text,stored_path text)')
            con.execute("insert into task_attachments values (1,'c','reports/prive.pdf')")
        def refuse(raw):
            raise FileNotFoundError()
        self.assertEqual(sunset.reel(self.reg, 1000, verifier=refuse)['taches'][-1]['pieces'], [None])
        fichiers = {}
        snap = sunset.reel(self.reg, 1000, verifier=lambda p: (p,'pdf'), fichiers=fichiers)
        self.assertNotIn('prive', str(snap))
        self.assertIn(snap['taches'][-1]['pieces'][0], fichiers)
        self.assertEqual(list(sunset.annonces('{"artifacts":["MEDIA:reports/a.pdf","note"]}')), ['reports/a.pdf'])

    def test_sonde_minimale(self):
        r = sunset.technique(dict(disponible=True, epoch=1, temperature=dict(courante_c=63),
                                   etat='arrete', inference=dict(url='privé', modele='qwen3.8-27b-exl3')))
        self.assertEqual(r['modele'], 'Qwen')
        self.assertEqual(r['temperature'], 63)
        self.assertNotIn('privé', str(r))
        self.assertNotIn('arrete', str(r))

    def test_reference_indisponible_seule(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("update tasks set result='' where id='c'")
            con.execute("update task_events set payload=? where task_id='c'",
                        (json.dumps({'artifacts':['reports/absent.pdf']}),))
        c = self.items()['gona/c']
        self.assertEqual(c['pieces'], [None])
        self.assertFalse(c['resultat'])

    def test_journal_structure(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            for i, kind in enumerate(('file_changed','tool_result','rate_limited','worker_result','timed_out')):
                payload = json.dumps(dict(path='/private/exemple.py', last_output='exemple',
                                          error='exemple', modified_files=['exemple'], exit_code=2,
                                          model='gpt-6.3-astra'))
                con.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)',
                            ('a', 7, kind, payload, 984+i))
        a = self.items()['gona/a']
        log = str(a['journal'])
        for word in ('Fichier modifié · .py','code 2','délai dépassé','1 / 1 étapes','limite de requêtes'):
            self.assertIn(word, log)
        self.assertNotIn('exemple', log)
        self.assertNotIn('/private', log)
        self.assertEqual(a['agent'], 'Astra')
        self.assertEqual(a['modele_observe'], 'Astra')

    def test_journal_borne_et_tardif(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            for i in list(range(65))+[3,500]:
                con.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)',
                            ('b', 8, 'tool_error', '[]', 950+i/2))
        journal = self.items()['gona/b']['journal']
        self.assertEqual(len(journal), 60)
        self.assertEqual([e['at'] for e in journal], sorted(e['at'] for e in journal))
        self.assertEqual(len(set(e['id'] for e in journal)), 60)
        self.assertLessEqual(journal[-1]['at'], ap._iso(1000))

    def test_blocage_historique(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("update tasks set status='blocked',current_run_id=null where id='c'")
            con.execute('update task_runs set ended_at=980 where id=9')
        c = self.items()['gona/c']
        self.assertEqual(c['run'], 9)
        self.assertTrue(c['fin_run'])
        self.assertFalse(c['confirme'])

    def test_sortie_reduite_aux_quantites(self):
        result = sunset.trace('worker_result', json.dumps(dict(
            last_output='sortie privée de test\nRan 42 tests in 0.39s\n\nOK\n', exit_code=0)), {})
        self.assertIn('42 tests · succès', result)
        self.assertNotIn('de test', result)
        self.assertNotIn('0.39', result)

    def test_b70_zero_et_fraicheur(self):
        with patch.object(sunset.time, 'time', return_value=1000):
            r = sunset.technique(dict(disponible=True, epoch=980, age_s=1, activite=dict(gpu_pct=0),
                                      vram=dict(utilisee_mib=0), ventilateur=dict(rpm=145)))
            self.assertEqual((r['age'], r['charge'], r['utilisee'], r['ventilateur']), (20, 0, 0, 145))
            self.assertLess(sunset.technique(dict(epoch=1001))['age'], 0)

    def test_fenetre_des_journaux_apres_filtrage(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            for i in range(6):
                tid = 'z%d' % i
                con.execute("insert into tasks(id,status,tenant,assignee,completed_at) values(?,'done',?,?,?)",
                            (tid, 'autre' if i==4 else 'demo', 'Ada' if i==5 else 'Leo', 900+i))
                con.execute("insert into task_events(task_id,kind,created_at) values(?,'completed',?)",
                            (tid, 900+i))
            con.execute("insert into tasks(id,status,tenant,assignee,completed_at) "
                        "values('sans-preuve','done','demo','Leo',999)")
        s = sunset.reel(self.reg, 1000, tenant='demo', responsable='Leo')
        self.assertEqual(s['closes'], 4)
        self.assertEqual([i['key'] for i in s['taches']], ['gona/z3','gona/z2','gona/z1'])
