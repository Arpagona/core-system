import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import report_local_summary as local
from report_summary import _short


class SummaryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(local, 'enabled', True))
        self.root = Path(tmp.name)
        self.enterContext(patch.multiple(local.config, PROFILE=self.root, DATA_DIR=self.root))
        self.parts = [('Le dossier reste en cours. ' * 11).strip()] * 3

    def test_sentences(self):
        self.assertEqual(_short('Fait. Encore une phrase trop longue.', 16), 'Fait.')
        self.assertEqual(_short('Retour Kokoro non retrouvé demain', 21), 'Retour Kokoro non …')
        self.assertEqual(_short('Indivisible', 4), 'Indivisible')

    def test_dates_kept_and_filenames_removed(self):
        text = 'Le rappel est prévu le 05/01 et la commande le 10/12. ' * 5
        self.assertEqual(len(local.validate(text + '\n\n' + text + '\n\n' + text, '05/01 10/12 1 2 3')), 3)
        for token in ['skills/diagramming/moteur/', 'audit.json']:
            sample = ' '.join(['Fait.'] * 20) + ' ' + token + ' ' + ' '.join(['Sans.'] * 20)
            self.assertNotIn(token, '\n\n'.join(local.validate('a\n\n' + sample + '\n\n' + sample, '')))

    def test_response(self):
        text = '\n\n'.join(self.parts)
        self.assertEqual(local.validate(text, ''), self.parts)
        for bad in [None, '', text[:-1], text + ' 872.', '# ' + text, text.replace('\n', ' ')]:
            self.assertFalse(local.validate(bad, ''))
        with patch.object(local.http.client, 'HTTPConnection') as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = b'{"choices":[{"message":{"content":null}}]}'
            self.assertFalse(local.generate('x' * 30000))
            conn.assert_called_once_with('127.0.0.1', 8080, timeout=30)
            body = json.loads(conn.return_value.request.call_args.args[2])
            self.assertFalse(body['chat_template_kwargs']['enable_thinking'])
            self.assertEqual(len(body['messages'][1]['content']), 20000)

    def test_background_and_cache(self):
        gate = threading.Event()
        with patch.object(local, 'generate', side_effect=lambda _: gate.wait(2) and self.parts) as gen:
            self.assertFalse(local.cached('a', 'texte'))
            self.assertFalse(local.cached('a', 'texte'))
            gate.set()
            local._jobs.join()
            self.assertEqual(local.cached('a', 'texte'), self.parts)
            gen.assert_called_once()
            self.assertFalse(local.cached('b', 'texte'))
            self.assertFalse(local.cached('a', 'modifié'))
            local._jobs.join()
            self.assertEqual(gen.call_count, 3)

    def test_failure_backoff(self):
        for i, err in enumerate([TimeoutError(), ConnectionRefusedError(), ValueError()]):
            with patch.object(local, 'generate', side_effect=err) as gen:
                self.assertFalse(local.cached(str(i), 'texte'))
                local._jobs.join()
                self.assertFalse(local.cached(str(i), 'texte'))
                gen.assert_called_once()

    def test_profile_only(self):
        path = self.root / 'reports' / 'doc.md'
        path.parent.mkdir()
        source = 'Source ' * 150
        path.write_text(source)
        (path.parent / 'link.md').symlink_to(path)
        with patch.object(local, 'cached', return_value=self.parts) as cache:
            item = {}
            local.attach(item, 'a', 'reports/link.md reports/../doc.md')
            cache.assert_not_called()
            local.attach(item, 'a', '`reports/doc.md`')
            cache.assert_called_once_with('a', source.strip())
            self.assertEqual(item['local_summary'], self.parts)
