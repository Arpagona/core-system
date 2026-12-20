import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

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

    def test_une_seule_fenetre_publiee_l_autre_indisponible_sans_estimation(self):
        r = raw(); r['raw']['rate_limit'].pop('primary_window')
        d = quotas.snapshot(fetch=lambda: r)
        self.assertFalse(d['windows'][0]['available']); self.assertIsNone(d['windows'][0]['remaining_pct'])
        self.assertTrue(d['windows'][1]['available'])

    def test_valeurs_aberrantes_refusees(self):
        for bad in (None, 'x', True, -1, 101):
            d = quotas.normalize(raw(used5=bad), datetime.now(timezone.utc))
            self.assertFalse(d['windows'][0]['available'], bad)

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


if __name__ == '__main__':
    unittest.main()
