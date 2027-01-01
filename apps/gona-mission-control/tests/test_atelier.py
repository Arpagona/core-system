"""L'Atelier dans Mission Control — scénarios V2 repris dans la CI + intégration au serveur.

- Les scénarios détaillés vivent dans `test_atelier_projection.py` (projection lecture seule) et
  `test_atelier_v2.py` (démo, commandes, flux SSE, mode réel avec faux CLI). Les deux restent
  exécutables en script direct (`python3 tests/test_atelier_v2.py`).
- Ici : la même suite vue par `unittest` (CI) et l'intégration à Mission Control — page `/atelier`,
  `/api/atelier/*` derrière la session, même Kanban que la vue Kanban, onglet masqué sans base
  lisible, commandes réservées à la session humaine de Thibaud, aucune écriture sans commande.
"""
import http.client
import importlib
import inspect
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False)
_tok.write('fixture-token')
_tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server  # noqa: E402

COOKIE = {'Cookie': 'gona_mc=fixture-cookie'}


def _agreger(source, nom_classe):
    """Transforme les fonctions `test_*` d'un module (0 ou 1 paramètre optionnel) en TestCase unittest."""
    mod = importlib.import_module(source)
    attrs = {}
    for nom, fn in vars(mod).items():
        if nom.startswith('test_') and inspect.isfunction(fn):
            params = list(inspect.signature(fn).parameters.values())
            if len(params) == 0 or (len(params) == 1 and params[0].default is None):
                attrs[nom] = (lambda self, f=fn: f())
    return type(nom_classe, (unittest.TestCase,), attrs)


AtelierProjection = _agreger('test_atelier_projection', 'AtelierProjection')
AtelierV2 = _agreger('test_atelier_v2', 'AtelierV2')


class AtelierDansMissionControl(unittest.TestCase):
    """Routes /atelier et /api/atelier/* sur le vrai Handler de Mission Control (bases jetables)."""

    @classmethod
    def setUpClass(cls):
        import test_atelier_projection as tap
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cfg = tap.base(cls.root, [
            dict(id='t_a0000001', title='En file', status='ready', assignee='gpt5', tenant='arpagona', created_at=1),
            dict(id='t_a0000002', title='En cours', status='running', assignee='gpt5', tenant='arpagona',
                 created_at=1, current_run_id=7),
            dict(id='t_a0000003', title='Livrée', status='done', assignee='gpt5', tenant='arpagona', created_at=1,
                 completed_at=9, result='ok'),
        ], events=[('t_a0000003', None, 'completed', None, 9)])
        gona = cls.root / 'kanban' / 'boards' / 'gona' / 'kanban.db'
        gona.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cfg.boards['gona'], gona)
        cls.default_db = cls.root / 'kanban.db'
        shutil.copyfile(cfg.boards['gona'], cls.default_db)
        cls.gona_db = gona

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.patches = [
            patch.object(server, 'TOKEN', 'fixture-token'),
            patch.object(server, 'COOKIE', 'fixture-cookie'),
            patch.object(server, 'KANBAN_DB', self.default_db),
            patch.object(server, 'PROFILE', self.root),
            patch.dict(os.environ, {'ATELIER_GONA_DB': str(self.gona_db), 'GONA_MC_ATELIER': '1'}),
        ]
        for p in self.patches:
            p.start()
        server._ATELIER.update(cle=None, banc=None)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        server._ATELIER.update(cle=None, banc=None)

    # -- outils -------------------------------------------------------------------------------------
    def requete(self, chemin, corps=None, entetes=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        h = dict(entetes or {})
        data = None
        if corps is not None:
            data = json.dumps(corps)
            h.setdefault('Content-Type', 'application/json')
        conn.request('POST' if corps is not None else 'GET', chemin, data, h)
        r = conn.getresponse()
        brut = r.read()
        statut, tete = r.status, dict(r.getheaders())
        conn.close()
        try:
            charge = json.loads(brut)
        except ValueError:
            charge = brut
        return statut, tete, charge

    def session(self):
        return {'Cookie': 'gona_mc=fixture-cookie'}

    # -- page et ressources --------------------------------------------------------------------------
    def test_page_atelier_servie_pour_iframe(self):
        statut, tete, corps = self.requete('/atelier')
        self.assertEqual(statut, 200)
        csp = tete.get('Content-Security-Policy', '')
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertNotIn('https:', csp)
        self.assertNotIn('http:', csp)   # aucune source distante, CDN interdit
        self.assertIn(b'L\xe2\x80\x99Atelier', corps)
        for ressource, type_ in (('/atelier.js', 'javascript'), ('/atelier.css', 'css'),
                                 ('/atelier-logo.png', 'png'), ('/vendor/pixi.min.js', 'javascript')):
            s, t, _ = self.requete(ressource)
            self.assertEqual(s, 200, ressource)
            self.assertIn(type_, t.get('Content-Type', ''), ressource)

    def test_sunset_optionnel_et_authentifie(self):
        status, headers, page = self.requete('/atelier?vue=sunset')
        self.assertEqual(status, 200)
        self.assertIn(b'sunset.js', page)
        self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        for suffix in ('.js', '.css', '-scene.js', '-gona.svg', '.webp', '-terrasse.webp', '-mini.webp'):
            self.assertEqual(self.requete('/sunset' + suffix)[0], 200)
        self.assertNotIn(b'sunset.js', self.requete('/atelier?monde=reel')[2])
        url = '/api/atelier/snapshot?vue=sunset&monde=reel&board=gona'
        self.assertEqual(self.requete(url)[0], 401)
        code, _, snap = self.requete(url, entetes=self.session())
        self.assertEqual(code, 200)
        self.assertEqual(len(snap['taches']), 3)
        self.assertNotIn('actions', str(snap))
        self.assertNotIn('chats', snap)
        self.assertNotIn('owner', str(snap))
        self.assertNotIn('worker_pid', str(snap))

    def test_entree_sunset_par_defaut(self):
        # Entrée Sunset de la navigation principale (01/01/2027) : Sunset réel par défaut, sans sélecteur.
        status, _, page = self.requete('/')
        self.assertEqual(status, 200)
        html = page.decode('utf-8')
        self.assertIn('class="tab tab-sec tab-sunset"', html)
        self.assertIn('data-view="atelier"', html)
        self.assertIn('aria-label="Sunset Headquarters"', html)
        self.assertRegex(html, r'<button class="tab tab-sec tab-sunset"[^>]*>\s*<svg class="tab-sunset-icone"')
        self.assertRegex(html, r'<span>Sunset</span></button>')
        self.assertNotIn('?>L\'Atelier</button>', html)
        self.assertNotIn('atelier-vues', html)          # plus de sélecteur intermédiaire
        self.assertNotIn('data-atelier-vue', html)
        status, _, app = self.requete('/app.js')
        self.assertEqual(status, 200)
        self.assertIn(b'VUES: ["sunset", "legere", "classique"]', app)
        self.assertIn(b'get("atelier")', app)
        self.assertIn(b'this.VUES.includes(p) ? p : "sunset"', app)
        self.assertIn(b'if (vue === "classique") return "/atelier?monde=reel"', app)
        self.assertIn(b'if (vue === "legere") return "/atelier?monde=reel&vue=sunset"', app)
        self.assertIn(b'return "/atelier?monde=reel&vue=sunset3d"', app)
        for vue in ('classique', 'legere'):
            self.assertEqual(self.requete('/?atelier=' + vue)[0], 200)
        code, _, villa = self.requete('/atelier?monde=reel&vue=sunset3d')
        self.assertEqual(code, 200)
        self.assertIn(b'id="scene3d"', villa)
        status, _, css = self.requete('/alpha.css')
        self.assertEqual(status, 200)
        self.assertIn(b'#nav .tab.tab-sunset', css)
        self.assertIn(b'linear-gradient(100deg,#ff9f43 0%,#ff7a59 55%,#ff5c8a 100%)', css)
        self.assertIn(b'color:#1f0a14', css)
        self.assertIn(b'#nav .tab.tab-sunset:focus-visible', css)
        # L'ancienne vue reste servie par /atelier et par le lien de retour de Sunset : rien n'est supprimé.
        code, _, classique = self.requete('/atelier')
        self.assertEqual(code, 200)
        self.assertIn(b'banc de test V2', classique)
        code, _, sunset = self.requete('/atelier?vue=sunset')
        self.assertEqual(code, 200)
        self.assertIn(b'id="ancien" href="/atelier?monde=reel"', sunset)

    def test_retour_historique_sans_migration(self):
        before = self.gona_db.read_bytes()
        page = (server.ROOT / 'web' / 'atelier.html').read_bytes()
        self.assertEqual(self.requete('/atelier')[2], page)
        self.assertEqual(self.requete('/atelier?vue=sunset')[0], 200)
        code, _, _ = self.requete('/api/atelier/snapshot?vue=sunset', entetes=self.session())
        self.assertEqual(code, 200)
        self.assertEqual(self.requete('/atelier')[2], page)
        self.assertEqual(self.gona_db.read_bytes(), before)

    def test_villa_technique(self):
        with patch.object(server._atelier_b70, 'sonde') as sonde:
            sonde.return_value.releve.return_value = dict(disponible=True, epoch=time.time()-20,
                temperature=dict(courante_c=63), inference=dict(url='privé'), etat='arrete')
            code, _, data = self.requete('/api/atelier/b70?vue=sunset', entetes=self.session())
            self.assertEqual(code, 200)
            self.assertGreaterEqual(data['age'], 20)
            self.assertEqual(data['temperature'], 63)
            self.assertNotIn('privé', str(data))
            self.assertNotIn('arrete', str(data))

    def test_villa_livrable(self):
        url = '/api/atelier/piece?board=gona&ref='
        self.assertEqual(self.requete(url+'x')[0], 401)
        with patch.object(server.Handler, 'humain', return_value=False):
            self.assertEqual(self.requete(url+'x', entetes=self.session())[0], 403)
        piece = self.root / 'exemple.pdf'
        piece.write_bytes(b'demo')
        with sqlite3.connect(self.gona_db) as con:
            con.execute('create table task_attachments(id integer,task_id text,stored_path text)')
            con.execute("insert into task_attachments values (1,'t_a0000003',?)", (str(piece),))
        try:
            with patch.object(server, 'FILE_ROOTS', (self.root,)), patch.object(server.Handler,'humain',return_value=True):
                _, _, s = self.requete('/api/atelier/snapshot?vue=sunset', entetes=self.session())
                self.assertNotIn('exemple.pdf', str(s))
                ref = s['taches'][-1]['pieces'][0]
                self.assertEqual(self.requete(url+ref, entetes=self.session())[2], b'demo')
                piece.unlink()
                self.assertEqual(self.requete(url+ref, entetes=self.session())[0], 404)
        finally:
            con.execute('drop table task_attachments')
            con.close()

    def test_me_publie_l_atelier_quand_le_kanban_est_lisible(self):
        statut, _, me = self.requete('/api/me', entetes=self.session())
        self.assertEqual(statut, 200)
        self.assertTrue(me['atelier'])

    def test_me_masque_l_atelier_sans_base_kanban(self):
        with patch.object(server, 'KANBAN_DB', self.root / 'absent' / 'kanban.db'), \
             patch.dict(os.environ, {'ATELIER_GONA_DB': str(self.root / 'absent' / 'gona.db')}):
            statut, _, me = self.requete('/api/me', entetes=self.session())
            self.assertEqual(statut, 200)
            self.assertFalse(me['atelier'])
            s, _, d = self.requete('/api/atelier/health', entetes=self.session())
            self.assertEqual(s, 200)
            self.assertEqual(d['boards'], [])
            s, _, d = self.requete('/api/atelier/snapshot?monde=reel&board=gona', entetes=self.session())
            self.assertEqual(s, 409)
            self.assertFalse(d['ok'])

    # -- lecture derrière la session -----------------------------------------------------------------
    def test_api_lecture_exige_la_session(self):
        for chemin in ('/api/atelier/health', '/api/atelier/snapshot?monde=demo',
                       '/api/atelier/events?monde=demo', '/api/atelier/closes?board=gona'):
            s, _, _ = self.requete(chemin)
            self.assertEqual(s, 401, chemin)

    def test_snapshot_demo_et_reel(self):
        s, _, d = self.requete('/api/atelier/snapshot?monde=demo', entetes=self.session())
        self.assertEqual(s, 200)
        self.assertTrue(d['demo'])
        self.assertIn('of-1', [t['id'] for t in d['taches']])
        s, _, d = self.requete('/api/atelier/snapshot?monde=reel&board=gona', entetes=self.session())
        self.assertEqual(s, 200)
        self.assertFalse(d['demo'])
        cles = {t['key'] for t in d['taches']}
        self.assertIn('gona/t_a0000001', cles)
        self.assertIn('gona/t_a0000002', cles)
        self.assertNotIn('default/t_a0000001', cles)   # pas d'agrégation entre boards
        prod = [t for t in d['taches'] if t['zone'] == 'production']
        self.assertEqual([t['id'] for t in prod], ['t_a0000002'])
        s, _, d = self.requete('/api/atelier/snapshot?monde=reel&board=default', entetes=self.session())
        self.assertEqual(s, 200)
        self.assertTrue(all(t['key'].startswith('default/') for t in d['taches']))
        s, _, d = self.requete('/api/atelier/snapshot?monde=reel&board=inconnu', entetes=self.session())
        self.assertEqual(s, 409)

    def test_route_inconnue_et_health(self):
        s, _, d = self.requete('/api/atelier/health', entetes=self.session())
        self.assertEqual((s, d['ok'], d['boards']), (200, True, ['gona', 'default']))
        s, _, d = self.requete('/api/atelier/ecrire?board=gona', entetes=self.session())
        self.assertEqual(s, 404)

    def test_flux_sse_envoie_les_evenements_demo(self):
        s, _, snap = self.requete('/api/atelier/snapshot?monde=demo', entetes=self.session())
        curseur = snap['curseur'] if isinstance(snap.get('curseur'), int) else 0
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        conn.request('GET', '/api/atelier/events?monde=demo&apres=%d' % curseur,
                     headers={'Cookie': 'gona_mc=fixture-cookie'})
        r = conn.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn('text/event-stream', r.getheader('Content-Type', ''))
        lignes = []
        for _ in range(12):
            ligne = r.readline().decode('utf-8', 'replace')
            if ligne.startswith('retry:'):
                break
        # Un tick de démo (0,4 s) produit au moins un événement `change` daté et numéroté.
        evenement = None
        for _ in range(40):
            ligne = r.readline().decode('utf-8', 'replace').strip()
            lignes.append(ligne)
            if ligne.startswith('data:') and '"monde"' in ligne:
                evenement = json.loads(ligne[5:].strip())
                break
        conn.close()
        self.assertIsNotNone(evenement, lignes)
        self.assertGreater(evenement['id'], curseur)
        self.assertEqual(evenement['monde'], 'demo')

    # -- commandes : session humaine obligatoire, jamais de décision à la place de Thibaud -----------
    def test_commande_sans_session_refusee(self):
        s, _, _ = self.requete('/api/atelier/cmd', {'monde': 'demo', 'commande': 'ordre', 'titre': 'Test'},
                               {'X-Gona': '1'})
        self.assertEqual(s, 401)
        s, _, _ = self.requete('/api/atelier/cmd', {'monde': 'demo', 'commande': 'ordre', 'titre': 'Test'},
                               {'X-MC-Token': 'fixture-token', 'X-Gona': '1'})
        self.assertEqual(s, 403)   # jeton de service = agent : il ne joue pas à la place de Thibaud

    def test_commande_sans_marqueur_refusee(self):
        s, _, _ = self.requete('/api/atelier/cmd', {'monde': 'demo', 'commande': 'ordre', 'titre': 'Test'},
                               self.session())
        self.assertEqual(s, 400)   # règle globale Mission Control : en-tête X-Gona: 1

    def test_commande_demo_avec_session(self):
        entetes = dict(self.session(), **{'X-Gona': '1'})
        s, _, rep = self.requete('/api/atelier/cmd', {'monde': 'demo', 'commande': 'ordre', 'titre': 'Ordre de test'}, entetes)
        self.assertEqual(s, 200)
        self.assertTrue(rep['ok'], rep)
        s, _, snap = self.requete('/api/atelier/snapshot?monde=demo', entetes=self.session())
        self.assertTrue(any(t['id'] == 'of-2' and t['zone'] == 'reception' for t in snap['taches']))

    def test_validation_refusee_en_reel_sans_rien_ecrire(self):
        entetes = dict(self.session(), **{'X-Gona': '1'})
        s, _, rep = self.requete('/api/atelier/cmd', {'monde': 'reel', 'board': 'gona', 'commande': 'valider',
                                                       'tache': 't_a0000001'}, entetes)
        self.assertEqual(s, 200)
        self.assertFalse(rep['ok'])
        self.assertTrue(rep.get('indisponible'))
        # La carte n'a pas bougé.
        con = sqlite3.connect(self.gona_db)
        statut = con.execute('select status from tasks where id=?', ('t_a0000001',)).fetchone()[0]
        con.close()
        self.assertEqual(statut, 'ready')

    def test_lecture_interdite_atlas_durci(self):
        """ProtectHome : Path.home() lève PermissionError → onglet fermé, routes 503/409, jamais de trace."""
        with patch.object(server._atelier_proj.Config, 'defaut', side_effect=PermissionError('home interdit')):
            s, _, me = self.requete('/api/me', entetes=self.session())
            self.assertEqual(s, 200)
            self.assertFalse(me['atelier'])
            s, _, d = self.requete('/api/atelier/health', entetes=self.session())
            self.assertEqual((s, d['disponible'], d['boards']), (200, False, []))
            s, _, d = self.requete('/api/atelier/snapshot?monde=reel&board=gona', entetes=self.session())
            self.assertEqual(s, 503)
            self.assertFalse(d['ok'])

    def test_desactive_par_variable(self):
        with patch.dict(os.environ, {'GONA_MC_ATELIER': '0'}):
            s, _, d = self.requete('/api/atelier/snapshot?monde=demo', entetes=self.session())
            self.assertEqual(s, 503)
            self.assertFalse(d['ok'])


def _base_fixture(tmp, taches, events=None, runs=None):
    import test_atelier_projection as tap
    return tap.base(tmp, taches, events=events or [], runs=runs or [])


class AtelierPorte6(unittest.TestCase):
    """Porte 6 : idempotence des commandes, égalité des clés sur toutes les surfaces, zéro inférence
    induite par l'affichage, fluidité sous charge. Bases jetables sous cache/scratch."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        now = 1798630000.0
        taches = [
            dict(id='t_b0000001', title='Porte 6 : en file', status='ready', assignee='gpt5', tenant='arpagona', created_at=now - 600),
            dict(id='t_b0000002', title='Porte 6 : en cours', status='running', assignee='gpt5', tenant='arpagona',
                 created_at=now - 500, current_run_id=3),
            dict(id='t_b0000003', title='Porte 6 : reportée', status='scheduled', assignee='gpt5', tenant='arpagona', created_at=now - 400),
            dict(id='t_b0000004', title='Porte 6 : livrée', status='done', assignee='gpt5', tenant='arpagona',
                 created_at=now - 900, completed_at=now - 60, result='ok'),
            dict(id='t_b0000005', title='Porte 6 : archivée', status='archived', assignee='gpt5', tenant='arpagona',
                 created_at=now - 1200, completed_at=now - 300, result='ok'),
        ]
        cfg = _base_fixture(self.root, taches, events=[('t_b0000002', 3, 'worker_bound', '{}', now - 30)])
        gona = self.root / 'kanban' / 'boards' / 'gona' / 'kanban.db'
        gona.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cfg.boards['gona'], gona)
        self.default_db = self.root / 'kanban.db'
        shutil.copyfile(cfg.boards['gona'], self.default_db)
        self.gona_db = gona
        self.patches = [
            patch.object(server, 'TOKEN', 'fixture-token'),
            patch.object(server, 'COOKIE', 'fixture-cookie'),
            patch.object(server, 'KANBAN_DB', self.default_db),
            patch.object(server, 'PROFILE', self.root),
            patch.dict(os.environ, {'ATELIER_GONA_DB': str(self.gona_db), 'GONA_MC_ATELIER': '1'}),
        ]
        for p in self.patches:
            p.start()
        server._ATELIER.update(cle=None, banc=None)
        self.banc = server.atelier_banc()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        server._ATELIER.update(cle=None, banc=None)
        self.tmp.cleanup()

    def requete(self, chemin, corps=None, entetes=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=15)
        h = dict(entetes or {})
        data = None
        if corps is not None:
            data = json.dumps(corps)
            h.setdefault('Content-Type', 'application/json')
        conn.request('POST' if corps is not None else 'GET', chemin, data, h)
        r = conn.getresponse()
        brut = r.read()
        statut = r.status
        conn.close()
        try:
            return statut, json.loads(brut)
        except ValueError:
            return statut, brut

    def session(self):
        return dict({'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1'})

    def _ordres(self, titre):
        _, snap = self.requete('/api/atelier/snapshot?monde=demo', entetes={'Cookie': 'gona_mc=fixture-cookie'})
        return [t for t in snap['taches'] if t.get('titre') == titre]

    # -- 1. idempotence -----------------------------------------------------------------------------
    def test_rejeu_meme_cid_une_seule_execution(self):
        corps = {'monde': 'demo', 'commande': 'ordre', 'titre': 'Ordre idempotent', 'cid': 'cid-porte6-0001'}
        s1, r1 = self.requete('/api/atelier/cmd', corps, self.session())
        s2, r2 = self.requete('/api/atelier/cmd', corps, self.session())
        self.assertEqual((s1, s2), (200, 200))
        self.assertTrue(r1['ok'] and r2['ok'])
        self.assertNotIn('rejoue', r1)
        self.assertTrue(r2.get('rejoue'))
        self.assertEqual(r1.get('tache'), r2.get('tache'))
        self.assertEqual(len(self._ordres('Ordre idempotent')), 1)
        # Un autre cid = une autre commande (deux clics volontaires distincts).
        corps['cid'] = 'cid-porte6-0002'
        s3, r3 = self.requete('/api/atelier/cmd', corps, self.session())
        self.assertEqual(s3, 200)
        self.assertTrue(r3['ok'])
        self.assertNotIn('rejoue', r3)
        self.assertEqual(len(self._ordres('Ordre idempotent')), 2)

    def test_envois_simultanes_meme_cid(self):
        corps = {'monde': 'demo', 'commande': 'ordre', 'titre': 'Ordre simultané', 'cid': 'cid-porte6-0003'}
        resultats = []

        def envoi():
            resultats.append(self.requete('/api/atelier/cmd', corps, self.session()))

        fils = [threading.Thread(target=envoi) for _ in range(4)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        self.assertEqual(len(resultats), 4)
        self.assertTrue(all(s == 200 and r['ok'] for s, r in resultats), resultats)
        rejeux = [r for s, r in resultats if r.get('rejoue')]
        self.assertEqual(len(rejeux), 3)
        self.assertEqual(len(self._ordres('Ordre simultané')), 1)

    # -- 2. égalité des clés --------------------------------------------------------------------------
    def test_egalite_des_cles_surfaces(self):
        for board, db in (('gona', self.gona_db), ('default', self.default_db)):
            _, snap = self.requete('/api/atelier/snapshot?monde=reel&board=%s' % board, entetes={'Cookie': 'gona_mc=fixture-cookie'})
            self.assertTrue(snap['ok'])
            cles = [t['key'] for t in snap['taches']]
            self.assertEqual(len(cles), len(set(cles)), 'doublon dans la scène : %s' % cles)
            vues = set(cles)
            apres, pages = None, 0
            while True:
                url = '/api/atelier/closes?board=%s&limite=1&generation=%s' % (board, snap['generation'])
                if apres:
                    url += '&apres=' + apres
                s, c = self.requete(url, entetes={'Cookie': 'gona_mc=fixture-cookie'})
                self.assertEqual(s, 200, c)
                pages += 1
                vues.update(x['key'] for x in c['cartes'])
                apres = c.get('suivant')
                if not apres or pages > 20:
                    break
            con = sqlite3.connect(db)
            attendues = {board + '/' + r[0] for r in con.execute('select id from tasks')}
            statuts = dict(con.execute('select id,status from tasks'))
            con.close()
            self.assertEqual(vues, attendues, 'clés scène + closes != SQLite pour %s' % board)
            self.assertTrue(all(k.startswith(board + '/') for k in vues), 'clé sans board : fuite entre boards')
            # La scène ne montre que des tâches dont le statut est connu de la projection.
            source = server._atelier_proj.compteurs_source(server.atelier_config(), board)
            self.assertEqual(set(source[0]), attendues)
        self.assertEqual(len(statuts), 5)

    # -- 3. zéro inférence induite par l'affichage ----------------------------------------------------
    def test_aucun_processus_pendant_l_affichage(self):
        interdit = AssertionError('un processus externe a été lancé pendant l’affichage')
        with patch('subprocess.run', side_effect=interdit), patch('subprocess.Popen', side_effect=interdit), \
             patch('subprocess.check_output', side_effect=interdit):
            s, h = self.requete('/api/atelier/health', entetes={'Cookie': 'gona_mc=fixture-cookie'})
            self.assertEqual((s, h['ok']), (200, True))
            for mon, board in (('demo', 'gona'), ('reel', 'gona'), ('reel', 'default')):
                s, d = self.requete('/api/atelier/snapshot?monde=%s&board=%s' % (mon, board),
                                    entetes={'Cookie': 'gona_mc=fixture-cookie'})
                self.assertEqual((s, d['ok']), (200, True), (mon, board))
            s, c = self.requete('/api/atelier/closes?board=gona', entetes={'Cookie': 'gona_mc=fixture-cookie'})
            self.assertEqual((s, c['ok']), (200, True))
        # Aucun client de modèle dans la chaîne d'affichage (source lue, pas seulement le comportement).
        for nom in ('atelier_monde.py', 'atelier_projection.py'):
            src = (Path(__file__).resolve().parents[1] / nom).read_text(encoding='utf-8')
            for interdit_txt in ('subprocess', 'requests', 'urllib.request', 'openai', 'chat/completions'):
                self.assertNotIn(interdit_txt, src, '%s ne doit pas contenir %s' % (nom, interdit_txt))

    # -- 4. fluidité sous charge ----------------------------------------------------------------------
    def test_fluidite_grosse_base(self):
        grosse = self.root / 'grosse'
        now = 1798630000.0
        import random
        rnd = random.Random(7)
        taches, events, runs = [], [], []
        for i in range(600):
            tid = 't_c%07d' % i
            st = ('ready', 'running', 'scheduled', 'done', 'archived', 'blocked', 'todo')[i % 7]
            taches.append(dict(id=tid, title='Charge %04d' % i, status=st, assignee='gpt5', tenant='arpagona',
                               created_at=now - 10000 + i * 5,
                               completed_at=(now - 1000 + i) if st in ('done', 'archived') else None,
                               current_run_id=(i + 1) if st == 'running' else None,
                               result='ok' if st in ('done', 'archived') else None))
            if st == 'running':
                runs.append((i + 1, tid, 'gpt5', 'running', None, now - 300, now - 5, None))
        for j in range(4000):
            events.append(('t_c%07d' % rnd.randrange(600), None, rnd.choice(('heartbeat', 'worker_bound', 'progress', 'commented')),
                           '{}', now - 5000 + j))
        cfg = _base_fixture(grosse, taches, events=events, runs=runs)
        gona = grosse / 'kanban' / 'boards' / 'gona' / 'kanban.db'
        gona.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cfg.boards['gona'], gona)
        default = grosse / 'kanban.db'
        shutil.copyfile(cfg.boards['gona'], default)
        with patch.object(server, 'KANBAN_DB', default), patch.dict(os.environ, {'ATELIER_GONA_DB': str(gona)}):
            server._ATELIER.update(cle=None, banc=None)
            t0 = time.monotonic()
            s, snap = self.requete('/api/atelier/snapshot?monde=reel&board=gona', entetes={'Cookie': 'gona_mc=fixture-cookie'})
            t_snap = time.monotonic() - t0
            self.assertEqual((s, snap['ok']), (200, True))
            self.assertGreaterEqual(len(snap['taches']), 400)   # ouvertes + quelques livrées récentes
            t0 = time.monotonic()
            vus = {t['key'] for t in snap['taches']}
            apres, pages = None, 0
            while True:
                url = '/api/atelier/closes?board=gona&limite=200&generation=%s' % snap['generation']
                if apres:
                    url += '&apres=' + apres
                s, c = self.requete(url, entetes={'Cookie': 'gona_mc=fixture-cookie'})
                self.assertEqual(s, 200)
                pages += 1
                vus.update(x['key'] for x in c['cartes'])
                apres = c.get('suivant')
                if not apres:
                    break
            t_closes = time.monotonic() - t0
            self.assertLess(t_snap, 3.0, 'instantané de 600 tâches trop lent : %.2fs' % t_snap)
            self.assertLess(t_closes, 3.0, 'pagination des closes trop lente : %.2fs' % t_closes)
            con = sqlite3.connect(gona)
            attendues = {'gona/' + r[0] for r in con.execute('select id from tasks')}
            con.close()
            self.assertEqual(len(attendues), 600)
            self.assertEqual(vus, attendues)   # scène + closes = toutes les tâches, sans perte sous charge
            print('[porte6] 600 tâches, 4000 événements : instantané %.0f ms, closes %d pages %.0f ms'
                  % (t_snap * 1000, pages, t_closes * 1000))
            server._ATELIER.update(cle=None, banc=None)


if __name__ == '__main__':
    unittest.main()
