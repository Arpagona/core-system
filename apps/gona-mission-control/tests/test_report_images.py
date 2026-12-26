"""Images dans les comptes rendus : liste portée par la carte, jamais de chemin, route à clé opaque, cloisonnement."""
import http.client
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import feed
import report_images
import server

DDL = """create table tasks(id text primary key, title text, body text, result text, block_kind text, status text, completed_at integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
create table task_attachments(id integer primary key autoincrement, task_id text, filename text, stored_path text, content_type text, size integer default 0, uploaded_by text, created_at integer default 0);"""
JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00' + b'x' * 300 + b'\xff\xd9'
PNG = b'\x89PNG\r\n\x1a\n' + b'y' * 200
TID, OTHER = 't_74d56353', 't_aaaaaaaa'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name).resolve() / 'home'
        (self.home / 'lab3d/croquis').mkdir(parents=True)
        self.db = Path(self.tmp.name) / 'kanban.db'
        self.k = sqlite3.connect(self.db)
        self.k.executescript(DDL)
        self.k.commit()

    def tearDown(self):
        self.k.close()
        self.tmp.cleanup()

    def pic(self, rel, data=JPEG):
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return str(p)

    def card(self, tid=TID, result='Rapport complet. ' * 30, artifacts=(), attachments=(), status='done'):
        self.k.execute('insert into tasks(id,title,body,result,status,completed_at) values(?,?,?,?,?,?)',
                       (tid, 'Croquis', 'Brief', result, status, int(time.time())))
        self.k.execute("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)",
                       (tid, 'completed', json.dumps({'summary': 's', 'artifacts': list(artifacts)}), 1))
        for a in attachments:
            self.k.execute('insert into task_attachments(task_id,filename,stored_path) values(?,?,?)', (tid, Path(a).name, a))
        self.k.commit()
        return tid

    def report(self, tid=TID):
        return feed.card_report(str(self.db), tid, home=self.home)


class Liste(Base):
    def test_artifacts_images_are_listed_without_path(self):
        a, b = self.pic('lab3d/croquis/deux-lumieres.jpg'), self.pic('lab3d/croquis/coeur-de-pierre.jpg')
        self.card(artifacts=[a, b])
        rp = self.report()
        self.assertEqual([i['name'] for i in rp['images']], ['deux-lumieres.jpg', 'coeur-de-pierre.jpg'])
        self.assertEqual(rp['images'][0]['alt'], 'Deux lumieres')
        blob = json.dumps(rp)
        self.assertNotIn(str(self.home), blob)                       # jamais de chemin vers le navigateur
        self.assertRegex(rp['images'][0]['url'], r'^/api/report-image\?task=t_74d56353&k=[0-9a-f]{12}$')
        self.assertEqual(rp['state'], 'result')                      # le texte du rapport reste intact
        self.assertTrue(rp['content'].startswith('Rapport complet.'))

    def test_caption_reuses_accented_wording_of_the_report(self):
        self.card(result='1. Deux Lumières — le même objet. 2. Cœur de pierre — la surprise. ' + 'x' * 300,
                  artifacts=[self.pic('lab3d/croquis/deux-lumieres.jpg'), self.pic('lab3d/croquis/coeur-de-pierre.jpg'),
                             self.pic('lab3d/croquis/Planche_Finale.png', PNG)])
        self.assertEqual([i['alt'] for i in self.report()['images']], ['Deux Lumières', 'Cœur de pierre', 'Planche Finale'])
        self.assertEqual(report_images.caption('a-b.jpg', 'xxdeux'), 'A b')

    def test_attachments_and_artifacts_are_merged_without_duplicate(self):
        a, b = self.pic('lab3d/croquis/a.jpg'), self.pic('lab3d/croquis/b.png', PNG)
        self.card(artifacts=[a, a], attachments=[a, b])
        self.assertEqual(sorted(i['name'] for i in self.report()['images']), ['a.jpg', 'b.png'])

    def test_non_images_missing_files_secrets_and_outside_home_are_ignored(self):
        ok = self.pic('lab3d/croquis/ok.jpg')
        txt = self.pic('lab3d/croquis/notes.md', b'# n')
        sec = self.pic('.ssh/cle.png', PNG)
        tok = self.pic('lab3d/token/x.png', PNG)
        out = Path(self.tmp.name) / 'dehors.png'; out.write_bytes(PNG)
        big = self.pic('lab3d/croquis/enorme.jpg', JPEG)
        with patch.object(report_images, 'MAX_BYTES', 100):
            self.card(artifacts=[txt, sec, tok, str(out), str(self.home / 'absent.jpg'), big, 'relatif.png'])
            self.assertEqual(self.report()['images'], [])
        self.k.execute("update task_events set payload=?", (json.dumps({'artifacts': [txt, sec, tok, str(out), ok, 'relatif.png']}),))
        self.k.commit()
        self.assertEqual([i['name'] for i in self.report()['images']], ['ok.jpg'])

    def test_image_already_cited_by_media_is_not_repeated(self):
        a, b = self.pic('lab3d/croquis/a.jpg'), self.pic('lab3d/croquis/b.jpg')
        self.card(result='Voir MEDIA:%s ici. ' % a + 'x' * 400, artifacts=[a, b])
        self.assertEqual([i['name'] for i in self.report()['images']], ['b.jpg'])

    def test_card_without_image_has_empty_list(self):
        self.card(artifacts=[self.pic('lab3d/croquis/notes.md', b'# n')])
        rp = self.report()
        self.assertEqual(rp['images'], [])
        self.assertEqual(rp['state'], 'result')

    def test_card_without_attachment_table_still_works(self):
        self.k.execute('drop table task_attachments'); self.k.commit()
        self.card(artifacts=[self.pic('lab3d/croquis/a.jpg')])
        self.assertEqual(len(self.report()['images']), 1)

    def test_unknown_card_and_missing_db(self):
        self.assertEqual(feed.card_report(str(self.db), 't_00000000')['images'], [])
        self.assertEqual(feed.card_report(None, TID)['images'], [])

    def test_find_requires_opaque_key_of_that_card(self):
        a = self.pic('lab3d/croquis/a.jpg')
        self.card(artifacts=[a]); self.card(OTHER, artifacts=[])
        k = report_images.key_of(Path(a).resolve())
        self.assertIsNotNone(report_images.find(self.k, TID, k, home=self.home))
        self.assertIsNone(report_images.find(self.k, OTHER, k, home=self.home))   # clé d'une autre carte
        for bad in (a, '../../etc/passwd', '', None, 'ZZZZZZZZZZZZ'):
            self.assertIsNone(report_images.find(self.k, TID, bad, home=self.home))


class Route(Base):
    def setUp(self):
        super().setUp()
        self.media_root = self.home
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'MEDIA_ROOTS', (self.home,)),
                        patch.object(server, '_card_db', lambda ident: self.db)]
        for p in self.patches:
            p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever); self.thread.start()

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def get(self, path, auth=True, headers=None):
        h = {'X-MC-Token': 'fixture-token'} if auth else {}
        h.update(headers or {})
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port)
        c.request('GET', path, None, h)
        r = c.getresponse(); raw = r.read(); out = (r.status, dict(r.getheaders()), raw); c.close()
        return out

    def test_image_is_served_with_auth_only_and_matches_the_file(self):
        a = self.pic('lab3d/croquis/deux-lumieres.jpg')
        self.card(artifacts=[a])
        with patch.object(feed, 'card_report', wraps=feed.card_report):
            url = feed.card_report(str(self.db), TID, home=self.home, media=server.media_file)['images'][0]['url']
        self.assertEqual(self.get(url, auth=False)[0], 401)
        code, heads, raw = self.get(url)
        self.assertEqual((code, heads['Content-Type'], raw), (200, 'image/jpeg', JPEG))
        self.assertIn('private', heads['Cache-Control'])
        self.assertEqual(self.get(url, headers={'If-None-Match': heads['ETag']})[0], 304)

    def test_no_free_path_other_card_or_non_artifact(self):
        a = self.pic('lab3d/croquis/a.jpg'); stray = self.pic('lab3d/croquis/stray.jpg')
        self.card(artifacts=[a]); self.card(OTHER, artifacts=[])
        k = report_images.key_of(Path(a).resolve())
        self.assertEqual(self.get('/api/report-image?task=%s&k=%s' % (OTHER, k))[0], 400)               # autre carte
        self.assertEqual(self.get('/api/report-image?task=%s&k=%s' % (TID, report_images.key_of(Path(stray).resolve())))[0], 400)   # image non portée par la carte
        self.assertEqual(self.get('/api/report-image?task=%s&k=%s' % (TID, stray))[0], 400)             # chemin à la place de la clé
        self.assertEqual(self.get('/api/report-image?task=../x&k=' + k)[0], 400)
        self.assertEqual(self.get('/api/report-image?task=%s' % TID)[0], 400)

    def test_zone_check_of_media_is_applied_even_if_card_lists_the_file(self):
        a = self.pic('lab3d/croquis/a.jpg')
        self.card(artifacts=[a])
        k = report_images.key_of(Path(a).resolve())
        with patch.object(server, 'MEDIA_ROOTS', (Path(self.tmp.name) / 'ailleurs',)):
            self.assertEqual(self.get('/api/report-image?task=%s&k=%s' % (TID, k))[0], 400)


class Front(unittest.TestCase):
    def test_app_renders_media_in_tile_and_reader(self):
        js = (Path(__file__).resolve().parents[1] / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('function reportMedia(', js)
        self.assertIn('reportMedia(rp, where)', js)
        self.assertIn('reportHead(rep, it.task, "tile")', js)     # média, question, résultat en clair : dans cet ordre
        self.assertIn('reportHead(rp, task.id, "full")', js)
        self.assertIn('function reportEnClair(', js)
        self.assertNotIn('report-full-details', js)              # plus de rapport technique affiché
        self.assertNotIn('reportImages(', js)
        css = (Path(__file__).resolve().parents[1] / 'web' / 'alpha.css').read_text(encoding='utf-8')
        self.assertIn('.report-img{', css)
        self.assertIn('max-height:none', css)    # sinon .msg-media (420 px) déforme l'image
        self.assertIn('.report-video{', css)
        self.assertIn('.report-media-tile .report-video{max-height:34vh}', css)
        self.assertIn('.report-en-clair-text{', css)


if __name__ == '__main__':
    unittest.main()
