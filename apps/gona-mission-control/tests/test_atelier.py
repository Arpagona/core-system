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


if __name__ == '__main__':
    unittest.main()
