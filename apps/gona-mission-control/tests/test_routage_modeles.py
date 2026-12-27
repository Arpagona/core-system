"""Routage des cartes et reçus du moteur, indépendants du chat."""
import sqlite3
import json
from unittest.mock import patch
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

from dataclasses import dataclass
from datetime import datetime
import worker_policy as wp
import mc_task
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

    def test_frontiere_paris_et_creation_native(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.execute('create table tasks(id integer primary key, assignee, model_override, provider_override)')
        c.execute(wp.default_trigger())
        for iso, expected in [('2026-12-30T22:59:59+00:00', ('claude-opus-5-6', 'claude-subscription-directsdk-experimental')),
                              ('2026-12-30T23:00:00+00:00', ('gpt-6.3-astra', 'openai-codex'))]:
            instant = datetime.fromisoformat(iso)
            c.create_function('unixepoch', 0, lambda: int(instant.timestamp()))
            c.execute("insert into tasks(assignee) values ('gpt5')")
            self.assertEqual(c.execute('select model_override,provider_override from tasks order by id desc').fetchone(), expected)
            with patch.object(wp, 'datetime') as clock:
                clock.now.return_value = instant
                chat = tasks.create_args('Titre témoin', 'cle-1')
                mission = declencheur.carte_args('Titre', 'cle', 'gpt5', 'arpagona', 5, 't_12345678')
                for args in (chat, mission):
                    self.assertEqual((args[args.index('--model')+1], args[args.index('--provider')+1]), expected)
                self.assertEqual(chat[-2:], ('--', 'Titre témoin'))
                self.assertEqual(mission[-3:], ['--parent', 't_12345678', 'Titre'])
        c.execute("insert into tasks values (3, 'gpt5', 'explicit', 'p')")
        self.assertEqual(c.execute('select model_override from tasks where id=3').fetchone()[0], 'explicit')

    def test_abonnement_et_chaine_privee(self):
        for paid, percent, ok in [(False, 5, True), (True, 5, False), (None, 5, False), (False, 97, False)]:
            self.assertEqual(wp.allowed(paid, {'session': percent, 'weekly_all': 10}), ok)
        self.assertFalse(wp.allowed(False, {}))

        @dataclass
        class Policy:
            source: str = 'kanban'
            kanban_json: str = '{}'
            model: str = wp.WORKERS['opus'][0]
            provider: str = wp.WORKERS['opus'][1]
            config_json: str = '{}'
            request_json: str = '{}'
            credential_ref: str = None
        cfg = {}
        p = Policy()
        self.assertIs(wp.prepare(p, cfg, '', lambda _: True), p)
        self.assertEqual([x['model'] for x in cfg['fallback_model']], ['gpt-6.3-astra', 'deepseek-v4.1-flash'])
        safe = wp.prepare(p, cfg, '', lambda _: False)
        self.assertEqual(safe.model, 'gpt-6.3-astra')
        self.assertEqual(json.loads(safe.config_json)['model']['provider'], 'openai-codex')
        self.assertEqual([x['model'] for x in cfg['fallback_model']], ['deepseek-v4.1-flash'])
        for source in ('cron', 'cli'):
            cfg = {}
            wp.prepare(Policy(source=source), cfg, '', lambda _: True)
            self.assertEqual(cfg, {})

    def test_choix_cli_et_validation_serveur(self):
        base = ['start', '--title', 'T', '--brief', 'B', '--done-when', 'C']
        with patch.object(mc_task, 'call', return_value={'ok': True}) as api:
            for alias, pair in wp.WORKERS.items():
                mc_task.main(base + ['--model', alias])
                args = tasks.create_args('T', 'k', api.call_args.args[1]['model'])
                self.assertEqual((args[args.index('--model')+1], args[args.index('--provider')+1]), pair)
            with self.assertRaises(SystemExit):
                mc_task.main(base + ['--model', 'autre'])
        for invalid in ('autre', [], ''):
            with self.assertRaises(tasks.TaskError):
                tasks.create_args('T', 'k', invalid)

    def test_repli_reel_du_worker_pas_des_auxiliaires(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / 'fixture.db'
            with sqlite3.connect(db) as c:
                c.executescript("""
                    create table task_events(id integer primary key, task_id, kind, payload);
                    create table session_model_usage(session_id, model, task, api_call_count, first_seen);
                    insert into session_model_usage values ('s','deepseek-v4.1-flash','vision',1,1);
                    insert into session_model_usage values ('other','deepseek-v4.1-flash','',1,2);
                """)
                c.execute("insert into task_events values (1,'t','owner_admitted',?)", (json.dumps({'session_id':'s'}),))
                c.commit()
                route = lambda: tasks.worker_route(db, db, 't', 'gpt-6.3-astra')
                self.assertIn('non confirmé', route())
                c.execute("insert into session_model_usage values ('s','gpt-6.3-astra','',1,3)")
                c.commit()
                self.assertEqual(route(), 'Astra')
                self.assertIn('Repli Opus → Astra', tasks.worker_route(db, db, 't', 'claude-opus-5-6'))
                c.execute("insert into session_model_usage values ('s','deepseek-v4.1-flash','',1,4)")
                c.commit()
                self.assertIn('Repli Astra → DeepSeek', route())
                self.assertIn('non confirmé', tasks.worker_route(db, None, 't', 'gpt-6.3-astra'))

    def test_mission_autre_assignee_sans_epingle(self):
        args = declencheur.carte_args('Titre', 'cle', 'task', 'arpagona', 5)
        self.assertNotIn('--model', args)
        self.assertNotIn('--provider', args)


if __name__ == '__main__':
    unittest.main()