import json
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quotas


def raw(used5=2, used7=3, d5=timedelta(hours=1), d7=timedelta(days=5), sec5=18000, sec7=604800, plan='Plus'):
    now = datetime.now(timezone.utc)
    return {'plan': plan, 'raw': {'rate_limit': {
        'primary_window': {'used_percent': used5, 'limit_window_seconds': sec5, 'reset_at': int((now + d5).timestamp())},
        'secondary_window': {'used_percent': used7, 'limit_window_seconds': sec7, 'reset_at': int((now + d7).timestamp())}}}}


class QuotasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'GONA_MC_QUOTAS': '1', 'GONA_MC_QUOTAS_PYTHON': sys.executable,
                                           'GONA_MC_QUOTAS_AGENT_DIR': self.tmp.name,
                                           'GONA_MC_QUOTAS_CACHE': str(Path(self.tmp.name) / 'c.json')})
        self.env.start()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_pourcentage_restant_et_echeance_paris(self):
        d = quotas.snapshot(fetch=lambda: raw(2, 3))
        a, b = d['windows']
        self.assertEqual((a['key'], a['remaining_pct'], a['used_pct']), ('5h', 98, 2))
        self.assertEqual((b['key'], b['remaining_pct']), ('7j', 97))
        self.assertRegex(a['reset_paris'], r'^\d\d:\d\d$|^\S+ \d+ \S+ \d\d:\d\d$')
        want = datetime.fromisoformat(a['reset_at']).astimezone(quotas.PARIS)
        self.assertTrue(a['reset_paris'].endswith('%02d:%02d' % (want.hour, want.minute)))
        self.assertRegex(b['reset_paris'], r'^(lun|mar|mer|jeu|ven|sam|dim)\. \d+ ')
        self.assertEqual((d['age_s'], d['stale'], d['plan']), (0, False, 'Plus'))

    def test_fenetres_identifiees_par_duree_pas_par_position(self):
        r = raw(sec5=604800, sec7=18000, used5=40, used7=10)   # positions inversées
        d = quotas.snapshot(fetch=lambda: r)
        self.assertEqual([(w['key'], w['remaining_pct']) for w in d['windows']], [('5h', 90), ('7j', 60)])

    def test_une_seule_fenetre_publiee_pas_de_jauge_fantome(self):
        r = raw(); r['raw']['rate_limit'].pop('primary_window')
        d = quotas.snapshot(fetch=lambda: r)
        self.assertEqual([w['key'] for w in d['windows']], ['7j'])
        self.assertTrue(d['windows'][0]['available'])
        self.assertIn('hebdomadaire', d['note'])

    def test_offre_pro_une_fenetre_hebdomadaire_et_plan_lisible(self):
        # Réponse réelle du compte Codex Pro (30/12/2026) : plan prolite, semaine seule.
        now = datetime.now(timezone.utc)
        r = {'plan': 'Prolite', 'raw': {'rate_limit': {
            'primary_window': {'used_percent': 12, 'limit_window_seconds': 604800,
                               'reset_at': int((now + timedelta(days=6)).timestamp())},
            'secondary_window': None}}}
        d = quotas.snapshot(fetch=lambda: r)
        self.assertEqual(d['plan'], 'Pro')
        self.assertEqual([(w['key'], w['remaining_pct']) for w in d['windows']], [('7j', 88)])
        self.assertIn('Offre Pro', d['note'])

    def test_aucune_fenetre_publiee_reste_indisponible_sans_estimation(self):
        r = {'plan': 'Plus', 'raw': {'rate_limit': {}}}
        d = quotas.snapshot(fetch=lambda: r)
        self.assertEqual([w['key'] for w in d['windows']], ['5h', '7j'])
        self.assertTrue(all(not w['available'] and w['remaining_pct'] is None for w in d['windows']))

    def test_valeurs_aberrantes_refusees(self):
        for bad in (None, 'x', True, -1, 101):
            d = quotas.normalize(raw(used5=bad), datetime.now(timezone.utc))
            self.assertNotIn('5h', [w['key'] for w in d['windows']])
            self.assertTrue(all(w['remaining_pct'] is not None or not w['available'] for w in d['windows']), bad)

    def test_cache_ttl_pas_de_second_appel(self):
        n = []
        f = lambda: n.append(1) or raw()
        quotas.snapshot(fetch=f); quotas.snapshot(fetch=f)
        self.assertEqual(len(n), 1)

    def test_echec_garde_derniere_mesure_stale_puis_indisponible(self):
        quotas.snapshot(fetch=lambda: raw())
        def boom(): raise RuntimeError('réseau')
        with patch.object(quotas, 'TTL', 0):
            d = quotas.snapshot(fetch=boom)
            self.assertTrue(d['ok'] and d['stale']); self.assertEqual(d['windows'][0]['remaining_pct'], 98)
            with patch.object(quotas, 'STALE_MAX', -1):
                d = quotas.snapshot(fetch=boom)
                self.assertFalse(d['ok']); self.assertIn('indisponibles', d['reason']); self.assertNotIn('windows', d)

    def test_jamais_de_cache_ni_mesure_indisponible(self):
        def boom(): raise RuntimeError('compte OpenAI Codex non connecté')
        d = quotas.snapshot(fetch=boom)
        self.assertEqual(d['ok'], False); self.assertIn('non connecté', d['reason'])

    def test_fenetre_echue_n_affiche_plus_de_pourcentage(self):
        d = quotas.snapshot(fetch=lambda: raw(d5=timedelta(seconds=-5)))
        self.assertFalse(d['windows'][0]['available']); self.assertIn('renouvelée', d['windows'][0]['note'])

    def test_reset_apres_cache_echoit_a_la_lecture(self):
        quotas.snapshot(fetch=lambda: raw(d5=timedelta(seconds=1)))
        p = Path(os.environ['GONA_MC_QUOTAS_CACHE']); c = json.loads(p.read_text())
        c['windows'][0]['reset_at'] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(); p.write_text(json.dumps(c))
        self.assertFalse(quotas.snapshot(fetch=lambda: raw())['windows'][0]['available'])

    def test_desactive_par_defaut(self):
        with patch.dict(os.environ, {'GONA_MC_QUOTAS': ''}):
            self.assertFalse(quotas.enabled()); self.assertFalse(quotas.snapshot()['ok'])

    def test_cache_prive_et_sans_secret(self):
        r = raw(); r['raw']['account_id'] = 'SECRET'; r['raw']['access_token'] = 'SECRET'
        d = quotas.snapshot(fetch=lambda: r)
        p = Path(os.environ['GONA_MC_QUOTAS_CACHE'])
        self.assertEqual(oct(p.stat().st_mode & 0o777), '0o600')
        self.assertNotIn('SECRET', p.read_text() + json.dumps(d))

    def test_refresh_force_mais_anti_rafale(self):
        n = []
        f = lambda: n.append(1) or raw()
        quotas.snapshot(fetch=f); quotas.snapshot(fetch=f, force=True)
        self.assertEqual(len(n), 1)


class OpenCodeQuotasTests(unittest.TestCase):
    KEY = 'sk-test-opencode-secret-1234'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.envfile = Path(self.tmp.name) / '.env'
        self.envfile.write_text('# test\nAUTRE=1\nexport OPENCODE_GO_API_KEY="%s"\n' % self.KEY)
        self.env = patch.dict(os.environ, {
            'GONA_MC_OPENCODE': '1',
            'GONA_MC_OPENCODE_ENV_FILE': str(self.envfile),
            'GONA_MC_OPENCODE_CACHE': str(Path(self.tmp.name) / 'oc.json')})
        self.env.start()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def oc(self, r=0, w=11, m=6, dr=timedelta(hours=3), dw=timedelta(days=5), dm=timedelta(days=8), st='ok'):
        now = datetime.now(timezone.utc)
        iso = lambda d: (now + d).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        return {'usage': {'rolling': {'status': st, 'percent': r, 'resetsAt': iso(dr)},
                          'weekly': {'status': st, 'percent': w, 'resetsAt': iso(dw)},
                          'monthly': {'status': st, 'percent': m, 'resetsAt': iso(dm)}}}

    def test_normalisation_trois_fenetres_et_restant(self):
        d = quotas.opencode_snapshot(fetch=lambda: self.oc())
        self.assertTrue(d['ok'])
        self.assertEqual([w['key'] for w in d['windows']], ['rolling', 'weekly', 'monthly'])
        self.assertEqual([w['used_pct'] for w in d['windows']], [0, 11, 6])
        self.assertEqual([w['remaining_pct'] for w in d['windows']], [100, 89, 94])
        self.assertEqual([w['label'] for w in d['windows']], ['5 h', 'Semaine', 'Mois'])
        self.assertTrue(all(w['available'] for w in d['windows']))
        self.assertRegex(d['windows'][0]['reset_paris'], r'^(\d\d:\d\d|(lun|mar|mer|jeu|ven|sam|dim)\. \d+ \S+ \d\d:\d\d)$')
        self.assertRegex(d['windows'][1]['reset_paris'], r'^(lun|mar|mer|jeu|ven|sam|dim)\. \d+ ')
        want = datetime.fromisoformat(d['windows'][0]['reset_at']).astimezone(quotas.PARIS)
        self.assertTrue(d['windows'][0]['reset_paris'].endswith('%02d:%02d' % (want.hour, want.minute)))
        self.assertEqual((d['age_s'], d['stale'], d['stale_reason']), (0, False, None))
        self.assertIn('OpenCode', d['source'])

    def test_percent_zero_et_cent(self):
        d = quotas.opencode_snapshot(fetch=lambda: self.oc(0, 100, 100))
        self.assertEqual([w['remaining_pct'] for w in d['windows']], [100, 0, 0])
        self.assertEqual([w['used_pct'] for w in d['windows']], [0, 100, 100])

    def test_resetsat_passe_plus_de_pourcentage(self):
        d = quotas.opencode_snapshot(fetch=lambda: self.oc(dr=timedelta(seconds=-5)))
        w = d['windows'][0]
        self.assertFalse(w['available']); self.assertIsNone(w['remaining_pct']); self.assertIn('renouvelée', w['note'])

    def test_fenetre_absente_ou_invalide_sans_estimation(self):
        r = self.oc(); del r['usage']['monthly']; r['usage']['weekly']['percent'] = 101
        d = quotas.opencode_snapshot(fetch=lambda: r)
        self.assertTrue(d['ok'])
        self.assertFalse(d['windows'][1]['available']); self.assertFalse(d['windows'][2]['available'])
        self.assertIsNone(d['windows'][2]['remaining_pct']); self.assertIn('non publiée', d['windows'][2]['note'])

    def test_401_403_timeout_reseau_messages_courts_sans_secret(self):
        for code, motif in ((401, '401'), (403, '403')):
            with patch.object(quotas.urllib.request, 'urlopen',
                              side_effect=urllib.error.HTTPError(quotas.OC_URL, code, 'x', None, None)):
                d = quotas.opencode_snapshot()
                self.assertFalse(d['ok']); self.assertIn(motif, d['reason'])
                self.assertNotIn(self.KEY, json.dumps(d, ensure_ascii=False))
        with patch.object(quotas.urllib.request, 'urlopen', side_effect=TimeoutError('x')):
            d = quotas.opencode_snapshot()
            self.assertFalse(d['ok']); self.assertIn('délai dépassé', d['reason'])
        with patch.object(quotas.urllib.request, 'urlopen', side_effect=urllib.error.URLError('refused')):
            d = quotas.opencode_snapshot()
            self.assertFalse(d['ok']); self.assertIn('injoignable', d['reason'])

    def test_appel_http_timeout_10s_et_cle_en_entete(self):
        body = json.dumps(self.oc()).encode()
        resp = MagicMock(); resp.__enter__.return_value.read.return_value = body
        with patch.object(quotas.urllib.request, 'urlopen', return_value=resp) as m:
            d = quotas.opencode_snapshot()
            self.assertTrue(d['ok']); self.assertEqual(d['windows'][1]['remaining_pct'], 89)
            req = m.call_args.args[0]
            self.assertEqual(m.call_args.kwargs.get('timeout'), 10)
            self.assertEqual(req.get_header('Authorization'), 'Bearer ' + self.KEY)
            self.assertNotIn(self.KEY, json.dumps(d, ensure_ascii=False))

    def test_aucun_secret_dans_sortie_cache_ni_erreur(self):
        d = quotas.opencode_snapshot(fetch=lambda: self.oc())
        p = Path(os.environ['GONA_MC_OPENCODE_CACHE'])
        self.assertEqual(oct(p.stat().st_mode & 0o777), '0o600')
        self.assertNotIn(self.KEY, json.dumps(d, ensure_ascii=False) + p.read_text())

    def test_cle_lue_dans_fichier_env_guillemets_et_export(self):
        self.assertEqual(quotas.opencode_key(), self.KEY)
        self.assertTrue(quotas.opencode_enabled())
        Path(os.environ['GONA_MC_OPENCODE_ENV_FILE']).write_text("OPENCODE_GO_API_KEY='abc123'\n")
        self.assertEqual(quotas.opencode_key(), 'abc123')

    def test_cache_ttl_pas_de_second_appel_et_anti_rafale(self):
        n = []
        f = lambda: n.append(1) or self.oc()
        quotas.opencode_snapshot(fetch=f); quotas.opencode_snapshot(fetch=f)
        self.assertEqual(len(n), 1)
        quotas.opencode_snapshot(fetch=f, force=True)
        self.assertEqual(len(n), 1)

    def test_echec_garde_mesure_stale_puis_indisponible(self):
        quotas.opencode_snapshot(fetch=lambda: self.oc())
        def boom(): raise RuntimeError('réseau')
        with patch.object(quotas, 'OC_TTL', 0):
            d = quotas.opencode_snapshot(fetch=boom)
            self.assertTrue(d['ok'] and d['stale']); self.assertEqual(d['windows'][1]['remaining_pct'], 89)
            self.assertIn('réseau', d['stale_reason'])
            with patch.object(quotas, 'OC_STALE_MAX', -1):
                d = quotas.opencode_snapshot(fetch=boom)
                self.assertFalse(d['ok']); self.assertIn('indisponibles', d['reason']); self.assertNotIn('windows', d)

    def test_desactivation_et_cle_absente(self):
        with patch.dict(os.environ, {'GONA_MC_OPENCODE': ''}):
            d = quotas.opencode_snapshot()
            self.assertFalse(d['ok']); self.assertIn('non activé', d['reason'])
        Path(os.environ['GONA_MC_OPENCODE_ENV_FILE']).unlink()
        d = quotas.opencode_snapshot()
        self.assertFalse(d['ok']); self.assertIn('non configurée', d['reason'])


if __name__ == '__main__':
    unittest.main()
