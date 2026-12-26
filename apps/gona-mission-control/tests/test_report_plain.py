"""Présentation en clair des comptes rendus (règle Thibaud 24/12/2026) : média en tête, texte simple, question visible.

Vérifie : extraction « En clair », fiche de présentation, extraction prudente sans jargon, question à choix,
média vidéo (clé opaque, Range, 206, 416, 304), absence de chemin exposé, ordre d'affichage, et le front.
"""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import report_decisions
import report_images
import report_plain
import report_summary

HERE = Path(__file__).resolve().parent
APP = HERE.parent


class EnClair(unittest.TestCase):
    def test_section_en_clair_prioritaire(self):
        content = ('## À retenir\n\nRésultat : sha 71cf34ac, 1080×1920, 24,64 s, /home/thibaud/x.mp4.\n\n'
                   '## En clair\n\nLe Reel est prêt. Tu peux le regarder juste au-dessus.\n\n'
                   '## Détails\n\nPlein de technique sha 71cf34ac (t_75b69652).\n')
        got = report_plain.build(content, '', report_summary.a_retenir(content, ''))
        self.assertEqual(got['source'], 'en_clair')
        self.assertEqual(got['result'], 'Le Reel est prêt. Tu peux le regarder juste au-dessus.')

    def test_fiche_de_presentation_pour_ancien_compte_rendu(self):
        content = '## À retenir\n\nRésultat : Le Reel existe en v3, visible dans ~/Bureau/x/ENT-P1.mp4 (sha 71cf34ac).\n'
        ov = {'t_aaaaaaaa': {'result': 'Le Reel est prêt. Il est visible juste au-dessus.',
                             'question': {'text': 'Faut-il produire une version 4 ?', 'reco': 'non',
                                          'choices': [{'id': 'oui', 'detail': 'Nouveau montage'},
                                                      {'id': 'non', 'detail': 'On garde celui-ci'}]}}}
        got = report_plain.build(content, '', report_summary.a_retenir(content, ''), ov, 't_aaaaaaaa')
        self.assertEqual(got['source'], 'fiche')
        self.assertEqual(got['result'], 'Le Reel est prêt. Il est visible juste au-dessus.')
        item = report_decisions.from_question(got['question'])
        self.assertTrue(item['closed']); self.assertEqual(item['reco'], 'non')
        self.assertEqual([c['id'] for c in item['choices']], ['oui', 'non'])

    def test_extraction_sans_jargon(self):
        content = ('## À retenir\n\nRésultat : Sonde Eddy réparée (reg_drive_current 0 → 12) et table recalibrée.\n'
                   'Impact : la machine imprime de nouveau.\n\n## Détails\n\nG28, QGL applied true, maillage 60×60.\n')
        got = report_plain.build(content, '', report_summary.a_retenir(content, ''))
        self.assertEqual(got['source'], 'derive')
        self.assertIn('Sonde Eddy', got['result'])
        for bad in ('→', 'reg_drive_current', 'QGL', 'G28', '60×60', 'sha'):
            self.assertNotIn(bad, got['result'])

    def test_aucun_texte_invente(self):
        got = report_plain.build('', '', None)
        self.assertEqual(got['result'], ''); self.assertEqual(got['source'], 'none')

    def test_jury_et_identifiants_retires(self):
        s = report_plain.dejargon('Jury cycle 3 : DA 8,1 / rétention 8,2, grand public 7,6 (t_75b69652, sha 71cf34ac). '
                                  'Le Reel est prêt pour la demande de prix.')
        self.assertNotIn('jury', s.lower()); self.assertNotIn('t_75b69652', s); self.assertNotIn('sha', s)
        self.assertIn('Le Reel est prêt', s)

    def test_chemins_quelconques_retires_date_gardee(self):
        s = report_plain.dejargon('Le Reel est là : /tmp/abc123/Bureau/Reel/ENT-P1.mp4. Il a été fait le 24/12/2026.')
        self.assertNotIn('/tmp/abc123', s); self.assertNotIn('ENT-P1.mp4', s)
        self.assertIn('Le Reel est là', s); self.assertIn('24/12/2026', s)


class Question(unittest.TestCase):
    def test_question_avec_choix_et_recommandation(self):
        content = ('## Question\n\nFaut-il produire une version 4 du Reel ?\n\n'
                   '- Oui : nouveau montage après le 26/12.\n- Non : on garde la version actuelle.\n'
                   'Recommandation : oui — le plan de prix presse.\n\n## Détails\n\nsha 71cf34ac\n')
        items = report_decisions.parse(content)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it['question'], 'Faut-il produire une version 4 du Reel ?')
        self.assertTrue(it['closed']); self.assertEqual(it['reco'], 'oui')
        self.assertEqual([c['id'] for c in it['choices']], ['oui', 'non'])
        self.assertIn('nouveau montage', it['choices'][0]['detail'])
        self.assertIn('presse', it['reco_text'])

    def test_question_ouverte_garde_le_texte_libre(self):
        content = '## Décision\n\nQuelle version publier ?\n'
        items = report_decisions.parse(content)
        self.assertEqual(len(items), 1); self.assertFalse(items[0]['closed'])


class MediaVideo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.db = sqlite3.connect(':memory:')
        self.db.execute('create table tasks (id text, title text, result text, body text, status text, completed_at int)')
        self.db.execute('create table task_events (id integer primary key, task_id text, kind text, payload text, ts int)')
        self.db.execute('create table task_attachments (id integer primary key, task_id text, stored_path text, created_at int)')
        self.folder = self.home / 'Bureau' / 'Reel - test'
        self.folder.mkdir(parents=True)
        self.mp4 = self.folder / 'ENT-P1.mp4'
        self.mp4.write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'A' * 4000)
        self.poster = self.folder / 'Apercu.jpg'
        self.poster.write_bytes(b'\xff\xd8\xff\xe0' + b'B' * 200 + b'\xff\xd9')
        self.other = self.home / 'reports' / 'essai' / 'evidence'
        self.other.mkdir(parents=True)
        self.jpg = self.other / 'webcam_1238.jpg'
        self.jpg.write_bytes(b'\xff\xd8\xff\xe0' + b'C' * 100 + b'\xff\xd9')

    def tearDown(self):
        self.db.close(); self.tmp.cleanup()

    def _media(self, result):
        return report_images.card_media(self.db, 't_75b69652', result, lambda raw: report_images.default_validate(raw, self.home), self.home)

    def test_video_trouvee_par_le_texte_avec_affiche(self):
        result = ('## À retenir\n\nLe Reel est visible : ~/Bureau/Reel - test/ENT-P1.mp4\n')
        result = result.replace('~/Bureau/Reel - test/ENT-P1.mp4', str(self.mp4))
        got = self._media(result)
        self.assertEqual([m['kind'] for m in got], ['video'])
        self.assertEqual(got[0]['name'], 'ENT-P1.mp4')
        self.assertEqual(got[0]['poster']['path'], self.poster.resolve())
        pub = report_images.public_media(got, 't_75b69652', result)
        self.assertEqual(pub[0]['kind'], 'video')
        self.assertTrue(pub[0]['url'].startswith('/api/report-media?task=t_75b69652&k='))
        self.assertNotIn(str(self.home), json.dumps(pub))          # aucun chemin exposé
        self.assertIn('poster', pub[0]); self.assertTrue(pub[0]['poster']['url'].startswith('/api/report-image?task='))

    def test_video_par_piece_jointe_puis_image(self):
        self.db.execute('insert into task_attachments (task_id, stored_path, created_at) values (?,?,?)',
                        ('t_75b69652', str(self.mp4), 1))
        self.db.execute('insert into task_attachments (task_id, stored_path, created_at) values (?,?,?)',
                        ('t_75b69652', str(self.jpg), 2))
        got = self._media('')
        self.assertEqual([m['kind'] for m in got], ['video', 'image'])   # la vidéo passe devant
        self.assertEqual([m['name'] for m in got], ['ENT-P1.mp4', 'webcam_1238.jpg'])

    def test_meme_video_jointe_et_citee_une_seule_fois(self):
        # la carte réelle ENT-P1 porte la pièce jointe ET cite le fichier du Bureau (avec son affiche) : une seule vidéo
        att = self.home / 'attachments' / 't_75b69652' / 'ENT-P1.mp4'
        att.parent.mkdir(parents=True)
        att.write_bytes(self.mp4.read_bytes())
        self.db.execute('insert into task_attachments (task_id, stored_path, created_at) values (?,?,?)',
                        ('t_75b69652', str(att), 1))
        got = self._media('Le Reel est là : %s' % self.mp4)
        self.assertEqual([m['kind'] for m in got], ['video'])
        self.assertEqual(got[0]['path'], att.resolve())
        self.assertEqual(got[0]['poster']['path'], self.poster.resolve())   # affiche complétée par la copie citée

    def test_cle_opaque_et_recherche(self):
        got = self._media(str(self.mp4))
        k = got[0]['k']
        self.assertRegex(k, r'^[0-9a-f]{12}$')
        self.assertNotIn('ENT-P1', k)
        found = report_images.find(self.db, 't_75b69652', k, str(self.mp4), lambda raw: report_images.default_validate(raw, self.home), self.home)
        self.assertEqual(found['kind'], 'video')
        self.assertIsNone(report_images.find(self.db, 't_75b69652', '../etc/passwd', str(self.mp4)))
        self.assertIsNone(report_images.find(self.db, 't_75b69652', '0' * 12, str(self.mp4)))

    def test_hors_zone_refuse(self):
        secret = self.home / 'Bureau' / 'token.txt'
        secret.write_text('x')
        with self.assertRaises(ValueError):
            report_images.default_validate(str(secret), self.home)

    def test_legende_reprise_du_rapport(self):
        self.assertEqual(report_images.caption('webcam_1238.jpg', 'la Webcam 1238 montre la buse'), 'Webcam 1238')
        self.assertEqual(report_images.caption('ENT-P1.mp4', 'le Reel ENT-P1 est prêt'), 'ENT-P1')
        # sans mention dans le rapport : les mots du fichier, jamais l'extension ni un chemin
        self.assertEqual(report_images.caption('ENT-P1.mp4', 'aucune mention ici'), 'ENT P1')
        self.assertEqual(report_images.caption('x.jpg', 'rien'), 'X')
        # légende AFFICHÉE sous le média : expression du rapport seulement, jamais un nom de fichier
        self.assertEqual(report_images.caption('webcam_1238.jpg', 'la Webcam 1238 montre la buse', fallback=False), 'Webcam 1238')
        self.assertEqual(report_images.caption('ENT-P1.mp4', 'aucune mention ici', fallback=False), '')
        pub = report_images.public_media([{'k': 'a' * 12, 'kind': 'video', 'name': 'ENT-P1.mp4', 'path': self.mp4,
                                           'ctype': 'video/mp4', 'size': 10}], 't_75b69652', 'aucune mention ici')
        self.assertEqual(pub[0]['caption'], '')
        self.assertEqual(pub[0]['alt'], 'ENT P1')          # étiquette d'accessibilité, sans extension


class Route(unittest.TestCase):
    """Route /api/report-media : en-têtes, Range, ETag, refus (même banc que test_report_images)."""

    def setUp(self):
        import threading
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        db_path = root / 'kanban.db'
        self.db = sqlite3.connect(db_path)
        self.db.executescript("""
            create table tasks(id text primary key, title text, body text, result text, block_kind text, status text, completed_at integer);
            create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
            create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
            create table task_attachments(id integer primary key autoincrement, task_id text, filename text, stored_path text, content_type text, size integer default 0, uploaded_by text, created_at integer default 0);
        """)
        folder = root / 'Bureau' / 'Reel'
        folder.mkdir(parents=True)
        self.mp4 = folder / 'ENT-P1.mp4'
        self.mp4.write_bytes(bytes(range(256)) * 40)          # 10 240 octets
        self.jpg = folder / 'Apercu.jpg'
        self.jpg.write_bytes(b'\xff\xd8\xff\xe0' + b'x' * 50 + b'\xff\xd9')
        self.db.execute('insert into tasks (id, title, body, result, status, completed_at) values (?,?,?,?,?,?)',
                        ('t_75b69652', 'Reel', '', 'Le Reel est là : %s' % self.mp4, 'done', 1798000000))
        self.db.commit()
        import server
        self.server = server
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'MEDIA_ROOTS', (root,)),
                        patch.object(server, 'report_media_roots', lambda: (root,)),
                        patch.object(server, '_card_db', lambda ident: db_path),
                        # banc hermétique : jamais la vraie fiche de présentation du profil
                        patch.dict(os.environ, {'GONA_MC_EN_CLAIR_FILE': str(root / 'absent.json')})]
        for p in self.patches:
            p.start()
        self.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True); self.thread.start()
        self.key = report_images.key_of(self.mp4.resolve())

    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.db.close(); self.tmp.cleanup()

    def _get(self, path, headers=None, auth=True):
        import http.client
        h = {'X-MC-Token': 'fixture-token'} if auth else {}
        h.update(headers or {})
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request('GET', path, None, h)
        r = c.getresponse(); body = r.read(); c.close()
        return r.status, dict(r.getheaders()), body

    def test_mp4_integral_puis_range(self):
        url = '/api/report-media?task=t_75b69652&k=%s' % self.key
        code, heads, body = self._get(url)
        self.assertEqual(code, 200); self.assertEqual(heads.get('Content-Type'), 'video/mp4')
        self.assertEqual(heads.get('Accept-Ranges'), 'bytes'); self.assertEqual(len(body), 10240)
        self.assertIn('inline', heads.get('Content-Disposition', ''))
        code, heads, body = self._get(url, {'Range': 'bytes=100-199'})
        self.assertEqual(code, 206); self.assertEqual(len(body), 100)
        self.assertEqual(heads.get('Content-Range'), 'bytes 100-199/10240')
        self.assertEqual(body, bytes(range(256))[100:200])
        code, heads, body = self._get(url, {'Range': 'bytes=-50'})
        self.assertEqual(code, 206); self.assertEqual(len(body), 50)
        code, heads, body = self._get(url, {'Range': 'bytes=999999-'})
        self.assertEqual(code, 416)
        etag = self._get(url)[1].get('ETag')
        self.assertEqual(self._get(url, {'If-None-Match': etag})[0], 304)

    def test_affiche_et_refus(self):
        pkey = report_images.key_of(self.jpg.resolve())
        code, heads, body = self._get('/api/report-image?task=t_75b69652&k=%s' % pkey)
        self.assertEqual(code, 200); self.assertEqual(heads.get('Content-Type'), 'image/jpeg')
        self.assertEqual(self._get('/api/report-image?task=t_75b69652&k=000000000000')[0], 400)
        self.assertEqual(self._get('/api/report-media?task=t_ffffffff&k=%s' % self.key)[0], 400)
        self.assertEqual(self._get('/api/report-media?task=t_75b69652&k=../../etc/passwd')[0], 400)
        self.assertEqual(self._get('/api/report-media?task=t_75b69652&k=%s' % self.key, auth=False)[0], 401)

    def test_rapport_porte_media_et_texte_en_clair(self):
        import feed
        rep = feed.card_report(str(self.root / 'kanban.db'), 't_75b69652', media=self.server.report_media_file)
        self.assertEqual([m['kind'] for m in rep['media']], ['video'])
        self.assertEqual(rep['media'][0]['url'], '/api/report-media?task=t_75b69652&k=%s' % self.key)
        self.assertEqual(rep['media'][0]['poster']['key'], report_images.key_of(self.jpg.resolve()))
        self.assertTrue(rep['simple']['result'])                     # texte en clair, même pour un ancien rapport
        self.assertNotIn(str(self.root), json.dumps(rep['media']))   # jamais de chemin dans les médias
        self.assertNotIn(str(self.root), json.dumps(rep['simple']))  # ni dans le texte en clair


if __name__ == '__main__':
    unittest.main()
