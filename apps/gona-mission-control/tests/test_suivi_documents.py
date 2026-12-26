"""Résolution relative limitée à la racine des rapports du profil."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server


class Documents(unittest.TestCase):
    def test_scoped_relative(self):
        with tempfile.TemporaryDirectory() as d:
            profile = Path(d)
            reports = profile / 'reports'
            reports.mkdir()
            note = reports / 'Mon bilan.md'
            note.write_text('Bilan')
            (profile / 'privé.md').write_text('Hors rapports')
            (reports / 'lien.md').symlink_to(profile / 'privé.md')
            with patch.object(server, 'PROFILE', profile), patch.object(server, 'FILE_ROOTS', (profile,)):
                self.assertEqual(server.download_file('reports/Mon bilan.md')[0], note)
                for name in ('reports/../privé.md', 'reports/lien.md', 'privé.md'):
                    with self.assertRaises(ValueError):
                        server.download_file(name)
