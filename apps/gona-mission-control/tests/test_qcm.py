import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
import qcm

SET = {'id': 'demo', 'titre': 'Démo', 'card': 't_12345678', 'board': 'gona', 'items': [
    {'id': 'b-lent', 'ordre': 20, 'question': 'Deuxième ?', 'duree': '30 s', 'effects': ['secret'],
     'choices': [{'id': 'a', 'label': 'A', 'reco': True, 'v': {'fr': 'secret'}}, {'id': 'autre', 'label': 'Autre', 'other': True, 'hint': '12'}],
     'other_re': r'^\d{1,2}$', 'other_err': 'Un nombre'},
    {'id': 'a-vite', 'ordre': 10, 'question': 'Première ?', 'duree': '5 s',
     'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]}]}


class QcmTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'sets').mkdir()
        (root / 'sets' / 'demo.json').write_text(json.dumps(SET))
        self.patches = [patch.object(qcm, 'QCM_DIR', root), patch.object(qcm, 'DECISIONS', root / 'decisions.jsonl'),
                        patch.object(qcm, '_kanban_db', lambda board: root / 'absent.db')]
        for p in self.patches:
            p.start()
        self.root = root

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_snapshot_ordre_et_aucun_effet_expose(self):
        s = qcm.snapshot()
        self.assertEqual([i['id'] for i in s['items']], ['a-vite', 'b-lent'])
        self.assertEqual(s['lots'][0]['total'], 2)
        brut = json.dumps(s)
        self.assertNotIn('secret', brut)            # effets et valeurs restent côté serveur
        self.assertTrue(s['items'][0]['choices'][0]['reco'])
        self.assertEqual(s['items'][1]['choices'][1]['hint'], '12')

    def test_apercu_montage_limite_a_cache_shorts_preview(self):
        base = self.root / 'cache' / 'shorts-preview'
        (base / 'X-1').mkdir(parents=True)
        mp4 = base / 'X-1' / 'short.mp4'; mp4.write_bytes(b'x')
        jpg = base / 'X-1' / 'affiche.jpg'; jpg.write_bytes(b'x')
        dehors = self.root / 'secret.mp4'; dehors.write_bytes(b'x')
        with patch.object(qcm, 'APERCU_ROOT', base):
            ok = qcm._apercu({'video': str(mp4), 'affiche': str(jpg), 'canal': 'youtube', 'version': 'abc', 'legende': 'L' * 5000, 'titre': 'T'})
            self.assertEqual((ok['canal'], ok['version'], len(ok['legende'])), ('youtube', 'abc', 1200))
            self.assertTrue(ok['affiche'].endswith('affiche.jpg'))
            self.assertIsNone(qcm._apercu({'video': str(dehors)}))          # hors zone : refusé
            self.assertIsNone(qcm._apercu({'video': str(base / 'X-1' / '..' / '..' / 'secret.mp4')}))
            self.assertIsNone(qcm._apercu('x'))
            self.assertEqual(qcm._apercu({'video': str(mp4), 'affiche': str(dehors)})['affiche'], '')
            # fiche LinkedIn texte sans vidéo (24/12/2026) : texte + légendes par canal + horaires, bornés
            t = qcm._apercu({'texte': 'X' * 9000, 'canal': 'LinkedIn page ARPAGONA (texte)', 'version': 'v', 'legende': 'L',
                             'legendes': [{'canal': 'YouTube Shorts', 'texte': 'Y' * 5000}, {'canal': 'TikTok', 'texte': 'T'}] * 1,
                             'horaires': {'youtube': '12:15', 'tiktok': '18:30'}})
            self.assertEqual((t['video'], len(t['texte']), t['legendes'][0]['canal'], len(t['legendes'][0]['texte']), t['horaires']['youtube']), ('', 6000, 'YouTube Shorts', 4000, '12:15'))
            self.assertEqual(t['affiche'], '')
            # illustration jointe (30/12/2026) : PNG sous cache/shorts-preview seulement, légende courte
            png = base / 'X-1' / 'illustration.png'; png.write_bytes(b'x')
            im = qcm._apercu({'texte': 'T', 'image': str(png), 'image_legende': 'I' * 400, 'canal': 'LinkedIn page ARPAGONA (texte + illustration)', 'version': 'v', 'legende': 'L'})
            self.assertTrue(im['image'].endswith('illustration.png')); self.assertEqual(len(im['image_legende']), 160)
            self.assertEqual(qcm._apercu({'texte': 'T', 'image': str(dehors)})['image'], '')
            self.assertEqual(qcm._apercu({'image': str(png)})['image'], str(png.resolve()))

    def test_reponse_enregistree_commentee_et_item_disparait(self):
        with patch.object(qcm, '_cli') as cli:
            r = qcm.answer('demo', 'a-vite', 'oui')
        self.assertTrue(r['ok']); self.assertEqual(r['restant'], 1)
        args = cli.call_args[0]
        self.assertEqual(args[:5], ('--board', 'gona', 'comment', 't_12345678', '--author'))
        self.assertIn('Première ?', args[-1]); self.assertIn('Oui', args[-1])
        self.assertEqual([i['id'] for i in qcm.snapshot()['items']], ['b-lent'])
        lignes = [json.loads(x) for x in (self.root / 'decisions.jsonl').read_text().splitlines()]
        self.assertEqual((lignes[0]['type'], lignes[0]['card'], lignes[0]['choice']), ('qcm', 't_12345678', 'oui'))
        self.assertEqual(json.loads((self.root / 'answers.jsonl').read_text())['item'], 'a-vite')

    def test_autre_valide_le_format_et_la_longueur(self):
        with patch.object(qcm, '_cli'):
            for mauvais in ('', 'abc', '123', '[x]', 'x' * 200):
                with self.assertRaises(qcm.QcmError):
                    qcm.answer('demo', 'b-lent', 'autre', mauvais)
            self.assertFalse((self.root / 'answers.jsonl').exists())
            qcm.answer('demo', 'b-lent', 'autre', ' 12 ')
        self.assertEqual(json.loads((self.root / 'answers.jsonl').read_text())['other'], '12')

    def test_entrees_invalides(self):
        for args in (('../x', 'a', 'b'), ('demo', 'inconnu', 'oui'), ('demo', 'a-vite', 'zzz'), ('inconnu', 'a-vite', 'oui')):
            with self.assertRaises(qcm.QcmError):
                qcm.answer(*args)

    def test_commentaire_en_echec_ne_perd_pas_la_reponse(self):
        with patch.object(qcm, '_cli', side_effect=RuntimeError('kanban indisponible')):
            r = qcm.answer('demo', 'a-vite', 'non')
        self.assertTrue(r['ok']); self.assertIn('commentaire non posé', r['note'])
        self.assertEqual(len(qcm.snapshot()['items']), 1)

    def test_hook_lance_une_seule_fois_par_reponse(self):
        lot = dict(SET, hook=['/bin/true'])
        (self.root / 'sets' / 'demo.json').write_text(json.dumps(lot))
        with patch.object(qcm, '_cli'), patch.object(qcm.subprocess, 'Popen') as po:
            r = qcm.answer('demo', 'a-vite', 'oui')
        self.assertTrue(r['hook']); self.assertEqual(po.call_args[0][0], ['/bin/true'])

    def test_etat_du_hook_expose(self):
        (self.root / 'hook-demo.json').write_text(json.dumps({'ok': True, 'msg': 'fait'}))
        self.assertEqual(qcm.snapshot()['lots'][0]['maj']['msg'], 'fait')


class QcmStatique(unittest.TestCase):
    def test_interface_et_routes_sans_envoi(self):
        ui = (Path(__file__).resolve().parents[1] / 'web' / 'pdca-ui.js').read_text()
        srv = (Path(__file__).resolve().parents[1] / 'server.py').read_text()
        self.assertIn('/api/qcm/answer', ui); self.assertIn('atoi-qcm', ui); self.assertIn('maxLength = 600', ui); self.assertIn('atoi-apercu-legende', ui)
        self.assertIn("'/api/qcm'", srv); self.assertIn("'/api/qcm/answer'", srv)
        import re
        self.assertNotRegex(ui, r'/api/(chat|send|telegram|mail)')


if __name__ == '__main__':
    unittest.main()
