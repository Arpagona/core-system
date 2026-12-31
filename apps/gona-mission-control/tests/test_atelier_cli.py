"""Processus synthétiques et instantanés SQLite jetables, sans appel au CLI."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import atelier_cli as cli
import atelier_reel as reel
from tests.test_atelier_projection import base

EXEC = ['codex', 'exec', '-m', cli.MODELE]


class PresenceCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.proc = self.root / 'proc'
        self.proc.mkdir()

    def processus(self, pid, args=EXEC, parent=0, groupe=None, etat='S', env=()):
        d = self.proc / str(pid)
        d.mkdir(exist_ok=True)
        (d / 'cmdline').write_bytes(('\0'.join(args)+'\0').encode())
        (d / 'stat').write_text(f'{pid} (nom ) composé) {etat} {parent} {groupe or pid} 0')
        (d / 'environ').write_bytes(('\0'.join(env)+'\0').encode())
        return d

    def groupes(self):
        return cli.processus_astra_cli(self.proc)

    def test_modeles(self):
        m = cli.MODELE
        for commande in ('exec', 'resume'):
            for options in (['-m', m], ['--model', m], ['--model='+m], ['-m='+m],
                            ['-c', 'model="'+m+'"'], ['-c', 'model='+m]):
                with self.subTest(commande=commande, options=options):
                    self.processus(1, ['/bin/codex', commande, *options, 'OK'])
                    self.assertEqual(self.groupes(), {1: None})

    def test_rejets(self):
        for pid, args in enumerate((['codex-code-mode-host', *EXEC[1:]], ['python', *EXEC],
                                    ['node', 'autre.js', *EXEC[1:]], ['codex', 'login', *EXEC[1:]],
                                    ['codex', 'app-server', *EXEC[1:]], [*EXEC, '--version'],
                                    [*EXEC, '--model=autre'], ['codex', 'exec', 'texte '+cli.MODELE],
                                    ['codex', 'exec', '--', '-m', cli.MODELE]), 1):
            self.processus(pid, args)
        self.processus(20, etat='Z')
        self.processus(21).joinpath('stat').unlink()
        self.assertEqual(self.groupes(), {})
        self.processus(22)
        with patch.object(os, 'getuid', return_value=os.getuid()+1):
            self.assertEqual(self.groupes(), {})

    def test_environnement_minimal(self):
        self.processus(1, env=['AUTRE_HERMES_KANBAN_TASK=t_faux', 'CLE=test', 'HERMES_KANBAN_TASK=t_vrai'])
        self.assertEqual(self.groupes(), {1: 't_vrai'})
        self.processus(1, env=['HERMES_KANBAN_TASK=t_vrai CLE=test'])
        self.assertEqual(self.groupes(), {1: None})

    def test_ancetres(self):
        self.processus(1, ['sh'], env=['HERMES_KANBAN_TASK=t_parent'])
        for pid in range(2, 6):
            self.processus(pid, ['sh'], parent=pid-1)
        self.processus(6, parent=5)
        self.processus(7, parent=6)
        self.assertEqual(self.groupes(), {6: 't_parent', 7: None})

    def test_groupes(self):
        self.processus(1, ['/bin/node', '/opt/codex.js', *EXEC[1:]])
        self.assertEqual(self.groupes(), {1: None})
        self.processus(2, parent=1, groupe=1)
        self.processus(3)
        self.assertEqual(self.groupes(), {1: None, 3: None})
        a = cli.agent_astra_cli('gona', proc_root=self.proc)
        self.assertIsNone(a['mission'])
        self.assertIsNone(a['tache'])
        self.assertNotIn(tuple(a['pos']), reel.POSTS)

    def test_snapshot(self):
        cfg = base(self.root, [dict(id='t_test', title='codex exec -m gpt-6.3-astra', status='ready',
                                    assignee='gpt5', tenant='arpagona', created_at=1)])
        registre = reel.ap.Registre(cfg, 'gona')
        commandes = reel.ReelCommandes(cfg)

        def agents():
            return reel.snapshot_reel(registre, commandes, 'gona')['agents']

        detecter = cli.processus_astra_cli
        with patch.object(cli, 'processus_astra_cli', side_effect=lambda _: detecter(self.proc)):
            self.assertEqual(agents(), [])
            self.processus(1, env=['HERMES_KANBAN_TASK=t_test'])
            self.processus(2)
            a, = agents()
            self.assertEqual((a['id'], a['nom'], a['tache']), ('astra-cli', 'astra cli', 'gona/t_test'))
            self.assertEqual(a['mission'], cli.agent_astra_cli('gona', [], cfg)['mission'])
            self.assertEqual(a['mission']['titre'], 'codex exec -m gpt-6.3-astra')
            self.processus(1, etat='Z')
            self.processus(2, etat='Z')
            self.assertEqual(agents(), [])
        with patch.object(cli, 'processus_astra_cli', side_effect=RuntimeError):
            self.assertEqual(agents(), [])
