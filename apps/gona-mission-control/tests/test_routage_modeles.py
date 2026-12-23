"""Routage des modèles (décision Thibaud du 23/12/2026) : Astra 6.3 orchestre, DeepSeek exécute, Qwen secours."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False)
_tok.write('fixture-token')
_tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)

import server
import tasks
import declencheur


class RoutageModelesTests(unittest.TestCase):
    def test_alias_model_chat_limites_a_la_hierarchie(self):
        self.assertEqual(server.MODEL_ALIASES, {
            'astra': ('gpt-6.3-astra', 'openai-codex'),
            'deepseek': ('deepseek-v4.1-flash', 'opencode-go'),
            'qwen': ('qwen3.8-27b-exl3', 'custom:b70-exl3')})
        self.assertEqual(set(server.MODEL_ALIASES), {'astra', 'deepseek', 'qwen'})

    def test_tache_de_fond_epingle_deepseek(self):
        args = tasks.create_args('Titre témoin', 'cle-1')
        i = args.index('--model')
        self.assertEqual(args[i:i + 2], ('--model', 'deepseek-v4.1-flash'))
        i = args.index('--provider')
        self.assertEqual(args[i:i + 2], ('--provider', 'opencode-go'))
        self.assertEqual(args[-2:], ('--', 'Titre témoin'))

    def test_mission_declencheur_epingle_deepseek(self):
        args = declencheur.carte_args('Titre', 'cle', 'gpt5', 'arpagona', 5, 't_12345678')
        i = args.index('--model')
        self.assertEqual(args[i:i + 2], ['--model', 'deepseek-v4.1-flash'])
        i = args.index('--provider')
        self.assertEqual(args[i:i + 2], ['--provider', 'opencode-go'])
        i = args.index('--parent')
        self.assertEqual(args[i + 1], 't_12345678')
        self.assertEqual(args[-1], 'Titre')

    def test_mission_autre_assignee_sans_epingle(self):
        args = declencheur.carte_args('Titre', 'cle', 'task', 'arpagona', 5)
        self.assertNotIn('--model', args)
        self.assertNotIn('--provider', args)


if __name__ == '__main__':
    unittest.main()
