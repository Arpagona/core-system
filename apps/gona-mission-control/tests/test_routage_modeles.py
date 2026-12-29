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

    def test_defaut_deepseek_et_explicite_opus_astra(self):
        self.assertEqual(wp.choose(), ('deepseek-v4.1-flash', 'opencode-go'))
        self.assertEqual(wp.choose('deepseek'), wp.choose())
        self.assertEqual(wp.choose('opus'), ('claude-opus-5-6', 'claude-subscription-directsdk-experimental'))
        self.assertEqual(wp.choose('astra'), ('gpt-6.3-astra', 'openai-codex'))
        self.assertEqual(wp.choose('qwen'), ('qwen3.8-27b-exl3', 'custom:b70-exl3'))
        for invalid in ('autre', '', []):
            with self.assertRaises(ValueError):
                wp.choose(invalid)

    def test_creation_native_sans_alias_deepseek(self):
        event = dict(assignee='gpt5', model_override=None, provider_override=None)
        for iso in ('2026-12-29T12:00:00+00:00', '2026-12-30T22:59:59+00:00',
                    '2026-12-30T23:00:00+00:00', '2027-06-01T12:00:00+00:00'):
            instant = datetime.fromisoformat(iso)
            self.assertEqual(wp.implicit_pair(event, instant.timestamp()), wp.WORKERS['deepseek'])
        chat = tasks.create_args('Titre témoin', 'cle-1')
        mission = declencheur.carte_args('Titre', 'cle', 'gpt5', 'arpagona', 5, 't_12345678')
        for args in (chat, mission):
            self.assertEqual((args[args.index('--model')+1], args[args.index('--provider')+1]), wp.WORKERS['deepseek'])
        self.assertEqual(chat[-2:], ('--', 'Titre témoin'))
        self.assertEqual(mission[-3:], ['--parent', 't_12345678', 'Titre'])
        self.assertIsNone(wp.implicit_pair(dict(event, model_override='explicit'), instant.timestamp()))

    def test_carte_native_ancien_defaut_et_choix_explicite(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / 'board.db'
            context = json.dumps(dict(board='gona', db=str(db), task_id='t'))
            with sqlite3.connect(db) as c:
                c.execute('create table task_events(id integer primary key, task_id, kind, payload, created_at)')
                event = dict(assignee='gpt5', model_override=None, provider_override=None)
                c.execute("insert into task_events values(1,'t','created',?,?)", (json.dumps(event), 1798600000))
                c.commit()
                self.assertEqual(wp.native_default(context), wp.WORKERS['deepseek'])
                c.execute("insert into task_events values(2,'t','model_override_set','{}',1)")
                c.commit()
                self.assertIsNone(wp.native_default(context))
                explicit = dict(assignee='gpt5', model_override='gpt-6.3-astra', provider_override='openai-codex')
                c.execute("insert into task_events values(3,'t','created',?,2)", (json.dumps(explicit),))
                c.commit()
                self.assertIsNone(wp.native_default(context))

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
                    create table task_events(id integer primary key, task_id, kind, payload, created_at);
                    create table session_model_usage(session_id, model, task, api_call_count, first_seen);
                    insert into session_model_usage values ('s','deepseek-v4.1-flash','vision',1,1);
                    insert into session_model_usage values ('other','deepseek-v4.1-flash','',1,2);
                """)
                c.execute("insert into task_events values (1,'t','owner_admitted',?,1)", (json.dumps({'session_id':'s'}),))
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