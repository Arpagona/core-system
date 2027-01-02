import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import formation


class FormationTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / 'lecons.json'
        self.data = dict(debut='2026-01-01', droits=dict(gona='Prépare', toi='Décide'),
                         lecons=[dict(id=str(n), titre='Action', geste='Clique', raison='Vérifie', exemple='Hier')
                                 for n in range(6)])

    def test_menu(self):
        web = Path(__file__).resolve().parents[1] / 'web'
        self.assertRegex((web / 'proto.js').read_text(), r'id: "systeme"[^}]+"formation"')

        self.assertIn('[data-view="formation"]{order:41}', (web / 'proto.css').read_text())

    def test_reload(self):
        self.assertFalse(formation.present(self.root))
        self.assertTrue(formation.lire(self.root)['absent'])
        for raw in ('{', 'null', '{}', '[]'):
            self.file.write_text(raw)
            self.assertTrue(formation.lire(self.root)['invalide'])
        self.file.write_text(json.dumps(self.data))
        self.assertEqual(len(formation.lire(self.root)['lecons']), 6)
        self.data['lecons'].pop()
        self.file.write_text(json.dumps(self.data))
        self.assertEqual(len(formation.lire(self.root)['lecons']), 5)

    def test_calendar(self):
        self.file.write_text(json.dumps(self.data))
        days = [formation.lire(self.root, date(2026, 1, 1) + timedelta(days=n)) for n in range(27)]
        self.assertEqual([d['index'] for d in days[:12]], [n // 2 for n in range(12)])
        self.assertEqual([i for i,d in enumerate(days) if formation.rappel(d)], [12, 19, 26])

    def test_state(self):
        self.file.write_text(json.dumps(self.data))
        for key, value in (('../other', True), ('0', 'false'), ('7', False)):
            self.assertRaises(ValueError, formation.marquer, self.root, key, value)
        for value in (True, True, False, False):
            formation.marquer(self.root, '0', value)
            self.assertIs(formation.lire(self.root)['lecons'][0]['lue'], value)
