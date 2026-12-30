import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import qcm
import veille_mail as mail


class MailTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name).resolve()
        self.q = self.p / 'refonte/qcm'
        self.v = self.p / 'documents/veille18'
        self.d = self.v / 'dossiers/demo'
        self.d.mkdir(parents=True)
        (self.q / 'sets').mkdir(parents=True)
        (self.p / 'token').write_text('fixture')
        with patch.dict(os.environ, GONA_MC_TOKEN_FILE=str(self.p / 'token'), GONA_MC_DATA_DIR=str(self.p)):
            import server
        self.h = object.__new__(server.Handler)
        self.h.humain = lambda: True
        self.h.send = lambda status, data: (status, data)
        for k, v in [('PROFILE', self.p), ('QCM_DIR', self.q), ('DECISIONS', self.q / 'journal')]:
            mock = patch.object(qcm, k, v)
            mock.start()
            self.addCleanup(mock.stop)
        self.lot = self.q / 'sets/veille-test.json'
        self.lot.write_bytes(mail.encode(dict(id='veille-test', items=[dict(id='o-demo', question='Envoyer ?',
            aide='À : test\n----- MESSAGE COMPLET -----\nBonjour\n----- FIN -----',
            choices=[dict(id='oui', label='Oui, envoyer'), dict(id='modif', label='Modifier')])])))
        env = dict(to='test@example.org', subject='Objet', canal='mail', boite='test', pj=['/local/cv.pdf'])
        (self.d / 'envoi.json').write_bytes(mail.encode(env))
        (self.d / 'corps.txt').write_text('Bonjour')
        self.o = dict(entreprise='Démo', poste='Test', statut='propose', dossier=str(self.d), canal='mail',
                      decision=dict(set='veille-test', item='o-demo', empreinte=mail.empreinte(env, 'Bonjour')))
        self.ledger = self.v / 'offres.json'
        self.ledger.write_bytes(mail.encode(dict(offres=dict(demo=self.o))))

    def post(self, **kw):
        return self.h.veille_dossier('demo', dict(id='demo', **kw))

    def test_edit_no_hook_and_exact_validation(self):
        with patch.object(qcm, '_lancer_hook') as hook, patch.object(qcm.declencheur, 'apres_reponse_qcm'):
            old = self.h.veille_dossier('demo')[1]['version']
            corps = 'Été\n\nMerci !\n'
            code, result = self.post(subject='Nouveau', corps=corps, version=old)
            self.assertEqual(code, 200)
            self.assertEqual(result['pj'], ['cv.pdf'])
            self.assertEqual(result['original']['corps'], 'Bonjour')
            self.assertEqual((self.d / 'corps.txt').read_text(), corps)
            self.assertIn('Objet : Nouveau', mail.lire(self.lot)['items'][0]['aide'])
            expected = hashlib.sha256(json.dumps(['test@example.org', 'Nouveau', corps, ['cv.pdf']],
                                                ensure_ascii=False).encode()).hexdigest()[:16]
            self.assertEqual(expected, mail.lire(self.ledger)['offres']['demo']['decision']['empreinte'])
            self.assertEqual(self.post(corps='a', version=old)[0], 409)
            for version in (None, old):
                with self.assertRaises(qcm.QcmError):
                    qcm.answer('veille-test', 'o-demo', 'oui', version=version)
            hook.assert_not_called()
            self.assertFalse((self.q / 'answers.jsonl').exists())
            qcm.answer('veille-test', 'o-demo', 'oui', version=expected, resume=False)
            hook.assert_called_once()
            self.assertEqual(self.post(corps='après oui')[0], 409)

    def test_modif_reopens_without_rewriting_answer(self):
        answers = self.q / 'answers.jsonl'
        answers.write_text(json.dumps(dict(set='veille-test', item='o-demo', choice='modif')) + '\n')
        before = answers.read_bytes()
        self.assertEqual(qcm.snapshot()['items'][0]['mail'], 'demo')
        self.assertEqual(self.post(corps='Retouche')[0], 200)
        self.assertEqual(answers.read_bytes(), before)

    def test_refus(self):
        for ident in ('../demo', 'absent', None):
            self.assertEqual(self.h.veille_dossier(ident, {'corps': 'a'})[0], 400)
        for kw in [dict(corps='  '), dict(subject='a\nb'), dict(to='ailleurs'), {}]:
            self.assertEqual(self.post(**kw)[0], 400)
        for change in [dict(statut='valide'), dict(envoi=dict(message_id='fait')), dict(dossier='/ailleurs')]:
            self.ledger.write_bytes(mail.encode(dict(offres=dict(demo={**self.o, **change}))))
            self.assertEqual(self.post(corps='a')[0], 409)
        self.h.humain = lambda: False
        self.assertEqual(self.h.veille_dossier('demo')[0], 403)
        self.assertEqual(self.post(corps='a')[0], 403)
        self.assertEqual((self.d / 'corps.txt').read_text(), 'Bonjour')

    def test_rollback_and_symlink(self):
        original = mail.remplacer
        def fail(p, data):
            if p == self.lot:
                raise OSError()
            original(p, data)
        with patch.object(mail, 'remplacer', fail):
            self.assertEqual(self.post(corps='Autre', subject='Autre')[0], 409)
        self.assertEqual(self.h.veille_dossier('demo')[1]['corps'], 'Bonjour')
        path = self.d / 'corps.txt'
        path.rename(self.p / 'outside')
        path.symlink_to(self.p / 'outside')
        self.assertEqual(self.post(corps='a')[0], 409)
