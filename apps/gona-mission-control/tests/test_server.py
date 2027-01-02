import http.client
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server
import bridge

SID = '20261120_071804_09c429dc'
ID = 't_12345678'


class AlphaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        # Snapshot réel copié par l'API backup SQLite, jamais de mutation sur la source.
        real_db = Path.home() / '.hermes/kanban.db'
        if real_db.exists():
            source = sqlite3.connect(real_db.as_uri() + '?mode=ro', uri=True)
            copied = sqlite3.connect(cls.root / 'copied.db')
            source.backup(copied); source.close(); copied.close()
        else:
            c = sqlite3.connect(cls.root / 'copied.db'); c.execute('create table tasks(id text primary key,title text,created_at integer)'); c.close()
        # Fixture dédiée pour tester précisément les états et les injections.
        c = sqlite3.connect(cls.root / 'fixture-source.db')
        c.execute('create table tasks(id text primary key,title text,body text,status text,tenant text,block_kind text,created_at integer,assignee text)')
        c.execute('insert into tasks values (?,?,?,?,?,?,?,?)', (ID,'Projet test','Fixture','blocked','prof','needs_input',1,None))
        c.commit(); c.close()
        shutil.copyfile(cls.root / 'fixture-source.db',cls.root / 'fixture.db')
        (cls.root / 'map.json').write_text(json.dumps({'umbrellas':{'cours':ID},'projects':{}}))
        (cls.root / 'ask.py').write_text('import json,sys\nprint("1. [decider] Fixture (2026-11-20 ; fixture.md)\\n1 question(s) ouverte(s)." if sys.argv[1]=="list" else json.dumps({"target":sys.argv[2],"action":sys.argv[3]}))\n')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.patches = [patch.object(server,'TOKEN','fixture-token'),patch.object(server,'COOKIE','fixture-cookie'),patch.object(server,'KANBAN_DB',self.root/'fixture.db'),patch.object(server,'MAPPING',self.root/'map.json'),patch.object(server,'ASK',self.root/'ask.py'),patch.object(server,'old_api',side_effect=self.fake_bridge)]
        for p in self.patches: p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever);self.thread.start()

    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        for p in reversed(self.patches):p.stop()

    def fake_bridge(self,path,body=None):
        if path=='/api/channels':return {'channels':[{'profile':'gpt5','session':SID},{'profile':'task','session':'other'}]}
        if path.startswith('/api/channel/messages'):return {'session':SID,'profile':'gpt5','messages':[{'role':'assistant','text':'Fixture'}]}
        if path.startswith('/api/channel/reply'):return {'state':'ready','text':'Fixture'}
        if path=='/api/channel/send':return {'ok':True,'session':body['id']}
        raise AssertionError(path)

    def request(self,path,body=None,auth=True,extra=None):
        headers={'X-MC-Token':'fixture-token','X-Gona':'1'} if auth else {}
        headers.update(extra or {})
        conn=http.client.HTTPConnection('127.0.0.1',self.http.server_port)
        conn.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
        r=conn.getresponse();raw=r.read();status=r.status;heads=dict(r.getheaders());conn.close()
        return status,heads,json.loads(raw) if heads['Content-Type']=='application/json' else raw

    def test_audio_inline_plage_et_telechargement(self):
        f = self.root / 'extrait.wav'; f.write_bytes(b'RIFF' + bytes(range(256)) * 4)
        size = f.stat().st_size
        with patch.object(server, 'FILE_ROOTS', (self.root,)):
            q = '/api/file?path=' + str(f)
            code, h, raw = self.request(q)   # sans inline : téléchargement forcé, comme avant
            self.assertEqual((code, len(raw)), (200, size)); self.assertTrue(h['Content-Disposition'].startswith('attachment'))
            self.assertNotIn('Accept-Ranges', h)
            code, h, raw = self.request(q + '&inline=1')
            self.assertEqual((code, h['Content-Type'], len(raw)), (200, 'audio/wav', size))
            self.assertTrue(h['Content-Disposition'].startswith('inline')); self.assertEqual(h['Accept-Ranges'], 'bytes')
            code, h, raw = self.request(q + '&inline=1', extra={'Range': 'bytes=10-19'})
            self.assertEqual((code, len(raw), h['Content-Range']), (206, 10, 'bytes 10-19/%d' % size))
            code, h, raw = self.request(q + '&inline=1', extra={'Range': 'bytes=-8'})
            self.assertEqual((code, len(raw)), (206, 8))
            self.assertEqual(self.request(q + '&inline=1', extra={'Range': 'bytes=99999-'})[0], 416)
            t = self.root / 'note.txt'; t.write_text('x')   # inline refusé hors audio : reste un téléchargement
            code, h, _ = self.request('/api/file?inline=1&path=' + str(t))
            self.assertTrue(h['Content-Disposition'].startswith('attachment'))

    def test_rapports_cites_s_ouvrent_depuis_reports_et_refonte_reports_avec_refus_conserves(self):
        import tempfile
        from pathlib import Path
        roots = [r.resolve() for r in server.FILE_ROOTS]
        self.assertIn((server.config.HOME / 'reports').resolve(), roots)
        self.assertIn((server.PROFILE / 'refonte' / 'reports').resolve(), roots)
        with tempfile.TemporaryDirectory() as d:
            hr = Path(d) / 'reports'; (Path(d) / 'prof' / 'refonte' / 'reports').mkdir(parents=True)
            rr = Path(d) / 'prof' / 'refonte' / 'reports'; hr.mkdir()
            f1 = hr / '2026-12-26-audit.md'; f1.write_text('Rapport lisible')
            f2 = rr / 'rapport-hebdo.md'; f2.write_text('Rapport refonte')
            secret = rr / 'mon-token.md'; secret.write_text('x')
            bad = hr / 'programme.exe'; bad.write_text('x')
            with patch.object(server, 'FILE_ROOTS', (hr, rr)):
                for f in (f1, f2):
                    code, h, raw = self.request('/api/file?path=' + str(f))
                    self.assertEqual((code, raw), (200, b'Rapport lisible' if f is f1 else b'Rapport refonte'))
                self.assertEqual(self.request('/api/file?path=' + str(secret))[0], 400)
                self.assertEqual(self.request('/api/file?path=' + str(bad))[0], 400)

    def test_quotas_proprietaire_seul_sans_secret(self):
        import quotas
        from datetime import datetime, timezone, timedelta
        now = datetime.now(timezone.utc)
        raw = {'raw': {'plan_type': 'plus', 'account_id': 'SECRET-ACC', 'rate_limit': {
            'primary_window': {'used_percent': 2, 'limit_window_seconds': 18000, 'reset_at': int((now + timedelta(hours=1)).timestamp())},
            'secondary_window': {'used_percent': 3, 'limit_window_seconds': 604800, 'reset_at': int((now + timedelta(days=5)).timestamp())}}}, 'plan': 'Plus'}
        env = {'GONA_MC_QUOTAS': '1', 'GONA_MC_QUOTAS_PYTHON': sys.executable, 'GONA_MC_QUOTAS_AGENT_DIR': str(self.root),
               'GONA_MC_QUOTAS_CACHE': str(self.root / 'quotas-http.json')}
        with patch.dict(os.environ, env), patch.object(quotas, '_fetch_raw', return_value=raw):
            code, _, d = self.request('/api/quotas')
            self.assertEqual(code, 200); self.assertEqual([w['remaining_pct'] for w in d['windows']], [98, 97])
            self.assertNotIn('SECRET-ACC', json.dumps(d)); self.assertNotIn('token', json.dumps(d).lower())
            self.assertEqual(self.request('/api/quotas', auth=False)[0], 401)
            with patch.object(server.Handler, 'ryzen_owner', return_value=False):
                self.assertEqual(self.request('/api/quotas')[0], 403)
                self.assertFalse(self.request('/api/me')[2]['quotas'])
            self.assertTrue(self.request('/api/me')[2]['quotas'])
        with patch.dict(os.environ, {'GONA_MC_QUOTAS': ''}):   # désactivé (Atlas) : 403, aucune lecture fournisseur
            self.assertEqual(self.request('/api/quotas')[0], 403); self.assertFalse(self.request('/api/me')[2]['quotas'])

    def test_quotas_opencode_expose_trois_fenetres_sans_secret(self):
        import quotas
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        iso = lambda d: (now + d).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        envf = self.root / 'oc.env'
        envf.write_text('OPENCODE_GO_API_KEY=sk-tes...9999\n')
        raw = {'raw': {'plan_type': 'plus', 'account_id': 'SECRET-ACC', 'rate_limit': {
            'primary_window': {'used_percent': 2, 'limit_window_seconds': 18000, 'reset_at': int((now + timedelta(hours=1)).timestamp())},
            'secondary_window': {'used_percent': 3, 'limit_window_seconds': 604800, 'reset_at': int((now + timedelta(days=5)).timestamp())}}}, 'plan': 'Plus'}
        oc = {'usage': {'rolling': {'status': 'ok', 'percent': 0, 'resetsAt': iso(timedelta(hours=3))},
                        'weekly': {'status': 'ok', 'percent': 11, 'resetsAt': iso(timedelta(days=5))},
                        'monthly': {'status': 'ok', 'percent': 6, 'resetsAt': iso(timedelta(days=8))}}}
        env = {'GONA_MC_QUOTAS': '1', 'GONA_MC_QUOTAS_PYTHON': sys.executable, 'GONA_MC_QUOTAS_AGENT_DIR': str(self.root),
               'GONA_MC_QUOTAS_CACHE': str(self.root / 'quotas-oc-http.json'),
               'GONA_MC_OPENCODE': '1', 'GONA_MC_OPENCODE_ENV_FILE': str(envf),
               'GONA_MC_OPENCODE_CACHE': str(self.root / 'quotas-oc-cache.json')}
        with patch.dict(os.environ, env), patch.object(quotas, '_fetch_raw', return_value=raw), \
                patch.object(quotas, '_fetch_opencode_raw', return_value=oc):
            code, _, d = self.request('/api/quotas')
            self.assertEqual(code, 200)
            self.assertEqual([w['remaining_pct'] for w in d['windows']], [98, 97])
            self.assertEqual([w['key'] for w in d['opencode']['windows']], ['rolling', 'weekly', 'monthly'])
            self.assertEqual([w['remaining_pct'] for w in d['opencode']['windows']], [100, 89, 94])
            self.assertNotIn('sk-tes...9999', json.dumps(d))
            self.assertNotIn('SECRET-ACC', json.dumps(d))
        with patch.dict(os.environ, dict(env, GONA_MC_OPENCODE='')), patch.object(quotas, '_fetch_raw', return_value=raw):
            code, _, d = self.request('/api/quotas')
            self.assertEqual(code, 200)
            self.assertFalse(d['opencode']['ok']); self.assertIn('non activé', d['opencode']['reason'])

    def test_quotas_identites_access_et_visiteur(self):
        import quotas
        env = {'GONA_MC_QUOTAS': '1', 'GONA_MC_QUOTAS_PYTHON': sys.executable, 'GONA_MC_QUOTAS_AGENT_DIR': str(self.root),
               'GONA_MC_QUOTAS_CACHE': str(self.root / 'quotas-acces.json')}
        ok = {'ok': True, 'windows': [], 'fetched_at': '2026-12-20T00:00:00+00:00'}
        def acces(mail): return {'X-Gona-Access': 'secret-access', 'X-Auth-User': mail}
        with patch.dict(os.environ, env), patch.object(quotas, 'snapshot', return_value=ok), \
                patch.object(server, 'ACCESS_SECRET', 'secret-access'), patch.object(server, 'CAND_OWNERS', {'thibaud', 'contact@arpagona.com'}):
            self.assertEqual(self.request('/api/quotas', auth=False, extra=acces('contact@arpagona.com'))[0], 200)   # chemin Cloudflare Access du propriétaire
            self.assertEqual(self.request('/api/quotas', auth=False, extra=acces('visiteur@example.com'))[0], 403)    # autre identité : refus
            self.assertEqual(self.request('/api/quotas', auth=False, extra={'X-Auth-User': 'contact@arpagona.com'})[0], 401)   # en-tête sans secret : rien
            self.assertFalse(self.request('/api/me', auth=False, extra=acces('visiteur@example.com'))[2]['quotas'])

    def test_auth_and_brand(self):
        self.assertEqual(self.request('/api/kanban/list',auth=False)[0],401)
        code,h,raw=self.request('/?t=fixture-token',auth=False)
        self.assertEqual(code,303);self.assertEqual(h['Location'],'/');self.assertIn('HttpOnly',h['Set-Cookie'])
        self.assertIn(b'ARPAGONA',self.request('/')[2])
        self.assertEqual(self.request('/api/me',auth=False,extra={'Cookie':'gona_mc=fixture-cookie'})[0],200)


    def test_compta_endpoints_humain_agent_et_pdf(self):
        import compta
        from pathlib import Path as _P
        C = compta.Compta(self.root / 'compta-http', git=False)
        with patch.object(server, 'COMPTA', C):
            self.assertEqual(self.request('/api/compta', auth=False)[0], 401)
            self.assertEqual(self.request('/api/compta/lab3d/doc', {'type': 'devis'}, auth=False, extra={'X-Gona': '1'})[0], 401)
            self.assertTrue(self.request('/api/me')[2]['compta'])
            self.assertEqual([e['id'] for e in self.request('/api/compta')[2]['entites']], ['lab3d', 'arpagona'])
            self.assertEqual(self.request('/api/compta/inconnue')[0], 404)
            human = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1'}
            # démo : chargée par Thibaud (navigateur), pièces visibles seulement avec demo=1
            code, _, r = self.request('/api/compta/lab3d/demo_charger', {}, auth=False, extra=human)
            self.assertEqual(code, 200); self.assertTrue(r['a_demo'])
            self.assertEqual(self.request('/api/compta/lab3d?demo=0')[2]['docs'], [])
            docs = self.request('/api/compta/lab3d?demo=1')[2]['docs']
            fac = [d for d in docs if d['type'] == 'facture'][0]
            code, h, pdf = self.request('/api/compta/lab3d/pdf/%d' % fac['id'])
            self.assertEqual((code, h['Content-Type']), (200, 'application/pdf')); self.assertTrue(pdf.startswith(b'%PDF-1.7'))
            self.assertEqual(self.request('/api/compta/arpagona/pdf/%d' % fac['id'])[0], 404)   # cloisonné
            # l'agent (jeton seul) prépare un brouillon mais ne peut ni émettre ni encaisser
            code, _, d = self.request('/api/compta/lab3d/doc', {'type': 'facture', 'lines': [{'desc': 'x', 'qty': '1', 'pu_ht': '10'}]})
            self.assertEqual(code, 200); self.assertEqual(d['status'], 'brouillon')
            for op, body in (('emettre', {'id': d['id']}), ('profil_confirmer', {}), ('paiement', {'id': fac['id'], 'amount': '1'})):
                c2, _, e = self.request('/api/compta/lab3d/' + op, body)
                self.assertEqual(c2, 403, op)
            # le navigateur de Thibaud, lui, peut valider
            self.assertEqual(self.request('/api/compta/lab3d/paiement', {'id': fac['id'], 'amount': '1', 'demo': True}, auth=False, extra=human)[0], 200)

    def test_pilotage_endpoints_fixture_only(self):
        import pilotage
        from datetime import date
        today = date.today().isoformat()
        f = self.root / 'pilotage-state.json'
        f.write_text(json.dumps({'version': 1, 'actions': [
            {'id': 'p1', 'date': today, 'titre': 'Contact fictif', 'type': 'contact', 'resultat': 'message_envoye', 'fait': False}],
            'vision': {}, 'objectifs': {}, 'historique': []}))
        with patch.object(server, 'PILOTAGE', pilotage.Pilotage(f)):
            self.assertEqual(self.request('/api/pilotage', auth=False)[0], 401)
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': True}, auth=False, extra={'X-Gona': '1'})[0], 401)
            self.assertTrue(self.request('/api/me')[2]['pilotage'])
            snap = self.request('/api/pilotage')[2]
            self.assertTrue(snap['enabled']); self.assertEqual(snap['calcul']['total'], 0)
            code, _, r = self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': True})
            self.assertEqual((code, r['points'], r['total']), (200, 10, 10))
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': True})[2]['total'], 10)
            self.assertEqual(json.loads(f.read_text())['actions'][0]['fait'], True)
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'nope', 'fait': True})[0], 404)
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': 'oui'})[0], 400)
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': False})[2]['total'], 0)
        with patch.object(server, 'PILOTAGE', pilotage.Pilotage(self.root / 'absent.json')):
            self.assertFalse(self.request('/api/me')[2]['pilotage'])
            self.assertEqual(self.request('/api/pilotage')[2], {'enabled': False})
            self.assertEqual(self.request('/api/pilotage/cocher', {'id': 'p1', 'fait': True})[0], 404)

    def test_pdca_endpoint_fixture_only(self):
        import pdca
        f = self.root / 'pdca.json'
        f.write_text(json.dumps({'version': 1, 'domaines': {'lab3d': {'nom': 'LAB3D', 'tenant': 'lab3d', 'suite': [
            {'action': 'Imprimer la coupelle', 'duree': '15 min', 'echeance': '2000-01-01'}]}}}))
        with patch.object(server, 'PDCA', pdca.Pdca(f)):
            self.assertEqual(self.request('/api/pdca', auth=False)[0], 401)
            self.assertTrue(self.request('/api/me')[2]['pdca'])
            snap = self.request('/api/pdca')[2]
            self.assertTrue(snap['enabled'])
            self.assertEqual(snap['gestes']['total'], 0)   # « À toi » : même endpoint, clé gestes (la carte fixture n'a pas de Contexte)
            self.assertEqual([g['contexte'] for g in snap['gestes']['groupes']], ['@maison', '@ordi', '@téléphone', '@atelier'])
            p = snap['domaines']['lab3d']['projets'][0]['prochaine']   # ancien format v1 lu comme un projet
            self.assertEqual((p['action'], p['duree'], p['urgence']), ('Imprimer la coupelle', '15 min', 'rouge'))
            self.assertEqual(self.request('/api/pdca', {'x': 1}, extra={'X-Gona': '1'})[0] in (404, 405, 400), True)
            f.write_text(json.dumps({'version': 2, 'domaines': {'prof': {'nom': 'Prof', 'tenant': 'prof', 'projets': [
                {'id': 'a', 'nom': 'A', 'suite': [{'action': 'Faire A', 'echeance': '2000-01-01'}]}, {'id': 'b', 'nom': 'B', 'suite': []}]}}}))
            s2 = self.request('/api/pdca')[2]['domaines']['prof']
            self.assertEqual([x['nom'] for x in s2['projets']], ['A', 'B'])
            f.write_text('pas du json')
            self.assertEqual(self.request('/api/pdca')[0], 500)
        with patch.object(server, 'PDCA', pdca.Pdca(self.root / 'absent.json')):
            self.assertFalse(self.request('/api/me')[2]['pdca'])
            self.assertEqual(self.request('/api/pdca')[2], {'enabled': False})

    def test_pdca_leger_meme_reponse_et_coupure(self):
        import pdca
        f = self.root / 'pdca-leger.json'
        f.write_text(json.dumps({'version': 2, 'domaines': {'prof': {'nom': 'Prof', 'tenant': 'prof', 'projets': [
            {'id': 'a', 'nom': 'A', 'carte': ID, 'suite': [{'carte': ID}, {'action': 'Faire B', 'echeance': '2000-01-01'}]}]}}}))
        lourd_pdca = pdca.Pdca(f, card=lambda i: server.read_kanban(i)['task'], cards=lambda: server.read_kanban()['tasks'],
                               pilotage=server._pdca_pilotage)
        with patch.object(server, 'PDCA', lourd_pdca):
            lourd = server.PDCA.snapshot()
            leger = server.pdca_snapshot()
            self.assertEqual(json.dumps(leger, sort_keys=True, ensure_ascii=False),
                             json.dumps(lourd, sort_keys=True, ensure_ascii=False))
            self.assertEqual(leger['domaines']['prof']['projets'][0]['prochaine']['carte']['id'], ID)
            with patch.dict(os.environ, {'GONA_MC_PDCA_LEGER': '0'}):
                self.assertEqual(server.pdca_snapshot(), lourd)

    def test_argent_attente_ligne_et_route(self):
        class Faux:
            def __init__(self, r, d):
                self.recu = {'relances_echues': r, 'non_envoyes': d, 'pret': d, 'brouillon': 0}
            def liste(self):
                return {'compteurs': dict(self.recu)}
        with patch.object(server, 'CANDS', Faux(4, 8)), patch.object(server, 'FREE', Faux(3, 6)):
            a = server.argent_attente(True, True)
            self.assertEqual((a['relances'], a['dossiers']), (7, 14))
            self.assertEqual([x['cle'] for x in a['sources']], ['candidatures', 'freelance'])
            self.assertEqual([(x['relances'], x['dossiers']) for x in a['sources']], [(4, 8), (3, 6)])
            self.assertEqual(a['lien'], {'view': 'candidatures'})
            self.assertEqual([x['lien'] for x in a['sources']], [{'view': 'candidatures'}, {'view': 'freelance'}])
            self.assertEqual((server.argent_attente(True, False)['relances'], server.argent_attente(True, False)['dossiers']), (4, 8))
            self.assertIsNone(server.argent_attente(False, False))
            with patch.dict(os.environ, {'GONA_MC_ARGENT': '0'}):
                self.assertIsNone(server.argent_attente(True, True))
            code, _, r = self.request('/api/argent', extra={'Cookie': 'gona_mc=fixture-cookie'})
            self.assertEqual((code, r['relances'], r['dossiers'], r['enabled']), (200, 7, 14, True))
            code, _, r = self.request('/api/argent')     # jeton d'agent seul : jamais les chiffres privés
            self.assertEqual((code, r), (200, {'enabled': False}))
            self.assertEqual(self.request('/api/argent', auth=False)[0], 401)

    def test_login_logout(self):
        self.assertEqual(self.request('/api/login',{'password':'fixture-token'},auth=False,extra={'X-Gona':'1'})[0],200)
        self.assertEqual(self.request('/api/logout',{})[0],200)

    def test_csrf(self):
        self.assertEqual(self.request('/api/login',{'password':'fixture-token'},auth=False)[0],400)
        self.assertEqual(self.request('/api/logout',{},extra={'Origin':'http://evil.invalid'})[0],403)

    def test_read_only_cards(self):
        data=self.request('/kanban')[2]
        self.assertEqual(data['total'],1);self.assertEqual(data['tasks'][0]['block_kind'],'needs_input')
        self.assertIsNone(data['tasks'][0]['assignee'])
        self.assertEqual(self.request('/api/kanban/show?id='+ID)[2]['task']['title'],'Projet test')
        self.assertEqual(self.request('/api/kanban/show?id=t_12345678%27')[0],400)

    def test_real_snapshot_count(self):
        with patch.object(server,'KANBAN_DB',self.root/'copied.db'):
            count=server.read_kanban()['total']
        c=sqlite3.connect(self.root/'copied.db')
        self.assertEqual(count,c.execute('select count(*) from tasks').fetchone()[0]);c.close()

    def test_read_connection_is_mode_ro(self):
        real=sqlite3.connect
        with patch.object(server.sqlite3,'connect',wraps=real) as connect:
            server.read_kanban()
            self.assertIn('?mode=ro',connect.call_args.args[0]);self.assertTrue(connect.call_args.kwargs['uri'])

    def test_ask_script_list_and_decide_fixture_only(self):
        expected=subprocess.check_output(['/usr/bin/python3',str(self.root/'ask.py'),'list'],text=True)
        self.assertEqual(self.request('/api/decisions')[2]['text'],expected)
        self.assertEqual(self.request('/api/decisions/decide',{'target':'1','action':'seen'})[2]['action'],'seen')
        self.assertEqual(self.request('/api/decisions/decide',{'target':'../fixture','action':'seen'})[0],400)

    def test_cloudflare_access_identity_requires_shared_secret(self):
        with patch.object(server,'ACCESS_SECRET','fixture-access'):
            ok={'X-Gona-Access':'fixture-access','X-Auth-User':'thibaud@example.test'}
            self.assertEqual(self.request('/api/me',auth=False,extra=ok)[0],200)
            self.assertEqual(self.request('/api/me',auth=False,extra={'X-Auth-User':'thibaud@example.test'})[0],401)
            self.assertEqual(self.request('/api/me',auth=False,extra={'X-Gona-Access':'faux','X-Auth-User':'thibaud@example.test'})[0],401)
            self.assertEqual(self.request('/api/me',auth=False,extra={'X-Gona-Access':'fixture-access'})[0],401)
        with patch.object(server,'ACCESS_SECRET',''):
            self.assertEqual(self.request('/api/me',auth=False,extra={'X-Gona-Access':'','X-Auth-User':'x'})[0],401)

    def test_chat_bridge_same_session_fixture_only(self):
        self.assertEqual(self.request('/api/channels')[2]['channels'],[{'profile':'gpt5','session':SID}])
        self.assertEqual(self.request('/api/channel/messages?id='+SID)[2]['session'],SID)
        self.assertEqual(self.request('/api/chat',{'id':SID,'text':'fixture','submission_id':'imac-mc-fixture-12345678'})[2]['session'],SID)
        self.assertEqual(self.request('/api/chat',{'id':'orphan','text':'fixture','submission_id':'imac-mc-fixture-12345678'})[0],400)

    def test_create_mock_cli_no_assignee(self):
        runner=Mock(return_value=subprocess.CompletedProcess([],0,'{"id":"fixture"}'))
        bridge.execute('create',{'title':'--assignee=intrus','body':'test'},runner)
        args=runner.call_args.args[0]
        self.assertEqual(args[:7],[bridge.CLI,'-p','gpt5','kanban','--board','default','create'])
        self.assertEqual(args[-2:],['--','--assignee=intrus'])
        self.assertNotIn('--assignee',args)
        self.assertEqual(self.request('/api/kanban/create',{'title':'fixture','assignee':'gpt5'})[0],400)

    def test_forbid_existing_mutations(self):
        for op in ('comment','complete','archive','block','unblock','dispatch'):
            self.assertEqual(self.request('/api/kanban/'+op,{'id':ID})[0],404)
            with self.assertRaises(ValueError):bridge.arguments(op,{'id':ID})

    def test_backend_failure_does_not_leak(self):
        with patch.object(server,'old_api',side_effect=RuntimeError('SECRET')):
            status,_,body=self.request('/api/channels')
            self.assertEqual(status,502);self.assertNotIn('SECRET',str(body))

    def test_commands_and_native_stop(self):
        data=self.request('/api/commands')[2]
        self.assertIn('/stop',[c['command'] for c in data['commands']])
        with patch.object(server,'live_op',return_value={'ok':True,'status':'interrupted'}) as op:
            out=self.request('/api/command',{'id':SID,'command':'/stop'})[2]
        self.assertTrue(out['ok']);self.assertIn('Interruption',out['text'])
        self.assertEqual(op.call_args.args[0],{'id':SID,'op':'interrupt'})

    def test_control_respond_forwards_only_allowed_fields(self):
        with patch.object(server,'live_op',return_value={'ok':True,'status':'delivered'}) as op:
            out=self.request('/api/control/respond',{'id':SID,'kind':'approval','prompt_id':'p_1',
                                                      'choice':'once','generation':43})[2]
        self.assertTrue(out['ok'])
        self.assertEqual(op.call_args.args[0],{'id':SID,'op':'respond','kind':'approval',
                                               'prompt_id':'p_1','generation':43,'choice':'once'})
        self.assertEqual(self.request('/api/control/respond',{'id':SID,'kind':'approval','prompt_id':'p','choice':'rm -rf'})[0],400)
        self.assertEqual(self.request('/api/control/respond',{'id':SID,'kind':'nope','prompt_id':'p'})[0],400)

    def test_media_allowlist_and_content_type(self):
        pic=self.root/'pic.png';pic.write_bytes(b'\x89PNG\r\n\x1a\nfixture')
        with patch.object(server,'MEDIA_ROOTS',(self.root,)):
            status,heads,raw=self.request('/api/media?path='+str(pic))
        self.assertEqual(status,200);self.assertEqual(heads['Content-Type'],'image/png');self.assertIn(b'fixture',raw)
        with patch.object(server,'MEDIA_ROOTS',(self.root,)):
            self.assertEqual(self.request('/api/media?path=/etc/passwd')[0],400)
            self.assertEqual(self.request('/api/media?path=relative.png')[0],400)

    def test_media_reports_dir_is_allowed_secrets_are_not(self):
        self.assertIn(server.PROFILE / 'reports', server.MEDIA_ROOTS)
        rep = self.root / 'reports'; rep.mkdir()
        pic = rep / 'cap.png'; pic.write_bytes(b'\x89PNG\r\n\x1a\nfixture')
        sec = self.root / '.ssh'; sec.mkdir(); (sec / 'x.png').write_bytes(b'\x89PNG')
        with patch.object(server, 'MEDIA_ROOTS', (self.root,)):
            self.assertEqual(self.request('/api/media?path=' + str(pic))[0], 200)
            self.assertEqual(self.request('/api/media?path=' + str(sec / 'x.png'))[0], 400)

    def test_sse_relays_sanitized_lines(self):
        fake=self.root/'live.py'
        fake.write_text('import json,sys\njson.load(sys.stdin)\n'
                        'print(\'{"type":"ready"}\',flush=True)\n'
                        'print(\'{"type":"delta","text":"bonjour"}\',flush=True)\n')
        with patch.object(server,'HERMES_PY',Path(sys.executable)),patch.object(server,'LIVE',fake),patch.object(server,'HERMES',self.root):
            status,heads,raw=self.request('/api/stream?id='+SID)
        self.assertEqual(status,200)
        self.assertTrue(heads['Content-Type'].startswith('text/event-stream'))
        self.assertIn(b'"type":"ready"',raw)
        self.assertIn(b'"text":"bonjour"',raw)

    def test_chat_reply_report_reserved_to_owner_and_validated(self):
        body = {'id': SID, 'text': 'Bonjour', 'submission_id': 'imac-mc-report-12345678', 'reply_report': {'key': 'kanban:gona:1'}}
        with patch.object(server.Handler, 'ryzen_owner', return_value=False):
            code, _, d = self.request('/api/chat', body)
        self.assertEqual(code, 403)                       # autre compte : aucune référence de compte rendu
        class FakeAPI:
            def __init__(self): self.sent = []
            def channels(self): return [{'profile': 'gpt5', 'session': SID}]
            def report_reply_context(self, key):
                if key == 'kanban:gona:1':
                    return {'key': key, 'title': 'T', 'date': '23/12/2026 11:00', 'context': 'CTX'}
                raise ValueError('Compte rendu introuvable')
            def send(self, sid, text, submission, live=False, reply_report=None):
                self.sent.append((sid, text, submission, reply_report))
                return {'ok': True, 'session': sid, 'state': 'queued'}
        fake = FakeAPI()
        with patch.object(server, 'API', fake), patch.object(server.Handler, 'ryzen_owner', return_value=True):
            code, _, d = self.request('/api/chat', body)
            self.assertEqual(code, 200)
            self.assertEqual(fake.sent[-1][3], {'key': 'kanban:gona:1'})
            self.assertEqual(self.request('/api/chat', dict(body, reply_report={'key': 'inconnue'}))[0], 400)
            self.assertEqual(self.request('/api/chat', dict(body, reply_report={'key': 'kanban:gona:1', 'title': 'faux'}))[0], 400)
            self.assertEqual(self.request('/api/chat', dict(body, reply_task='t_12345678'))[0], 400)
            self.assertEqual(len(fake.sent), 1)           # aucun envoi pour les requêtes refusées


if __name__=='__main__':unittest.main()
