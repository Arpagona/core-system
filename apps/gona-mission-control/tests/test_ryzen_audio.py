import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ryzen_audio as ra


def fake_resolve(raw):
    p = Path(raw).resolve(strict=True)
    return p, 'audio/wav'


class RyzenAudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.profile = t / 'profile'
        (self.profile / 'reports').mkdir(parents=True)
        self.wav = self.profile / 'reports' / 'A.wav'; self.wav.write_bytes(b'RIFF')
        self.other = self.profile / 'reports' / 'B.wav'; self.other.write_bytes(b'RIFF')
        self.txt = self.profile / 'reports' / 'x.txt'; self.txt.write_text('x')
        self.outside = t / 'C.wav'; self.outside.write_bytes(b'RIFF')
        bindir = t / 'bin'; bindir.mkdir()
        fake = bindir / 'pw-play'; fake.write_text('#!/bin/sh\nsleep 30\n'); fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.old_path = os.environ['PATH']; os.environ['PATH'] = str(bindir) + ':' + self.old_path
        self.db = t / 'k.db'
        c = sqlite3.connect(self.db)
        c.execute('create table tasks(id text, result text)'); c.execute('create table task_events(kind text, payload text)')
        c.execute('insert into tasks values(?,?)', ('t_1', 'Fichiers : MEDIA:%s et %s' % (self.wav, self.outside)))
        c.commit(); c.close()
        ra._current.update(proc=None, name=None, path=None)

    def tearDown(self):
        ra.stop(); os.environ['PATH'] = self.old_path; self.tmp.cleanup()

    def play(self, p, busy=lambda: None):
        return ra.play(str(p), fake_resolve, self.profile, [self.db], busy=busy)

    def test_play_stop_et_pas_de_superposition(self):
        self.assertEqual(self.play(self.wav)['playing'], 'A.wav')
        self.assertEqual(ra.state()['playing'], 'A.wav')
        with self.assertRaises(ra.RyzenAudioError) as e:
            self.play(self.wav)
        self.assertEqual(e.exception.status, 409)
        self.assertIsNone(ra.stop()['playing'])
        self.assertIsNone(ra.state()['playing'])

    def test_refus_chemins(self):
        for p, status in ((self.other, 403), (self.outside, 403), (self.txt, 415)):
            with self.assertRaises(ra.RyzenAudioError) as e:
                self.play(p)
            self.assertEqual(e.exception.status, status, p)

    def test_occupe_ne_lance_pas(self):
        with self.assertRaises(ra.RyzenAudioError) as e:
            self.play(self.wav, busy=lambda: 'Un appel ou un micro est actif sur le Ryzen')
        self.assertEqual(e.exception.status, 409)
        self.assertIsNone(ra.state()['playing'])

    def test_busy_reason_flux_externes(self):
        def node(cls, state, pid='1'):
            return {'type': 'PipeWire:Interface:Node', 'info': {'state': state, 'props': {'media.class': cls, 'application.process.id': pid}}}
        self.assertIsNone(ra.busy_reason([node('Stream/Output/Audio/Internal', 'running'), node('Stream/Output/Audio', 'idle')]))
        self.assertIn('appel', ra.busy_reason([node('Stream/Input/Audio', 'running')]))
        self.assertIn('joue', ra.busy_reason([node('Stream/Output/Audio', 'running')]))


if __name__ == '__main__':
    unittest.main()
